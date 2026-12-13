import numpy as np
import pandas as pd
import pytest

from signalapp.indicators import cagr, max_drawdown, rolling_max_prior, rolling_min_prior, rsi, sma


def test_sma_needs_full_window():
    s = pd.Series([1.0, 2, 3, 4])
    out = sma(s, 3)
    assert np.isnan(out.iloc[1])
    assert out.iloc[2] == pytest.approx(2.0)
    assert out.iloc[3] == pytest.approx(3.0)


def test_rsi_extremes():
    up = pd.Series(np.arange(1, 30, dtype=float))
    down = pd.Series(np.arange(30, 1, -1, dtype=float))
    assert rsi(up, 2).iloc[-1] == pytest.approx(100.0)
    assert rsi(down, 2).iloc[-1] == pytest.approx(0.0)


def test_rsi_wilder_known_value():
    # 상승 1, 하락 1 반복이면 RSI는 50 근처에 머문다
    s = pd.Series([10.0, 11, 10, 11, 10, 11, 10, 11, 10, 11, 10])
    assert 30 < rsi(s, 2).iloc[-1] < 70


def test_rolling_prior_excludes_today():
    s = pd.Series([1.0, 5, 2, 9])
    assert rolling_max_prior(s, 3).iloc[3] == 5.0
    assert rolling_min_prior(s, 3).iloc[3] == 1.0


def test_max_drawdown_and_cagr():
    idx = pd.to_datetime(["2020-01-01", "2020-07-01", "2021-01-01"])
    eq = pd.Series([1.0, 0.5, 1.21], index=idx)
    assert max_drawdown(eq) == pytest.approx(-0.5)
    assert cagr(eq) == pytest.approx(0.21, abs=0.01)
