"""환경변수(.env)에서 설정을 읽는다."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


def _f(name: str, default: float) -> float:
    return float(os.getenv(name, default))


def _i(name: str, default: int) -> int:
    return int(os.getenv(name, default))


def _b(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "y")


@dataclass
class Config:
    broker: str = field(default_factory=lambda: os.getenv("BROKER", "paper"))
    live_trading: bool = field(default_factory=lambda: _b("LIVE_TRADING", False))
    symbols: list[str] = field(
        default_factory=lambda: [s.strip().upper() for s in os.getenv("SYMBOLS", "TSLA,NVDA,AMD").split(",") if s.strip()]
    )
    interval: str = field(default_factory=lambda: os.getenv("INTERVAL", "5m"))
    data_source: str = field(default_factory=lambda: os.getenv("DATA_SOURCE", "auto"))
    poll_seconds: int = field(default_factory=lambda: _i("POLL_SECONDS", 15))

    # 매매할 세션: day(데이마켓), pre(프리마켓), regular(정규장), after(애프터마켓)
    sessions: set[str] = field(default_factory=lambda: {
        x.strip().lower() for x in os.getenv("SESSIONS", "day,pre,regular,after").split(",") if x.strip()})
    # 시간외 세션 안전장치
    max_spread_pct: float = field(default_factory=lambda: _f("MAX_SPREAD_PCT", 0.003))
    ext_size_mult: float = field(default_factory=lambda: _f("EXT_SIZE_MULT", 0.5))
    ext_limit_buffer: float = field(default_factory=lambda: _f("EXT_LIMIT_BUFFER", 0.002))

    risk_per_trade: float = field(default_factory=lambda: _f("RISK_PER_TRADE", 0.005))
    max_position_pct: float = field(default_factory=lambda: _f("MAX_POSITION_PCT", 0.20))
    max_daily_loss: float = field(default_factory=lambda: _f("MAX_DAILY_LOSS", 0.02))
    max_trades_per_day: int = field(default_factory=lambda: _i("MAX_TRADES_PER_DAY", 6))
    max_order_usd: float = field(default_factory=lambda: _f("MAX_ORDER_USD", 500))
    commission_rate: float = field(default_factory=lambda: _f("COMMISSION_RATE", 0.001))

    # 봇이 쓸 수 있는 최대 금액(USD). 계좌의 다른 돈/보유주식은 건드리지 않음
    bot_capital: float = field(default_factory=lambda: _f("BOT_CAPITAL", 1000))

    paper_cash: float = field(default_factory=lambda: _f("PAPER_CASH", 10000))

    toss_base_url: str = field(default_factory=lambda: os.getenv("TOSS_BASE_URL", ""))
    toss_client_id: str = field(default_factory=lambda: os.getenv("TOSS_CLIENT_ID", ""))
    toss_client_secret: str = field(default_factory=lambda: os.getenv("TOSS_CLIENT_SECRET", ""))
    toss_account_no: str = field(default_factory=lambda: os.getenv("TOSS_ACCOUNT_NO", ""))

    telegram_token: str = field(default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN", ""))
    telegram_chat_id: str = field(default_factory=lambda: os.getenv("TELEGRAM_CHAT_ID", ""))

    @property
    def interval_minutes(self) -> int:
        return int(self.interval.rstrip("m"))
