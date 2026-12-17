"""토스 과거 분봉 + 장 운영 정보를 받아 디스크에 저장(캐시). 백테스트/최적화 공용."""
from __future__ import annotations

import pickle
import time
from pathlib import Path

import pandas as pd

CACHE_DIR = Path("data/cache")
MAX_AGE_HOURS = 12


def load_toss(cfg, symbols: list[str], days: int, interval: str, refresh: bool = False):
    """반환: (data: {symbol: DataFrame}, sessions: [Session])"""
    from .broker.toss import TossBroker
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tb = None
    data = {}
    for s in symbols:
        f = CACHE_DIR / f"{s}_{interval}_{days}d.pkl"
        if not refresh and f.exists() and time.time() - f.stat().st_mtime < MAX_AGE_HOURS * 3600:
            df = pd.read_pickle(f)
            src = "저장본"
        else:
            tb = tb or TossBroker(cfg)
            print(f"{s}: 토스에서 {days}거래일 분봉 받는 중...", flush=True)
            df = tb.get_history(s, days, interval)
            df.to_pickle(f)
            src = "토스"
        dates = sorted(set(df.index.date))
        rng = f"{dates[0]} ~ {dates[-1]}" if dates else "-"
        print(f"{s}: {len(df)}개 봉 ({len(dates)}일, {rng}) [{src}]")
        if not df.empty:
            data[s] = df

    dates = sorted({d for df in data.values() for d in df.index.date})
    cal_file = CACHE_DIR / "sessions.pkl"
    cache = {}
    if cal_file.exists():
        try:
            cache = pickle.loads(cal_file.read_bytes())
        except Exception:  # noqa: BLE001
            cache = {}
    missing = [str(d) for d in dates if str(d) not in cache or refresh]
    if missing:
        tb = tb or TossBroker(cfg)
        print(f"장 운영 정보 조회 중 ({len(missing)}일)...", flush=True)
        for d in missing:
            cache[d] = tb.us_sessions(day=d)
        cal_file.write_bytes(pickle.dumps(cache))
    found = {}
    for d in dates:
        for sess in cache.get(str(d), []):
            found[sess.key] = sess
    return data, sorted(found.values(), key=lambda x: x.start)


def load_toss_daily(cfg, symbols: list[str], refresh: bool = False) -> dict:
    """정규장 일봉 {symbol: DataFrame(open/high/low/close, 인덱스=date)}"""
    from .broker.toss import TossBroker
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tb, out = None, {}
    for s in symbols:
        f = CACHE_DIR / f"{s}_dailybars.pkl"
        if not refresh and f.exists() and time.time() - f.stat().st_mtime < MAX_AGE_HOURS * 3600:
            out[s] = pd.read_pickle(f)
        else:
            tb = tb or TossBroker(cfg)
            out[s] = tb.get_daily_bars(s)
            out[s].to_pickle(f)
    return out
