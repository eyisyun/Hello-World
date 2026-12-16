"""실시간 단타 매매 루프 (데이/프리/정규/애프터 세션 지원)."""
from __future__ import annotations

import json
import logging
import math
import time
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .broker.base import Broker
from .config import Config
from .notify import Notifier
from .risk import RiskManager
from .sessions import Session, find_current
from .strategy import ORBStrategy, PositionState

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
STATE_FILE = Path("state/engine_state.json")


class Engine:
    def __init__(self, cfg: Config, broker: Broker, data, strategy: ORBStrategy | None = None):
        self.cfg = cfg
        self.broker = broker
        self.data = data  # get_intraday_bars(symbol, interval, since) 제공 객체
        self.strategy = strategy or ORBStrategy(cfg.strategy_params(), interval_minutes=cfg.interval_minutes)
        self.risk = RiskManager(cfg.risk_per_trade, cfg.max_position_pct, cfg.max_daily_loss,
                                cfg.max_trades_per_day, cfg.max_order_usd)
        self.notifier = Notifier(cfg.telegram_token, cfg.telegram_chat_id)
        self.positions: dict[str, PositionState] = {}
        self.day = ""            # 미국 거래일 (손실한도·거래횟수 기준)
        self.session_key = ""    # 현재 세션 (종목당 1회 진입 기준)
        self.realized_today = 0.0
        self.trades_today = 0
        self.traded_symbols: set[str] = set()
        self.user_held: set[str] = set()
        self.halted = False
        self._sessions: list[Session] = []
        self._sessions_at = 0.0
        self._load_state()

    # ---------- 상태 저장(재시작해도 손절/익절가 유지) ----------
    def _save_state(self):
        STATE_FILE.parent.mkdir(exist_ok=True)
        STATE_FILE.write_text(json.dumps({
            "day": self.day, "session_key": self.session_key, "realized_today": self.realized_today,
            "trades_today": self.trades_today, "traded_symbols": sorted(self.traded_symbols),
            "user_held": sorted(self.user_held), "halted": self.halted,
            "positions": {k: asdict(v) for k, v in self.positions.items()},
        }, ensure_ascii=False, indent=2))

    def _load_state(self):
        if not STATE_FILE.exists():
            return
        s = json.loads(STATE_FILE.read_text())
        self.day = s.get("day", "")
        self.session_key = s.get("session_key", "")
        self.realized_today = s.get("realized_today", 0.0)
        self.trades_today = s.get("trades_today", 0)
        self.traded_symbols = set(s.get("traded_symbols", []))
        self.user_held = set(s.get("user_held", []))
        self.halted = s.get("halted", False)
        self.positions = {k: PositionState(**v) for k, v in s.get("positions", {}).items()}

    # ---------- 세션 ----------
    def sessions(self, now: datetime) -> list[Session]:
        if not self._sessions or time.time() - self._sessions_at > 600 or now >= self._sessions[-1].end:
            try:
                self._sessions = self.broker.us_sessions(now)
            except Exception as e:  # noqa: BLE001
                log.warning("장 운영 정보 조회 실패: %s", e)
                if not self._sessions:
                    from .sessions import default_sessions
                    self._sessions = default_sessions(now)
            self._sessions_at = time.time()
        return self._sessions

    def current_session(self, now: datetime) -> Session | None:
        return find_current(self.sessions(now), now, self.cfg.sessions)

    def _roll(self, sess: Session):
        """거래일/세션이 바뀌면 카운터 초기화."""
        if self.day != sess.date:
            self.day = sess.date
            self.realized_today = 0.0
            self.trades_today = 0
            self.halted = False
            # 사용자가 원래 갖고 있던 종목은 봇이 매매하지 않음 (평단가 섞임 방지)
            try:
                self.user_held = set(self.broker.get_holdings()) - set(self.positions)
            except Exception as e:  # noqa: BLE001
                log.warning("보유종목 조회 실패: %s", e)
            skipped = sorted(self.user_held & set(self.cfg.symbols))
            if skipped:
                log.info("이미 보유 중이라 봇이 매매하지 않는 종목: %s", skipped)
        if self.session_key != sess.key:
            self.session_key = sess.key
            self.traded_symbols.clear()
            self.notifier.send(f"[{sess.label}] 시작 {sess.start:%H:%M}~{sess.end:%H:%M} ET "
                               f"— 봇 운용 한도 ${self.cfg.bot_capital:,.0f}")
        self._save_state()

    # ---------- 주문 ----------
    def _exit(self, sym: str, reason: str, price_hint: float, sess: Session | None):
        pos = self.positions.get(sym)
        if not pos:
            return  # 봇이 직접 산 포지션만 판다
        if sym in self.user_held:
            # 이중 안전장치: 사용자가 원래 갖고 있던 종목은 어떤 경우에도 매도하지 않음
            log.error("%s 는 사용자 보유 종목 — 매도 차단", sym)
            del self.positions[sym]
            self._save_state()
            return
        extended = sess is None or sess.extended
        try:
            res = self.broker.sell_market(sym, pos.qty, extended=extended)
        except Exception as e:  # noqa: BLE001
            log.error("%s 매도 실패: %s", sym, e)
            self.notifier.send(f"⚠️ {sym} 매도 실패: {e} — 다음 루프에서 재시도")
            return
        px = float(res.get("price", price_hint))
        sold = int(res.get("qty", pos.qty))
        pnl = (px - pos.entry) * sold
        self.realized_today += pnl
        self.notifier.send(f"🔻 {sym} {sold}주 매도 @ {px:.2f} ({reason}) 손익 ${pnl:+.2f}")
        if sold < pos.qty:
            pos.qty -= sold
            self.notifier.send(f"⚠️ {sym} 일부만 체결 — 잔여 {pos.qty}주는 다음 루프에서 재시도")
        else:
            del self.positions[sym]
        self._save_state()

    def _enter(self, sig, sess: Session):
        px = self.broker.get_price(sig.symbol)
        if px <= sig.stop or px >= sig.target:
            log.info("%s 현재가 %.2f 가 손절/익절 범위 밖 — 진입 포기", sig.symbol, px)
            return
        if sess.extended:
            spread = self.broker.get_spread_pct(sig.symbol)
            if spread is None or spread > self.cfg.max_spread_pct:
                log.info("%s 호가 차이 %s — 시간외라 진입 포기", sig.symbol,
                         "없음" if spread is None else f"{spread:.2%}")
                self.traded_symbols.add(sig.symbol)
                return
        # 계좌 전체가 아니라 BOT_CAPITAL 기준으로 수량 계산 (시간외는 축소)
        capital = self.cfg.bot_capital + self.realized_today
        invested = sum(p.qty * p.entry for p in self.positions.values())
        cash = min(self.broker.get_cash(), capital - invested)
        qty = self.risk.position_size(capital, cash, sig.price, sig.stop)
        if sess.extended:
            qty = int(qty * self.cfg.ext_size_mult)
        if qty <= 0:
            log.info("%s 신호 있으나 수량 0 (자금/리스크 한도)", sig.symbol)
            return
        self.traded_symbols.add(sig.symbol)
        try:
            res = self.broker.buy_market(sig.symbol, qty, extended=sess.extended)
        except Exception as e:  # noqa: BLE001
            log.error("%s 매수 실패: %s", sig.symbol, e)
            self._save_state()
            return
        fill = float(res.get("price", sig.price))
        qty = int(res.get("qty", qty))
        if qty <= 0:
            log.warning("%s 매수 미체결", sig.symbol)
            self._save_state()
            return
        self.positions[sig.symbol] = PositionState(sig.symbol, qty, fill, sig.stop, sig.target,
                                                   sig.stop, sess.key)
        self.trades_today += 1
        self.notifier.send(f"🔺 [{sess.label}] {sig.symbol} {qty}주 매수 @ {fill:.2f} | 손절 {sig.stop:.2f} "
                           f"익절 {sig.target:.2f} | {sig.reason}")
        self._save_state()

    # ---------- 한 번의 루프 ----------
    def step(self, now: datetime):
        sess = self.current_session(now)

        # 보유 포지션 관리 (세션 밖이어도 남은 포지션은 정리 시도)
        unrealized = 0.0
        for sym, pos in list(self.positions.items()):
            try:
                px = self.broker.get_price(sym)
            except Exception as e:  # noqa: BLE001
                log.warning("%s 현재가 조회 실패: %s", sym, e)
                continue
            unrealized += (px - pos.entry) * pos.qty
            self.strategy.update_stop(pos, px)
            ex = self.strategy.check_exit(pos, px, px, now, sess)
            if ex:
                self._exit(sym, ex[1], px if math.isnan(ex[0]) else ex[0], sess)

        if sess is None:
            return
        self._roll(sess)

        # 일일 손실 한도 (봇 자신의 손익만, 계좌의 다른 주식 등락은 무시)
        pnl_today = self.realized_today + unrealized
        if not self.halted and pnl_today <= -self.cfg.bot_capital * self.cfg.max_daily_loss:
            self.halted = True
            self.notifier.send(f"⛔ 일일 손실 한도 도달 (${pnl_today:+.2f}) — 전량 청산, 오늘 매매 중지")
            for sym in list(self.positions):
                self._exit(sym, "일일 손실 한도", self.broker.get_price(sym), sess)
            self._save_state()

        if self.halted or not self.risk.can_trade_more(self.trades_today):
            return
        if now >= sess.entry_deadline(self.strategy.p.entry_cutoff_min):
            return

        # 신규 진입 탐색 (세션당 종목별 1회)
        step = timedelta(minutes=self.cfg.interval_minutes)
        for sym in self.cfg.symbols:
            if sym in self.positions or sym in self.traded_symbols or sym in self.user_held:
                continue
            try:
                bars = self.data.get_intraday_bars(sym, self.cfg.interval, since=sess.start)
            except Exception as e:  # noqa: BLE001
                log.warning("%s 분봉 조회 실패: %s", sym, e)
                continue
            if bars is None or bars.empty:
                continue
            # 이 세션의 '완성된' 봉만
            bars = bars[(bars.index >= sess.start) & (bars.index + step <= now)]
            sig = self.strategy.check_entry(sym, bars, sess)
            if sig:
                self._enter(sig, sess)
                if not self.risk.can_trade_more(self.trades_today):
                    break

    def run(self):
        mode = f"{self.cfg.broker}{' LIVE' if self.cfg.live_trading else ' (주문 미전송)'}"
        self.notifier.send(f"자동매매 시작 ({mode}) 종목: {', '.join(self.cfg.symbols)} "
                           f"세션: {', '.join(sorted(self.cfg.sessions))}")
        while True:
            now = datetime.now(ET)
            try:
                self.step(now)
                active = self.current_session(now) is not None
            except Exception:  # noqa: BLE001
                log.exception("루프 오류")
                active = True
            time.sleep(self.cfg.poll_seconds if active or self.positions else 30)
