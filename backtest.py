"""백테스트 실행.

  python backtest.py                      # .env 의 SYMBOLS, 야후 5분봉 최근 60일
  python backtest.py --symbols TSLA NVDA --interval 5m
  python backtest.py --csv TSLA=data/tsla_5m.csv
  python backtest.py --source toss --days 40 --sessions day pre regular after
"""
import argparse
from pathlib import Path

import pandas as pd

from trader.backtest import run_backtest
from trader.config import Config
from trader.data import download, load_csv
from trader.risk import RiskManager
from trader.strategy import ORBStrategy


def main():
    cfg = Config()
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", nargs="*", default=cfg.symbols)
    ap.add_argument("--interval", default=cfg.interval)
    ap.add_argument("--period", default=None, help="야후 기간 (5m 최대 60d, 1m 최대 7d)")
    ap.add_argument("--csv", nargs="*", default=[], help="SYMBOL=path.csv")
    ap.add_argument("--source", choices=["yahoo", "toss"], default="yahoo", help="과거 분봉 출처")
    ap.add_argument("--days", type=int, default=20, help="--source toss 일 때 최근 거래일 수")
    ap.add_argument("--sessions", nargs="*", default=sorted(cfg.sessions),
                    help="day pre regular after 중 선택 (토스 데이터만 시간외 지원)")
    ap.add_argument("--cash", type=float, default=cfg.paper_cash)
    ap.add_argument("--refresh", action="store_true", help="저장된 토스 데이터 무시하고 새로 받기")
    ap.add_argument("--or-minutes", type=int, default=cfg.or_minutes)
    ap.add_argument("--rr", type=float, default=cfg.rr)
    a = ap.parse_args()

    data: dict[str, pd.DataFrame] = {}
    sessions = None
    wanted = {x.lower() for x in a.sessions}
    if a.csv:
        for item in a.csv:
            sym, path = item.split("=", 1)
            data[sym.upper()] = load_csv(path)
    elif a.source == "toss":
        from trader.history import load_toss
        data, all_sessions = load_toss(cfg, a.symbols, a.days, a.interval, refresh=a.refresh)
        sessions = [x for x in all_sessions if x.name in wanted]
    else:
        period = a.period or ("7d" if a.interval == "1m" else "60d")
        for s in a.symbols:
            df = download(s, a.interval, period)
            print(f"{s}: {len(df)}개 봉")
            if not df.empty:
                data[s] = df
    if not data:
        print("데이터 없음")
        return

    interval_min = int(a.interval.rstrip("m"))
    params = cfg.strategy_params()
    params.or_minutes, params.rr = a.or_minutes, a.rr
    strat = ORBStrategy(params, interval_minutes=interval_min)
    risk = RiskManager(cfg.risk_per_trade, cfg.max_position_pct, cfg.max_daily_loss,
                       cfg.max_trades_per_day, max_order_usd=float("inf"))  # 백테스트는 금액 상한 없이 비율로만
    if sessions is None and wanted != {"regular"}:
        print("※ 야후/CSV 데이터는 정규장만 백테스트합니다 (시간외는 --source toss)")
    res = run_backtest(data, strat, risk, sessions=sessions, cash=a.cash, commission=cfg.commission_rate,
                       ext_size_mult=cfg.ext_size_mult)

    print("\n===== 백테스트 결과 =====")
    for k, v in res.summary().items():
        print(f"{k:>12}: {v}")
    by = res.by_session()
    if not by.empty:
        print("\n----- 세션별 -----")
        print(by.to_string())
    Path("results").mkdir(exist_ok=True)
    pd.DataFrame([t.__dict__ for t in res.trades]).to_csv("results/trades.csv", index=False, encoding="utf-8-sig")
    print("\n거래 내역: results/trades.csv")


if __name__ == "__main__":
    main()
