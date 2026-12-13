import numpy as np
import pandas as pd
import pytest

from signalapp.backtest import PortfolioSimulator, TradeSimulator, summarize_trades
from signalapp.costs import CostModel
from signalapp.domain import Trade
from signalapp.strategies import PullbackRsi2
from tests.conftest import make_bars

ZERO = CostModel(0.0, 0.0)


def _pullback_series(uptrend):
    # 160 -> 150 급락일(260)에 RSI(2)가 10 아래로 떨어진다
    closes = list(uptrend) + [150.0, 140.0, 141.0, 170.0, 171.0, 172.0]
    opens = list(uptrend) + [158.0, 142.0, 140.0, 168.0, 173.0, 172.0]
    return make_bars(closes, opens=opens)


def test_entry_and_exit_fill_next_open(uptrend):
    bars = _pullback_series(uptrend)
    trades = TradeSimulator(PullbackRsi2(), ZERO).run("AAA", bars)
    assert len(trades) == 1
    t = trades[0]
    assert t.signal_date == bars.index[260].date()  # 150 급락일
    assert t.entry_date == bars.index[261].date()
    assert t.entry_price == 142.0                  # 다음 날 시가
    assert t.exit_date == bars.index[264].date()   # 170 회복일(263)의 다음 날
    assert t.exit_price == 173.0
    assert t.net_return == pytest.approx(173 / 142 - 1)
    assert t.holding_bars == 3


def test_costs_reduce_return(uptrend):
    bars = _pullback_series(uptrend)
    t = TradeSimulator(PullbackRsi2(), CostModel(0.001, 0.003)).run("AAA", bars)[0]
    assert t.net_return == pytest.approx(173 * 0.997 / (142 * 1.001) - 1)


def test_regime_blocks_entries(uptrend):
    bars = _pullback_series(uptrend)
    regime = pd.Series(False, index=bars.index)
    assert TradeSimulator(PullbackRsi2(), ZERO).run("AAA", bars, regime) == []


def test_time_exit_and_open_trade(uptrend):
    # 급락 후 계속 5일선 아래에서 흘러내리면 10거래일 뒤 시간 청산
    tail = list(np.linspace(140, 120, 14))
    bars = make_bars(list(uptrend) + [150.0] + tail)
    trades = TradeSimulator(PullbackRsi2(), ZERO).run("AAA", bars)
    assert trades[0].exit_reason == "time"
    assert trades[0].holding_bars == 10


def test_open_trade_marked_at_last_close(uptrend):
    bars = make_bars(list(uptrend) + [150.0, 140.0, 139.0])
    trades = TradeSimulator(PullbackRsi2(), ZERO).run("AAA", bars)
    assert trades[-1].is_open and trades[-1].exit_reason == "open"
    assert summarize_trades(trades)["trades"] == 0


def _trade(sym, d_in, d_out, p_in, p_out, score=0.0):
    return Trade(sym, "x", d_in.date(), d_in.date(), p_in, d_out.date(), p_out, "signal",
                 p_out / p_in - 1, 1, score)


def test_portfolio_respects_slots_and_score():
    idx = pd.bdate_range("2021-01-01", periods=5)
    closes = pd.DataFrame({"A": [10.0, 10, 10, 10, 10], "B": [10.0, 10, 20, 20, 20]}, index=idx)
    trades = [_trade("A", idx[1], idx[3], 10, 10, score=1.0), _trade("B", idx[1], idx[3], 10, 20, score=5.0)]
    res = PortfolioSimulator(max_positions=1).run(trades, closes, ZERO)
    assert [t.symbol for t in res.taken] == ["B"]
    assert res.equity.iloc[-1] == pytest.approx(2.0)


def test_portfolio_equal_weight_two_slots():
    idx = pd.bdate_range("2021-01-01", periods=4)
    closes = pd.DataFrame({"A": [10.0, 10, 11, 11], "B": [10.0, 10, 9, 9]}, index=idx)
    trades = [_trade("A", idx[1], idx[3], 10, 11), _trade("B", idx[1], idx[3], 10, 9)]
    res = PortfolioSimulator(max_positions=2).run(trades, closes, ZERO)
    assert res.equity.iloc[-1] == pytest.approx(1.0)
    assert res.equity.iloc[2] == pytest.approx(1.0)


def test_summarize_trades():
    idx = pd.bdate_range("2021-01-01", periods=3)
    trades = [_trade("A", idx[0], idx[1], 10, 11), _trade("A", idx[1], idx[2], 10, 9),
              _trade("A", idx[1], idx[2], 10, 12)]
    s = summarize_trades(trades)
    assert s["trades"] == 3
    assert s["win_rate"] == pytest.approx(2 / 3)
    assert s["profit_factor"] == pytest.approx(0.3 / 0.1)
