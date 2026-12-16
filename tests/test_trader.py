from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from trader.backtest import run_backtest
from trader.broker.base import Holding
from trader.broker.paper import PaperBroker
from trader.config import Config
from trader.engine import Engine
from trader.risk import RiskManager
from trader.sessions import Session, regular_only
from trader.strategy import ORBStrategy, PositionState

ET = "America/New_York"
TZ = ZoneInfo(ET)
DAY = "2026-12-14"
REG = regular_only(DAY)
# 데이마켓 예: 전날 20:00 ET ~ 당일 03:50 ET
DAYMKT = Session("day", DAY, datetime(2026, 12, 13, 20, 0, tzinfo=TZ), datetime(2026, 12, 14, 3, 50, tzinfo=TZ))


def make_bars(sess=REG, prices=None, base_vol=1000, spike_at=None):
    idx = pd.date_range(sess.start, sess.end - timedelta(minutes=5), freq="5min")
    prices = np.full(len(idx), 100.0) if prices is None else np.asarray(prices, dtype=float)[:len(idx)]
    if len(prices) < len(idx):
        prices = np.concatenate([prices, np.full(len(idx) - len(prices), prices[-1])])
    vol = np.full(len(idx), base_vol, dtype=float)
    if spike_at is not None:
        vol[spike_at] = base_vol * 5
    return pd.DataFrame({"open": prices, "high": prices + 0.2, "low": prices - 0.2,
                         "close": prices, "volume": vol}, index=idx)


def breakout_prices(n=100, after=None):
    p = np.full(n, 100.0)
    p[0], p[1], p[2] = 100.0, 100.5, 99.8   # 시가 범위 고가 ~100.7, 저가 ~99.6
    p[3:6] = 100.3
    p[6] = 101.2                             # 돌파 (세션 시작 30~35분 봉)
    if after is not None:
        p[7] = 101.3                         # 진입 봉
        p[8:] = after
    return p


def risk():
    return RiskManager(0.01, 0.5, 0.05, 5, float("inf"))


# ---------------- 전략 ----------------
def test_entry_on_breakout():
    s = ORBStrategy()
    bars = make_bars(prices=breakout_prices(), spike_at=6)
    assert s.check_entry("X", bars.iloc[:6], REG) is None
    sig = s.check_entry("X", bars.iloc[:7], REG)
    assert sig is not None and sig.stop < sig.price < sig.target


def test_entry_in_day_market_session():
    s = ORBStrategy()
    bars = make_bars(DAYMKT, prices=breakout_prices(), spike_at=6)
    assert s.check_entry("X", bars.iloc[:7], DAYMKT) is not None


def test_no_entry_without_volume():
    bars = make_bars(prices=breakout_prices())
    assert ORBStrategy().check_entry("X", bars.iloc[:7], REG) is None


def test_no_entry_near_session_end():
    p = np.full(78, 100.3)
    p[0], p[1], p[2] = 100.0, 100.5, 99.8
    p[70] = 101.5  # 15:20 돌파 → 마감 60분 전 이후
    bars = make_bars(prices=p, spike_at=70)
    assert ORBStrategy().check_entry("X", bars.iloc[:71], REG) is None


def test_short_session_cutoff_is_proportional():
    after = Session("after", DAY, datetime(2026, 12, 14, 16, 0, tzinfo=TZ), datetime(2026, 12, 14, 18, 0, tzinfo=TZ))
    assert after.entry_deadline(60) == datetime(2026, 12, 14, 17, 20, tzinfo=TZ)  # 2시간 세션 → 40분 전


def test_exit_rules():
    s = ORBStrategy()
    pos = PositionState("X", 10, 100, 99, 102, 99, REG.key)
    now = datetime(2026, 12, 14, 10, 0, tzinfo=TZ)
    assert s.check_exit(pos, 98.9, 100, now, REG)[1] == "손절"
    assert s.check_exit(pos, 99.5, 102.1, now, REG)[1] == "익절"
    assert s.check_exit(pos, 99.5, 100.5, datetime(2026, 12, 14, 15, 50, tzinfo=TZ), REG)[1] == "세션 마감 청산"
    assert s.check_exit(pos, 99.5, 100.5, now, None)[1] == "세션 종료 청산"
    s.update_stop(pos, 101.0)  # 1R 도달 → 본전
    assert pos.stop == 100


def test_position_size_caps():
    r = RiskManager(0.01, 0.2, 0.02, 5, 500)
    assert r.position_size(10000, 10000, 100, 99) == 5      # 주문금액 상한 500$
    r2 = RiskManager(0.01, 0.2, 0.02, 5, float("inf"))
    assert r2.position_size(10000, 10000, 100, 99) == 20    # 비중 20%
    assert r2.position_size(10000, 10000, 100, 100) == 0


# ---------------- 백테스트 ----------------
def test_backtest_winner():
    bars = make_bars(prices=breakout_prices(after=110.0), spike_at=6)
    res = run_backtest({"X": bars}, ORBStrategy(), risk(), cash=10000)
    assert len(res.trades) == 1 and res.trades[0].reason == "익절" and res.trades[0].pnl > 0


def test_backtest_loser():
    bars = make_bars(prices=breakout_prices(after=95.0), spike_at=6)
    res = run_backtest({"X": bars}, ORBStrategy(), risk(), cash=10000)
    assert len(res.trades) == 1 and res.trades[0].reason == "손절" and res.trades[0].pnl < 0


def test_backtest_flat_at_session_end():
    bars = make_bars(prices=breakout_prices(after=101.3), spike_at=6)
    res = run_backtest({"X": bars}, ORBStrategy(), risk(), cash=10000)
    assert res.trades[0].reason == "세션 마감 청산"
    assert res.trades[0].exit_time <= "15:50:00"


def test_backtest_skip_gap_through_stop():
    p = breakout_prices()
    p[7:] = 95.0
    res = run_backtest({"X": make_bars(prices=p, spike_at=6)}, ORBStrategy(), risk(), cash=10000)
    assert res.trades == []


def test_backtest_multiple_sessions_half_size_extended():
    day_bars = make_bars(DAYMKT, prices=breakout_prices(after=110.0), spike_at=6)
    reg_bars = make_bars(REG, prices=breakout_prices(after=110.0), spike_at=6)
    data = {"X": pd.concat([day_bars, reg_bars])}
    res = run_backtest(data, ORBStrategy(), risk(), sessions=[DAYMKT, REG], cash=10000)
    by = {t.session.split(":")[1]: t for t in res.trades}
    assert set(by) == {"day", "regular"}                     # 세션마다 따로 매매
    assert by["day"].qty <= by["regular"].qty // 2 + 1       # 시간외는 절반 크기


# ---------------- 엔진 ----------------
class FakeData:
    def __init__(self, bars):
        self.bars = bars
        self.now = None

    def get_intraday_bars(self, symbol, interval, since=None):
        return self.bars

    def get_price(self, symbol):
        b = self.bars[self.bars.index + pd.Timedelta(minutes=5) <= self.now]
        return float(b["close"].iloc[-1])


class SessBroker(PaperBroker):
    def __init__(self, *a, sessions=(REG,), spread=0.001, **k):
        super().__init__(*a, **k)
        self._s, self.spread, self.ext_flags = list(sessions), spread, []

    def us_sessions(self, now):
        return self._s

    def get_spread_pct(self, symbol):
        return self.spread

    def buy_market(self, symbol, qty, extended=False):
        self.ext_flags.append(extended)
        return super().buy_market(symbol, qty, extended)


def _engine(tmp_path, monkeypatch, bars, sessions=(REG,), spread=0.001, symbols="X", held=None):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SYMBOLS", symbols)
    monkeypatch.setenv("BOT_CAPITAL", "5000")
    monkeypatch.setenv("MAX_ORDER_USD", "5000")
    data = FakeData(bars)
    broker = SessBroker(10000, 0.001, data, slippage=0, sessions=sessions, spread=spread)
    for h in held or []:
        broker.holdings[h.symbol] = h
    return Engine(Config(), broker, data), broker, data


def test_engine_round_trip_regular(tmp_path, monkeypatch):
    eng, broker, data = _engine(tmp_path, monkeypatch, make_bars(prices=breakout_prices(after=110.0), spike_at=6))
    data.now = datetime(2026, 12, 14, 10, 5, 1, tzinfo=TZ)   # 돌파봉(10:00~10:05) 마감 직후
    eng.step(data.now)
    assert "X" in eng.positions and broker.ext_flags == [False]
    data.now = datetime(2026, 12, 14, 10, 20, 1, tzinfo=TZ)  # 110 → 익절
    eng.step(data.now)
    assert not eng.positions and not broker.holdings and broker.cash > 10000
    eng.step(data.now)                                        # 같은 세션 재진입 없음
    assert not eng.positions


def test_engine_day_market_uses_extended_orders_and_half_size(tmp_path, monkeypatch):
    bars = make_bars(DAYMKT, prices=breakout_prices(after=101.3), spike_at=6)
    eng, broker, data = _engine(tmp_path, monkeypatch, bars, sessions=[DAYMKT, REG])
    data.now = DAYMKT.start + timedelta(minutes=35, seconds=1)
    eng.step(data.now)
    assert broker.ext_flags == [True]
    full = eng.risk.position_size(5000, 5000, 101.2, eng.positions["X"].stop)
    assert eng.positions["X"].qty == int(full * 0.5)
    # 세션 마감 10분 전 → 청산
    data.now = DAYMKT.end - timedelta(minutes=9)
    eng.step(data.now)
    assert not eng.positions


def test_engine_skips_wide_spread_in_extended(tmp_path, monkeypatch):
    bars = make_bars(DAYMKT, prices=breakout_prices(), spike_at=6)
    eng, broker, data = _engine(tmp_path, monkeypatch, bars, sessions=[DAYMKT], spread=0.01)
    data.now = DAYMKT.start + timedelta(minutes=35, seconds=1)
    eng.step(data.now)
    assert not eng.positions and not broker.ext_flags


def test_engine_respects_session_setting(tmp_path, monkeypatch):
    monkeypatch.setenv("SESSIONS", "regular")
    bars = make_bars(DAYMKT, prices=breakout_prices(), spike_at=6)
    eng, broker, data = _engine(tmp_path, monkeypatch, bars, sessions=[DAYMKT])
    data.now = DAYMKT.start + timedelta(minutes=35, seconds=1)
    assert eng.current_session(data.now) is None
    eng.step(data.now)
    assert not eng.positions


def test_engine_holiday_no_session(tmp_path, monkeypatch):
    eng, broker, data = _engine(tmp_path, monkeypatch, make_bars(), sessions=[])
    assert eng.current_session(datetime(2026, 12, 25, 11, 0, tzinfo=TZ)) is None


def test_engine_ignores_user_holdings(tmp_path, monkeypatch):
    """사용자가 이미 가진 종목은 매매 안 하고, 그 종목 등락으로 손실한도가 걸리지 않는다."""
    bars = make_bars(prices=breakout_prices(after=110.0), spike_at=6)
    eng, broker, data = _engine(tmp_path, monkeypatch, bars, symbols="X,Y", held=[Holding("X", 1000, 500.0)])
    data.now = datetime(2026, 12, 14, 10, 5, 1, tzinfo=TZ)
    eng.step(data.now)
    assert "X" not in eng.positions and broker.holdings["X"].qty == 1000   # 기존 보유 종목은 손대지 않음
    assert "Y" in eng.positions and not eng.halted
    assert eng.positions["Y"].qty * eng.positions["Y"].entry <= 5000       # BOT_CAPITAL 기준 수량
