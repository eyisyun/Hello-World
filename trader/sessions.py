"""미국 주식 거래 세션 (데이마켓 / 프리마켓 / 정규장 / 애프터마켓).

토스 장 운영 API 기준 (KST): 데이 09:00~16:50, 프리 17:00~22:30, 정규 22:30~05:00, 애프터 05:00~07:00
(서머타임 해제 기간에는 1시간씩 늦어짐). 하나의 '미국 거래일(date)' 에 4개 세션이 순서대로 있다.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd

ET = "America/New_York"
API_KEYS = {"day": "dayMarket", "pre": "preMarket", "regular": "regularMarket", "after": "afterMarket"}
KOR = {"day": "데이마켓", "pre": "프리마켓", "regular": "정규장", "after": "애프터마켓"}
ORDER = ["day", "pre", "regular", "after"]


@dataclass(frozen=True)
class Session:
    name: str        # day / pre / regular / after
    date: str        # 미국 거래일 YYYY-MM-DD
    start: datetime  # ET, tz-aware
    end: datetime

    @property
    def extended(self) -> bool:
        return self.name != "regular"

    @property
    def key(self) -> str:
        return f"{self.date}:{self.name}"

    @property
    def label(self) -> str:
        return f"{self.date} {KOR.get(self.name, self.name)}"

    @property
    def minutes(self) -> float:
        return (self.end - self.start).total_seconds() / 60

    def contains(self, t: datetime) -> bool:
        return self.start <= t < self.end

    def entry_deadline(self, cutoff_min: float) -> datetime:
        """신규 진입 마감 (짧은 세션은 세션 길이의 1/3 전까지)."""
        return self.end - timedelta(minutes=min(cutoff_min, self.minutes / 3))

    def flatten_time(self, before_min: float) -> datetime:
        return self.end - timedelta(minutes=before_min)


def _ts(s: str) -> datetime:
    return pd.Timestamp(s).tz_convert(ET).to_pydatetime()


def parse_calendar_day(rec: dict | None) -> list[Session]:
    """토스 market-calendar/US 의 today/previousBusinessDay/nextBusinessDay 한 항목 → 세션 목록."""
    if not rec:
        return []
    out = []
    for name in ORDER:
        s = rec.get(API_KEYS[name])
        if s and s.get("startTime") and s.get("endTime"):
            out.append(Session(name, rec["date"], _ts(s["startTime"]), _ts(s["endTime"])))
    return out


def regular_only(day: datetime | str) -> Session:
    """장 운영 정보가 없을 때(모의매매/야후) 쓰는 기본 정규장 09:30~16:00 ET."""
    d = pd.Timestamp(day).date() if isinstance(day, str) else day.date()
    start = pd.Timestamp(f"{d} 09:30", tz=ET).to_pydatetime()
    return Session("regular", str(d), start, start + timedelta(hours=6, minutes=30))


def default_sessions(now: datetime) -> list[Session]:
    return [regular_only(now)] if now.weekday() < 5 else []


def find_current(sessions: list[Session], now: datetime, enabled: set[str]) -> Session | None:
    for s in sessions:
        if s.name in enabled and s.contains(now):
            return s
    return None
