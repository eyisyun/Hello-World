"""백테스트: 실매매와 같은 전략/리스크 코드로 과거 분봉을 돌린다.

체결 가정
- 진입: 신호 봉 다음 봉 시가 + 슬리피지
- 손절/익절: 봉 안에서 가격이 닿으면 그 가격(시가가 이미 넘어섰으면 시가). 같은 봉에서 둘 다 닿으면 손절로 처리(보수적)
- 수수료: 편도 commission_rate
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import pandas as pd

from .risk import RiskManager
from .strategy import ORBStrategy, PositionState


@dataclass
class Trade:
    symbol: str
    date: str
    entry_time: str
    exit_time: str
    qty: int
    entry: float
    exit: float
    pnl: float
    reason: str


@dataclass
class BacktestResult:
    trades: list[Trade] = field(default_factory=list)
    equity_curve: pd.Series | None = None
    start_cash: float = 0.0

    def summary(self) -> dict:
        n = len(self.trades)
        pnls = [t.pnl for t in self.trades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]
        eq = self.equity_curve if self.equity_curve is not None and len(self.equity_curve) else pd.Series([self.start_cash])
        mdd = float(((eq - eq.cummax()) / eq.cummax()).min()) if len(eq) else 0.0
        return {
            "거래수": n,
            "승률": f"{len(wins) / n:.1%}" if n else "-",
            "총손익($)": round(sum(pnls), 2),
            "수익률": f"{(eq.iloc[-1] / self.start_cash - 1):.2%}",
            "평균수익($)": round(sum(wins) / len(wins), 2) if wins else 0,
            "평균손실($)": round(sum(losses) / len(losses), 2) if losses else 0,
            "손익비(PF)": round(sum(wins) / -sum(losses), 2) if losses and sum(losses) < 0 else "-",
            "최대낙폭(MDD)": f"{mdd:.2%}",
        }


def run_backtest(data: dict[str, pd.DataFrame], strategy: ORBStrategy, risk: RiskManager,
                 cash: float = 10000, commission: float = 0.001, slippage: float = 0.0005) -> BacktestResult:
    res = BacktestResult(start_cash=cash)
    days = sorted({d for df in data.values() for d in df.index.date})
    equity_points = {}

    for day in days:
        day_bars = {s: df[df.index.date == day] for s, df in data.items()}
        day_bars = {s: b for s, b in day_bars.items() if len(b) > 3}
        if not day_bars:
            continue
        times = sorted({t for b in day_bars.values() for t in b.index})
        start_equity = cash
        trades_today = 0
        traded: set[str] = set()
        positions: dict[str, PositionState] = {}
        entry_info: dict[str, str] = {}
        pending: dict[str, object] = {}
        halted = False
        last_px = {}

        def close(sym, px, ts, reason):
            nonlocal cash
            pos = positions.pop(sym)
            fill = px * (1 - slippage)
            cash += fill * pos.qty * (1 - commission)
            pnl = (fill * (1 - commission) - pos.entry * (1 + commission)) * pos.qty
            res.trades.append(Trade(sym, str(day), entry_info.pop(sym), str(ts.time()), pos.qty,
                                    round(pos.entry, 4), round(fill, 4), round(pnl, 2), reason))

        for ts in times:
            # 1) 직전 봉에서 나온 신호를 이번 봉 시가에 체결
            for sym, sig in list(pending.items()):
                bars = day_bars[sym]
                if ts not in bars.index:
                    continue
                o = float(bars.at[ts, "open"])
                pending.pop(sym)
                fill = o * (1 + slippage)
                stop, target = sig.stop, sig.target
                if fill <= stop or fill >= target:
                    continue  # 갭으로 이미 손절/익절 구간을 넘어섰으면 진입 포기
                equity = cash + sum(p.qty * last_px.get(s, p.entry) for s, p in positions.items())
                qty = risk.position_size(equity, cash / (1 + commission), fill, stop)
                if qty <= 0 or halted:
                    continue
                cash -= fill * qty * (1 + commission)
                positions[sym] = PositionState(sym, qty, fill, stop, target, stop)
                entry_info[sym] = str(ts.time())
                trades_today += 1
                traded.add(sym)

            # 2) 보유 포지션 청산 체크
            for sym in list(positions):
                bars = day_bars[sym]
                if ts not in bars.index:
                    continue
                bar = bars.loc[ts]
                o, h, l = float(bar["open"]), float(bar["high"]), float(bar["low"])
                pos = positions[sym]
                bar_end = (ts + strategy.interval).time()
                ex = strategy.check_exit(pos, l, h, bar_end)
                if ex:
                    px, reason = ex
                    if math.isnan(px):
                        px = float(bar["close"])
                    elif reason == "익절":
                        px = max(px, o)  # 갭상승 시 시가 체결
                    else:
                        px = min(px, o)  # 갭하락 시 시가 체결
                    close(sym, px, ts, reason)
                else:
                    strategy.update_stop(pos, h)

            for sym, b in day_bars.items():
                if ts in b.index:
                    last_px[sym] = float(b.at[ts, "close"])

            # 3) 일일 손실 한도
            equity = cash + sum(p.qty * last_px.get(s, p.entry) for s, p in positions.items())
            if not halted and risk.daily_loss_hit(start_equity, equity):
                halted = True
                for sym in list(positions):
                    close(sym, last_px[sym], ts, "일일 손실 한도")

            # 4) 신규 신호 (봉 마감 기준)
            if halted or not risk.can_trade_more(trades_today + len(pending)):
                continue
            for sym, bars in day_bars.items():
                if sym in positions or sym in traded or sym in pending or ts not in bars.index:
                    continue
                sig = strategy.check_entry(sym, bars[bars.index <= ts])
                if sig:
                    pending[sym] = sig

        # 장 마감 잔여 정리(데이터가 15:50 전에 끝난 경우)
        for sym in list(positions):
            close(sym, last_px[sym], times[-1], "데이터 종료 청산")
        equity_points[pd.Timestamp(day)] = cash

    res.equity_curve = pd.Series(equity_points, dtype=float)
    return res
