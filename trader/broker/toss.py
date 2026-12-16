"""토스증권 Open API 어댑터.

⚠️ 이 파일은 공식 문서를 보고 '맞춰야 하는' 부분이 있다.
   이 코드를 쓴 환경에서는 토스증권 개발자 문서에 접속할 수 없었기 때문에
   알려진 사항(REST + OAuth 2.0 Client Credentials, 국내·해외 통합 API)만 반영했다.
   아래 ENDPOINTS 의 경로와 `_parse_*` 함수의 응답 필드명을 공식 문서대로 고친 뒤
   `python -m trader.toss_check` 로 조회 기능부터 확인할 것.

안전장치:
- LIVE_TRADING=false 이면 주문 함수는 요청 내용을 로그로만 남기고 실제로 보내지 않는다.
- 토스 Open API에는 모의투자 환경이 없다고 알려져 있으므로 첫 실주문은 반드시 소액으로.
"""
from __future__ import annotations

import logging
import threading
import time

import pandas as pd
import requests

from .base import Broker, Holding

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# TODO(공식 문서 확인): 경로는 자리표시자다. 문서 기준으로 바꿀 것.
# ---------------------------------------------------------------------------
ENDPOINTS = {
    "token": "/oauth2/token",                 # OAuth 2.0 client_credentials 토큰 발급
    "price": "/v1/overseas/quotes/{symbol}",  # 해외주식 현재가
    "candles": "/v1/overseas/candles/{symbol}",  # 해외주식 분봉
    "balance": "/v1/accounts/{account}/overseas/balance",   # 보유종목
    "cash": "/v1/accounts/{account}/overseas/buying-power",  # 주문가능금액(USD)
    "order": "/v1/accounts/{account}/overseas/orders",       # 주문
}

MIN_REQUEST_INTERVAL = 0.2  # 초. 호출 한도는 문서 확인 후 조정


class TossAPIError(RuntimeError):
    pass


class TossBroker(Broker):
    def __init__(self, cfg):
        if not (cfg.toss_base_url and cfg.toss_client_id and cfg.toss_client_secret):
            raise ValueError("TOSS_BASE_URL / TOSS_CLIENT_ID / TOSS_CLIENT_SECRET 을 .env 에 설정하세요")
        self.base = cfg.toss_base_url.rstrip("/")
        self.client_id = cfg.toss_client_id
        self.client_secret = cfg.toss_client_secret
        self.account = cfg.toss_account_no
        self.live = cfg.live_trading
        self.max_order_usd = cfg.max_order_usd
        self.session = requests.Session()
        self._token: str | None = None
        self._token_exp = 0.0
        self._last_call = 0.0
        self._lock = threading.Lock()
        if not self.live:
            log.warning("LIVE_TRADING=false — 토스 주문은 전송되지 않고 로그만 남습니다 (드라이런)")

    # ---------------- 인증 / 공통 ----------------
    def _get_token(self) -> str:
        if self._token and time.time() < self._token_exp - 60:
            return self._token
        r = self.session.post(
            self.base + ENDPOINTS["token"],
            data={
                "grant_type": "client_credentials",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
            },
            timeout=10,
        )
        if r.status_code != 200:
            raise TossAPIError(f"토큰 발급 실패 {r.status_code}: {r.text[:300]}")
        j = r.json()
        self._token = j["access_token"]
        self._token_exp = time.time() + float(j.get("expires_in", 3600))
        return self._token

    def _request(self, method: str, path: str, *, params=None, json=None, retries: int = 3) -> dict:
        url = self.base + path.format(account=self.account)
        for attempt in range(retries):
            with self._lock:
                wait = MIN_REQUEST_INTERVAL - (time.time() - self._last_call)
                if wait > 0:
                    time.sleep(wait)
                self._last_call = time.time()
            headers = {"Authorization": f"Bearer {self._get_token()}", "Content-Type": "application/json"}
            try:
                r = self.session.request(method, url, params=params, json=json, headers=headers, timeout=10)
            except requests.RequestException as e:
                log.warning("토스 API 네트워크 오류(%d/%d): %s", attempt + 1, retries, e)
                time.sleep(1 + attempt)
                continue
            if r.status_code == 401:
                self._token = None  # 토큰 만료 → 재발급 후 재시도
                continue
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(1 + attempt)
                continue
            if r.status_code >= 400:
                raise TossAPIError(f"{method} {path} 실패 {r.status_code}: {r.text[:300]}")
            return r.json()
        raise TossAPIError(f"{method} {path} 재시도 초과")

    # ---------------- 조회 ----------------
    # TODO(공식 문서 확인): 응답 필드명
    def get_price(self, symbol: str) -> float:
        j = self._request("GET", ENDPOINTS["price"].replace("{symbol}", symbol))
        return float(j["price"])

    def get_cash(self) -> float:
        j = self._request("GET", ENDPOINTS["cash"])
        return float(j["buyingPowerUsd"])

    def get_holdings(self) -> dict[str, Holding]:
        j = self._request("GET", ENDPOINTS["balance"])
        out = {}
        for item in j.get("holdings", []):
            qty = int(float(item["quantity"]))
            if qty > 0:
                out[item["symbol"]] = Holding(item["symbol"], qty, float(item["averagePrice"]))
        return out

    def get_intraday_bars(self, symbol: str, interval: str) -> pd.DataFrame:
        j = self._request("GET", ENDPOINTS["candles"].replace("{symbol}", symbol),
                          params={"interval": interval})
        rows = j.get("candles", [])
        df = pd.DataFrame(rows)
        if df.empty:
            return df
        df = df.rename(columns={"time": "ts"})
        df["ts"] = pd.to_datetime(df["ts"], utc=True).dt.tz_convert("America/New_York")
        df = df.set_index("ts").sort_index()
        return df[["open", "high", "low", "close", "volume"]].astype(float)

    # ---------------- 주문 ----------------
    def _order(self, side: str, symbol: str, qty: int) -> dict:
        body = {"symbol": symbol, "side": side, "orderType": "MARKET", "quantity": qty}  # TODO 필드명
        if side == "BUY":
            est = self.get_price(symbol) * qty
            if est > self.max_order_usd * 1.05:
                raise TossAPIError(f"주문 금액 {est:.2f} USD 가 MAX_ORDER_USD 초과 — 차단")
        if not self.live:
            log.info("[DRY-RUN] 토스 주문 미전송: %s", body)
            return {"dry_run": True, **body}
        log.info("[LIVE] 토스 주문 전송: %s", body)
        return self._request("POST", ENDPOINTS["order"], json=body, retries=1)  # 주문은 중복 방지 위해 재시도 X

    def buy_market(self, symbol: str, qty: int) -> dict:
        return self._order("BUY", symbol, qty)

    def sell_market(self, symbol: str, qty: int) -> dict:
        return self._order("SELL", symbol, qty)
