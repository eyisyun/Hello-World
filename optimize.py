"""전략 설정 자동 시험 (워크포워드 검증).

여러 설정 조합을 과거 데이터로 돌려보고, 진짜로 통하는 설정이 있는지 확인한다.
  1) 기간을 앞 2/3(학습)과 뒤 1/3(검증)으로 나눈다
  2) 학습 기간에서 성적 좋은 설정을 고른다
  3) 그 설정이 '한 번도 안 본' 검증 기간에서도 이기는지 확인한다  ← 이게 진짜 실력

  python optimize.py                                  # .env 의 SYMBOLS, 정규장, 최근 40거래일
  python optimize.py --sessions regular pre           # 세션 지정
  python optimize.py --symbols NVDA AMD PLTR --days 40
  python optimize.py --strategy dip --symbols SOXL SOXS --sessions day pre regular after
"""
from __future__ import annotations

import argparse
import itertools
import os
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import pandas as pd

from trader.backtest import run_backtest
from trader.config import Config
from trader.risk import RiskManager
from trader.strategy import ORBStrategy, StrategyParams

GRID = {
    "or_minutes": [5, 15, 30],
    "rr": [1.0, 1.5, 2.0, 3.0],
    "min_or_pct": [0.003, 0.006, 0.01],
    "vol_mult": [1.0, 1.5],
    "breakeven_at_r": [1.0, 99.0],   # 99 = 본전 이동 끔
}
MIN_TRAIN_TRADES = 15
MIN_TEST_TRADES = 8

DIP_GRID = {   # pct 모드
    "levels": [(0.05, 0.10, 0.15), (0.08, 0.13, 0.18), (0.10, 0.15, 0.20)],
    "take_profit": [0.03, 0.04, 0.05, 0.06, 0.07, 0.08],
    "stop_loss": [0.0, 0.10, 0.20],
    "max_hold_days": [0, 5],
}
SUPPORT_GRID = {   # support 모드
    "pivot_k": [2, 3, 5],
    "support_tol": [0.01, 0.02],
    "take_profit": [0.03, 0.04, 0.05, 0.06, 0.07, 0.08],
    "break_stop": [False, True],
}

_G: dict = {}


def _init(data, train, test, cfg_vals):
    _G.update(data=data, train=train, test=test, cfg=cfg_vals)


def _stats(res) -> dict:
    pnls = [t.pnl for t in res.trades]
    wins = sum(p for p in pnls if p > 0)
    losses = -sum(p for p in pnls if p <= 0)
    return {"n": len(pnls), "pnl": round(sum(pnls), 2),
            "win": (sum(p > 0 for p in pnls) / len(pnls)) if pnls else 0.0,
            "pf": round(wins / losses, 2) if losses > 0 else (99.0 if wins > 0 else 0.0)}


def _run(params: StrategyParams, sessions) -> tuple[dict, object]:
    c = _G["cfg"]
    risk = RiskManager(c["risk"], c["max_pos"], c["max_daily_loss"], c["max_trades"], float("inf"))
    strat = ORBStrategy(params, interval_minutes=c["interval_min"])
    res = run_backtest(_G["data"], strat, risk, sessions=sessions, cash=c["cash"],
                       commission=c["commission"], ext_size_mult=c["ext_mult"])
    return _stats(res), res


def _job(params: StrategyParams) -> tuple[StrategyParams, dict]:
    return params, _run(params, _G["train"])[0]


def _dip_run(params, sessions):
    from trader.dip import run_dip_backtest
    c = _G["cfg"]
    res = run_dip_backtest(_G["data"], _G["daily"], sessions, params, capital=c["capital"], commission=c["commission"])
    pnls = [t.pnl for t in res.trades]
    unreal = sum(u for _, u in res.open_positions)
    eq = res.equity
    total = float(eq.iloc[-1] - c["capital"]) if eq is not None and len(eq) else 0.0
    mdd = float(((eq - eq.cummax()) / eq.cummax()).min()) if eq is not None and len(eq) else 0.0
    return {"n": len(pnls), "win": (sum(x > 0 for x in pnls) / len(pnls)) if pnls else 0.0,
            "real": round(sum(pnls), 2), "open": len(res.open_positions), "unreal": round(unreal, 2),
            "total": round(total, 2), "mdd": mdd}


def _dip_job(params):
    return params, _dip_run(params, _G["train"])


def dfmt(s: dict) -> str:
    return (f"{s['n']:>3}회 승률 {s['win']:>4.0%} 총손익 ${s['total']:>8.2f} "
            f"(미청산 {s['open']}) MDD {s['mdd']:>6.1%}")


def dip_optimize(a, cfg):
    from trader.history import load_toss, load_toss_daily
    data, all_sessions = load_toss(cfg, a.symbols, a.days, "1m", refresh=a.refresh)
    daily = load_toss_daily(cfg, a.symbols, refresh=a.refresh)
    wanted = {x.lower() for x in a.sessions}
    sessions = [s for s in all_sessions if s.name in wanted]
    dates = sorted({s.date for s in sessions})
    if len(dates) < 9:
        print(f"거래일이 {len(dates)}일뿐이라 검증이 어렵습니다. --days 를 늘려보세요.")
        return
    cut = dates[int(len(dates) * 2 / 3)]
    train = [s for s in sessions if s.date < cut]
    test = [s for s in sessions if s.date >= cut]
    print(f"\n학습 기간: {dates[0]} ~ {train[-1].date} / 검증 기간: {cut} ~ {dates[-1]}")
    print(f"세션: {', '.join(sorted(wanted))} / 종목: {', '.join(data)} / 운용 한도 ${cfg.bot_capital:,.0f}")
    from dataclasses import replace as _rep
    base0 = cfg.dip_params()
    grid = SUPPORT_GRID if base0.mode == "support" else DIP_GRID
    combos = [_rep(base0, **dict(zip(grid, vals))) for vals in itertools.product(*grid.values())]
    cfg_vals = dict(capital=cfg.bot_capital, commission=cfg.commission_rate)
    workers = max(1, (os.cpu_count() or 2) - 1)
    print(f"\n설정 {len(combos)}개 시험 중 (CPU {workers}개, 몇 분 걸려요)...", flush=True)
    t0, results = time.time(), []
    with ProcessPoolExecutor(workers, initializer=_dip_init, initargs=(data, daily, train, test, cfg_vals)) as ex:
        for i, r in enumerate(ex.map(_dip_job, combos, chunksize=2), 1):
            results.append(r)
            if i % 12 == 0 or i == len(combos):
                print(f"  {i}/{len(combos)} 완료 ({time.time() - t0:.0f}초)", flush=True)
    _dip_init(data, daily, train, test, cfg_vals)
    base = cfg.dip_params()

    ranked = sorted(results, key=lambda r: (r[1]["total"], -abs(r[1]["mdd"])), reverse=True)[:a.top]
    print(f"\n===== 학습 기간 상위 {len(ranked)}개 → 검증 기간 성적 (총손익 = 실현 + 미청산 평가) =====")
    rows = []
    for i, (p, tr) in enumerate(ranked, 1):
        te = _dip_run(p, test)
        print(f"{i:>2} {p.label()}\n     학습 {dfmt(tr)}\n     검증 {dfmt(te)}")
        rows.append((p, tr, te))
    print(f"\n현재 설정: {base.label()}\n     학습 {dfmt(_dip_run(base, train))}\n     검증 {dfmt(_dip_run(base, test))}")

    Path("results").mkdir(exist_ok=True)
    pd.DataFrame([{"설정": p.label(), **{f"학습_{k}": v for k, v in tr.items()}, **{f"검증_{k}": v for k, v in te.items()}}
                  for p, tr, te in rows]).to_csv("results/optimize_dip.csv", index=False, encoding="utf-8-sig")

    passed = [(p, tr, te) for p, tr, te in rows if tr["total"] > 0 and te["total"] > 0 and tr["n"] >= 3 and te["n"] >= 2]
    print("\n===== 판정 =====")
    if not passed and all(te["n"] == 0 and te["open"] == 0 for _, _, te in rows):
        print("➖ 검증 기간에 매수 조건(구간 안 지지선)이 한 번도 안 맞았어요. 판단할 거래가 없어요.")
        print("   → --days 를 늘려 더 긴 기간으로 다시 시험하세요 (예: --days 120).")
    elif not passed:
        print("❌ 학습·검증 기간 모두에서 번 설정이 없어요. 이 규칙은 이 기간에 통하지 않았어요.")
    else:
        p, tr, te = max(passed, key=lambda x: x[2]["total"])
        print(f"✅ 후보 {len(passed)}개. 검증 성적이 가장 좋은 설정: {p.label()}")
        if p.mode == "support":
            print(f"   .env 에 넣을 값:\n   PIVOT_DAYS={p.pivot_k}\n   SUPPORT_TOL={p.support_tol * 100:g}\n"
                  f"   TAKE_PROFIT={p.take_profit * 100:g}\n   BREAK_STOP={'true' if p.break_stop else 'false'}")
        else:
            print(f"   .env 에 넣을 값:\n   DIP_LEVELS={','.join(f'{x * 100:g}' for x in p.levels)}\n"
                  f"   TAKE_PROFIT={p.take_profit * 100:g}\n   STOP_LOSS={p.stop_loss * 100:g}\n   MAX_HOLD_DAYS={p.max_hold_days}")
        if te["n"] + tr["n"] < 20:
            print(f"   ⚠️ 거래가 {tr['n'] + te['n']}번뿐이라 '우연히 맞았을' 가능성이 커요 (랜덤 데이터로도 이 정도는 통과해요).")
            print("      --days 를 늘려 더 긴 기간으로 다시 확인하세요 (예: --days 120).")
    print("\n전체 결과: results/optimize_dip.csv")


def _dip_init(data, daily, train, test, cfg_vals):
    _G.update(data=data, daily=daily, train=train, test=test, cfg=cfg_vals)


def fmt(s: dict) -> str:
    return f"{s['n']:>4}회 승률 {s['win']:>4.0%} PF {s['pf']:>5.2f} 손익 ${s['pnl']:>8.2f}"


def main():
    cfg = Config()
    ap = argparse.ArgumentParser(description="전략 설정 자동 시험")
    ap.add_argument("--symbols", nargs="*", default=cfg.symbols)
    ap.add_argument("--days", type=int, default=40)
    ap.add_argument("--interval", default=cfg.interval)
    ap.add_argument("--sessions", nargs="*", default=["regular"], help="day pre regular after")
    ap.add_argument("--refresh", action="store_true", help="저장된 토스 데이터 무시하고 새로 받기")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--strategy", choices=["dip", "orb"], default=cfg.strategy)
    a = ap.parse_args()
    if a.strategy == "dip":
        if a.sessions == ["regular"] and "--sessions" not in __import__("sys").argv:
            a.sessions = sorted(cfg.sessions)
        return dip_optimize(a, cfg)

    from trader.history import load_toss
    data, all_sessions = load_toss(cfg, a.symbols, a.days, a.interval, refresh=a.refresh)
    if not data:
        print("데이터 없음")
        return
    wanted = {x.lower() for x in a.sessions}
    sessions = [s for s in all_sessions if s.name in wanted]
    dates = sorted({s.date for s in sessions})
    if len(dates) < 9:
        print(f"거래일이 {len(dates)}일뿐이라 검증이 어렵습니다. --days 를 늘려보세요.")
        return
    cut = dates[int(len(dates) * 2 / 3)]
    train = [s for s in sessions if s.date < cut]
    test = [s for s in sessions if s.date >= cut]
    print(f"\n학습 기간: {dates[0]} ~ {train[-1].date} ({len({s.date for s in train})}일)")
    print(f"검증 기간: {cut} ~ {dates[-1]} ({len({s.date for s in test})}일)")
    print(f"세션: {', '.join(sorted(wanted))} / 종목: {', '.join(data)}")

    base = cfg.strategy_params()
    combos = [replace(base, **dict(zip(GRID, vals))) for vals in itertools.product(*GRID.values())]
    cfg_vals = dict(risk=cfg.risk_per_trade, max_pos=cfg.max_position_pct, max_daily_loss=cfg.max_daily_loss,
                    max_trades=cfg.max_trades_per_day, interval_min=int(a.interval.rstrip("m")),
                    cash=cfg.paper_cash, commission=cfg.commission_rate, ext_mult=cfg.ext_size_mult)
    workers = max(1, (os.cpu_count() or 2) - 1)
    print(f"\n설정 {len(combos)}개 시험 중 (CPU {workers}개 사용, 몇 분 걸려요)...", flush=True)
    t0 = time.time()
    results = []
    with ProcessPoolExecutor(workers, initializer=_init, initargs=(data, train, test, cfg_vals)) as ex:
        for i, r in enumerate(ex.map(_job, combos, chunksize=4), 1):
            results.append(r)
            if i % 24 == 0 or i == len(combos):
                print(f"  {i}/{len(combos)} 완료 ({time.time() - t0:.0f}초)", flush=True)

    _init(data, train, test, cfg_vals)
    base_train = _run(base, train)[0]
    base_test = _run(base, test)[0]

    # 학습 기간 순위: 거래 수가 충분한 것 중 PF → 손익 순
    ranked = sorted([r for r in results if r[1]["n"] >= MIN_TRAIN_TRADES],
                    key=lambda r: (r[1]["pf"], r[1]["pnl"]), reverse=True)[:a.top]
    rows = []
    print(f"\n===== 학습 기간 상위 {len(ranked)}개 → 검증 기간 성적 =====")
    print(f"{'#':>2} {'범위':>4} {'손익비':>5} {'최소폭':>6} {'거래량':>5} {'본전':>4} | {'학습':^38} | {'검증':^38}")
    for i, (p, tr) in enumerate(ranked, 1):
        te = _run(p, test)[0]
        be = "끔" if p.breakeven_at_r > 50 else f"{p.breakeven_at_r:g}R"
        print(f"{i:>2} {p.or_minutes:>3}분 {p.rr:>5.1f} {p.min_or_pct:>6.1%} {p.vol_mult:>5.1f} {be:>4} | {fmt(tr)} | {fmt(te)}")
        rows.append({"or_minutes": p.or_minutes, "rr": p.rr, "min_or_pct": p.min_or_pct, "vol_mult": p.vol_mult,
                     "breakeven_at_r": p.breakeven_at_r, **{f"train_{k}": v for k, v in tr.items()},
                     **{f"test_{k}": v for k, v in te.items()}, "_p": p, "_te": te})
    print(f"\n현재 설정(.env)            | {fmt(base_train)} | {fmt(base_test)}")

    Path("results").mkdir(exist_ok=True)
    pd.DataFrame([{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]).to_csv(
        "results/optimize.csv", index=False, encoding="utf-8-sig")

    # 판정: 학습과 검증 모두에서 이긴 설정
    passed = [r for r in rows if r["train_pf"] >= 1.2 and r["_te"]["pf"] >= 1.2 and r["_te"]["n"] >= MIN_TEST_TRADES]
    print("\n===== 판정 =====")
    if not passed:
        print("❌ 학습·검증 기간 모두에서 이긴 설정이 없어요.")
        print("   → 이 전략은 이 종목/세션에서 통하지 않는다고 보는 게 맞아요. 실거래 금지, 다른 전략/종목 시험 권장.")
    else:
        best = max(passed, key=lambda r: (r["_te"]["pf"], r["_te"]["pnl"]))
        p = best["_p"]
        print(f"✅ 후보 {len(passed)}개. 검증 성적이 가장 좋은 설정:")
        print(f"   OR_MINUTES={p.or_minutes}\n   RR={p.rr}\n   MIN_OR_PCT={p.min_or_pct}\n"
              f"   VOL_MULT={p.vol_mult}\n   BREAKEVEN_AT_R={p.breakeven_at_r:g}")
        print("   ⚠️ 과거 성적일 뿐이에요. .env 에 넣고 드라이런으로 2주 이상 지켜본 뒤 판단하세요.")
        # 종목별 검증 성적
        res = _run(p, test)[1]
        if res.trades:
            df = pd.DataFrame([t.__dict__ for t in res.trades])
            by = df.groupby("symbol")["pnl"].agg(["count", "sum"]).round(2)
            by.columns = ["거래수", "손익($)"]
            print("\n   검증 기간 종목별:\n" + "\n".join("   " + l for l in by.to_string().splitlines()))
    print("\n전체 결과: results/optimize.csv")


if __name__ == "__main__":
    main()
