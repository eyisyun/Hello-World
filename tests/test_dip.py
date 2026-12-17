from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from trader.broker.base import Holding
from trader.dip import (DipEngine, DipParams, DipPosition, exit_signal, levels_hit, prev_close,
                        run_dip_backtest)
from trader.sessions import Session, regular_only

TZ = ZoneInfo("America/New_York")
D = pd.Timestamp


def bars(sess, prices):
    idx = pd.date_range(sess.start, periods=len(prices), freq="1min")
    return pd.DataFrame({"open": prices, "high": prices, "low": prices, "close": prices,
                         "volume": 1000.0}, index=idx)


def daily(**closes):
    return pd.Series(list(closes.values()), index=[D(k.replace("_", "-")).date() for k in closes])


def test_prev_close_and_levels():
    s = daily(**{"2026_12_11": 100.0, "2026_12_14": 110.0})
    assert prev_close(s, "2026-12-14") == 100.0 and prev_close(s, "2026-12-15") == 110.0
    p = DipParams()
    assert levels_hit(p, 100, 91.5, []) == [0]            # -8.5% → 1차
    assert levels_hit(p, 100, 85, [0]) == [1]             # -15% → 2차 (1차 이미 체결)
    assert levels_hit(p, 100, 80, []) == [0, 1, 2]        # 한 번에 다 뚫음


def test_exit_rules():
    pos = DipPosition("SOXL", 10, 900.0, 100, [0], "2026-12-14", 88)   # 평단 90
    p = DipParams(take_profit=0.05)
    assert exit_signal(p, pos, 90, 94.4, "2026-12-14") is None
    assert exit_signal(p, pos, 90, 94.6, "2026-12-14") == (pytest.approx(94.5), "익절")
    assert exit_signal(DipParams(stop_loss=0.1), pos, 80, 85, "2026-12-14")[1] == "손절"
    assert exit_signal(DipParams(max_hold_days=3), pos, 90, 91, "2026-12-17")[1] == "보유기간 만료"
    assert exit_signal(DipParams(max_hold_days=3), pos, 90, 91, "2026-12-16") is None


def test_backtest_ladder_and_take_profit():
    s1 = regular_only("2026-12-14")
    data = {"SOXL": bars(s1, [100, 95, 91, 88, 86, 90, 93, 95])}
    res = run_dip_backtest(data, {"SOXL": daily(**{"2026_12_11": 100.0})}, [s1], DipParams(),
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
    res = run_dip_backtest(data, d, [s1, s2], DipParams(), capital=900, commission=0, slippage=0, ext_slippage=0)
    # 12/14 1차 매수 → 12/15 96에서 익절(평단 91*1.05=95.55). 같은 날 다시 -8%(82.8)는 아니므로 재매수 없음
    assert len(res.trades) == 1 and res.trades[0].opened == "2026-12-14" and res.trades[0].closed == "2026-12-15"
    assert res.trades[0].hold_days == 1 and not res.open_positions


def test_backtest_open_position_reported():
    s1 = regular_only("2026-12-14")
    res = run_dip_backtest({"SOXL": bars(s1, [100, 91, 85, 80])}, {"SOXL": daily(**{"2026_12_11": 100.0})},
                           [s1], DipParams(), capital=900, commission=0, slippage=0, ext_slippage=0)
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

    def get_daily_closes(self, sym):
        return daily(**{"2026_12_11": 100.0})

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
    eng = DipEngine(_cfg(), b, DipParams())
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
    eng = DipEngine(_cfg(), b, DipParams())
    eng.step(sess.start + timedelta(minutes=1))
    assert b.orders == [("BUY", "SOXL", 300 // 91, True)]
    eng2 = DipEngine(_cfg(), b, DipParams())      # 재시작
    assert eng2.positions["SOXL"].anchor == 100.0 and eng2.positions["SOXL"].filled == [0]


def test_engine_never_touches_user_holdings(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sess = regular_only("2026-12-14")
    b = FakeBroker(sess, [85], held={"SOXL": Holding("SOXL", 50, 120.0)})
    eng = DipEngine(_cfg(), b, DipParams())
    eng.step(sess.start + timedelta(minutes=5))
    assert b.orders == [] and "SOXL" in eng.user_held


def test_abnormal_drop_not_bought():
    s1 = regular_only("2026-12-14")
    # 전날 100 → 오늘 48 (분할처럼 보이는 -52%) : 매수하면 안 됨
    res = run_dip_backtest({"SOXL": bars(s1, [50, 49, 48])}, {"SOXL": daily(**{"2026_12_11": 100.0})},
                           [s1], DipParams(), capital=900, commission=0, slippage=0, ext_slippage=0)
    assert not res.trades and not res.open_positions


def test_engine_abnormal_drop_alert(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sess = regular_only("2026-12-14")
    b = FakeBroker(sess, [50])
    eng = DipEngine(_cfg(), b, DipParams())
    eng.step(sess.start + timedelta(minutes=5))
    assert b.orders == [] and eng._warned["SOXL"] == "2026-12-14"
