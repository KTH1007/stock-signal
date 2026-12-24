"""유스케이스: 백테스트와 매일 신호 계산."""
from __future__ import annotations

import logging
import math
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from signalapp.backtest import PortfolioSimulator, TradeSimulator, strategy_stats, symbol_stats
from signalapp.domain import Instrument, MarketState, Position, Side, Signal, StrategyStats, SymbolStats
from signalapp.markets import MarketConfig
from signalapp.message import build_messages, build_quiet_message
from signalapp.ports import Notifier, StateStore, StatsStore
from signalapp.strategies import RegimeFilter, Strategy

log = logging.getLogger(__name__)


def _clean(d: dict) -> dict:
    return {k: (None if isinstance(v, float) and math.isinf(v) else v) for k, v in d.items()}


def _series_points(s: pd.Series, every: str = "W") -> list[list]:
    if s.empty:
        return []
    s = s.resample(every).last().dropna()
    return [[d.date().isoformat(), round(float(v), 6)] for d, v in s.items()]


class BacktestService:
    def __init__(self, market: MarketConfig, strategies: list[Strategy], regime: RegimeFilter,
                 stats_store: StatsStore, today: date | None = None):
        self.market = market
        self.strategies = strategies
        self.regime = regime
        self.stats_store = stats_store
        self.today = today or date.today()

    def run(self, years: int = 15) -> dict:
        m = self.market
        warm = max(s.warmup_bars for s in self.strategies)
        start = self.today - timedelta(days=int(years * 365.25) + int(warm * 1.6))
        instruments = m.universe.instruments()
        log.info("%s 백테스트: 종목 %d개, %s부터", m.label, len(instruments), start)
        bench_bars = m.price_source.daily_bars([m.benchmark.symbol], start).get(m.benchmark.symbol)
        if bench_bars is None or len(bench_bars) <= warm:
            raise RuntimeError(f"벤치마크 {m.benchmark.symbol} 시세를 받지 못했습니다")
        regime = self.regime.allowed(bench_bars)
        bars_by_symbol = m.price_source.daily_bars([i.symbol for i in instruments], start)
        test_start = bench_bars.index[warm]

        closes = pd.DataFrame({s: b["Close"] for s, b in bars_by_symbol.items()})
        closes = closes[closes.index >= test_start]
        bench_close = bench_bars["Close"][bench_bars.index >= test_start]

        payload: dict = {
            "market": m.key,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "universe_size": len(instruments),
            "symbols_with_data": len(bars_by_symbol),
            "assumptions": {
                "fill": "신호 다음 거래일 시가",
                "buy_cost": m.costs.buy_rate, "sell_cost": m.costs.sell_rate,
                "max_positions": m.max_positions,
                "survivorship_bias": "현재 구성 종목으로 과거를 돌렸기 때문에 결과가 실제보다 좋게 나올 수 있음",
            },
            "strategies": {}, "symbols": {}, "equity": {},
            "benchmark": _series_points(bench_close / bench_close.iloc[0]),
        }
        for strat in self.strategies:
            sim = TradeSimulator(strat, m.costs)
            all_trades = []
            per_symbol: dict[str, dict] = {}
            for sym, bars in bars_by_symbol.items():
                trades = sim.run(sym, bars, RegimeFilter.align(regime, bars.index))
                all_trades.extend(trades)
                per_symbol[sym] = symbol_stats(trades, bars, strat.warmup_bars).to_dict()
            portfolio = PortfolioSimulator(m.max_positions).run(all_trades, closes, m.costs)
            st = strategy_stats(strat.key, all_trades, portfolio, bench_close, m.max_positions)
            payload["strategies"][strat.key] = _clean(st.to_dict())
            payload["symbols"][strat.key] = per_symbol
            payload["equity"][strat.key] = _series_points(portfolio.equity)
        self.stats_store.save(m.key, payload)
        return payload


class SignalService:
    def __init__(self, market: MarketConfig, strategies: list[Strategy], regime: RegimeFilter,
                 state_store: StateStore, stats_store: StatsStore, notifier: Notifier,
                 today: date | None = None, lookback_days: int = 450, now: datetime | None = None,
                 notify_quiet: bool = False):
        self.market = market
        self.notify_quiet = notify_quiet
        self.now = now
        self.strategies = {s.key: s for s in strategies}
        self.regime = regime
        self.state_store = state_store
        self.stats_store = stats_store
        self.notifier = notifier
        self.today = today or date.today()
        self.lookback_days = lookback_days

    def run(self, force: bool = False, save: bool = True, ignore_regime: bool = False) -> list[Signal]:
        """ignore_regime은 점검용: 시장 필터가 막혀 있어도 신호 계산 경로를 끝까지 돌려 본다."""
        m = self.market
        state = self.state_store.load(m.key)
        start = self.today - timedelta(days=self.lookback_days)
        cutoff = self._last_complete_date()
        bench = _trim(m.price_source.daily_bars([m.benchmark.symbol], start).get(m.benchmark.symbol), cutoff)
        if bench is None or bench.empty:
            raise RuntimeError(f"벤치마크 {m.benchmark.symbol} 시세를 받지 못했습니다")
        last_ts = bench.index[-1]
        last_date = last_ts.date()
        if not force and state.last_bar_date and last_date <= state.last_bar_date:
            log.info("%s: 새 일봉 없음(마지막 %s). 건너뜀", m.label, last_date)
            return []
        regime_ok = ignore_regime or bool(self.regime.allowed(bench).iloc[-1])

        instruments = {i.symbol: i for i in m.universe.instruments()}
        for p in state.positions:
            instruments.setdefault(p.symbol, Instrument(p.symbol, p.symbol))
        bars_by_symbol = {k: _trim(v, cutoff) for k, v in m.price_source.daily_bars(list(instruments), start).items()}
        stats = self.stats_store.load(m.key) or {}

        signals: list[Signal] = []
        candidates: dict[str, list[tuple[float, Signal]]] = {k: [] for k in self.strategies}
        for sym, inst in instruments.items():
            bars = bars_by_symbol.get(sym)
            if bars is None or bars.empty or bars.index[-1] != last_ts:
                if state.positions and any(p.symbol == sym for p in state.positions):
                    log.warning("%s: 보유 종목 %s 오늘 시세 없음", m.label, sym)
                continue
            for key, strat in self.strategies.items():
                result = self._evaluate(inst, strat, bars, state, regime_ok, last_date)
                if result is None:
                    continue
                sig, score = result
                if sig.side is Side.SELL:
                    signals.append(self._with_stats(sig, stats))
                else:
                    candidates[key].append((score, sig))

        # 백테스트 계좌와 같은 규칙: 전략마다 빈 자리만큼, 점수 높은 순으로만 매수 신호를 낸다
        for key, cands in candidates.items():
            held = sum(1 for p in state.positions if p.strategy == key)
            slots = max(0, m.max_positions - held)
            cands.sort(key=lambda t: t[0], reverse=True)
            for _, sig in cands[:slots]:
                state.open(Position(sig.instrument.symbol, key, last_date, sig.close))
                signals.append(self._with_stats(sig, stats))
            if len(cands) > slots:
                log.info("%s %s: 매수 후보 %d개 중 %d개만 알림(빈 자리 기준)", m.label, key, len(cands), slots)

        messages = build_messages(m.label, signals, self.notifier.max_length, self.notifier.measure)
        if not messages and self.notify_quiet:
            messages = [build_quiet_message(m.label, last_date, regime_ok, len(state.positions))]
        for title, body in messages:
            self.notifier.send(title, body)
        state.last_bar_date = last_date
        if save:
            self.state_store.save(m.key, state)
        log.info("%s %s: 시장 필터 %s, 신호 %d개", m.label, last_date, "통과" if regime_ok else "막힘", len(signals))
        return signals

    def _last_complete_date(self) -> date | None:
        session = self.market.session
        if session is None:
            return None
        return session.last_complete_date(self.now or datetime.now(timezone.utc))

    def _evaluate(self, inst: Instrument, strat: Strategy, bars: pd.DataFrame, state: MarketState,
                  regime_ok: bool, last_date: date) -> tuple[Signal, float] | None:
        if len(bars) <= strat.warmup_bars:
            return None
        ev = strat.evaluate(bars)
        row = ev.iloc[-1]
        close = float(row["close"])
        pos = state.find(inst.symbol, strat.key)
        if pos is not None:
            held = int((bars.index > pd.Timestamp(pos.signal_date)).sum())
            reason = None
            if held >= 1 and bool(row["exit"]):
                reason = strat.describe_exit(row)
            elif held >= 1 and strat.max_hold_bars is not None and held >= strat.max_hold_bars:
                reason = strat.describe_time_exit()
            if reason is None:
                return None
            state.close(inst.symbol, strat.key)
            return Signal(self.market.key, inst, strat.key, strat.name, Side.SELL, last_date, close, reason), 0.0
        if bool(row["entry"]) and regime_ok:
            score = float(row["score"]) if pd.notna(row["score"]) else 0.0
            return Signal(self.market.key, inst, strat.key, strat.name, Side.BUY, last_date, close,
                          strat.describe_entry(row)), score
        return None

    @staticmethod
    def _with_stats(sig: Signal, stats: dict) -> Signal:
        g = stats.get("strategies", {}).get(sig.strategy_key)
        sym = stats.get("symbols", {}).get(sig.strategy_key, {}).get(sig.instrument.symbol)
        if g is not None and g.get("profit_factor") is None:
            g = {**g, "profit_factor": float("inf")}
        return Signal(
            sig.market, sig.instrument, sig.strategy_key, sig.strategy_name, sig.side, sig.bar_date, sig.close,
            sig.reason,
            symbol_stats=SymbolStats.from_dict(sym) if sym else (SymbolStats(0, 0.0, 0.0, 0.0) if g else None),
            strategy_stats=StrategyStats.from_dict(g) if g else None,
        )


def _trim(bars: pd.DataFrame | None, cutoff: date | None) -> pd.DataFrame | None:
    """장중이라 아직 확정되지 않은 오늘 일봉을 뺀다."""
    if bars is None or cutoff is None or bars.empty:
        return bars
    return bars[bars.index.date <= cutoff]
