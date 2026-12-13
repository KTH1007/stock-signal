import numpy as np
import pandas as pd

from signalapp.strategies import PullbackRsi2, RegimeFilter, TrendBreakout
from tests.conftest import make_bars


def test_breakout_entry_on_new_high_above_trend():
    closes = list(np.full(220, 100.0)) + [101.0, 100.5, 120.0]
    ev = TrendBreakout().evaluate(make_bars(closes))
    assert bool(ev["entry"].iloc[-1]) is True
    assert bool(ev["entry"].iloc[-2]) is False


def test_breakout_no_entry_below_trend():
    closes = list(np.full(220, 200.0)) + list(np.linspace(199, 120, 60)) + [125.0]
    ev = TrendBreakout().evaluate(make_bars(closes))
    assert bool(ev["entry"].iloc[-1]) is False


def test_breakout_exit_on_20d_low():
    closes = list(np.linspace(100, 150, 230)) + [140.0]
    ev = TrendBreakout().evaluate(make_bars(closes))
    assert bool(ev["exit"].iloc[-1]) is True


def test_pullback_entry_after_sharp_drop_in_uptrend(uptrend):
    closes = list(uptrend) + [150.0, 140.0]
    ev = PullbackRsi2().evaluate(make_bars(closes))
    assert ev["rsi"].iloc[-1] < 10
    assert bool(ev["entry"].iloc[-1]) is True
    assert "RSI(2)" in PullbackRsi2().describe_entry(ev.iloc[-1])


def test_pullback_exit_above_5sma(uptrend):
    closes = list(uptrend) + [150.0, 140.0, 165.0]
    ev = PullbackRsi2().evaluate(make_bars(closes))
    assert bool(ev["exit"].iloc[-1]) is True


def test_regime_filter_and_align():
    bench = make_bars(list(np.full(210, 100.0)) + [90.0, 110.0])
    reg = RegimeFilter().allowed(bench)
    assert bool(reg.iloc[-2]) is False
    assert bool(reg.iloc[-1]) is True
    other = pd.DatetimeIndex([bench.index[-1], bench.index[-1] + pd.Timedelta(days=1)])
    aligned = RegimeFilter.align(reg, other)
    assert aligned.tolist() == [True, True]
    early = pd.DatetimeIndex([bench.index[0] - pd.Timedelta(days=3)])
    assert RegimeFilter.align(reg, early).tolist() == [False]
