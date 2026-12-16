from .base import Broker, Holding
from .paper import PaperBroker
from .toss import TossBroker


def make_broker(cfg, data=None) -> Broker:
    if cfg.broker == "toss":
        return TossBroker(cfg)
    if cfg.broker == "paper":
        return PaperBroker(cfg.paper_cash, cfg.commission_rate, data)
    raise ValueError(f"알 수 없는 BROKER: {cfg.broker}")


__all__ = ["Broker", "Holding", "PaperBroker", "TossBroker", "make_broker"]
