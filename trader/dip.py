"""하락 분할매수 전략 (SOXL/SOXS 등 변동성 큰 레버리지 ETF용).

두 가지 매수 방식 (DIP_MODE)
- support (기본): 지지선 매수
  · 지지선 = 최근 60거래일 일봉의 '전저점'(앞뒤 N일보다 낮았던 날의 저가). 매일 새로 계산, 2% 이내 저점은 하나로 묶음
  · 전날 종가 대비 -8% ~ -18% 구간(DIP_ZONE) 안에 있는 지지선에 가격이 닿으면(±1.5%) 매수
  · 구간 안 지지선마다 1번씩 분할매수 (최대 MAX_BUYS 번). 구간 안에 지지선이 없으면 매수 안 함
  · 가장 낮게 산 지지선을 3% 넘게 깨면 → 기본은 알림만(직접 판단), BREAK_STOP=true 면 자동 손절
- pct: 전날 종가 대비 -8% / -13% / -18% (DIP_LEVELS) 에 1/N씩 분할매수

공통
- 분할매수 기준가(anchor)는 첫 매수 때의 전날 종가로 고정
- 평단가 대비 +5% (TAKE_PROFIT) 에 전량 매도
- 선택: 평단 대비 손절(STOP_LOSS), 최대 보유 거래일(MAX_HOLD_DAYS)
- 매도한 날에는 같은 종목 재매수 안 함. 목표가까지 며칠이고 보유 가능
- 하루 -45% 넘는 하락은 액면분할/데이터 오류로 보고 매수 안 함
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
MAX_SANE_DROP = 0.45      # 하루 -45% 넘는 하락은 매수하지 않음
MIN_GAP = 0.03            # 추가 매수는 직전 매수가보다 3% 이상 낮은 지지선에서만
MERGE_PCT = 0.02          # 2% 이내 저점은 같은 지지선으로 묶음


@dataclass
class DipParams:
    mode: str = "support"               # support / pct
    levels: tuple = (0.08, 0.13, 0.18)  # pct 모드 단계
    zone: tuple = (0.08, 0.18)          # support 모드: 전날 종가 대비 매수 구간
    support_tol: float = 0.015          # 지지선 ±1.5% 이내면 '닿음'
    pivot_k: int = 3                    # 전저점 판정: 앞뒤 N일보다 낮은 날
    lookback: int = 60                  # 지지선 찾는 기간(거래일)
    max_buys: int = 3
    break_pct: float = 0.03             # 가장 낮은 매수 지지선 -3% 이탈 = 지지선 깨짐
    break_stop: bool = False            # 깨지면 자동 손절(True) / 알림만(False)
    take_profit: float = 0.05
    stop_loss: float = 0.0              # 0 = 손절 없음
    max_hold_days: int = 0              # 0 = 제한 없음

    @property
    def n_buys(self) -> int:
        return len(self.levels) if self.mode == "pct" else self.max_buys

    def label(self) -> str:
        if self.mode == "pct":
            buy = "매수 " + "/".join(f"-{x:.0%}" for x in self.levels)
        else:
            buy = (f"지지선(전저점 앞뒤{self.pivot_k}일, ±{self.support_tol:.1%}) & 구간 "
                   f"-{self.zone[0]:.0%}~-{self.zone[1]:.0%}, 최대 {self.max_buys}회")
        brk = "" if self.mode == "pct" else f" | 지지 이탈: {'자동 손절' if self.break_stop else '알림만'}"
        sl = f"-{self.stop_loss:.0%}" if self.stop_loss else "없음"
        mh = f"{self.max_hold_days}일" if self.max_hold_days else "없음"
        return f"{buy} | 익절 +{self.take_profit:.0%}{brk} | 손절 {sl} | 최대보유 {mh}"


@dataclass
class DipPosition:
    symbol: str
    qty: int
    cost: float                 # 매수 총액 (수수료 제외)
    anchor: float               # 첫 매수 때 전날 종가
    filled: list = field(default_factory=list)  # pct: 단계 번호 / support: 매수한 지지선 가격
    opened: str = ""            # 첫 매수 거래일
    min_px: float = 0.0         # 보유 중 최저가
    last_fill: float = 0.0      # 마지막 매수가

    @property
    def avg(self) -> float:
        return self.cost / self.qty if self.qty else 0.0

    @property
    def lowest_support(self) -> float | None:
        sup = [x for x in self.filled if isinstance(x, float)]
        return min(sup) if sup else None


# ------------------------------------------------------------------ 공용 판단 함수
def _close_series(daily) -> pd.Series | None:
    if daily is None:
        return None
    return daily["close"] if isinstance(daily, pd.DataFrame) else daily


def prev_close(daily, date: str) -> float | None:
    """daily: 인덱스=미국 거래일(date). date 이전 마지막 정규장 종가."""
    s = _close_series(daily)
    if s is None or s.empty:
        return None
    before = s[s.index < pd.Timestamp(date).date()]
    return float(before.iloc[-1]) if len(before) else None


def find_supports(daily: pd.DataFrame | None, date: str, k: int = 3, lookback: int = 60) -> list[float]:
    """date 이전 일봉의 전저점들 (높은 가격 순). 미래 데이터는 쓰지 않음."""
    if daily is None or not isinstance(daily, pd.DataFrame) or daily.empty:
        return []
    d = daily[daily.index < pd.Timestamp(date).date()].tail(lookback)
    lows = d["low"].to_numpy(dtype=float)
    piv = [lows[i] for i in range(k, len(lows) - k) if lows[i] == lows[i - k:i + k + 1].min()]
    out: list[list[float]] = []
    for x in sorted(piv, reverse=True):
        if out and abs(x / np.mean(out[-1]) - 1) <= MERGE_PCT:
            out[-1].append(x)
        else:
            out.append([x])
    return [round(float(np.mean(c)), 4) for c in out]


def zone_supports(p: DipParams, anchor: float, supports: list[float]) -> list[float]:
    lo, hi = anchor * (1 - p.zone[1]), anchor * (1 - p.zone[0])
    return [s for s in supports if lo <= s <= hi]


def abnormal_drop(ref: float | None, price: float) -> bool:
    return bool(ref) and price < ref * (1 - MAX_SANE_DROP)


def held_days(opened: str, today: str) -> int:
    return int(np.busday_count(opened, today)) if opened and today else 0


def buy_signals(p: DipParams, anchor: float, o: float, h: float, l: float, pos: DipPosition | None,
                supports: list[float]) -> list[tuple[object, float]]:
    """이번 봉(실시간이면 o=h=l=현재가)에서 매수할 (키, 체결가) 목록."""
    filled = pos.filled if pos else []
    if len(filled) >= p.n_buys:
        return []
    if p.mode == "pct":
        out = []
        for i, lv in enumerate(p.levels):
            px = anchor * (1 - lv)
            if i not in filled and l <= px:
                out.append((i, min(o, px)))
        return out[: p.n_buys - len(filled)]
    # support 모드: 구간 안 지지선 중 아직 안 산 것, 직전 매수가보다 3% 이상 낮은 것
    for s in zone_supports(p, anchor, supports):           # 높은 지지선부터
        if any(abs(s / f - 1) <= MERGE_PCT for f in filled if isinstance(f, float)):
            continue
        if pos and pos.last_fill and s > pos.last_fill * (1 - MIN_GAP):
            continue
        band_lo, band_hi = s * (1 - p.support_tol), s * (1 + p.support_tol)
        if l <= band_hi and h >= band_lo:                  # 이번 봉 가격이 지지선 범위에 들어옴
            return [(float(s), min(max(o, band_lo), band_hi))]
    return []


def exit_signal(p: DipParams, pos: DipPosition, low: float, high: float, today: str) -> tuple[float, str] | None:
    """(청산가, 사유). 같은 봉에서 손절·익절이 다 닿으면 손절(보수적). 청산가 nan = 현재가."""
    if p.stop_loss and low <= pos.avg * (1 - p.stop_loss):
        return pos.avg * (1 - p.stop_loss), "손절"
    ls = pos.lowest_support
    if p.break_stop and ls and low <= ls * (1 - p.break_pct):
        return ls * (1 - p.break_pct), "지지선 이탈 손절"
    target = pos.avg * (1 + p.take_profit)
    if high >= target:
        return target, "익절"
    if p.max_hold_days and held_days(pos.opened, today) >= p.max_hold_days:
        return float("nan"), "보유기간 만료"
    return None


def support_broken(p: DipParams, pos: DipPosition, price: float) -> bool:
    ls = pos.lowest_support
    return bool(ls) and price <= ls * (1 - p.break_pct)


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
    broke_support: bool = False


@dataclass
class DipResult:
    trades: list = field(default_factory=list)
    open_positions: list = field(default_factory=list)   # (DipPosition, 미실현손익)
    equity: pd.Series | None = None
    capital: float = 0.0
    breaks: int = 0                                       # 지지선 이탈 발생 횟수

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
            "지지선 이탈": f"{self.breaks}번",
            "최대 물림(보유 중)": f"{worst:.1%}",
            "계좌 최대낙폭(MDD)": f"{mdd:.2%}",
        }


def run_dip_backtest(data: dict[str, pd.DataFrame], daily: dict, sessions: list[Session],
                     p: DipParams, capital: float = 1000, commission: float = 0.001,
                     slippage: float = 0.0005, ext_slippage: float = 0.002) -> DipResult:
    res = DipResult(capital=capital)
    cash = capital
    per_buy = capital / p.n_buys
    positions: dict[str, DipPosition] = {}
    broke: dict[str, bool] = {}
    cooldown: dict[str, str] = {}
    last_px: dict[str, float] = {}
    equity = {}
    sup_cache: dict[tuple, list] = {}

    for sess in sorted(sessions, key=lambda s: s.start):
        slip = ext_slippage if sess.extended else slippage
        bars = {s: df[(df.index >= sess.start) & (df.index < sess.end)] for s, df in data.items()}
        refs = {s: prev_close(daily.get(s), sess.date) for s in data}
        sups = {}
        for s in data:
            key = (s, sess.date)
            if key not in sup_cache:
                sup_cache[key] = find_supports(daily.get(s), sess.date, p.pivot_k, p.lookback) if p.mode == "support" else []
            sups[s] = sup_cache[key]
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
                    if support_broken(p, pos, l) and not broke.get(sym):
                        broke[sym] = True
                        res.breaks += 1
                    ex = exit_signal(p, pos, l, h, sess.date)
                    if ex:
                        px, reason = ex
                        px = c if math.isnan(px) else (max(px, o) if reason == "익절" else min(px, o))
                        fill = px * (1 - slip)
                        cash += fill * pos.qty * (1 - commission)
                        pnl = fill * pos.qty * (1 - commission) - pos.cost * (1 + commission)
                        res.trades.append(DipTrade(sym, pos.opened, sess.date, len(pos.filled), pos.qty,
                                                   round(pos.avg, 4), round(fill, 4), round(pnl, 2), reason,
                                                   held_days(pos.opened, sess.date), round(pos.min_px / pos.avg - 1, 4),
                                                   broke.pop(sym, False)))
                        del positions[sym]
                        cooldown[sym] = sess.date
                        continue
                if cooldown.get(sym) == sess.date:
                    continue
                anchor = pos.anchor if pos else refs[sym]
                if not anchor or abnormal_drop(refs[sym], l):
                    continue
                for key, px in buy_signals(p, anchor, o, h, l, pos, sups[sym]):
                    fill = px * (1 + slip)
                    invested = sum(x.cost for x in positions.values())
                    budget = min(per_buy, capital - invested, cash / (1 + commission))
                    qty = int(budget // fill)
                    if qty <= 0:
                        break
                    cash -= fill * qty * (1 + commission)
                    if pos is None:
                        pos = positions[sym] = DipPosition(sym, 0, 0.0, anchor, [], sess.date, l)
                    pos.qty += qty
                    pos.cost += fill * qty
                    pos.filled.append(key)
                    pos.last_fill = fill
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
        self._daily: dict[str, tuple[str, object]] = {}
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

    def daily(self, sym: str, date: str):
        hit = self._daily.get(sym)
        if hit and hit[0] == date:
            return hit[1]
        d = self.broker.get_daily_bars(sym)
        self._daily[sym] = (date, d)
        return d

    def levels_today(self, sym: str, date: str) -> tuple[float | None, list[float]]:
        """(전날 종가, 오늘 매수 구간 안의 지지선)"""
        d = self.daily(sym, date)
        ref = prev_close(d, date)
        if not ref or self.p.mode != "support":
            return ref, []
        return ref, zone_supports(self.p, ref, find_supports(d, date, self.p.pivot_k, self.p.lookback))

    def _warn_once(self, key: str, date: str, msg: str):
        if self._warned.get(key) != date:
            self._warned[key] = date
            self.notifier.send(msg)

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
        if self.p.mode == "support":
            for sym in self.cfg.symbols:
                if sym in skipped:
                    continue
                try:
                    ref, zs = self.levels_today(sym, date)
                    zs_txt = ", ".join(f"{s:.2f}" for s in zs) or "없음 (오늘은 매수 안 함)"
                    log.info("%s 전날 종가 %s / 매수 구간 지지선: %s", sym, f"{ref:.2f}" if ref else "?", zs_txt)
                except Exception as e:  # noqa: BLE001
                    log.warning("%s 지지선 계산 실패: %s", sym, e)
        self._save()

    def step(self, now: datetime):
        sess = self.current_session(now)
        if sess is None:
            return
        self._new_day(sess.date)
        per_buy = self.cfg.bot_capital / self.p.n_buys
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
                if support_broken(self.p, pos, px) and not self.p.break_stop:
                    self._warn_once(f"break:{sym}", sess.date,
                                    f"⚠️ {sym} 지지선 {pos.lowest_support:.2f} 이탈 (현재 {px:.2f}, 평단 {pos.avg:.2f}, "
                                    f"{px / pos.avg - 1:+.1%}). 봇은 계속 보유 중 — 직접 판단하세요. "
                                    f"정리하려면: python -m trader.dip_admin sell {sym}")
                ex = exit_signal(self.p, pos, px, px, sess.date)
                if ex:
                    self._sell(sym, pos, px, ex[1], sess)
                    continue
            if self.cooldown.get(sym) == sess.date:
                continue
            try:
                d = self.daily(sym, sess.date)
            except Exception as e:  # noqa: BLE001
                log.warning("%s 일봉 조회 실패: %s", sym, e)
                continue
            ref = prev_close(d, sess.date)
            anchor = pos.anchor if pos else ref
            if not anchor:
                continue
            if abnormal_drop(ref, px):
                self._warn_once(f"abn:{sym}", sess.date,
                                f"⚠️ {sym} 전날 종가 {ref:.2f} 대비 {px / ref - 1:.0%} — 액면분할/데이터 오류 의심, "
                                f"매수하지 않음. 토스 앱에서 직접 확인하세요.")
                continue
            sups = find_supports(d, sess.date, self.p.pivot_k, self.p.lookback) if self.p.mode == "support" else []
            sigs = buy_signals(self.p, anchor, px, px, px, pos, sups)
            if not sigs:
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
            budget = min(per_buy * len(sigs), self.cfg.bot_capital - invested, self.cfg.max_order_usd, cash)
            qty = int(budget // px)
            if qty <= 0:
                log.info("%s 매수 신호 있으나 자금 부족", sym)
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
            pos.filled.extend(k for k, _ in sigs)
            pos.last_fill = fill
            why = (f"지지선 {sigs[0][0]:.2f}" if self.p.mode == "support"
                   else "/".join(f"-{self.p.levels[k]:.0%}" for k, _ in sigs))
            self.notifier.send(f"🔺 [{sess.label}] {sym} {got}주 매수 @ {fill:.2f} ({why}, 전날 종가 대비 "
                               f"{fill / anchor - 1:+.1%}, {len(pos.filled)}/{self.p.n_buys}차) "
                               f"평단 {pos.avg:.2f} → 목표 {pos.avg * (1 + self.p.take_profit):.2f}")
            self._save()

    def _sell(self, sym: str, pos: DipPosition, px: float, reason: str, sess: Session | None):
        if sym in self.user_held:
            log.error("%s 는 사용자 보유 종목 — 매도 차단", sym)
            return False
        try:
            r = self.broker.sell_market(sym, pos.qty, extended=sess is None or sess.extended)
        except Exception as e:  # noqa: BLE001
            log.error("%s 매도 실패: %s", sym, e)
            self.notifier.send(f"⚠️ {sym} 매도 실패: {e} — 다음 루프에서 재시도")
            return False
        sold, fill = int(r.get("qty", pos.qty)), float(r.get("price", px))
        pnl = (fill - pos.avg) * sold
        label = sess.label if sess else "수동"
        date = sess.date if sess else datetime.now(ET).date().isoformat()
        self.notifier.send(f"🔻 [{label}] {sym} {sold}주 매도 @ {fill:.2f} ({reason}) "
                           f"평단 {pos.avg:.2f}, 손익 ${pnl:+.2f}, 보유 {held_days(pos.opened, date)}거래일")
        if sold < pos.qty:
            pos.cost -= pos.avg * sold
            pos.qty -= sold
        else:
            del self.positions[sym]
            self.cooldown[sym] = date
        self._save()
        return True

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
