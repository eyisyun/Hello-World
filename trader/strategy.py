"""단타 전략: 시가 범위 돌파(ORB) + VWAP 필터. 롱(매수)만 한다.

- 장 시작(09:30 ET) 후 첫 N분의 고가/저가 = "시가 범위(Opening Range)"
- 종가가 범위 고가를 돌파하고, VWAP 위이고, 거래량이 평균보다 많으면 매수
- 손절 = 범위 저가와 (진입가 - 1.5 x 범위폭/2) 중 가까운 쪽
- 익절 = 진입가 + 손절폭 x RR
- 1R 수익이 나면 손절을 본전으로 올림
- 15:00 이후 신규 진입 금지, 15:50에 전량 청산(오버나잇 없음)

백테스트와 실매매가 같은 함수를 쓴다.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import time, timedelta

import pandas as pd

MARKET_OPEN = time(9, 30)


@dataclass
class StrategyParams:
    or_minutes: int = 15          # 시가 범위 구간(분)
    rr: float = 2.0               # 손익비
    min_or_pct: float = 0.003     # 범위가 너무 좁으면(0.3% 미만) 거래 안 함
    max_or_pct: float = 0.04      # 범위가 너무 넓으면(4% 초과) 거래 안 함
    vol_mult: float = 1.2         # 돌파봉 거래량 >= 당일 평균 x 1.2
    last_entry: time = time(15, 0)
    flatten_at: time = time(15, 50)
    breakeven_at_r: float = 1.0   # 1R 도달 시 손절을 본전으로


@dataclass
class EntrySignal:
    symbol: str
    price: float
    stop: float
    target: float
    reason: str


@dataclass
class PositionState:
    symbol: str
    qty: int
    entry: float
    stop: float
    target: float
    initial_stop: float


def vwap(bars: pd.DataFrame) -> pd.Series:
    typical = (bars["high"] + bars["low"] + bars["close"]) / 3
    cum_vol = bars["volume"].cumsum().replace(0, float("nan"))
    return (typical * bars["volume"]).cumsum() / cum_vol


class ORBStrategy:
    def __init__(self, params: StrategyParams | None = None, interval_minutes: int = 5):
        self.p = params or StrategyParams()
        self.interval = timedelta(minutes=interval_minutes)

    def opening_range(self, bars: pd.DataFrame) -> tuple[float, float] | None:
        """당일 봉(인덱스 = 봉 시작 시각, 미국 동부시간)에서 시가 범위를 구한다."""
        if bars.empty:
            return None
        day = bars.index[0].date()
        tz = bars.index.tz
        start = pd.Timestamp.combine(day, MARKET_OPEN).tz_localize(tz)
        end = start + timedelta(minutes=self.p.or_minutes)
        rng = bars[(bars.index >= start) & (bars.index < end)]
        expected = self.p.or_minutes // int(self.interval.total_seconds() // 60)
        if len(rng) < max(1, expected):
            return None  # 아직 범위가 완성되지 않음
        return float(rng["high"].max()), float(rng["low"].min())

    def check_entry(self, symbol: str, bars: pd.DataFrame) -> EntrySignal | None:
        """bars: 당일 '완성된' 봉들. 마지막 봉 기준으로 진입 여부 판단."""
        orng = self.opening_range(bars)
        if orng is None:
            return None
        or_high, or_low = orng
        last = bars.iloc[-1]
        bar_end = (bars.index[-1] + self.interval).time()
        if bar_end <= (pd.Timestamp.combine(bars.index[0].date(), MARKET_OPEN)
                       + timedelta(minutes=self.p.or_minutes)).time():
            return None  # 범위 구간 안의 봉
        if bar_end > self.p.last_entry:
            return None

        width = or_high - or_low
        mid = (or_high + or_low) / 2
        if mid <= 0 or not (self.p.min_or_pct <= width / mid <= self.p.max_or_pct):
            return None

        close = float(last["close"])
        prev_close = float(bars["close"].iloc[-2]) if len(bars) >= 2 else close
        # 이번 봉에서 "새로" 돌파했을 때만 (이미 한참 올라간 뒤 추격 매수 방지)
        if not (close > or_high and prev_close <= or_high):
            return None
        vw = float(vwap(bars).iloc[-1])
        if close <= vw:
            return None
        avg_vol = float(bars["volume"].mean())
        if avg_vol > 0 and float(last["volume"]) < avg_vol * self.p.vol_mult:
            return None

        stop = max(or_low, close - 0.75 * width)
        risk = close - stop
        if risk <= 0:
            return None
        target = close + risk * self.p.rr
        return EntrySignal(symbol, close, round(stop, 2), round(target, 2),
                           f"ORB 돌파 (범위 {or_low:.2f}~{or_high:.2f}, VWAP {vw:.2f})")

    def update_stop(self, pos: PositionState, high: float) -> None:
        """1R 수익 구간에 닿으면 손절을 본전으로 끌어올린다."""
        r = pos.entry - pos.initial_stop
        if r > 0 and high >= pos.entry + r * self.p.breakeven_at_r:
            pos.stop = max(pos.stop, pos.entry)

    def check_exit(self, pos: PositionState, low: float, high: float, now_t: time) -> tuple[float, str] | None:
        """(청산가, 사유) 또는 None. 손절을 먼저 본다(보수적)."""
        if low <= pos.stop:
            return pos.stop, "손절" if pos.stop < pos.entry else "본전/트레일링 청산"
        if high >= pos.target:
            return pos.target, "익절"
        if now_t >= self.p.flatten_at:
            return float("nan"), "장마감 청산"  # 청산가는 호출 측에서 현재가로 채움
        return None
