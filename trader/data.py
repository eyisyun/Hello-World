"""시세 데이터 (야후 파이낸스). 테스트/모의매매/백테스트용.

야후 분봉은 무료지만 수 초~수 분 지연될 수 있고, 1분봉은 최근 7일,
5분봉은 최근 60일까지만 받을 수 있다. 실매매는 DATA_SOURCE=broker 권장.
"""
from __future__ import annotations

import pandas as pd

ET = "America/New_York"


def _normalize(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
    idx = df.index
    df.index = idx.tz_localize("UTC").tz_convert(ET) if idx.tz is None else idx.tz_convert(ET)
    return df.dropna()


def regular_session(df: pd.DataFrame) -> pd.DataFrame:
    """정규장(09:30~16:00 ET) 봉만 남긴다."""
    if df.empty:
        return df
    t = df.index.time
    return df[(t >= pd.Timestamp("09:30").time()) & (t < pd.Timestamp("16:00").time())]


def resample(df: pd.DataFrame, interval: str) -> pd.DataFrame:
    """1분봉을 N분봉으로 합친다 (인덱스 = 봉 시작 시각)."""
    if df.empty or interval == "1m":
        return df
    rule = f"{int(interval.rstrip('m'))}min"
    out = df.resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    return out.dropna(subset=["open"])


def download(symbol: str, interval: str = "5m", period: str = "60d") -> pd.DataFrame:
    import yfinance as yf
    df = yf.download(symbol, interval=interval, period=period, progress=False, auto_adjust=False, prepost=False)
    return regular_session(_normalize(df))


def load_csv(path: str) -> pd.DataFrame:
    """CSV 열: timestamp,open,high,low,close,volume (timestamp는 ET 또는 UTC+오프셋)."""
    df = pd.read_csv(path)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True).dt.tz_convert(ET)
    return regular_session(df.set_index("timestamp").sort_index())


class YahooData:
    def get_intraday_bars(self, symbol: str, interval: str, since=None) -> pd.DataFrame:
        df = download(symbol, interval=interval, period="1d" if interval == "1m" else "5d")
        if df.empty:
            return df
        last_day = df.index[-1].date()
        return df[df.index.date == last_day]

    def get_price(self, symbol: str) -> float:
        import yfinance as yf
        df = _normalize(yf.download(symbol, interval="1m", period="1d", progress=False, auto_adjust=False))
        if df.empty:
            raise RuntimeError(f"{symbol} 현재가 조회 실패")
        return float(df["close"].iloc[-1])

    def get_daily_bars(self, symbol: str) -> pd.DataFrame:
        import yfinance as yf
        df = yf.download(symbol, interval="1d", period="6mo", progress=False, auto_adjust=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.rename(columns=str.lower)[["open", "high", "low", "close"]]
        df.index = [d.date() for d in df.index]
        return df
