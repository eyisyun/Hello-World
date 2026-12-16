from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import pandas as pd


@dataclass
class Holding:
    symbol: str
    qty: int
    avg_price: float


class Broker(ABC):
    """증권사 연결 인터페이스. 새 증권사는 이것만 구현하면 된다."""

    @abstractmethod
    def get_cash(self) -> float: ...

    @abstractmethod
    def get_holdings(self) -> dict[str, Holding]: ...

    @abstractmethod
    def get_price(self, symbol: str) -> float: ...

    @abstractmethod
    def buy_market(self, symbol: str, qty: int, extended: bool = False) -> dict:
        """extended=True 면 시간외 세션 → 지정가로 체결 시도. 반환: {"qty": 체결수량, "price": 평균체결가}"""

    @abstractmethod
    def sell_market(self, symbol: str, qty: int, extended: bool = False) -> dict: ...

    def get_intraday_bars(self, symbol: str, interval: str, since=None) -> pd.DataFrame:
        raise NotImplementedError("이 브로커는 분봉 조회를 지원하지 않음 — DATA_SOURCE=yahoo 사용")

    def us_sessions(self, now) -> list:
        """오늘 전후의 거래 세션 목록. 기본은 평일 정규장만."""
        from ..sessions import default_sessions
        return default_sessions(now)

    def get_spread_pct(self, symbol: str) -> float | None:
        return None

    def get_equity(self) -> float:
        total = self.get_cash()
        for h in self.get_holdings().values():
            total += h.qty * self.get_price(h.symbol)
        return total
