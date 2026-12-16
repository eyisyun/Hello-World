"""포지션 크기 계산과 일일 손실 한도."""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class RiskManager:
    risk_per_trade: float
    max_position_pct: float
    max_daily_loss: float
    max_trades_per_day: int
    max_order_usd: float

    def position_size(self, equity: float, cash: float, entry: float, stop: float) -> int:
        risk_per_share = entry - stop
        if risk_per_share <= 0 or entry <= 0:
            return 0
        by_risk = equity * self.risk_per_trade / risk_per_share
        by_weight = equity * self.max_position_pct / entry
        by_cap = self.max_order_usd / entry
        by_cash = cash / entry
        return max(0, math.floor(min(by_risk, by_weight, by_cap, by_cash)))

    def daily_loss_hit(self, start_equity: float, equity: float) -> bool:
        return start_equity > 0 and (equity - start_equity) / start_equity <= -self.max_daily_loss

    def can_trade_more(self, trades_today: int) -> bool:
        return trades_today < self.max_trades_per_day
