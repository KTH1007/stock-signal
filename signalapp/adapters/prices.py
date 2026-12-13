"""시세 어댑터."""
from __future__ import annotations

import logging
import re
import time
from datetime import date
from io import StringIO

import pandas as pd
import requests

from signalapp.ports import PriceSource

log = logging.getLogger(__name__)

COLUMNS = ["Open", "High", "Low", "Close", "Volume"]
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"


def normalize(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=COLUMNS, index=pd.DatetimeIndex([], name="Date"))
    df = df[[c for c in COLUMNS if c in df.columns]].copy()
    idx = pd.to_datetime(df.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    df.index = idx.normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df.dropna(subset=["Close"])
    return df[df["Close"] > 0]


class YahooPriceSource(PriceSource):
    """Yahoo Finance(yfinance). 무료, 키 없음, 비공식 API라 가끔 막히거나 빈 값이 올 수 있다.

    분할과 배당을 반영한 수정 주가(auto_adjust)를 쓴다.
    """

    def __init__(self, batch_size: int = 100, retries: int = 2, retry_pause_sec: float = 5.0):
        self.batch_size = batch_size
        self.retries = retries
        self.retry_pause_sec = retry_pause_sec

    def daily_bars(self, symbols: list[str], start: date) -> dict[str, pd.DataFrame]:
        out = self._download(symbols, start)
        for attempt in range(self.retries):
            missing = [s for s in symbols if s not in out]
            if not missing:
                break
            log.info("yahoo: %d개 빠져서 다시 받음(%d회째)", len(missing), attempt + 1)
            time.sleep(self.retry_pause_sec * (attempt + 1))
            out.update(self._download(missing, start))
        for s in symbols:
            if s not in out:
                log.warning("yahoo: %s 데이터 없음", s)
        return out

    def _download(self, symbols: list[str], start: date) -> dict[str, pd.DataFrame]:
        import yfinance as yf

        out: dict[str, pd.DataFrame] = {}
        for i in range(0, len(symbols), self.batch_size):
            batch = symbols[i:i + self.batch_size]
            try:
                raw = yf.download(batch, start=start.isoformat(), interval="1d", auto_adjust=True,
                                  group_by="ticker", progress=False, threads=True)
            except Exception as e:
                log.warning("yahoo: 묶음 다운로드 실패: %s", e)
                continue
            for sym in batch:
                try:
                    df = raw[sym] if isinstance(raw.columns, pd.MultiIndex) else raw
                except KeyError:
                    continue
                df = normalize(df)
                if not df.empty:
                    out[sym] = df
        return out


_NAVER_ITEM = re.compile(r'<item data="([^"]+)"\s*/>')


def parse_naver_chart(text: str) -> pd.DataFrame:
    rows = _NAVER_ITEM.findall(text)
    if not rows:
        return normalize(None)
    df = pd.read_csv(StringIO("\n".join(rows)), sep="|", header=None, dtype={0: str})
    df.columns = ["Date", *COLUMNS]
    df["Date"] = pd.to_datetime(df["Date"], format="%Y%m%d")
    df = df.set_index("Date")
    for c in COLUMNS:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df.loc[df["Open"] <= 0, "Open"] = float("nan")
    return normalize(df)


class NaverPriceSource(PriceSource):
    """네이버 금융 차트 데이터. 무료, 로그인 없음, 비공식 엔드포인트. 국내 종목/ETF 6자리 코드."""

    URL = "https://fchart.stock.naver.com/sise.nhn"

    def __init__(self, pause_sec: float = 0.1, session: requests.Session | None = None):
        self.pause_sec = pause_sec
        self.session = session or requests.Session()
        self.session.headers.setdefault("User-Agent", USER_AGENT)

    def daily_bars(self, symbols: list[str], start: date) -> dict[str, pd.DataFrame]:
        count = max(30, int((date.today() - start).days * 0.75) + 30)
        out: dict[str, pd.DataFrame] = {}
        for sym in symbols:
            params = {"timeframe": "day", "count": count, "requestType": 0, "symbol": sym}
            try:
                r = self.session.get(self.URL, params=params, timeout=15)
                r.raise_for_status()
                df = parse_naver_chart(r.text)
            except Exception as e:  # 한 종목 실패가 전체를 멈추지 않게 한다
                log.warning("naver: %s 실패: %s", sym, e)
                continue
            if df.empty:
                log.warning("naver: %s 시세 없음(없는 코드이거나 상장폐지)", sym)
                continue
            df = df[df.index >= pd.Timestamp(start)]
            if not df.empty:
                out[sym] = df
            time.sleep(self.pause_sec)
        return out
