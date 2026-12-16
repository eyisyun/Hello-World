from datetime import datetime, time
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from trader.backtest import run_backtest
from trader.broker.paper import PaperBroker
from trader.config import Config
from trader.engine import Engine
from trader.risk import RiskManager
from trader.strategy import ORBStrategy, PositionState

ET = "America/New_York"


def make_day(day="2026-12-14", prices=None, base_vol=1000, spike_at=None):
    idx = pd.date_range(f"{day} 09:30", f"{day} 15:55", freq="5min", tz=ET)
    if prices is None:
        prices = np.full(len(idx), 100.0)
    prices = np.asarray(prices, dtype=float)
    vol = np.full(len(idx), base_vol, dtype=float)
    if spike_at is not None:
        vol[spike_at] = base_vol * 5
    return pd.DataFrame({
        "open": prices, "high": prices + 0.2, "low": prices - 0.2, "close": prices, "volume": vol,
    }, index=idx)


def breakout_prices(n=78, after=None):
    p = np.full(n, 100.0)
    p[0], p[1], p[2] = 100.0, 100.5, 99.8   # 시가 범위 고가 ~100.7, 저가 ~99.6
    p[3:6] = 100.3
    p[6] = 101.2                             # 돌파
    if after is not None:
        p[7] = 101.3                         # 진입 봉
        p[8:] = after
    return p


def risk():
    return RiskManager(0.01, 0.5, 0.05, 5, float("inf"))


def test_entry_on_breakout():
    s = ORBStrategy()
    bars = make_day(prices=breakout_prices(), spike_at=6)
    assert s.check_entry("X", bars.iloc[:6]) is None
    sig = s.check_entry("X", bars.iloc[:7])
    assert sig is not None and sig.stop < sig.price < sig.target


def test_no_entry_without_volume():
    s = ORBStrategy()
    bars = make_day(prices=breakout_prices())  # 거래량 급증 없음
    assert s.check_entry("X", bars.iloc[:7]) is None


def test_no_entry_after_last_entry_time():
    s = ORBStrategy()
    p = np.full(78, 100.3)
    p[0], p[1], p[2] = 100.0, 100.5, 99.8
    p[70] = 101.5  # 15:20 돌파
    bars = make_day(prices=p, spike_at=70)
    assert s.check_entry("X", bars.iloc[:71]) is None


def test_exit_rules():
    s = ORBStrategy()
    pos = PositionState("X", 10, 100, 99, 102, 99)
    assert s.check_exit(pos, 98.9, 100, time(10, 0))[1] == "손절"
    assert s.check_exit(pos, 99.5, 102.1, time(10, 0))[1] == "익절"
    assert s.check_exit(pos, 99.5, 100.5, time(15, 50))[1] == "장마감 청산"
    s.update_stop(pos, 101.0)  # 1R 도달 → 본전
    assert pos.stop == 100


def test_position_size_caps():
    r = RiskManager(0.01, 0.2, 0.02, 5, 500)
    assert r.position_size(10000, 10000, 100, 99) == 5      # 주문금액 상한 500$
    r2 = RiskManager(0.01, 0.2, 0.02, 5, float("inf"))
    assert r2.position_size(10000, 10000, 100, 99) == 20    # 비중 20%
    assert r2.position_size(10000, 10000, 100, 100) == 0


def test_backtest_winner():
    bars = make_day(prices=breakout_prices(after=110.0), spike_at=6)
    res = run_backtest({"X": bars}, ORBStrategy(), risk(), cash=10000)
    assert len(res.trades) == 1
    t = res.trades[0]
    assert t.reason == "익절" and t.pnl > 0


def test_backtest_loser_and_one_trade_per_day():
    bars = make_day(prices=breakout_prices(after=95.0), spike_at=6)
    res = run_backtest({"X": bars}, ORBStrategy(), risk(), cash=10000)
    assert len(res.trades) == 1 and res.trades[0].reason == "손절" and res.trades[0].pnl < 0


def test_backtest_flat_at_close():
    bars = make_day(prices=breakout_prices(after=101.3), spike_at=6)
    res = run_backtest({"X": bars}, ORBStrategy(), risk(), cash=10000)
    assert res.trades[0].reason == "장마감 청산"
    assert res.trades[0].exit_time <= "15:50:00"


def test_backtest_skip_gap_through_stop():
    p = breakout_prices()
    p[7:] = 95.0                             # 다음 봉이 손절가 아래로 갭하락
    bars = make_day(prices=p, spike_at=6)
    res = run_backtest({"X": bars}, ORBStrategy(), risk(), cash=10000)
    assert res.trades == []


class FakeData:
    def __init__(self, bars):
        self.bars = bars
        self.now = None

    def get_intraday_bars(self, symbol, interval):
        return self.bars

    def get_price(self, symbol):
        b = self.bars[self.bars.index + pd.Timedelta(minutes=5) <= self.now]
        return float(b["close"].iloc[-1])


def test_engine_paper_round_trip(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SYMBOLS", "X")
    monkeypatch.setenv("MAX_ORDER_USD", "5000")
    cfg = Config()
    bars = make_day(prices=breakout_prices(after=110.0), spike_at=6)
    data = FakeData(bars)
    broker = PaperBroker(10000, 0.001, data, slippage=0)
    eng = Engine(cfg, broker, data)
    tz = ZoneInfo(ET)
    data.now = datetime(2026, 12, 14, 10, 5, 1, tzinfo=tz)   # 돌파봉(10:00~10:05) 마감 직후
    eng.step(data.now)
    assert "X" in eng.positions and "X" in broker.holdings
    data.now = datetime(2026, 12, 14, 10, 20, 1, tzinfo=tz)  # 110 → 익절
    eng.step(data.now)
    assert not eng.positions and not broker.holdings
    assert broker.cash > 10000
    # 같은 날 같은 종목 재진입 안 함
    eng.step(data.now)
    assert not eng.positions


def test_engine_early_close_and_holiday(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    tz = ZoneInfo(ET)

    class CalBroker(PaperBroker):
        def regular_session(self, day):
            if day == "2026-12-25":
                return None
            d = datetime.fromisoformat(day).replace(tzinfo=tz)
            return d.replace(hour=9, minute=30), d.replace(hour=13)

    data = FakeData(make_day(day="2026-11-27"))
    eng = Engine(Config(), CalBroker(10000, 0.001, data), data)
    assert not eng.market_open(datetime(2026, 12, 25, 11, 0, tzinfo=tz))
    now = datetime(2026, 11, 27, 10, 0, tzinfo=tz)
    data.now = now
    assert eng.market_open(now) and not eng.market_open(datetime(2026, 11, 27, 13, 5, tzinfo=tz))
    eng.step(now)
    assert eng.strategy.p.flatten_at == time(12, 50) and eng.strategy.p.last_entry == time(12, 0)


def test_engine_ignores_user_holdings(tmp_path, monkeypatch):
    """사용자가 이미 가진 종목은 매매 안 하고, 그 종목 등락으로 손실한도가 걸리지 않는다."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SYMBOLS", "X,Y")
    monkeypatch.setenv("BOT_CAPITAL", "1000")
    monkeypatch.setenv("MAX_ORDER_USD", "5000")
    bars = make_day(prices=breakout_prices(after=110.0), spike_at=6)
    data = FakeData(bars)
    broker = PaperBroker(10000, 0.001, data, slippage=0)
    broker.holdings["X"] = __import__("trader.broker.base", fromlist=["Holding"]).Holding("X", 1000, 500.0)  # 큰 손실 중
    eng = Engine(Config(), broker, data)
    tz = ZoneInfo(ET)
    data.now = datetime(2026, 12, 14, 10, 5, 1, tzinfo=tz)
    eng.step(data.now)
    assert "X" not in eng.positions and broker.holdings["X"].qty == 1000   # 기존 보유 종목은 손대지 않음
    assert "Y" in eng.positions and not eng.halted
    assert eng.positions["Y"].qty * eng.positions["Y"].entry <= 1000      # BOT_CAPITAL 기준 수량
