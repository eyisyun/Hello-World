"""실시간 자동매매 실행.  python run.py"""
import logging
from pathlib import Path

from trader.broker import make_broker
from trader.config import Config
from trader.data import YahooData
from trader.engine import Engine

Path("logs").mkdir(exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[logging.StreamHandler(), logging.FileHandler("logs/trader.log", encoding="utf-8")],
)


def main():
    cfg = Config()
    yahoo = YahooData()
    broker = make_broker(cfg, data=yahoo)
    # 토스를 쓰면 시세도 토스에서 (야후는 지연될 수 있음)
    use_broker_data = cfg.data_source == "broker" or (cfg.data_source == "auto" and cfg.broker == "toss")
    data = broker if use_broker_data else yahoo
    if cfg.broker == "toss" and cfg.live_trading:
        ans = input("⚠️ 토스 실계좌로 실제 주문을 보냅니다. 계속하려면 'YES' 입력: ")
        if ans.strip() != "YES":
            print("취소됨")
            return
    if cfg.strategy == "dip":
        from trader.dip import DipEngine
        DipEngine(cfg, broker, cfg.dip_params()).run()
    else:
        Engine(cfg, broker, data).run()


if __name__ == "__main__":
    main()
