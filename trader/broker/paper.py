"""가상 계좌. 실제 시세로 돌리되 주문은 메모리에서만 체결된다."""
from __future__ import annotations

import logging

from .base import Broker, Holding

log = logging.getLogger(__name__)


class PaperBroker(Broker):
    def __init__(self, cash: float, commission_rate: float = 0.001, data=None, slippage: float = 0.0005):
        self.cash = cash
        self.commission_rate = commission_rate
        self.slippage = slippage
        self.data = data
        self.holdings: dict[str, Holding] = {}

    def get_cash(self) -> float:
        return self.cash

    def get_holdings(self) -> dict[str, Holding]:
        return dict(self.holdings)

    def get_price(self, symbol: str) -> float:
        return self.data.get_price(symbol)

    def buy_market(self, symbol: str, qty: int, extended: bool = False) -> dict:
        px = self.get_price(symbol) * (1 + self.slippage)
        cost = px * qty * (1 + self.commission_rate)
        if qty <= 0 or cost > self.cash:
            raise ValueError(f"[PAPER] 매수 불가: {symbol} {qty}주, 필요 {cost:.2f} / 현금 {self.cash:.2f}")
        self.cash -= cost
        h = self.holdings.get(symbol)
        if h:
            h.avg_price = (h.avg_price * h.qty + px * qty) / (h.qty + qty)
            h.qty += qty
        else:
            self.holdings[symbol] = Holding(symbol, qty, px)
        log.info("[PAPER] 매수 %s %d주 @ %.2f", symbol, qty, px)
        return {"symbol": symbol, "qty": qty, "price": px}

    def sell_market(self, symbol: str, qty: int, extended: bool = False) -> dict:
        h = self.holdings.get(symbol)
        if not h or qty <= 0 or qty > h.qty:
            raise ValueError(f"[PAPER] 매도 불가: {symbol} {qty}주")
        px = self.get_price(symbol) * (1 - self.slippage)
        self.cash += px * qty * (1 - self.commission_rate)
        h.qty -= qty
        if h.qty == 0:
            del self.holdings[symbol]
        log.info("[PAPER] 매도 %s %d주 @ %.2f", symbol, qty, px)
        return {"symbol": symbol, "qty": qty, "price": px}

    def get_intraday_bars(self, symbol: str, interval: str, since=None):
        return self.data.get_intraday_bars(symbol, interval)

    def get_daily_closes(self, symbol: str):
        return self.data.get_daily_closes(symbol)
