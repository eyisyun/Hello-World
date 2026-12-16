"""백테스트: 실매매와 같은 전략/리스크 코드로 과거 분봉을 돌린다 (세션 단위).

체결 가정
- 진입: 신호 봉 다음 봉 시가 + 슬리피지 (시간외 세션은 슬리피지 더 크게)
- 손절/익절: 봉 안에서 가격이 닿으면 그 가격(시가가 이미 넘어섰으면 시가). 같은 봉에서 둘 다 닿으면 손절(보수적)
- 수수료: 편도 commission_rate
- 세션 종료 10분 전 전량 청산, 세션 간 보유 없음
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import pandas as pd

from .risk import RiskManager
from .sessions import Session, regular_only
from .strategy import ORBStrategy, PositionState


@dataclass
class Trade:
    symbol: str
    session: str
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

    def by_session(self) -> pd.DataFrame:
        if not self.trades:
            return pd.DataFrame()
        df = pd.DataFrame([t.__dict__ for t in self.trades])
        df["세션"] = df["session"].str.split(":").str[1]
        g = df.groupby("세션")["pnl"]
        return pd.DataFrame({"거래수": g.size(), "승률": g.apply(lambda x: f"{(x > 0).mean():.0%}"),
                             "총손익($)": g.sum().round(2)})


def regular_sessions_for(data: dict[str, pd.DataFrame]) -> list[Session]:
    days = sorted({d for df in data.values() for d in df.index.date if d.weekday() < 5})
    return [regular_only(str(d)) for d in days]


def run_backtest(data: dict[str, pd.DataFrame], strategy: ORBStrategy, risk: RiskManager,
                 sessions: list[Session] | None = None, cash: float = 10000, commission: float = 0.001,
                 slippage: float = 0.0005, ext_slippage: float = 0.002, ext_size_mult: float = 0.5) -> BacktestResult:
    res = BacktestResult(start_cash=cash)
    sessions = sorted(sessions or regular_sessions_for(data), key=lambda s: s.start)
    equity_points = {}
    day = None
    day_start_cash = cash
    trades_today = 0
    halted = False

    for sess in sessions:
        sess_bars = {s: df[(df.index >= sess.start) & (df.index < sess.end)] for s, df in data.items()}
        sess_bars = {s: b for s, b in sess_bars.items() if len(b) > 3}
        if not sess_bars:
            continue
        if sess.date != day:
            day, day_start_cash, trades_today, halted = sess.date, cash, 0, False
        slip = ext_slippage if sess.extended else slippage
        times = sorted({t for b in sess_bars.values() for t in b.index})
        traded: set[str] = set()
        positions: dict[str, PositionState] = {}
        entry_info: dict[str, str] = {}
        pending: dict[str, object] = {}
        last_px: dict[str, float] = {}

        def close(sym, px, ts, reason):
            nonlocal cash
            pos = positions.pop(sym)
            fill = px * (1 - slip)
            cash += fill * pos.qty * (1 - commission)
            pnl = (fill * (1 - commission) - pos.entry * (1 + commission)) * pos.qty
            res.trades.append(Trade(sym, sess.key, entry_info.pop(sym), str(ts.time()), pos.qty,
                                    round(pos.entry, 4), round(fill, 4), round(pnl, 2), reason))

        for ts in times:
            bar_end = ts + strategy.interval
            # 1) 직전 봉에서 나온 신호를 이번 봉 시가에 체결
            for sym, sig in list(pending.items()):
                bars = sess_bars[sym]
                if ts not in bars.index:
                    continue
                pending.pop(sym)
                fill = float(bars.at[ts, "open"]) * (1 + slip)
                if halted or fill <= sig.stop or fill >= sig.target:
                    continue  # 갭으로 이미 손절/익절 구간을 넘어섰으면 진입 포기
                equity = cash + sum(p.qty * last_px.get(s, p.entry) for s, p in positions.items())
                qty = risk.position_size(equity, cash / (1 + commission), fill, sig.stop)
                if sess.extended:
                    qty = int(qty * ext_size_mult)
                if qty <= 0:
                    continue
                cash -= fill * qty * (1 + commission)
                positions[sym] = PositionState(sym, qty, fill, sig.stop, sig.target, sig.stop, sess.key)
                entry_info[sym] = str(ts.time())
                trades_today += 1

            # 2) 보유 포지션 청산 체크
            for sym in list(positions):
                bars = sess_bars[sym]
                if ts not in bars.index:
                    continue
                bar = bars.loc[ts]
                o, h, l = float(bar["open"]), float(bar["high"]), float(bar["low"])
                pos = positions[sym]
                ex = strategy.check_exit(pos, l, h, bar_end, sess)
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

            for sym, b in sess_bars.items():
                if ts in b.index:
                    last_px[sym] = float(b.at[ts, "close"])

            # 3) 일일 손실 한도
            equity = cash + sum(p.qty * last_px.get(s, p.entry) for s, p in positions.items())
            if not halted and risk.daily_loss_hit(day_start_cash, equity):
                halted = True
                for sym in list(positions):
                    close(sym, last_px[sym], ts, "일일 손실 한도")

            # 4) 신규 신호 (봉 마감 기준)
            if halted or not risk.can_trade_more(trades_today + len(pending)):
                continue
            for sym, bars in sess_bars.items():
                if sym in positions or sym in traded or sym in pending or ts not in bars.index:
                    continue
                sig = strategy.check_entry(sym, bars[bars.index <= ts], sess)
                if sig:
                    pending[sym] = sig
                    traded.add(sym)

        # 데이터가 세션 마감 전에 끝난 경우 정리
        for sym in list(positions):
            close(sym, last_px[sym], times[-1], "데이터 종료 청산")
        equity_points[pd.Timestamp(sess.end)] = cash

    res.equity_curve = pd.Series(equity_points, dtype=float)
    return res
