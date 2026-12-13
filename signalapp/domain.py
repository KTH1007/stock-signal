"""도메인 모델. 외부 라이브러리나 I/O에 의존하지 않는다."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from enum import Enum


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"

    @property
    def label(self) -> str:
        return "매수" if self is Side.BUY else "매도"


@dataclass(frozen=True)
class Instrument:
    symbol: str
    name: str


@dataclass(frozen=True)
class Trade:
    """신호 하나가 만든 한 번의 왕복 거래. 체결은 신호 다음 날 시가 기준."""

    symbol: str
    strategy: str
    signal_date: date
    entry_date: date
    entry_price: float
    exit_date: date
    exit_price: float
    exit_reason: str
    net_return: float
    holding_bars: int
    score: float = 0.0
    is_open: bool = False


@dataclass(frozen=True)
class StrategyStats:
    """전략 하나를 시장 전체 종목에 돌린 결과."""

    strategy: str
    trades: int
    win_rate: float
    avg_return: float
    median_return: float
    profit_factor: float
    avg_holding_bars: float
    period_start: str
    period_end: str
    portfolio_cagr: float
    portfolio_mdd: float
    benchmark_cagr: float
    benchmark_mdd: float
    max_positions: int

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "StrategyStats":
        return cls(**d)


@dataclass(frozen=True)
class SymbolStats:
    """전략 하나를 종목 하나에 돌린 결과."""

    trades: int
    win_rate: float
    avg_return: float
    buy_hold_return: float

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "SymbolStats":
        return cls(**d)


@dataclass(frozen=True)
class Signal:
    market: str
    instrument: Instrument
    strategy_key: str
    strategy_name: str
    side: Side
    bar_date: date
    close: float
    reason: str
    symbol_stats: SymbolStats | None = None
    strategy_stats: StrategyStats | None = None


@dataclass
class Position:
    """앱이 보낸 매수 신호를 따라 산 것으로 가정한 가상 보유. 매도 신호를 내기 위해 쓴다."""

    symbol: str
    strategy: str
    signal_date: date
    signal_close: float

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "strategy": self.strategy,
            "signal_date": self.signal_date.isoformat(),
            "signal_close": self.signal_close,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Position":
        return cls(
            symbol=d["symbol"],
            strategy=d["strategy"],
            signal_date=date.fromisoformat(d["signal_date"]),
            signal_close=float(d["signal_close"]),
        )


@dataclass
class MarketState:
    last_bar_date: date | None = None
    positions: list[Position] = field(default_factory=list)

    def find(self, symbol: str, strategy: str) -> Position | None:
        for p in self.positions:
            if p.symbol == symbol and p.strategy == strategy:
                return p
        return None

    def open(self, position: Position) -> None:
        if self.find(position.symbol, position.strategy) is None:
            self.positions.append(position)

    def close(self, symbol: str, strategy: str) -> None:
        self.positions = [
            p for p in self.positions if not (p.symbol == symbol and p.strategy == strategy)
        ]
