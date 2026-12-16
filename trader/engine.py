"""실시간 단타 매매 루프."""
from __future__ import annotations

import json
import logging
import math
import time
from dataclasses import asdict
from datetime import datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .broker.base import Broker
from .config import Config
from .notify import Notifier
from .risk import RiskManager
from .strategy import ORBStrategy, PositionState

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
STATE_FILE = Path("state/engine_state.json")


class Engine:
    def __init__(self, cfg: Config, broker: Broker, data, strategy: ORBStrategy | None = None):
        self.cfg = cfg
        self.broker = broker
        self.data = data  # get_intraday_bars(symbol, interval) 제공 객체
        self.strategy = strategy or ORBStrategy(interval_minutes=cfg.interval_minutes)
        self.risk = RiskManager(cfg.risk_per_trade, cfg.max_position_pct, cfg.max_daily_loss,
                                cfg.max_trades_per_day, cfg.max_order_usd)
        self.notifier = Notifier(cfg.telegram_token, cfg.telegram_chat_id)
        self.positions: dict[str, PositionState] = {}
        self.day: str = ""
        self.realized_today = 0.0
        self.user_held: set[str] = set()
        self.trades_today = 0
        self.traded_symbols: set[str] = set()
        self.halted = False
        self._sessions: dict = {}
        self._base_params = (self.strategy.p.last_entry, self.strategy.p.flatten_at)
        self._load_state()

    # ---------- 상태 저장(재시작해도 손절/익절가 유지) ----------
    def _save_state(self):
        STATE_FILE.parent.mkdir(exist_ok=True)
        STATE_FILE.write_text(json.dumps({
            "day": self.day, "realized_today": self.realized_today, "trades_today": self.trades_today,
            "user_held": sorted(self.user_held),
            "traded_symbols": sorted(self.traded_symbols), "halted": self.halted,
            "positions": {k: asdict(v) for k, v in self.positions.items()},
        }, ensure_ascii=False, indent=2))

    def _load_state(self):
        if not STATE_FILE.exists():
            return
        s = json.loads(STATE_FILE.read_text())
        self.day = s.get("day", "")
        self.realized_today = s.get("realized_today", 0.0)
        self.user_held = set(s.get("user_held", []))
        self.trades_today = s.get("trades_today", 0)
        self.traded_symbols = set(s.get("traded_symbols", []))
        self.halted = s.get("halted", False)
        self.positions = {k: PositionState(**v) for k, v in s.get("positions", {}).items()}

    # ---------- 장 시간 ----------
    def session_for(self, now: datetime) -> tuple[datetime, datetime] | None:
        """오늘 정규장 (시작, 종료). 브로커가 장 운영 정보를 주면(토스) 휴장일·조기폐장 반영."""
        key = now.date().isoformat()
        if key in self._sessions:
            return self._sessions[key]
        sess = None
        if hasattr(self.broker, "regular_session"):
            try:
                sess = self.broker.regular_session(key)
                if sess and sess[0].date() != now.date():
                    sess = None
            except Exception as e:  # noqa: BLE001
                log.warning("장 운영 정보 조회 실패, 기본 시간 사용: %s", e)
                sess = self._default_session(now)
        else:
            sess = self._default_session(now)
        self._sessions[key] = sess
        if sess is None:
            log.info("%s 휴장일", key)
        elif sess[1].time() < dtime(16, 0):
            log.info("%s 조기 폐장: %s 종료", key, sess[1].strftime("%H:%M"))
        return sess

    @staticmethod
    def _default_session(now: datetime):
        if now.weekday() >= 5:
            return None
        d = now.replace(second=0, microsecond=0)
        return d.replace(hour=9, minute=30), d.replace(hour=16, minute=0)

    def market_open(self, now: datetime) -> bool:
        sess = self.session_for(now)
        return bool(sess) and sess[0] <= now < sess[1]

    def _new_day(self, now: datetime):
        today = now.date().isoformat()
        if self.day == today:
            if not getattr(self, "_params_set", False):
                self._apply_session_params(now)
            return
        self.day = today
        self.realized_today = 0.0
        # 사용자가 원래 갖고 있던 종목은 봇이 매매하지 않음 (평단가 섞임 방지)
        try:
            self.user_held = set(self.broker.get_holdings()) - set(self.positions)
        except Exception as e:  # noqa: BLE001
            log.warning("보유종목 조회 실패: %s", e)
        skipped = sorted(self.user_held & set(self.cfg.symbols))
        if skipped:
            log.info("이미 보유 중이라 봇이 매매하지 않는 종목: %s", skipped)
        self.trades_today = 0
        self.traded_symbols.clear()
        self.halted = False
        self._apply_session_params(now)
        self.notifier.send(f"[{today}] 장 시작 — 봇 운용 한도 ${self.cfg.bot_capital:,.0f}")
        self._save_state()

    def _apply_session_params(self, now: datetime):
        """조기 폐장일엔 청산/진입 마감 시각을 앞당김."""
        last_entry, flatten_at = self._base_params
        sess = self.session_for(now)
        if sess:
            end = sess[1]
            flatten_at = min(flatten_at, (end - timedelta(minutes=10)).time())
            last_entry = min(last_entry, (end - timedelta(minutes=60)).time())
        self.strategy.p.last_entry, self.strategy.p.flatten_at = last_entry, flatten_at
        self._params_set = True

    # ---------- 주문 ----------
    def _exit(self, sym: str, reason: str, price_hint: float):
        pos = self.positions.get(sym)
        if not pos:
            return  # 봇이 직접 산 포지션만 판다
        if sym in self.user_held:
            # 이중 안전장치: 사용자가 원래 갖고 있던 종목은 어떤 경우에도 매도하지 않음
            log.error("%s 는 사용자 보유 종목 — 매도 차단", sym)
            del self.positions[sym]
            self._save_state()
            return
        try:
            res = self.broker.sell_market(sym, pos.qty)
        except Exception as e:  # noqa: BLE001
            log.error("%s 매도 실패: %s", sym, e)
            self.notifier.send(f"⚠️ {sym} 매도 실패: {e} — 직접 확인 필요!")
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

    def _enter(self, sig):
        px = self.broker.get_price(sig.symbol)
        if px <= sig.stop or px >= sig.target:
            log.info("%s 현재가 %.2f 가 손절/익절 범위 밖 — 진입 포기", sig.symbol, px)
            return
        # 계좌 전체가 아니라 BOT_CAPITAL 기준으로 수량 계산
        capital = self.cfg.bot_capital + self.realized_today
        invested = sum(p.qty * p.entry for p in self.positions.values())
        cash = min(self.broker.get_cash(), capital - invested)
        qty = self.risk.position_size(capital, cash, sig.price, sig.stop)
        if qty <= 0:
            log.info("%s 신호 있으나 수량 0 (자금/리스크 한도)", sig.symbol)
            return
        try:
            res = self.broker.buy_market(sig.symbol, qty)
        except Exception as e:  # noqa: BLE001
            log.error("%s 매수 실패: %s", sig.symbol, e)
            return
        fill = float(res.get("price", sig.price))
        qty = int(res.get("qty", qty))
        if qty <= 0:
            log.warning("%s 매수 미체결", sig.symbol)
            self.traded_symbols.add(sig.symbol)
            return
        self.positions[sig.symbol] = PositionState(sig.symbol, qty, fill, sig.stop, sig.target, sig.stop)
        self.trades_today += 1
        self.traded_symbols.add(sig.symbol)
        self.notifier.send(f"🔺 {sig.symbol} {qty}주 매수 @ {fill:.2f} | 손절 {sig.stop:.2f} "
                           f"익절 {sig.target:.2f} | {sig.reason}")
        self._save_state()

    # ---------- 한 번의 루프 ----------
    def step(self, now: datetime):
        self._new_day(now)

        # 보유 포지션 관리 + 봇 손익 계산
        unrealized = 0.0
        for sym, pos in list(self.positions.items()):
            px = self.broker.get_price(sym)
            unrealized += (px - pos.entry) * pos.qty
            self.strategy.update_stop(pos, px)
            ex = self.strategy.check_exit(pos, px, px, now.time())
            if ex:
                self._exit(sym, ex[1], px if math.isnan(ex[0]) else ex[0])

        # 일일 손실 한도 (봇 자신의 손익만, 계좌의 다른 주식 등락은 무시)
        pnl_today = self.realized_today + unrealized
        if not self.halted and pnl_today <= -self.cfg.bot_capital * self.cfg.max_daily_loss:
            self.halted = True
            self.notifier.send(f"⛔ 일일 손실 한도 도달 (${pnl_today:+.2f}) — 전량 청산, 오늘 매매 중지")
            for sym in list(self.positions):
                self._exit(sym, "일일 손실 한도", self.broker.get_price(sym))
            self._save_state()

        if self.halted or not self.risk.can_trade_more(self.trades_today):
            return

        # 신규 진입 탐색 (종목당 하루 1회)
        step = timedelta(minutes=self.cfg.interval_minutes)
        for sym in self.cfg.symbols:
            if sym in self.positions or sym in self.traded_symbols or sym in self.user_held:
                continue
            try:
                bars = self.data.get_intraday_bars(sym, self.cfg.interval)
            except Exception as e:  # noqa: BLE001
                log.warning("%s 분봉 조회 실패: %s", sym, e)
                continue
            if bars is None or bars.empty or bars.index[-1].date() != now.date():
                continue
            # 아직 진행 중인 봉은 제외
            bars = bars[bars.index + step <= now]
            if len(bars) < 2:
                continue
            sig = self.strategy.check_entry(sym, bars)
            if sig:
                self._enter(sig)
                if not self.risk.can_trade_more(self.trades_today):
                    break

    def run(self):
        mode = f"{self.cfg.broker}{' LIVE' if self.cfg.live_trading else ''}"
        self.notifier.send(f"자동매매 시작 ({mode}) 종목: {', '.join(self.cfg.symbols)}")
        while True:
            now = datetime.now(ET)
            try:
                is_open = self.market_open(now)
            except Exception:  # noqa: BLE001
                log.exception("장 운영 정보 오류")
                is_open = False
            if not is_open:
                if self.positions and now.time() >= dtime(16, 0):
                    log.warning("장 마감 후 잔여 포지션 있음(직접 확인 필요): %s", list(self.positions))
                time.sleep(60)
                continue
            try:
                self.step(now)
            except Exception:  # noqa: BLE001
                log.exception("루프 오류")
            time.sleep(self.cfg.poll_seconds)
