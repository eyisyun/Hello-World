"""하락 분할매수 전략 (SOXL/SOXS 등 변동성 큰 레버리지 ETF용).

규칙
- 기준가 = 전날 정규장 종가
- 기준가 대비 -8%, -13%, -18% (DIP_LEVELS) 에 닿을 때마다 1/3씩 분할매수
  · 분할매수 기준가는 '첫 매수 때의 기준가'로 고정 (며칠에 걸쳐 내려가도 같은 사다리)
- 평단가 대비 +5% (TAKE_PROFIT) 에 닿으면 전량 매도
- 선택: 평단가 대비 -N% 손절 (STOP_LOSS, 0=없음), 최대 보유 거래일 (MAX_HOLD_DAYS, 0=없음)
- 매도한 날에는 같은 종목 재매수 안 함 (다음 거래일부터 다시)
- 목표가가 올 때까지 며칠이고 보유 가능 (오버나잇 O)
"""
from __future__ import annotations

import json
import logging
import math
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .notify import Notifier
from .sessions import Session, find_current

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
STATE_FILE = Path("state/dip_state.json")


@dataclass
class DipParams:
    levels: tuple = (0.08, 0.13, 0.18)
    take_profit: float = 0.05
    stop_loss: float = 0.0      # 0 = 손절 없음
    max_hold_days: int = 0      # 0 = 제한 없음

    def label(self) -> str:
        lv = "/".join(f"-{x:.0%}" for x in self.levels)
        sl = f"-{self.stop_loss:.0%}" if self.stop_loss else "없음"
        mh = f"{self.max_hold_days}일" if self.max_hold_days else "없음"
        return f"매수 {lv} | 익절 +{self.take_profit:.0%} | 손절 {sl} | 최대보유 {mh}"


@dataclass
class DipPosition:
    symbol: str
    qty: int
    cost: float                 # 매수 총액 (수수료 제외)
    anchor: float               # 분할매수 사다리 기준가 (첫 매수 때 전날 종가)
    filled: list = field(default_factory=list)  # 체결된 사다리 단계 번호
    opened: str = ""            # 첫 매수 거래일
    min_px: float = 0.0         # 보유 중 최저가 (최대 물림 계산용)

    @property
    def avg(self) -> float:
        return self.cost / self.qty if self.qty else 0.0


def level_price(anchor: float, level: float) -> float:
    return anchor * (1 - level)


def levels_hit(p: DipParams, anchor: float, low: float, filled: list) -> list[int]:
    return [i for i, lv in enumerate(p.levels) if i not in filled and low <= level_price(anchor, lv)]


MAX_SANE_DROP = 0.45   # 하루 -45% 넘는 하락은 액면분할/데이터 오류로 보고 매수하지 않음


def abnormal_drop(ref: float | None, price: float) -> bool:
    return bool(ref) and price < ref * (1 - MAX_SANE_DROP)


def held_days(opened: str, today: str) -> int:
    return int(np.busday_count(opened, today)) if opened and today else 0


def exit_signal(p: DipParams, pos: DipPosition, low: float, high: float, today: str) -> tuple[float, str] | None:
    """(청산가, 사유). 같은 봉에서 손절·익절이 다 닿으면 손절(보수적). 청산가 nan = 현재가."""
    if p.stop_loss and low <= pos.avg * (1 - p.stop_loss):
        return pos.avg * (1 - p.stop_loss), "손절"
    target = pos.avg * (1 + p.take_profit)
    if high >= target:
        return target, "익절"
    if p.max_hold_days and held_days(pos.opened, today) >= p.max_hold_days:
        return float("nan"), "보유기간 만료"
    return None


def prev_close(daily: pd.Series, date: str) -> float | None:
    """daily: 인덱스=미국 거래일(date), 값=정규장 종가. date 이전 마지막 종가."""
    if daily is None or daily.empty:
        return None
    before = daily[daily.index < pd.Timestamp(date).date()]
    return float(before.iloc[-1]) if len(before) else None


# =============================================================== 백테스트
@dataclass
class DipTrade:
    symbol: str
    opened: str
    closed: str
    buys: int
    qty: int
    avg: float
    exit: float
    pnl: float
    reason: str
    hold_days: int
    max_drawdown: float   # 보유 중 평단 대비 최대 물림


@dataclass
class DipResult:
    trades: list = field(default_factory=list)
    open_positions: list = field(default_factory=list)   # (DipPosition, 미실현손익)
    equity: pd.Series | None = None
    capital: float = 0.0

    def summary(self) -> dict:
        n = len(self.trades)
        pnls = [t.pnl for t in self.trades]
        wins = sum(p > 0 for p in pnls)
        unreal = sum(u for _, u in self.open_positions)
        eq = self.equity if self.equity is not None and len(self.equity) else pd.Series([self.capital])
        mdd = float(((eq - eq.cummax()) / eq.cummax()).min())
        worst = min((t.max_drawdown for t in self.trades), default=0.0)
        worst = min([worst] + [(p.min_px / p.avg - 1) for p, _ in self.open_positions if p.avg])
        return {
            "완료 거래": n,
            "승률": f"{wins / n:.0%}" if n else "-",
            "실현손익($)": round(sum(pnls), 2),
            "미청산 보유": f"{len(self.open_positions)}건 (평가손익 ${unreal:+.2f})",
            "수익률(평가 포함)": f"{(eq.iloc[-1] / self.capital - 1):+.2%}",
            "평균 보유일": round(sum(t.hold_days for t in self.trades) / n, 1) if n else "-",
            "최대 물림(보유 중)": f"{worst:.1%}",
            "계좌 최대낙폭(MDD)": f"{mdd:.2%}",
        }


def run_dip_backtest(data: dict[str, pd.DataFrame], daily: dict[str, pd.Series], sessions: list[Session],
                     p: DipParams, capital: float = 1000, commission: float = 0.001,
                     slippage: float = 0.0005, ext_slippage: float = 0.002) -> DipResult:
    res = DipResult(capital=capital)
    cash = capital
    per_level = capital / len(p.levels)
    positions: dict[str, DipPosition] = {}
    cooldown: dict[str, str] = {}
    last_px: dict[str, float] = {}
    equity = {}

    for sess in sorted(sessions, key=lambda s: s.start):
        slip = ext_slippage if sess.extended else slippage
        bars = {s: df[(df.index >= sess.start) & (df.index < sess.end)] for s, df in data.items()}
        refs = {s: prev_close(daily.get(s), sess.date) for s in data}
        times = sorted({t for b in bars.values() for t in b.index})
        for ts in times:
            for sym, b in bars.items():
                if ts not in b.index:
                    continue
                o, h, l, c = (float(b.at[ts, k]) for k in ("open", "high", "low", "close"))
                last_px[sym] = c
                pos = positions.get(sym)
                if pos:
                    pos.min_px = min(pos.min_px, l)
                    ex = exit_signal(p, pos, l, h, sess.date)
                    if ex:
                        px, reason = ex
                        px = c if math.isnan(px) else (max(px, o) if reason == "익절" else min(px, o))
                        fill = px * (1 - slip)
                        cash += fill * pos.qty * (1 - commission)
                        pnl = fill * pos.qty * (1 - commission) - pos.cost * (1 + commission)
                        res.trades.append(DipTrade(sym, pos.opened, sess.date, len(pos.filled), pos.qty,
                                                   round(pos.avg, 4), round(fill, 4), round(pnl, 2), reason,
                                                   held_days(pos.opened, sess.date), round(pos.min_px / pos.avg - 1, 4)))
                        del positions[sym]
                        cooldown[sym] = sess.date
                        continue
                if cooldown.get(sym) == sess.date:
                    continue
                anchor = pos.anchor if pos else refs[sym]
                if not anchor:
                    continue
                if abnormal_drop(refs[sym], l):
                    continue  # 비정상 하락(분할/오류 의심) → 매수 안 함
                for i in levels_hit(p, anchor, l, pos.filled if pos else []):
                    fill = min(o, level_price(anchor, p.levels[i])) * (1 + slip)
                    invested = sum(x.cost for x in positions.values())
                    budget = min(per_level, capital - invested, cash / (1 + commission))
                    qty = int(budget // fill)
                    if qty <= 0:
                        break
                    cash -= fill * qty * (1 + commission)
                    if pos is None:
                        pos = positions[sym] = DipPosition(sym, 0, 0.0, anchor, [], sess.date, l)
                    pos.qty += qty
                    pos.cost += fill * qty
                    pos.filled.append(i)
                    pos.min_px = min(pos.min_px, l)
        equity[pd.Timestamp(sess.end)] = cash + sum(x.qty * last_px.get(s, x.avg) for s, x in positions.items())

    for sym, pos in positions.items():
        px = last_px.get(sym, pos.avg)
        res.open_positions.append((pos, round(px * pos.qty - pos.cost, 2)))
    res.equity = pd.Series(equity, dtype=float)
    return res


# =============================================================== 실매매 엔진
class DipEngine:
    def __init__(self, cfg, broker, params: DipParams):
        self.cfg, self.broker, self.p = cfg, broker, params
        self.notifier = Notifier(cfg.telegram_token, cfg.telegram_chat_id)
        self.positions: dict[str, DipPosition] = {}
        self.cooldown: dict[str, str] = {}
        self.user_held: set[str] = set()
        self.day = ""
        self._sessions: list[Session] = []
        self._sessions_at = 0.0
        self._refs: dict[str, tuple[str, float | None]] = {}
        self._warned: dict[str, str] = {}
        self._load()

    def _save(self):
        STATE_FILE.parent.mkdir(exist_ok=True)
        STATE_FILE.write_text(json.dumps({
            "day": self.day, "cooldown": self.cooldown, "user_held": sorted(self.user_held),
            "positions": {k: asdict(v) for k, v in self.positions.items()},
        }, ensure_ascii=False, indent=2))

    def _load(self):
        if STATE_FILE.exists():
            s = json.loads(STATE_FILE.read_text())
            self.day = s.get("day", "")
            self.cooldown = s.get("cooldown", {})
            self.user_held = set(s.get("user_held", []))
            self.positions = {k: DipPosition(**v) for k, v in s.get("positions", {}).items()}

    def current_session(self, now: datetime) -> Session | None:
        if not self._sessions or time.time() - self._sessions_at > 600 or now >= self._sessions[-1].end:
            try:
                self._sessions = self.broker.us_sessions(now)
            except Exception as e:  # noqa: BLE001
                log.warning("장 운영 정보 조회 실패: %s", e)
            self._sessions_at = time.time()
        return find_current(self._sessions, now, self.cfg.sessions)

    def ref_price(self, sym: str, date: str) -> float | None:
        hit = self._refs.get(sym)
        if hit and hit[0] == date:
            return hit[1]
        ref = prev_close(self.broker.get_daily_closes(sym), date)
        self._refs[sym] = (date, ref)
        return ref

    def _new_day(self, date: str):
        if self.day == date:
            return
        self.day = date
        try:
            self.user_held = set(self.broker.get_holdings()) - set(self.positions)
        except Exception as e:  # noqa: BLE001
            log.warning("보유종목 조회 실패: %s", e)
        skipped = sorted(self.user_held & set(self.cfg.symbols))
        if skipped:
            log.info("이미 보유 중이라 봇이 매매하지 않는 종목: %s", skipped)
        self._save()

    def step(self, now: datetime):
        sess = self.current_session(now)
        if sess is None:
            return
        self._new_day(sess.date)
        per_level = self.cfg.bot_capital / len(self.p.levels)
        for sym in self.cfg.symbols:
            if sym in self.user_held:
                continue
            try:
                px = self.broker.get_price(sym)
            except Exception as e:  # noqa: BLE001
                log.warning("%s 현재가 조회 실패: %s", sym, e)
                continue
            pos = self.positions.get(sym)
            if pos:
                pos.min_px = min(pos.min_px or px, px)
                ex = exit_signal(self.p, pos, px, px, sess.date)
                if ex:
                    self._sell(sym, pos, px, ex[1], sess)
                    continue
            if self.cooldown.get(sym) == sess.date:
                continue
            ref = self.ref_price(sym, sess.date)
            anchor = pos.anchor if pos else ref
            if not anchor:
                continue
            if abnormal_drop(ref, px):
                if self._warned.get(sym) != sess.date:
                    self._warned[sym] = sess.date
                    self.notifier.send(f"⚠️ {sym} 전날 종가 {ref:.2f} 대비 {px / ref - 1:.0%} — 액면분할/데이터 오류 의심, "
                                       f"매수하지 않음. 토스 앱에서 직접 확인하세요.")
                continue
            hits = levels_hit(self.p, anchor, px, pos.filled if pos else [])
            if not hits:
                continue
            if sess.extended:
                spread = self.broker.get_spread_pct(sym)
                if spread is None or spread > self.cfg.max_spread_pct:
                    log.info("%s 호가 차이 %s — 시간외라 매수 보류", sym, "없음" if spread is None else f"{spread:.2%}")
                    continue
            invested = sum(x.cost for x in self.positions.values())
            try:
                cash = self.broker.get_cash()
            except Exception as e:  # noqa: BLE001
                log.warning("매수가능금액 조회 실패: %s", e)
                continue
            # 여러 단계를 한꺼번에 뚫었으면 그만큼 한 번에 매수
            budget = min(per_level * len(hits), self.cfg.bot_capital - invested, self.cfg.max_order_usd, cash)
            qty = int(budget // px)
            if qty <= 0:
                log.info("%s 매수 신호(-%s) 있으나 자금 부족", sym, "/".join(f"{self.p.levels[i]:.0%}" for i in hits))
                continue
            try:
                r = self.broker.buy_market(sym, qty, extended=sess.extended)
            except Exception as e:  # noqa: BLE001
                log.error("%s 매수 실패: %s", sym, e)
                continue
            got, fill = int(r.get("qty", qty)), float(r.get("price", px))
            if got <= 0:
                continue
            if pos is None:
                pos = self.positions[sym] = DipPosition(sym, 0, 0.0, anchor, [], sess.date, px)
            pos.qty += got
            pos.cost += fill * got
            pos.filled.extend(hits)
            self.notifier.send(f"🔺 [{sess.label}] {sym} {got}주 매수 @ {fill:.2f} "
                               f"(기준가 {anchor:.2f} 대비 {fill / anchor - 1:+.1%}, {len(pos.filled)}/{len(self.p.levels)}차) "
                               f"평단 {pos.avg:.2f} → 목표 {pos.avg * (1 + self.p.take_profit):.2f}")
            self._save()

    def _sell(self, sym: str, pos: DipPosition, px: float, reason: str, sess: Session):
        if sym in self.user_held:
            log.error("%s 는 사용자 보유 종목 — 매도 차단", sym)
            return
        try:
            r = self.broker.sell_market(sym, pos.qty, extended=sess.extended)
        except Exception as e:  # noqa: BLE001
            log.error("%s 매도 실패: %s", sym, e)
            self.notifier.send(f"⚠️ {sym} 매도 실패: {e} — 다음 루프에서 재시도")
            return
        sold, fill = int(r.get("qty", pos.qty)), float(r.get("price", px))
        pnl = (fill - pos.avg) * sold
        self.notifier.send(f"🔻 [{sess.label}] {sym} {sold}주 매도 @ {fill:.2f} ({reason}) "
                           f"평단 {pos.avg:.2f}, 손익 ${pnl:+.2f}, 보유 {held_days(pos.opened, sess.date)}거래일")
        if sold < pos.qty:
            pos.cost -= pos.avg * sold
            pos.qty -= sold
        else:
            del self.positions[sym]
            self.cooldown[sym] = sess.date
        self._save()

    def run(self):
        mode = "LIVE" if self.cfg.live_trading else "주문 미전송"
        self.notifier.send(f"하락 분할매수 봇 시작 ({mode}) 종목: {', '.join(self.cfg.symbols)} | {self.p.label()} "
                           f"| 운용 한도 ${self.cfg.bot_capital:,.0f}")
        while True:
            now = datetime.now(ET)
            try:
                self.step(now)
                active = self.current_session(now) is not None
            except Exception:  # noqa: BLE001
                log.exception("루프 오류")
                active = True
            time.sleep(self.cfg.poll_seconds if active else 30)
