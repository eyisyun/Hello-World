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
        self.start_equity = 0.0
        self.trades_today = 0
        self.traded_symbols: set[str] = set()
        self.halted = False
        self._load_state()

    # ---------- 상태 저장(재시작해도 손절/익절가 유지) ----------
    def _save_state(self):
        STATE_FILE.parent.mkdir(exist_ok=True)
        STATE_FILE.write_text(json.dumps({
            "day": self.day, "start_equity": self.start_equity, "trades_today": self.trades_today,
            "traded_symbols": sorted(self.traded_symbols), "halted": self.halted,
            "positions": {k: asdict(v) for k, v in self.positions.items()},
        }, ensure_ascii=False, indent=2))

    def _load_state(self):
        if not STATE_FILE.exists():
            return
        s = json.loads(STATE_FILE.read_text())
        self.day = s.get("day", "")
        self.start_equity = s.get("start_equity", 0.0)
        self.trades_today = s.get("trades_today", 0)
        self.traded_symbols = set(s.get("traded_symbols", []))
        self.halted = s.get("halted", False)
        self.positions = {k: PositionState(**v) for k, v in s.get("positions", {}).items()}

    # ---------- 장 시간 ----------
    @staticmethod
    def market_open(now: datetime) -> bool:
        # 미국 공휴일은 체크하지 않음 → 휴장일엔 시세가 안 들어와 진입이 일어나지 않음
        return now.weekday() < 5 and dtime(9, 30) <= now.time() < dtime(16, 0)

    def _new_day(self, now: datetime):
        today = now.date().isoformat()
        if self.day == today:
            return
        self.day = today
        self.start_equity = self.broker.get_equity()
        self.trades_today = 0
        self.traded_symbols.clear()
        self.halted = False
        self.notifier.send(f"[{today}] 장 시작 — 시작 자산 ${self.start_equity:,.2f}")
        self._save_state()

    # ---------- 주문 ----------
    def _exit(self, sym: str, reason: str, price_hint: float):
        pos = self.positions.get(sym)
        if not pos:
            return
        try:
            res = self.broker.sell_market(sym, pos.qty)
        except Exception as e:  # noqa: BLE001
            log.error("%s 매도 실패: %s", sym, e)
            self.notifier.send(f"⚠️ {sym} 매도 실패: {e} — 직접 확인 필요!")
            return
        px = float(res.get("price", price_hint))
        pnl = (px - pos.entry) * pos.qty
        self.notifier.send(f"🔻 {sym} {pos.qty}주 매도 @ {px:.2f} ({reason}) 손익 ${pnl:+.2f}")
        del self.positions[sym]
        self._save_state()

    def _enter(self, sig):
        px = self.broker.get_price(sig.symbol)
        if px <= sig.stop or px >= sig.target:
            log.info("%s 현재가 %.2f 가 손절/익절 범위 밖 — 진입 포기", sig.symbol, px)
            return
        equity, cash = self.broker.get_equity(), self.broker.get_cash()
        qty = self.risk.position_size(equity, cash, sig.price, sig.stop)
        if qty <= 0:
            log.info("%s 신호 있으나 수량 0 (자금/리스크 한도)", sig.symbol)
            return
        try:
            res = self.broker.buy_market(sig.symbol, qty)
        except Exception as e:  # noqa: BLE001
            log.error("%s 매수 실패: %s", sig.symbol, e)
            return
        fill = float(res.get("price", sig.price))
        self.positions[sig.symbol] = PositionState(sig.symbol, qty, fill, sig.stop, sig.target, sig.stop)
        self.trades_today += 1
        self.traded_symbols.add(sig.symbol)
        self.notifier.send(f"🔺 {sig.symbol} {qty}주 매수 @ {fill:.2f} | 손절 {sig.stop:.2f} "
                           f"익절 {sig.target:.2f} | {sig.reason}")
        self._save_state()

    # ---------- 한 번의 루프 ----------
    def step(self, now: datetime):
        self._new_day(now)

        # 일일 손실 한도
        if not self.halted and self.risk.daily_loss_hit(self.start_equity, self.broker.get_equity()):
            self.halted = True
            self.notifier.send("⛔ 일일 손실 한도 도달 — 전량 청산, 오늘 매매 중지")
            for sym in list(self.positions):
                self._exit(sym, "일일 손실 한도", self.broker.get_price(sym))
            self._save_state()

        # 보유 포지션 관리
        for sym, pos in list(self.positions.items()):
            px = self.broker.get_price(sym)
            self.strategy.update_stop(pos, px)
            ex = self.strategy.check_exit(pos, px, px, now.time())
            if ex:
                self._exit(sym, ex[1], px if math.isnan(ex[0]) else ex[0])

        if self.halted or not self.risk.can_trade_more(self.trades_today):
            return

        # 신규 진입 탐색 (종목당 하루 1회)
        step = timedelta(minutes=self.cfg.interval_minutes)
        for sym in self.cfg.symbols:
            if sym in self.positions or sym in self.traded_symbols:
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
            if not self.market_open(now):
                if self.positions and now.time() >= dtime(16, 0):
                    log.warning("장 마감 후 잔여 포지션 있음: %s", list(self.positions))
                time.sleep(60)
                continue
            try:
                self.step(now)
            except Exception:  # noqa: BLE001
                log.exception("루프 오류")
            time.sleep(self.cfg.poll_seconds)
