"""기술 지표. 모두 해당 봉 종가까지만 사용하므로 미래 데이터를 보지 않는다."""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(series: pd.Series, window: int) -> pd.Series:
    return series.rolling(window, min_periods=window).mean()


def rsi(series: pd.Series, window: int) -> pd.Series:
    """Wilder 방식 RSI."""
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    alpha = 1.0 / window
    avg_gain = gain.ewm(alpha=alpha, adjust=False, min_periods=window).mean()
    avg_loss = loss.ewm(alpha=alpha, adjust=False, min_periods=window).mean()
    rs = avg_gain / avg_loss
    out = 100.0 - 100.0 / (1.0 + rs)
    out = out.where(avg_loss != 0, 100.0)
    out = out.where(~(avg_gain.eq(0) & avg_loss.eq(0)), 50.0)
    return out.where(avg_gain.notna())


def rolling_max_prior(series: pd.Series, window: int) -> pd.Series:
    """오늘을 제외한 직전 window개 봉의 최댓값."""
    return series.shift(1).rolling(window, min_periods=window).max()


def rolling_min_prior(series: pd.Series, window: int) -> pd.Series:
    """오늘을 제외한 직전 window개 봉의 최솟값."""
    return series.shift(1).rolling(window, min_periods=window).min()


def max_drawdown(equity: pd.Series) -> float:
    if equity.empty:
        return 0.0
    peak = equity.cummax()
    dd = equity / peak - 1.0
    return float(dd.min())


def cagr(equity: pd.Series) -> float:
    if len(equity) < 2 or equity.iloc[0] <= 0:
        return 0.0
    days = (equity.index[-1] - equity.index[0]).days
    if days <= 0:
        return 0.0
    years = days / 365.25
    ratio = equity.iloc[-1] / equity.iloc[0]
    if ratio <= 0:
        return -1.0
    return float(np.power(ratio, 1.0 / years) - 1.0)


def fmt_price(x: float) -> str:
    """1,000 이상은 소수점 없이(원화), 그 아래는 소수 둘째 자리(달러)."""
    return f"{x:,.0f}" if abs(x) >= 1000 else f"{x:,.2f}"
