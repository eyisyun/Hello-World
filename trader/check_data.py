"""토스 데이터 점검: 액면분할/데이터 불일치 찾기.  python -m trader.check_data SOXL SOXS

- 하루 종가 변동이 ±35% 넘는 날 (분할 의심)
- 분봉의 정규장 마지막 가격과 일봉 종가가 3% 넘게 다른 날 (분봉 미보정 의심)
"""
import sys

import pandas as pd

from .config import Config
from .history import load_toss, load_toss_daily


def main():
    syms = [s.upper() for s in sys.argv[1:]] or Config().symbols
    cfg = Config()
    data, sessions = load_toss(cfg, syms, 60, "1m")
    daily = load_toss_daily(cfg, syms, refresh=True)
    reg = {s.date: s for s in sessions if s.name == "regular"}
    for sym in syms:
        print(f"\n===== {sym} =====")
        d = daily[sym]["close"]
        chg = d.pct_change()
        big = chg[chg.abs() > 0.35]
        print("일봉 최근 종가:", ", ".join(f"{i}: {v:.2f}" for i, v in d.tail(3).items()))
        if big.empty:
            print("✅ 하루 ±35% 넘는 종가 변동 없음")
        for day, c in big.items():
            print(f"⚠️ {day}: 종가 {c:+.0%} 변동 (액면분할 의심)")
        df = data.get(sym)
        bad = []
        for day, close in d.items():
            sess = reg.get(str(day))
            if df is None or sess is None:
                continue
            m = df[(df.index >= sess.start) & (df.index < sess.end)]
            if m.empty:
                continue
            ratio = float(m["close"].iloc[-1]) / close
            if abs(ratio - 1) > 0.03:
                bad.append((day, float(m["close"].iloc[-1]), close, ratio))
        if not bad:
            print("✅ 분봉과 일봉 종가 일치")
        else:
            print(f"⚠️ 분봉과 일봉 종가가 다른 날 {len(bad)}일 (분봉이 분할 반영 안 됐을 가능성):")
            for day, mc, dc, r in bad[:10]:
                print(f"   {day}: 분봉 {mc:.2f} / 일봉 {dc:.2f} (x{r:.2f})")


if __name__ == "__main__":
    main()
