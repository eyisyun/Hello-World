"""공식 문서 응답 예시 형식으로 토스 어댑터를 검증 (실제 서버 호출 없음)."""
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from trader.broker import toss as toss_mod
from trader.broker.toss import TossAPIError, TossBroker


class Resp:
    def __init__(self, status, body, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}
        self.text = json.dumps(body)

    def json(self):
        return self._body


def minute_candles(start_et: str, n: int, price=100.0):
    """토스 형식: 최신순, timestamp = 봉 종료 시각(KST)."""
    start = pd.Timestamp(start_et, tz="America/New_York")
    out = []
    for i in range(n):
        end = (start + pd.Timedelta(minutes=i + 1)).tz_convert("Asia/Seoul")
        p = price + i * 0.01
        out.append({"timestamp": end.isoformat(), "openPrice": str(p), "highPrice": str(p + 0.05),
                    "lowPrice": str(p - 0.05), "closePrice": str(p), "volume": "1000", "currency": "USD"})
    return out[::-1]


class FakeToss:
    def __init__(self):
        self.calls = []
        self.orders = {}
        self.token_calls = 0
        self.canceled = []
        self.partial = False
        self.candles = minute_candles("2026-12-14 09:30", 30)

    def post(self, url, data=None, headers=None, timeout=None):
        self.token_calls += 1
        assert data["grant_type"] == "client_credentials"
        if data["client_secret"] != "secret":
            return Resp(401, {"error": "invalid_client", "error_description": "Client authentication failed: client_secret"})
        return Resp(200, {"access_token": f"tok{self.token_calls}", "token_type": "Bearer", "expires_in": 86400})

    def request(self, method, url, params=None, json=None, headers=None, timeout=None):
        path = url.replace("https://openapi.tossinvest.com", "")
        self.calls.append((method, path, params, json, headers))
        assert headers["Authorization"].startswith("Bearer tok")
        acct_paths = ("/api/v1/holdings", "/api/v1/buying-power", "/api/v1/orders")
        if path.startswith(acct_paths):
            assert headers.get("X-Tossinvest-Account") == "7"
        if path == "/api/v1/accounts":
            return Resp(200, {"result": [{"accountNo": "11122233344", "accountSeq": 3, "accountType": "BROKERAGE"},
                                         {"accountNo": "99988877766", "accountSeq": 7, "accountType": "BROKERAGE"}]})
        if path == "/api/v1/prices":
            return Resp(200, {"result": [{"symbol": params["symbols"], "timestamp": None, "lastPrice": "185.70", "currency": "USD"}]})
        if path == "/api/v1/buying-power":
            assert params == {"currency": "USD"}
            return Resp(200, {"result": {"currency": "USD", "cashBuyingPower": "3500.5"}})
        if path == "/api/v1/holdings":
            return Resp(200, {"result": {"marketValue": {"amount": {"krw": "7200000", "usd": "1785"}}, "items": [
                {"symbol": "005930", "currency": "KRW", "quantity": "100", "averagePurchasePrice": "65000"},
                {"symbol": "AAPL", "currency": "USD", "quantity": "10.5", "averagePurchasePrice": "155.3"}]}})
        if path == "/api/v1/candles" and params["interval"] == "1d":
            return Resp(200, {"result": {"candles": [
                {"timestamp": "2026-12-15T00:00:00-05:00", "openPrice": "40", "highPrice": "41", "lowPrice": "39",
                 "closePrice": "40.5", "volume": "1", "currency": "USD"},
                {"timestamp": "2026-12-14T00:00:00-05:00", "openPrice": "42", "highPrice": "43", "lowPrice": "41",
                 "closePrice": "42.25", "volume": "1", "currency": "USD"}], "nextBefore": None}})
        if path == "/api/v1/candles":
            assert params["interval"] == "1m"
            return Resp(200, {"result": {"candles": self.candles, "nextBefore": None}})
        if path == "/api/v1/market-calendar/US":
            return Resp(200, {"result": {"today": {"date": "2026-11-27",
                "dayMarket": {"startTime": "2026-11-27T10:00:00+09:00", "endTime": "2026-11-27T17:50:00+09:00"},
                "preMarket": {"startTime": "2026-11-27T18:00:00+09:00", "endTime": "2026-11-27T23:30:00+09:00"},
                "regularMarket": {"startTime": "2026-11-27T23:30:00+09:00", "endTime": "2026-11-28T03:00:00+09:00"},
                "afterMarket": None},
                "previousBusinessDay": {"date": "2026-11-25", "dayMarket": None, "preMarket": None,
                                        "regularMarket": None, "afterMarket": None},
                "nextBusinessDay": {"date": "2026-11-30"}}})
        if path == "/api/v1/orderbook":
            return Resp(200, {"result": {"currency": "USD", "asks": [{"price": "185.80", "volume": "10"}, {"price": "185.75", "volume": "5"}],
                                         "bids": [{"price": "185.65", "volume": "3"}, {"price": "185.60", "volume": "9"}]}})
        if path.endswith("/cancel"):
            oid = path.split("/")[-2]
            self.canceled.append(oid)
            return Resp(200, {"result": {"orderId": oid + "c"}})
        if path == "/api/v1/orders" and method == "POST":
            assert json["orderType"] in ("MARKET", "LIMIT") and json["quantity"].isdigit() and json["clientOrderId"]
            assert ("price" in json) == (json["orderType"] == "LIMIT")
            oid = f"o{len(self.orders)}"
            self.orders[oid] = json
            return Resp(200, {"result": {"orderId": oid, "clientOrderId": json["clientOrderId"]}})
        if path.startswith("/api/v1/orders/"):
            oid = path.rsplit("/", 1)[1]
            q = self.orders[oid]["quantity"]
            if self.partial and oid not in self.canceled:   # 지정가가 일부만 체결된 채 대기
                return Resp(200, {"result": {"orderId": oid, "status": "PARTIAL_FILLED", "quantity": q, "execution": {
                    "filledQuantity": "1", "averageFilledPrice": "185.70"}}})
            if self.partial:
                return Resp(200, {"result": {"orderId": oid, "status": "CANCELED", "quantity": q, "execution": {
                    "filledQuantity": "1", "averageFilledPrice": "185.70"}}})
            return Resp(200, {"result": {"orderId": oid, "status": "FILLED", "quantity": q, "execution": {
                "filledQuantity": q, "averageFilledPrice": "185.25"}}})
        return Resp(404, {"error": {"requestId": "r", "code": "not-found", "message": "?"}})


@pytest.fixture
def broker(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(toss_mod, "MIN_INTERVAL", 0)

    def make(live=False, secret="secret", account="999-888-777-66"):
        cfg = SimpleNamespace(toss_base_url="", toss_client_id="tsck_live_x", toss_client_secret=secret,
                              toss_account_no=account, live_trading=live, max_order_usd=5000)
        b = TossBroker(cfg)
        b.session = FakeToss()
        return b
    return make


def test_queries(broker):
    b = broker()
    assert b.account_seq == 7                     # 계좌번호로 accountSeq 매칭
    assert b.get_price("AAPL") == 185.70
    assert b.get_cash() == 3500.5
    h = b.get_holdings()
    assert list(h) == ["AAPL"] and h["AAPL"].qty == 10   # KRW 종목 제외, 소수점 버림
    assert b.get_equity() == pytest.approx(3500.5 + 1785)


def test_token_cached_across_instances(broker):
    b = broker()
    b.get_price("AAPL")
    assert b.session.token_calls == 1
    b2 = broker()                                  # 재시작해도 토큰 재발급 안 함(재발급 시 기존 토큰 무효)
    b2.get_price("AAPL")
    assert b2.session.token_calls == 0


def test_bad_secret_message(broker):
    b = broker(secret="wrong")
    with pytest.raises(TossAPIError, match="Secret 오입력"):
        b.get_price("AAPL")


def test_candles_shift_to_bar_start_and_resample():
    from trader.data import resample
    rows = minute_candles("2026-12-14 09:30", 10)
    fake = FakeToss()
    fake.candles = rows
    b = TossBroker.__new__(TossBroker)
    b.base, b.session, b._token, b._token_exp = "https://openapi.tossinvest.com", fake, "tok1", 9e18
    b._last_call, b._account_seq = 0, 7
    import threading
    b._lock = threading.Lock()
    df = b.get_minute_candles("AAPL", pd.Timestamp("2026-12-14 09:30", tz="America/New_York"))
    assert df.index[0] == pd.Timestamp("2026-12-14 09:30", tz="America/New_York")   # 종료시각 09:31 → 시작 09:30
    assert len(df) == 10 and df["close"].is_monotonic_increasing
    five = resample(df, "5m")
    assert list(five.index.strftime("%H:%M")) == ["09:30", "09:35"]
    assert five["volume"].iloc[0] == 5000


def test_dry_run_sends_nothing(broker):
    b = broker(live=False)
    res = b.buy_market("AAPL", 2)
    assert res["dry_run"] and not b.session.orders


def test_live_order_and_fill(broker):
    b = broker(live=True)
    res = b.buy_market("AAPL", 3)
    assert res["qty"] == 3 and res["price"] == 185.25
    body = list(b.session.orders.values())[0]
    assert body == {**body, "symbol": "AAPL", "side": "BUY", "orderType": "MARKET", "quantity": "3"}


def test_order_cap(broker):
    b = broker(live=True)
    with pytest.raises(TossAPIError, match="MAX_ORDER_USD"):
        b.buy_market("AAPL", 100)                  # 185.7 * 100 > 5000
    assert not b.session.orders


def test_early_close_calendar(broker):
    b = broker()
    s, e = b.regular_session("2026-11-27")
    assert s.strftime("%H:%M") == "09:30" and e.strftime("%H:%M") == "13:00"


def test_us_sessions_parsing(broker):
    b = broker()
    ss = b.us_sessions(day="2026-11-27")
    assert [x.name for x in ss] == ["day", "pre", "regular"]          # 조기폐장일: 애프터 없음
    day = ss[0]
    assert day.start.strftime("%m-%d %H:%M") == "11-26 20:00"          # 데이마켓은 전날 밤(ET)
    assert ss[2].end.strftime("%H:%M") == "13:00"


def test_spread(broker):
    b = broker()
    assert abs(b.get_spread_pct("AAPL") - (185.75 - 185.65) / 185.70) < 1e-9


def test_extended_limit_order_and_cancel(broker, monkeypatch):
    monkeypatch.setattr(toss_mod.time, "sleep", lambda s: None)
    b = broker(live=True)
    b.session.partial = True
    clock = iter(range(0, 10000, 5))
    monkeypatch.setattr(toss_mod.time, "time", lambda: next(clock))
    res = b.buy_market("AAPL", 3, extended=True)
    body = list(b.session.orders.values())[0]
    assert body["orderType"] == "LIMIT" and body["price"] == f"{185.75 * 1.002:.2f}"   # 매도1호가 + 0.2%
    assert b.session.canceled                                         # 미체결분 취소
    assert res["qty"] == 1 and res["price"] == 185.70


def test_daily_closes(broker):
    import datetime as dt
    d = broker().get_daily_bars("SOXL")
    assert list(d.index) == [dt.date(2026, 12, 14), dt.date(2026, 12, 15)]
    assert d["close"].iloc[-1] == 40.5 and d["low"].iloc[0] == 41
