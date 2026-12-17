"""토스증권 Open API 어댑터.

공식 사양: https://developers.tossinvest.com/  (OpenAPI JSON: openapi.tossinvest.com/openapi-docs/latest/openapi.json)

- Base URL: https://openapi.tossinvest.com
- 인증: OAuth 2.0 Client Credentials (POST /oauth2/token, form-urlencoded), 유효기간 보통 24시간
  ※ client 당 유효 토큰은 1개 — 재발급하면 이전 토큰은 즉시 무효. 그래서 토큰을 state/ 에 캐시한다.
- 계좌/주문/자산 API 는 `X-Tossinvest-Account: {accountSeq}` 헤더 필요 (GET /api/v1/accounts 로 조회)
- 숫자 필드는 전부 문자열(decimal)로 온다.
- 허용 IP 에 등록되지 않은 IP 에서 호출하면 403.

안전장치:
- LIVE_TRADING=false 이면 주문은 로그만 남기고 전송하지 않는다(드라이런). 조회 API 는 정상 호출.
- 매수 금액이 MAX_ORDER_USD 를 넘으면 차단.
- 주문에 clientOrderId(멱등성 키)를 붙여 네트워크 재시도 시 중복 주문을 막는다.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import requests

from .base import Broker, Holding

log = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://openapi.tossinvest.com"
ET = "America/New_York"
TOKEN_CACHE = Path("state/toss_token.json")

ENDPOINTS = {
    "token": "/oauth2/token",
    "accounts": "/api/v1/accounts",
    "prices": "/api/v1/prices",
    "candles": "/api/v1/candles",
    "holdings": "/api/v1/holdings",
    "buying_power": "/api/v1/buying-power",
    "orderbook": "/api/v1/orderbook",
    "orders": "/api/v1/orders",
    "order": "/api/v1/orders/{orderId}",
    "cancel": "/api/v1/orders/{orderId}/cancel",
    "calendar_us": "/api/v1/market-calendar/US",
}

# 그룹별 초당 한도(문서 기준)보다 살짝 여유 있게
MIN_INTERVAL = 0.12
FILL_STATUSES = {"FILLED"}
DEAD_STATUSES = {"CANCELED", "REJECTED"}


class TossAPIError(RuntimeError):
    def __init__(self, msg: str, status: int | None = None, code: str | None = None):
        super().__init__(msg)
        self.status, self.code = status, code


def _d(x) -> float:
    return float(x) if x not in (None, "") else 0.0


class TossBroker(Broker):
    def __init__(self, cfg):
        if not (cfg.toss_client_id and cfg.toss_client_secret):
            raise ValueError(".env 에 TOSS_CLIENT_ID / TOSS_CLIENT_SECRET 을 설정하세요")
        self.base = (cfg.toss_base_url or DEFAULT_BASE_URL).rstrip("/")
        self.client_id = cfg.toss_client_id.strip()
        self.client_secret = cfg.toss_client_secret.strip()
        self.account_no = cfg.toss_account_no.strip().replace("-", "")
        self.live = cfg.live_trading
        self.max_order_usd = cfg.max_order_usd
        self.session = requests.Session()
        self._token: str | None = None
        self._token_exp = 0.0
        self._account_seq: int | None = None
        self.ext_limit_buffer = getattr(cfg, "ext_limit_buffer", 0.002)
        self._cal_cache: dict = {}
        self._last_call = 0.0
        self._lock = threading.Lock()
        self._load_token()
        if not self.live:
            log.warning("LIVE_TRADING=false — 토스 주문은 전송되지 않고 로그만 남습니다 (드라이런)")

    # ------------------------------------------------------------------ 인증
    def _load_token(self):
        try:
            j = json.loads(TOKEN_CACHE.read_text())
            if j.get("client_id") == self.client_id and j["exp"] > time.time() + 300:
                self._token, self._token_exp = j["access_token"], j["exp"]
        except (OSError, ValueError, KeyError):
            pass

    def _get_token(self, force: bool = False) -> str:
        if not force and self._token and time.time() < self._token_exp - 300:
            return self._token
        r = self.session.post(
            self.base + ENDPOINTS["token"],
            data={"grant_type": "client_credentials", "client_id": self.client_id,
                  "client_secret": self.client_secret},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=10,
        )
        if r.status_code != 200:
            try:
                e = r.json()
                msg = f"{e.get('error')}: {e.get('error_description', '')}"
            except ValueError:
                msg = r.text[:300]
            hint = ""
            if r.status_code == 403:
                hint = " (허용 IP 에 이 PC 의 공인 IP 가 등록돼 있는지 확인)"
            elif "invalid_client" in msg:
                hint = " (Client Id / Secret 오입력 — 앞뒤 공백 확인)"
            raise TossAPIError(f"토큰 발급 실패 {r.status_code} {msg}{hint}", r.status_code)
        j = r.json()
        self._token = j["access_token"]
        self._token_exp = time.time() + float(j.get("expires_in", 86400))
        try:
            TOKEN_CACHE.parent.mkdir(exist_ok=True)
            TOKEN_CACHE.write_text(json.dumps({"client_id": self.client_id,
                                               "access_token": self._token, "exp": self._token_exp}))
            os.chmod(TOKEN_CACHE, 0o600)
        except OSError:
            pass
        log.info("토스 액세스 토큰 발급 (만료까지 %.1f시간)", (self._token_exp - time.time()) / 3600)
        return self._token

    # ------------------------------------------------------------------ 공통 요청
    def _request(self, method: str, path: str, *, params=None, json_body=None,
                 account: bool = False, retries: int = 3) -> dict:
        url = self.base + path
        refreshed = False
        for attempt in range(retries):
            with self._lock:
                wait = MIN_INTERVAL - (time.time() - self._last_call)
                if wait > 0:
                    time.sleep(wait)
                self._last_call = time.time()
            headers = {"Authorization": f"Bearer {self._get_token()}", "Accept": "application/json"}
            if account:
                headers["X-Tossinvest-Account"] = str(self.account_seq)
            try:
                r = self.session.request(method, url, params=params, json=json_body,
                                         headers=headers, timeout=10)
            except requests.RequestException as e:
                log.warning("토스 API 네트워크 오류 (%d/%d) %s %s: %s", attempt + 1, retries, method, path, e)
                time.sleep(1 + attempt)
                continue
            if r.status_code == 401 and not refreshed:
                self._get_token(force=True)
                refreshed = True
                continue
            if r.status_code == 429:
                time.sleep(float(r.headers.get("Retry-After", 1)))
                continue
            if r.status_code >= 500:
                time.sleep(1 + attempt)
                continue
            if r.status_code >= 400:
                code, msg = None, r.text[:300]
                try:
                    err = r.json()["error"]
                    code, msg = err.get("code"), f"{err.get('code')}: {err.get('message')} {err.get('data') or ''}"
                except (ValueError, KeyError, TypeError):
                    pass
                if r.status_code == 403:
                    msg += " (허용 IP 등록 여부 확인)"
                raise TossAPIError(f"{method} {path} 실패 {r.status_code} {msg}", r.status_code, code)
            return r.json()
        raise TossAPIError(f"{method} {path} 재시도 초과")

    # ------------------------------------------------------------------ 계좌
    def get_accounts(self) -> list[dict]:
        return self._request("GET", ENDPOINTS["accounts"])["result"]

    @property
    def account_seq(self) -> int:
        if self._account_seq is None:
            accts = self.get_accounts()
            if not accts:
                raise TossAPIError("Open API 로 사용할 수 있는 종합매매 계좌가 없습니다")
            chosen = accts[0]
            if self.account_no:
                match = [a for a in accts if str(a["accountNo"]).replace("-", "") == self.account_no]
                if not match:
                    raise TossAPIError(f"TOSS_ACCOUNT_NO 와 일치하는 계좌 없음. 조회된 계좌: "
                                       f"{[a['accountNo'] for a in accts]}")
                chosen = match[0]
            self._account_seq = int(chosen["accountSeq"])
            log.info("토스 계좌 사용: %s (accountSeq=%s)", chosen["accountNo"], self._account_seq)
        return self._account_seq

    # ------------------------------------------------------------------ 조회
    def get_prices(self, symbols: list[str]) -> dict[str, float]:
        j = self._request("GET", ENDPOINTS["prices"], params={"symbols": ",".join(symbols)})
        return {p["symbol"]: _d(p["lastPrice"]) for p in j["result"]}

    def get_price(self, symbol: str) -> float:
        px = self.get_prices([symbol]).get(symbol)
        if not px:
            raise TossAPIError(f"{symbol} 현재가 없음")
        return px

    def get_cash(self) -> float:
        j = self._request("GET", ENDPOINTS["buying_power"], params={"currency": "USD"}, account=True)
        return _d(j["result"]["cashBuyingPower"])

    def get_holdings(self) -> dict[str, Holding]:
        j = self._request("GET", ENDPOINTS["holdings"], account=True)
        out: dict[str, Holding] = {}
        for it in j["result"].get("items", []):
            if it.get("currency") != "USD":
                continue  # 미국주식만
            qty = int(_d(it["quantity"]))  # 소수점 보유분은 버림 (봇은 정수 주만 매매)
            if qty > 0:
                out[it["symbol"]] = Holding(it["symbol"], qty, _d(it["averagePurchasePrice"]))
        return out

    def get_equity(self) -> float:
        """USD 현금 + 미국주식 평가금액."""
        j = self._request("GET", ENDPOINTS["holdings"], account=True)
        usd_value = _d(((j["result"].get("marketValue") or {}).get("amount") or {}).get("usd"))
        return self.get_cash() + usd_value

    def calendar(self, day: str | None = None) -> dict:
        key = day or pd.Timestamp.now(tz=ET).date().isoformat()
        hit = self._cal_cache.get(key)
        if hit and time.time() - hit[0] < 600:
            return hit[1]
        params = {"date": day} if day else None
        res = self._request("GET", ENDPOINTS["calendar_us"], params=params)["result"]
        self._cal_cache[key] = (time.time(), res)
        return res

    def us_sessions(self, now=None, day: str | None = None) -> list:
        """전/당/익 영업일의 데이·프리·정규·애프터 세션 (ET). 휴장일은 자동으로 빠짐."""
        from ..sessions import parse_calendar_day
        if day is None and now is not None:
            day = pd.Timestamp(now).tz_convert(ET).date().isoformat()
        res = self.calendar(day)
        out = {}
        for k in ("previousBusinessDay", "today", "nextBusinessDay"):
            for sess in parse_calendar_day(res.get(k)):
                out[sess.key] = sess
        return sorted(out.values(), key=lambda x: x.start)

    def regular_session(self, day: str | None = None):
        """오늘 정규장 (시작, 종료) ET. 휴장이면 None."""
        res = self.calendar(day)
        from ..sessions import parse_calendar_day
        reg = [x for x in parse_calendar_day(res.get("today")) if x.name == "regular"]
        return (reg[0].start, reg[0].end) if reg else None

    def get_orderbook(self, symbol: str) -> tuple[float, float]:
        """(매수1호가, 매도1호가)"""
        r = self._request("GET", ENDPOINTS["orderbook"], params={"symbol": symbol})["result"]
        bids, asks = r.get("bids") or [], r.get("asks") or []
        bid = max((_d(b["price"]) for b in bids), default=0.0)
        ask = min((_d(a["price"]) for a in asks if _d(a["price"]) > 0), default=0.0)
        return bid, ask

    def get_spread_pct(self, symbol: str) -> float | None:
        bid, ask = self.get_orderbook(symbol)
        if bid <= 0 or ask <= 0:
            return None
        return (ask - bid) / ((ask + bid) / 2)

    def get_daily_bars(self, symbol: str, count: int = 200) -> pd.DataFrame:
        """정규장 일봉 (open/high/low/close). 인덱스 = 미국 거래일(date)."""
        res = self._request("GET", ENDPOINTS["candles"],
                            params={"symbol": symbol, "interval": "1d", "count": count})["result"]
        rows = res.get("candles", [])
        if not rows:
            return pd.DataFrame(columns=["open", "high", "low", "close"])
        # 일봉 timestamp 는 '현지 자정' 고정(예: 2026-03-25T00:00:00-04:00) → 표기된 날짜 그대로 사용
        idx = [pd.Timestamp(r["timestamp"][:10]).date() for r in rows]
        df = pd.DataFrame({"open": [_d(r["openPrice"]) for r in rows], "high": [_d(r["highPrice"]) for r in rows],
                           "low": [_d(r["lowPrice"]) for r in rows], "close": [_d(r["closePrice"]) for r in rows]},
                          index=idx)
        return df.sort_index()

    def get_daily_closes(self, symbol: str, count: int = 200) -> pd.Series:
        return self.get_daily_bars(symbol, count)["close"]

    def get_minute_candles(self, symbol: str, since: pd.Timestamp, max_pages: int = 50) -> pd.DataFrame:
        """since 이후의 1분봉. 인덱스 = 봉 '시작' 시각(ET). (토스는 봉 '종료' 시각을 주므로 1분 뺌)"""
        rows, before = [], None
        for _ in range(max_pages):
            params = {"symbol": symbol, "interval": "1m", "count": 200}
            if before:
                params["before"] = before
            res = self._request("GET", ENDPOINTS["candles"], params=params)["result"]
            candles = res.get("candles", [])
            rows.extend(candles)
            before = res.get("nextBefore")
            if not candles or not before or pd.Timestamp(candles[-1]["timestamp"]) <= since:
                break
        if not rows:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        df = pd.DataFrame(rows)
        df["ts"] = pd.to_datetime(df["timestamp"], utc=True).dt.tz_convert(ET) - pd.Timedelta(minutes=1)
        df = df.drop_duplicates("ts").set_index("ts").sort_index()
        df = df.rename(columns={"openPrice": "open", "highPrice": "high", "lowPrice": "low",
                                "closePrice": "close"})[["open", "high", "low", "close", "volume"]].astype(float)
        return df[df.index >= since]

    def get_intraday_bars(self, symbol: str, interval: str, since=None) -> pd.DataFrame:
        """since(세션 시작) 이후 분봉. interval 이 5m 등이면 1분봉을 합쳐서 만든다."""
        now = pd.Timestamp.now(tz=ET)
        since = pd.Timestamp(since).tz_convert(ET) if since is not None else now - pd.Timedelta(hours=8)
        pages = int((now - since).total_seconds() // 60 // 200) + 2
        df = self.get_minute_candles(symbol, since, max_pages=min(pages, 10))
        from ..data import resample
        return resample(df, interval)

    def get_history(self, symbol: str, days: int, interval: str = "1m") -> pd.DataFrame:
        """백테스트용 과거 분봉 (대략 최근 N 거래일). 토스가 제공하는 범위까지만 받아진다."""
        cal_days = int(days * 1.5) + 3
        since = pd.Timestamp.now(tz=ET).normalize() - pd.Timedelta(days=cal_days)
        # 토스 1분봉엔 데이/프리/애프터마켓까지 포함돼 하루 최대 ~1200개(200개씩 6~7페이지)
        df = self.get_minute_candles(symbol, since, max_pages=cal_days * 8 + 10)
        from ..data import resample
        return resample(df, interval)  # 모든 세션 포함. 세션 구분은 백테스트에서 장 운영 정보로

    # ------------------------------------------------------------------ 주문
    def _wait_fill(self, order_id: str, timeout: float = 15.0) -> dict:
        deadline = time.time() + timeout
        last = {}
        while time.time() < deadline:
            last = self._request("GET", ENDPOINTS["order"].format(orderId=order_id), account=True)["result"]
            if last["status"] in FILL_STATUSES | DEAD_STATUSES:
                break
            time.sleep(0.7)
        return last

    def _cancel(self, order_id: str) -> None:
        try:
            self._request("POST", ENDPOINTS["cancel"].format(orderId=order_id), json_body={}, account=True, retries=1)
        except TossAPIError as e:
            log.warning("주문 취소 실패(이미 체결됐을 수 있음) %s: %s", order_id, e)

    def _order(self, side: str, symbol: str, qty: int, extended: bool = False) -> dict:
        if qty <= 0:
            raise TossAPIError("수량이 0 이하")
        px = self.get_price(symbol)
        body = {
            "clientOrderId": f"bot-{uuid.uuid4().hex[:28]}",
            "symbol": symbol, "side": side, "quantity": str(int(qty)),
        }
        if extended:
            # 시간외 세션: 시장가 대신 '바로 체결될 만한' 지정가 (최우선호가 ± 버퍼)
            bid, ask = self.get_orderbook(symbol)
            ref = (ask or px) if side == "BUY" else (bid or px)
            limit = ref * (1 + self.ext_limit_buffer) if side == "BUY" else ref * (1 - self.ext_limit_buffer)
            body.update(orderType="LIMIT", price=f"{limit:.2f}", timeInForce="DAY")
            est_px = limit
        else:
            body["orderType"] = "MARKET"
            est_px = px
        if side == "BUY" and est_px * qty > self.max_order_usd * 1.05:
            raise TossAPIError(f"주문 금액 ${est_px * qty:,.2f} 가 MAX_ORDER_USD(${self.max_order_usd:,.0f}) 초과 — 차단")

        if not self.live:
            log.info("[DRY-RUN] 토스 주문 미전송: %s (현재가 %.2f)", body, px)
            return {"dry_run": True, "symbol": symbol, "qty": qty, "price": est_px if extended else px}

        log.info("[LIVE] 토스 주문 전송: %s", body)
        # clientOrderId 덕분에 같은 요청을 재시도해도 중복 주문이 생기지 않음
        order_id = self._request("POST", ENDPOINTS["orders"], json_body=body, account=True)["result"]["orderId"]
        o = self._wait_fill(order_id, timeout=20 if extended else 15)
        if o.get("status") not in FILL_STATUSES | DEAD_STATUSES:
            # 제한 시간 안에 다 체결되지 않으면 남은 수량 취소 (지정가가 걸려 있는 채로 두지 않음)
            log.warning("%s %s 주문 %s — 미체결분 취소", symbol, side, o.get("status"))
            self._cancel(order_id)
            time.sleep(1)
            o = self._request("GET", ENDPOINTS["order"].format(orderId=order_id), account=True)["result"]
        ex = o.get("execution") or {}
        filled = int(_d(ex.get("filledQuantity")))
        status = o.get("status")
        if filled == 0:
            raise TossAPIError(f"{symbol} {side} 미체결 ({status}, orderId={order_id})")
        if filled < qty:
            log.warning("%s %s 일부 체결 %d/%d주", symbol, side, filled, qty)
        return {"order_id": order_id, "symbol": symbol, "status": status, "qty": filled,
                "price": _d(ex.get("averageFilledPrice")) or est_px}

    def buy_market(self, symbol: str, qty: int, extended: bool = False) -> dict:
        return self._order("BUY", symbol, qty, extended)

    def sell_market(self, symbol: str, qty: int, extended: bool = False) -> dict:
        return self._order("SELL", symbol, qty, extended)
