"""단타 전략: 세션 시가 범위 돌파(ORB) + VWAP 필터. 롱(매수)만 한다.

각 세션(데이/프리/정규/애프터)을 독립된 하루처럼 다룬다.
- 세션 시작 후 첫 N분의 고가/저가 = "시가 범위(Opening Range)"
- 종가가 범위 고가를 '새로' 돌파 + 세션 VWAP 위 + 거래량이 세션 평균보다 많으면 매수
- 손절 = max(범위 저가, 진입가 - 범위폭 x 0.75)
- 익절 = 진입가 + 손절폭 x RR
- 1R 수익이 나면 손절을 본전으로 올림
- 세션 종료 60분 전(짧은 세션은 길이의 1/3) 이후 신규 진입 금지, 세션 종료 10분 전 전량 청산

백테스트와 실매매가 같은 함수를 쓴다.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd

from .sessions import Session


@dataclass
class StrategyParams:
    or_minutes: int = 15          # 시가 범위 구간(분)
    rr: float = 2.0               # 손익비
    min_or_pct: float = 0.003     # 범위가 너무 좁으면(0.3% 미만) 거래 안 함
    max_or_pct: float = 0.04      # 범위가 너무 넓으면(4% 초과) 거래 안 함
    vol_mult: float = 1.2         # 돌파봉 거래량 >= 세션 평균 x 1.2
    entry_cutoff_min: float = 60  # 세션 종료 N분 전부터 신규 진입 금지
    flatten_before_min: float = 10  # 세션 종료 N분 전 전량 청산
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
    session: str = ""   # 진입한 세션 키 (date:name)


def vwap(bars: pd.DataFrame) -> pd.Series:
    typical = (bars["high"] + bars["low"] + bars["close"]) / 3
    cum_vol = bars["volume"].cumsum().replace(0, float("nan"))
    return (typical * bars["volume"]).cumsum() / cum_vol


class ORBStrategy:
    def __init__(self, params: StrategyParams | None = None, interval_minutes: int = 5):
        self.p = params or StrategyParams()
        self.interval = timedelta(minutes=interval_minutes)

    def opening_range(self, bars: pd.DataFrame, session: Session) -> tuple[float, float] | None:
        """bars: 이 세션의 봉(인덱스 = 봉 시작 시각, ET)."""
        or_end = session.start + timedelta(minutes=self.p.or_minutes)
        rng = bars[(bars.index >= session.start) & (bars.index < or_end)]
        expected = max(1, int(self.p.or_minutes // (self.interval.total_seconds() // 60)))
        # 시간외 세션은 체결 없는 분이 있어 봉이 비기도 함 → 절반 이상이면 인정
        if len(rng) < max(1, (expected + 1) // 2):
            return None
        return float(rng["high"].max()), float(rng["low"].min())

    def check_entry(self, symbol: str, bars: pd.DataFrame, session: Session) -> EntrySignal | None:
        """bars: 이 세션의 '완성된' 봉들. 마지막 봉 기준으로 진입 여부 판단."""
        if len(bars) < 2:
            return None
        orng = self.opening_range(bars, session)
        if orng is None:
            return None
        or_high, or_low = orng
        bar_end = bars.index[-1] + self.interval
        if bar_end <= session.start + timedelta(minutes=self.p.or_minutes):
            return None  # 아직 시가 범위 구간
        if bar_end > session.entry_deadline(self.p.entry_cutoff_min):
            return None

        width = or_high - or_low
        mid = (or_high + or_low) / 2
        if mid <= 0 or not (self.p.min_or_pct <= width / mid <= self.p.max_or_pct):
            return None

        last = bars.iloc[-1]
        close = float(last["close"])
        prev_close = float(bars["close"].iloc[-2])
        if not (close > or_high and prev_close <= or_high):
            return None  # 이번 봉에서 새로 돌파했을 때만 (추격 매수 방지)
        vw = float(vwap(bars).iloc[-1])
        if close <= vw:
            return None
        avg_vol = float(bars["volume"].mean())
        if avg_vol <= 0 or float(last["volume"]) < avg_vol * self.p.vol_mult:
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

    def check_exit(self, pos: PositionState, low: float, high: float,
                   now: datetime, session: Session | None) -> tuple[float, str] | None:
        """(청산가, 사유) 또는 None. 손절을 먼저 본다(보수적). 청산가 nan = 현재가로."""
        if low <= pos.stop:
            return pos.stop, "손절" if pos.stop < pos.entry else "본전/트레일링 청산"
        if high >= pos.target:
            return pos.target, "익절"
        if session is None or pos.session and pos.session != session.key:
            return float("nan"), "세션 종료 청산"
        if now >= session.flatten_time(self.p.flatten_before_min):
            return float("nan"), "세션 마감 청산"
        return None
