"""토스 API 연결 점검 (조회만 함, 주문 안 함).  python -m trader.toss_check"""
import logging

from .broker.toss import TossBroker
from .config import Config

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def main():
    cfg = Config()
    b = TossBroker(cfg)
    print("1) 토큰 발급 ...", "OK" if b._get_token() else "실패")
    sym = cfg.symbols[0]
    print(f"2) {sym} 현재가:", b.get_price(sym))
    print("3) 주문가능금액(USD):", b.get_cash())
    print("4) 보유종목:", b.get_holdings())
    bars = b.get_intraday_bars(sym, cfg.interval)
    print(f"5) {sym} 분봉 {len(bars)}개\n", bars.tail())


if __name__ == "__main__":
    main()
