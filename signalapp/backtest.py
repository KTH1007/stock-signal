"""백테스트 엔진.

규칙
- 신호는 t일 종가로 판단하고 체결은 t+1일 시가로 가정한다(당일 종가를 보고 바로 살 수 없으므로).
- 매도도 같은 방식으로 다음 날 시가에 체결한다.
- 거래 비용은 CostModel로 반영한다.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from signalapp.costs import CostModel
from signalapp.domain import StrategyStats, SymbolStats, Trade
from signalapp.indicators import cagr, max_drawdown
from signalapp.strategies import Strategy


def _fill_price(open_px: float, fallback: float) -> float:
    if open_px is None or not np.isfinite(open_px) or open_px <= 0:
        return fallback
    return float(open_px)


class TradeSimulator:
    """종목 하나에 전략 하나를 돌려 거래 목록을 만든다. 슬롯 제한 없이 모든 신호를 따른다."""

    def __init__(self, strategy: Strategy, costs: CostModel):
        self.strategy = strategy
        self.costs = costs

    def run(self, symbol: str, bars: pd.DataFrame, regime: pd.Series | None = None) -> list[Trade]:
        if len(bars) < 2:
            return []
        ev = self.strategy.evaluate(bars)
        entry = ev["entry"].fillna(False).to_numpy(dtype=bool)
        if regime is not None:
            entry = entry & regime.reindex(bars.index).fillna(False).to_numpy(dtype=bool)
        exit_ = ev["exit"].fillna(False).to_numpy(dtype=bool)
        score = ev["score"].to_numpy(dtype=float)
        opens = bars["Open"].to_numpy(dtype=float)
        closes = bars["Close"].to_numpy(dtype=float)
        dates = [d.date() for d in bars.index]
        max_hold = self.strategy.max_hold_bars

        trades: list[Trade] = []
        in_pos = False
        entry_i = signal_i = -1
        entry_px = 0.0
        n = len(bars)
        for i in range(n - 1):
            if not in_pos:
                if entry[i]:
                    signal_i = i
                    entry_i = i + 1
                    entry_px = _fill_price(opens[i + 1], closes[i])
                    in_pos = True
                continue
            if i < entry_i:
                continue
            held = i - entry_i + 1
            reason = None
            if exit_[i]:
                reason = "signal"
            elif max_hold is not None and held >= max_hold:
                reason = "time"
            if reason is None:
                continue
            exit_px = _fill_price(opens[i + 1], closes[i])
            trades.append(Trade(
                symbol=symbol, strategy=self.strategy.key,
                signal_date=dates[signal_i], entry_date=dates[entry_i], entry_price=entry_px,
                exit_date=dates[i + 1], exit_price=exit_px, exit_reason=reason,
                net_return=self.costs.net_return(entry_px, exit_px),
                holding_bars=(i + 1) - entry_i, score=float(np.nan_to_num(score[signal_i])),
            ))
            in_pos = False

        if in_pos and entry_i <= n - 1:
            last_px = float(closes[-1])
            trades.append(Trade(
                symbol=symbol, strategy=self.strategy.key,
                signal_date=dates[signal_i], entry_date=dates[entry_i], entry_price=entry_px,
                exit_date=dates[-1], exit_price=last_px, exit_reason="open",
                net_return=self.costs.net_return(entry_px, last_px),
                holding_bars=(n - 1) - entry_i, score=float(np.nan_to_num(score[signal_i])),
                is_open=True,
            ))
        return trades


@dataclass
class PortfolioResult:
    equity: pd.Series
    taken: list[Trade]


class PortfolioSimulator:
    """모든 종목의 거래를 한 계좌로 합쳐 본다. 동시 보유는 max_positions개, 종목당 자산의 1/max_positions.

    같은 날 신호가 남는 슬롯보다 많으면 score가 큰 것부터 산다.
    """

    def __init__(self, max_positions: int = 10, initial_capital: float = 1.0):
        self.max_positions = max_positions
        self.initial_capital = initial_capital

    def run(self, trades: list[Trade], closes: pd.DataFrame, costs: CostModel) -> PortfolioResult:
        if closes.empty:
            return PortfolioResult(pd.Series(dtype=float), [])
        closes = closes.sort_index().ffill()
        days = [d.date() for d in closes.index]
        by_entry: dict = {}
        for t in trades:
            by_entry.setdefault(t.entry_date, []).append(t)

        cash = self.initial_capital
        holdings: dict[int, tuple[Trade, float]] = {}  # id -> (trade, shares)
        taken: list[Trade] = []
        equity_values: list[float] = []
        prev_equity = self.initial_capital
        col_index = {c: i for i, c in enumerate(closes.columns)}
        close_arr = closes.to_numpy(dtype=float)

        for di, day in enumerate(days):
            # 1) 시가 매도
            for key in [k for k, (t, _) in holdings.items() if t.exit_date == day and not t.is_open]:
                t, shares = holdings.pop(key)
                cash += shares * t.exit_price * (1.0 - costs.sell_rate)
            # 2) 시가 매수
            free = self.max_positions - len(holdings)
            candidates = sorted(by_entry.get(day, []), key=lambda t: t.score, reverse=True)
            held_symbols = {t.symbol for t, _ in holdings.values()}
            for t in candidates:
                if free <= 0:
                    break
                if t.symbol in held_symbols:
                    continue
                alloc = min(prev_equity / self.max_positions, cash)
                if alloc <= 0:
                    break
                shares = alloc / (t.entry_price * (1.0 + costs.buy_rate))
                cash -= alloc
                holdings[id(t)] = (t, shares)
                held_symbols.add(t.symbol)
                taken.append(t)
                free -= 1
            # 3) 종가 평가
            value = cash
            for t, shares in holdings.values():
                ci = col_index.get(t.symbol)
                px = close_arr[di, ci] if ci is not None else np.nan
                if not np.isfinite(px):
                    px = t.entry_price
                value += shares * px
            equity_values.append(value)
            prev_equity = value

        equity = pd.Series(equity_values, index=closes.index, name="equity")
        return PortfolioResult(equity, taken)


def summarize_trades(trades: list[Trade]) -> dict:
    closed = [t for t in trades if not t.is_open]
    if not closed:
        return {"trades": 0, "win_rate": 0.0, "avg_return": 0.0, "median_return": 0.0,
                "profit_factor": 0.0, "avg_holding_bars": 0.0}
    r = np.array([t.net_return for t in closed])
    gains = r[r > 0].sum()
    losses = -r[r < 0].sum()
    pf = float(gains / losses) if losses > 0 else float("inf")
    return {
        "trades": int(len(r)),
        "win_rate": float((r > 0).mean()),
        "avg_return": float(r.mean()),
        "median_return": float(np.median(r)),
        "profit_factor": pf,
        "avg_holding_bars": float(np.mean([t.holding_bars for t in closed])),
    }


def symbol_stats(trades: list[Trade], bars: pd.DataFrame, warmup: int) -> SymbolStats:
    s = summarize_trades(trades)
    closes = bars["Close"].iloc[warmup:] if len(bars) > warmup else bars["Close"]
    bh = float(closes.iloc[-1] / closes.iloc[0] - 1.0) if len(closes) >= 2 else 0.0
    return SymbolStats(trades=s["trades"], win_rate=s["win_rate"], avg_return=s["avg_return"],
                       buy_hold_return=bh)


def strategy_stats(strategy_key: str, trades: list[Trade], portfolio: PortfolioResult,
                   benchmark_close: pd.Series, max_positions: int) -> StrategyStats:
    s = summarize_trades(trades)
    eq = portfolio.equity
    if not eq.empty:
        bench = benchmark_close.reindex(eq.index).ffill().dropna()
    else:
        bench = benchmark_close
    return StrategyStats(
        strategy=strategy_key,
        trades=s["trades"], win_rate=s["win_rate"], avg_return=s["avg_return"],
        median_return=s["median_return"], profit_factor=s["profit_factor"],
        avg_holding_bars=s["avg_holding_bars"],
        period_start=str(eq.index[0].date()) if not eq.empty else "",
        period_end=str(eq.index[-1].date()) if not eq.empty else "",
        portfolio_cagr=cagr(eq), portfolio_mdd=max_drawdown(eq),
        benchmark_cagr=cagr(bench), benchmark_mdd=max_drawdown(bench),
        max_positions=max_positions,
    )
