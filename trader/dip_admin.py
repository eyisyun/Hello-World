"""하락 분할매수 봇 관리 명령.

  python -m trader.dip_admin status          # 봇 보유 현황 + 오늘 지지선
  python -m trader.dip_admin sell SOXL       # 봇이 산 SOXL 을 지금 전량 매도 (지지선 이탈 등 직접 판단했을 때)
  python -m trader.dip_admin forget SOXL     # 토스 앱에서 직접 팔았을 때: 봇 기록에서만 지우기

※ sell / forget 은 봇(run.py)을 먼저 끄고(Ctrl+C) 실행하세요. 켜 둔 채로 하면 기록이 엇갈릴 수 있어요.
"""
import logging
import sys
from datetime import datetime

from .broker import make_broker
from .config import Config
from .data import YahooData
from .dip import ET, DipEngine, find_supports, prev_close

logging.basicConfig(level=logging.WARNING, format="%(message)s")


def status(eng: DipEngine, cfg: Config):
    now = datetime.now(ET)
    sess = eng.current_session(now)
    date = sess.date if sess else now.date().isoformat()
    print(f"현재 세션: {sess.label if sess else '장 쉬는 시간'} / 설정: {eng.p.label()}\n")
    try:
        eng.user_held = set(eng.broker.get_holdings()) - set(eng.positions)
    except Exception:  # noqa: BLE001
        pass
    for sym in cfg.symbols:
        d = eng.daily(sym, date)
        ref = prev_close(d, date)
        try:
            px = eng.broker.get_price(sym)
        except Exception:  # noqa: BLE001
            px = None
        print(f"■ {sym}  현재가 {px if px else '?'}  전날 종가 {ref:.2f}" if ref else f"■ {sym}")
        if eng.p.mode == "support" and ref:
            sups = find_supports(d, date, eng.p.pivot_k, eng.p.lookback)
            lo, hi = ref * (1 - eng.p.zone[1]), ref * (1 - eng.p.zone[0])
            print(f"   매수 구간: {lo:.2f} ~ {hi:.2f} (전날 종가 -{eng.p.zone[0]:.0%} ~ -{eng.p.zone[1]:.0%})")
            print("   지지선(전저점): " + (", ".join(
                f"{s:.2f}{' ◀구간 안' if lo <= s <= hi else ''}" for s in sups[:8]) or "없음"))
        pos = eng.positions.get(sym)
        if pos:
            pnl = f"{(px / pos.avg - 1):+.1%}" if px else "?"
            print(f"   봇 보유: {pos.qty}주 평단 {pos.avg:.2f} ({pnl}) / 목표 {pos.avg * (1 + eng.p.take_profit):.2f} "
                  f"/ {pos.opened}부터 / 분할 {len(pos.filled)}회"
                  + (f" / 최저 지지선 {pos.lowest_support:.2f}" if pos.lowest_support else ""))
        elif sym in eng.user_held:
            print("   (원래 갖고 계신 종목이라 봇이 매매하지 않음)")
        else:
            print("   봇 보유 없음")
        print()


def main():
    args = sys.argv[1:]
    if not args or args[0] not in ("status", "sell", "forget"):
        print(__doc__)
        return
    cfg = Config()
    broker = make_broker(cfg, data=YahooData())
    eng = DipEngine(cfg, broker, cfg.dip_params())
    cmd = args[0]
    if cmd == "status":
        status(eng, cfg)
        return
    if len(args) < 2:
        print(f"종목을 적어주세요. 예: python -m trader.dip_admin {cmd} SOXL")
        return
    sym = args[1].upper()
    pos = eng.positions.get(sym)
    if not pos:
        print(f"봇이 보유한 {sym} 이 없어요.")
        return
    if cmd == "forget":
        if input(f"{sym} {pos.qty}주를 봇 기록에서 지울까요? (토스에서 이미 팔았을 때만) [y/N] ").lower() == "y":
            del eng.positions[sym]
            eng._save()
            print("지웠어요.")
        return
    px = broker.get_price(sym)
    live = "실제 주문" if cfg.live_trading else "드라이런(주문 미전송)"
    if input(f"{sym} {pos.qty}주를 지금 매도할까요? 현재가 {px:.2f}, 평단 {pos.avg:.2f} ({px / pos.avg - 1:+.1%}) "
             f"[{live}] [y/N] ").lower() != "y":
        print("취소했어요.")
        return
    sess = eng.current_session(datetime.now(ET))
    if sess is None:
        print("지금은 장 쉬는 시간이라 주문할 수 없어요. 세션이 열리면 다시 실행하세요.")
        return
    print("매도 완료" if eng._sell(sym, pos, px, "수동 매도", sess) else "매도 실패 — 로그를 확인하세요")


if __name__ == "__main__":
    main()
