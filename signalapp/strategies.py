"""매매 신호 전략. 새 전략은 Strategy를 상속해 등록만 하면 된다(OCP)."""
from __future__ import annotations

from abc import ABC, abstractmethod

import pandas as pd

from signalapp.indicators import fmt_price, rolling_max_prior, rolling_min_prior, rsi, sma


class Strategy(ABC):
    """일봉 DataFrame(Open, High, Low, Close, Volume)을 받아 진입/청산 여부를 계산한다.

    evaluate()가 돌려주는 DataFrame에는 최소한 다음 열이 있어야 한다.
    - entry: bool, 이 봉 종가 기준 매수 조건 충족
    - exit: bool, 이 봉 종가 기준 매도 조건 충족 (보유 중일 때만 의미가 있음)
    - score: float, 같은 날 신호가 여러 개일 때 우선순위(클수록 먼저)
    """

    key: str
    name: str
    max_hold_bars: int | None = None
    warmup_bars: int = 0

    @abstractmethod
    def evaluate(self, bars: pd.DataFrame) -> pd.DataFrame: ...

    @abstractmethod
    def describe_entry(self, row: pd.Series) -> str: ...

    @abstractmethod
    def describe_exit(self, row: pd.Series) -> str: ...

    def describe_time_exit(self) -> str:
        return f"보유 {self.max_hold_bars}거래일 경과"


class TrendBreakout(Strategy):
    """추세 돌파: 200일선 위에서 55일 종가 신고가를 내면 매수, 20일 종가 신저가로 내려오면 매도."""

    key = "breakout"
    name = "추세 돌파"

    def __init__(self, trend: int = 200, entry_window: int = 55, exit_window: int = 20):
        self.trend = trend
        self.entry_window = entry_window
        self.exit_window = exit_window
        self.warmup_bars = trend

    def evaluate(self, bars: pd.DataFrame) -> pd.DataFrame:
        close = bars["Close"]
        out = pd.DataFrame(index=bars.index)
        out["close"] = close
        out["sma_trend"] = sma(close, self.trend)
        out["high_n"] = rolling_max_prior(close, self.entry_window)
        out["low_n"] = rolling_min_prior(close, self.exit_window)
        out["entry"] = (close > out["sma_trend"]) & (close > out["high_n"])
        out["exit"] = close < out["low_n"]
        out["score"] = (close / close.shift(126) - 1.0).fillna(0.0)
        return out

    def describe_entry(self, row: pd.Series) -> str:
        return (
            f"종가 {fmt_price(row['close'])}가 직전 {self.entry_window}일 최고 종가 {fmt_price(row['high_n'])}를 넘었고 "
            f"{self.trend}일선 {fmt_price(row['sma_trend'])} 위"
        )

    def describe_exit(self, row: pd.Series) -> str:
        return f"종가 {fmt_price(row['close'])}가 직전 {self.exit_window}일 최저 종가 {fmt_price(row['low_n'])} 아래로 내려옴"


class PullbackRsi2(Strategy):
    """눌림목 반등: 200일선 위 상승 추세에서 RSI(2)가 10 아래로 급락하면 매수, 5일선 위로 회복하면 매도."""

    key = "pullback"
    name = "눌림목 반등"

    def __init__(self, trend: int = 200, rsi_window: int = 2, threshold: float = 10.0,
                 exit_sma: int = 5, max_hold_bars: int = 10):
        self.trend = trend
        self.rsi_window = rsi_window
        self.threshold = threshold
        self.exit_sma = exit_sma
        self.max_hold_bars = max_hold_bars
        self.warmup_bars = trend

    def evaluate(self, bars: pd.DataFrame) -> pd.DataFrame:
        close = bars["Close"]
        out = pd.DataFrame(index=bars.index)
        out["close"] = close
        out["sma_trend"] = sma(close, self.trend)
        out["sma_exit"] = sma(close, self.exit_sma)
        out["rsi"] = rsi(close, self.rsi_window)
        out["entry"] = (close > out["sma_trend"]) & (out["rsi"] < self.threshold)
        out["exit"] = close > out["sma_exit"]
        out["score"] = (-out["rsi"]).fillna(0.0)
        return out

    def describe_entry(self, row: pd.Series) -> str:
        return (
            f"RSI({self.rsi_window}) {row['rsi']:.1f}로 {self.threshold:g} 아래 급락, "
            f"{self.trend}일선 {fmt_price(row['sma_trend'])} 위 상승 추세"
        )

    def describe_exit(self, row: pd.Series) -> str:
        return f"종가 {fmt_price(row['close'])}가 {self.exit_sma}일선 {fmt_price(row['sma_exit'])} 위로 회복"


class RegimeFilter:
    """시장 국면 필터: 기준 지수 ETF 종가가 200일선 위일 때만 매수 신호를 허용한다."""

    def __init__(self, window: int = 200):
        self.window = window

    def allowed(self, benchmark_bars: pd.DataFrame) -> pd.Series:
        close = benchmark_bars["Close"]
        return (close > sma(close, self.window)).rename("regime")

    @staticmethod
    def align(regime: pd.Series, index: pd.Index) -> pd.Series:
        """벤치마크 날짜를 종목 날짜에 맞춘다. 없는 날은 직전 값을 쓰고, 그 전이면 False."""
        numeric = regime.astype(float)
        aligned = numeric.reindex(numeric.index.union(index)).ffill().reindex(index)
        return aligned.fillna(0.0) > 0.5


def default_strategies() -> list[Strategy]:
    return [TrendBreakout(), PullbackRsi2()]
