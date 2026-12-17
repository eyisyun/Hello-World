from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from trader.broker.base import Holding
from trader.dip import (DipEngine, DipParams, DipPosition, buy_signals, exit_signal, find_supports,
                        prev_close, run_dip_backtest, zone_supports)
from trader.sessions import Session, regular_only

TZ = ZoneInfo("America/New_York")
D = pd.Timestamp
PCT = DipParams(mode="pct")


def bars(sess, prices):
    idx = pd.date_range(sess.start, periods=len(prices), freq="1min")
    return pd.DataFrame({"open": prices, "high": prices, "low": prices, "close": prices,
                         "volume": 1000.0}, index=idx)


def daily(**closes):
    return pd.Series(list(closes.values()), index=[D(k.replace("_", "-")).date() for k in closes])


def test_prev_close_and_levels():
    s = daily(**{"2026_12_11": 100.0, "2026_12_14": 110.0})
    assert prev_close(s, "2026-12-14") == 100.0 and prev_close(s, "2026-12-15") == 110.0
    p = PCT
    hit = lambda l, filled: [k for k, _ in buy_signals(p, 100, l, l, l, DipPosition("X", 1, 1, 100, filled) if filled else None, [])]
    assert hit(91.5, []) == [0]                           # -8.5% → 1차
    assert hit(85, [0]) == [1]                            # -15% → 2차 (1차 이미 체결)
    assert hit(80, []) == [0, 1, 2]                       # 한 번에 다 뚫음


def test_exit_rules():
    pos = DipPosition("SOXL", 10, 900.0, 100, [0], "2026-12-14", 88)   # 평단 90
    p = DipParams(mode="pct", take_profit=0.05)
    assert exit_signal(p, pos, 90, 94.4, "2026-12-14") is None
    assert exit_signal(p, pos, 90, 94.6, "2026-12-14") == (pytest.approx(94.5), "익절")
    assert exit_signal(DipParams(mode="pct", stop_loss=0.1), pos, 80, 85, "2026-12-14")[1] == "손절"
    assert exit_signal(DipParams(mode="pct", max_hold_days=3), pos, 90, 91, "2026-12-17")[1] == "보유기간 만료"
    assert exit_signal(DipParams(mode="pct", max_hold_days=3), pos, 90, 91, "2026-12-16") is None


def test_backtest_ladder_and_take_profit():
    s1 = regular_only("2026-12-14")
    data = {"SOXL": bars(s1, [100, 95, 91, 88, 86, 90, 93, 95])}
    res = run_dip_backtest(data, {"SOXL": daily(**{"2026_12_11": 100.0})}, [s1], PCT,
                           capital=900, commission=0, slippage=0, ext_slippage=0)
    assert len(res.trades) == 1
    t = res.trades[0]
    assert t.buys == 2 and t.reason == "익절" and t.pnl > 0
    assert t.qty == 300 // 91 + 300 // 86                 # 단계당 1/3씩
    assert t.exit == 93.0 and t.max_drawdown < 0


def test_backtest_multi_day_hold_and_cooldown():
    s1, s2 = regular_only("2026-12-14"), regular_only("2026-12-15")
    data = {"SOXL": pd.concat([bars(s1, [100, 91, 90]), bars(s2, [89, 92, 96, 91, 90])])}
    d = {"SOXL": daily(**{"2026_12_11": 100.0, "2026_12_14": 90.0})}
    res = run_dip_backtest(data, d, [s1, s2], PCT, capital=900, commission=0, slippage=0, ext_slippage=0)
    # 12/14 1차 매수 → 12/15 96에서 익절(평단 91*1.05=95.55). 같은 날 다시 -8%(82.8)는 아니므로 재매수 없음
    assert len(res.trades) == 1 and res.trades[0].opened == "2026-12-14" and res.trades[0].closed == "2026-12-15"
    assert res.trades[0].hold_days == 1 and not res.open_positions


def test_backtest_open_position_reported():
    s1 = regular_only("2026-12-14")
    res = run_dip_backtest({"SOXL": bars(s1, [100, 91, 85, 80])}, {"SOXL": daily(**{"2026_12_11": 100.0})},
                           [s1], PCT, capital=900, commission=0, slippage=0, ext_slippage=0)
    assert not res.trades and len(res.open_positions) == 1
    pos, unreal = res.open_positions[0]
    assert pos.filled == [0, 1, 2] and unreal < 0


# ------------------------------------------------------------ 엔진
class FakeBroker:
    def __init__(self, sess, prices, held=None):
        self.sess, self.prices, self.i = sess, list(prices), 0
        self.orders, self.holdings = [], held or {}

    def us_sessions(self, now):
        return [self.sess]

    def get_daily_bars(self, sym):
        c = daily(**{"2026_12_11": 100.0})
        return pd.DataFrame({"open": c, "high": c, "low": c, "close": c})

    def get_holdings(self):
        return self.holdings

    def get_price(self, sym):
        return self.prices[min(self.i, len(self.prices) - 1)]

    def get_cash(self):
        return 10000.0

    def get_spread_pct(self, sym):
        return 0.001

    def buy_market(self, sym, qty, extended=False):
        self.orders.append(("BUY", sym, qty, extended))
        return {"qty": qty, "price": self.get_price(sym)}

    def sell_market(self, sym, qty, extended=False):
        self.orders.append(("SELL", sym, qty, extended))
        return {"qty": qty, "price": self.get_price(sym)}


def _cfg(**kw):
    base = dict(symbols=["SOXL"], sessions={"day", "pre", "regular", "after"}, bot_capital=900,
                max_order_usd=5000, max_spread_pct=0.003, telegram_token="", telegram_chat_id="",
                live_trading=False, poll_seconds=1)
    base.update(kw)
    return SimpleNamespace(**base)


def test_engine_ladder_sell_cooldown(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sess = regular_only("2026-12-14")
    b = FakeBroker(sess, [95, 91, 86, 93, 85])
    eng = DipEngine(_cfg(), b, PCT)
    now = sess.start + timedelta(minutes=5)
    for _ in range(5):
        eng.step(now)
        b.i += 1
    kinds = [o[0] for o in b.orders]
    assert kinds == ["BUY", "BUY", "SELL"]           # 91 1차, 86 2차, 93 익절, 85 는 같은 날이라 재매수 X
    assert not eng.positions and eng.cooldown["SOXL"] == "2026-12-14"


def test_engine_extended_session_uses_limit_and_state_survives_restart(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sess = Session("pre", "2026-12-14", datetime(2026, 12, 14, 4, 0, tzinfo=TZ), datetime(2026, 12, 14, 9, 30, tzinfo=TZ))
    b = FakeBroker(sess, [91])
    eng = DipEngine(_cfg(), b, PCT)
    eng.step(sess.start + timedelta(minutes=1))
    assert b.orders == [("BUY", "SOXL", 300 // 91, True)]
    eng2 = DipEngine(_cfg(), b, PCT)      # 재시작
    assert eng2.positions["SOXL"].anchor == 100.0 and eng2.positions["SOXL"].filled == [0]


def test_engine_never_touches_user_holdings(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sess = regular_only("2026-12-14")
    b = FakeBroker(sess, [85], held={"SOXL": Holding("SOXL", 50, 120.0)})
    eng = DipEngine(_cfg(), b, PCT)
    eng.step(sess.start + timedelta(minutes=5))
    assert b.orders == [] and "SOXL" in eng.user_held


def test_abnormal_drop_not_bought():
    s1 = regular_only("2026-12-14")
    # 전날 100 → 오늘 48 (분할처럼 보이는 -52%) : 매수하면 안 됨
    res = run_dip_backtest({"SOXL": bars(s1, [50, 49, 48])}, {"SOXL": daily(**{"2026_12_11": 100.0})},
                           [s1], PCT, capital=900, commission=0, slippage=0, ext_slippage=0)
    assert not res.trades and not res.open_positions


def test_engine_abnormal_drop_alert(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sess = regular_only("2026-12-14")
    b = FakeBroker(sess, [50])
    eng = DipEngine(_cfg(), b, PCT)
    eng.step(sess.start + timedelta(minutes=5))
    assert b.orders == [] and eng._warned["abn:SOXL"] == "2026-12-14"



# ------------------------------------------------------------ 지지선 모드
def daily_bars(lows: list, start="2026-09-01", close=None):
    idx = [d.date() for d in pd.bdate_range(start, periods=len(lows))]
    lows = pd.Series(lows, index=idx, dtype=float)
    c = lows + 2 if close is None else pd.Series(close, index=idx, dtype=float)
    return pd.DataFrame({"open": c, "high": c + 1, "low": lows, "close": c})


def test_find_supports_pivots_merge_and_no_lookahead():
    lows = [100, 98, 95, 90, 95, 98, 100, 97, 91, 96, 99, 100, 99, 85, 99, 100, 101]
    d = daily_bars(lows)
    after = str(d.index[-1] + pd.Timedelta(days=1))
    sup = find_supports(d, after, k=2)
    assert sup == [90.5, 85.0]                            # 90과 91은 2% 이내라 하나로 묶임
    # 85 저점 다음 날 기준으로는 아직 확정 안 된 저점이라 안 보임 (미래 데이터 사용 X)
    assert 85.0 not in find_supports(d, str(d.index[14]), k=2)


def test_support_buy_only_inside_zone():
    p = DipParams()                                       # support, 구간 -8~-18%, ±1.5%
    assert zone_supports(p, 100, [95.0, 90.0, 84.0, 70.0]) == [90.0, 84.0]
    assert buy_signals(p, 100, 95, 95, 95, None, [95.0, 70.0]) == []          # 구간 밖 지지선은 무시
    assert buy_signals(p, 100, 90.8, 90.8, 90.8, None, [90.0]) == [(90.0, 90.8)]  # 90 ±1.5% 안
    assert buy_signals(p, 100, 92, 92, 92, None, [90.0]) == []                # 아직 안 닿음
    pos = DipPosition("X", 3, 270.0, 100, [90.0], "2026-12-14", 90, last_fill=90.0)
    assert buy_signals(p, 100, 89, 89, 89, pos, [90.0, 84.0]) == []           # 같은 지지선 재매수 X
    assert buy_signals(p, 100, 84.5, 84.5, 84.5, pos, [90.0, 84.0]) == [(84.0, 84.5)]


def test_support_backtest_buy_and_break_compare():
    d = daily_bars([100] * 10 + [90, 95, 100, 100, 100, 100], close=[100] * 16)   # 지지선 90 (전날 종가 100)
    day = str(d.index[-1] + pd.Timedelta(days=1))
    s1 = regular_only(day)
    path = [100, 95, 91, 90.2, 88, 86, 85]                # 90 지지선에서 매수 후 이탈(-3% = 87.3)
    base = dict(data={"SOXL": bars(s1, path)}, daily={"SOXL": d}, sessions=[s1], capital=900,
                commission=0, slippage=0, ext_slippage=0)
    hold = run_dip_backtest(p=DipParams(pivot_k=2), **base)
    assert hold.breaks == 1 and len(hold.open_positions) == 1 and not hold.trades
    stop = run_dip_backtest(p=DipParams(pivot_k=2, break_stop=True), **base)
    assert len(stop.trades) == 1 and stop.trades[0].reason == "지지선 이탈 손절"
    assert stop.trades[0].exit == 86.0      # 88 → 86 으로 87.3(이탈선)을 건너뛰어 내려감 → 그 봉 시가에 체결


class SupportBroker(FakeBroker):
    def get_daily_bars(self, sym):
        return daily_bars([100] * 10 + [90, 95, 100, 100, 100, 100], start="2026-11-20", close=[100] * 16)


def test_engine_support_buy_then_break_alert_no_sell(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sess = regular_only("2026-12-14")
    b = SupportBroker(sess, [95, 90.5, 86, 85])
    eng = DipEngine(_cfg(), b, DipParams(pivot_k=2))
    sent = []
    eng.notifier.send = sent.append
    now = sess.start + timedelta(minutes=5)
    for _ in range(4):
        eng.step(now)
        b.i += 1
    assert [o[0] for o in b.orders] == ["BUY"]            # 지지선 90에서 1번 매수, 이탈해도 자동 매도 X
    assert eng.positions["SOXL"].filled == [90.0]
    assert sum("지지선" in m and "이탈" in m for m in sent) == 1   # 이탈 알림은 하루 1번
