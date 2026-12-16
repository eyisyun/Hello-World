"""토스 API 연결 점검 (조회만 함, 주문 안 함).  python -m trader.toss_check"""
import logging

from .broker.toss import TossBroker
from .config import Config

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def step(n, title, fn):
    try:
        out = fn()
        print(f"✅ {n}) {title}: {out}")
        return True
    except Exception as e:  # noqa: BLE001
        print(f"❌ {n}) {title} 실패: {e}")
        return False


def main():
    cfg = Config()
    b = TossBroker(cfg)
    sym = cfg.symbols[0]
    if not step(1, "토큰 발급", lambda: "OK"if b._get_token() else "?"):
        return
    step(2, "계좌 목록", lambda: [(a["accountNo"], a["accountSeq"]) for a in b.get_accounts()])
    step(3, f"{sym} 현재가", lambda: b.get_price(sym))
    step(4, "오늘 거래 세션(ET)", lambda: "\n" + "\n".join(
        f"   {x.label}: {x.start:%m-%d %H:%M} ~ {x.end:%m-%d %H:%M}" for x in b.us_sessions(
            __import__("pandas").Timestamp.now(tz="America/New_York"))))
    step(5, f"{sym} 호가 차이", lambda: (lambda v: "호가 없음" if v is None else f"{v:.3%}")(b.get_spread_pct(sym)))
    step(6, "매수가능금액(USD)", lambda: b.get_cash())
    step(7, "보유 미국주식", lambda: b.get_holdings() or "없음")
    step(8, "총자산(USD)", lambda: round(b.get_equity(), 2))
    step(9, f"{sym} 최근 1분봉", lambda: "\n" + b.get_minute_candles(
        sym, since=__import__("pandas").Timestamp("2000-01-01", tz="UTC"), max_pages=1).tail(3).to_string())
    print("\n주문 기능은 점검하지 않습니다. LIVE_TRADING=false 로 python run.py 를 돌려 드라이런 로그를 확인하세요.")


if __name__ == "__main__":
    main()
