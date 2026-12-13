"""시장별 설정. 시장을 추가하려면 MarketConfig를 하나 더 만들면 된다."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from signalapp.adapters.prices import NaverPriceSource, YahooPriceSource
from signalapp.adapters.universe import (CachedUniverse, CompositeUniverse, DatasetsSp500, FallbackUniverse,
                                         FileUniverse, NaverMarketCap, WikipediaSp500)
from signalapp.costs import KR_COSTS, US_COSTS, CostModel
from signalapp.domain import Instrument
from signalapp.ports import PriceSource, UniverseSource


@dataclass(frozen=True)
class MarketConfig:
    key: str
    label: str
    price_source: PriceSource
    universe: UniverseSource
    benchmark: Instrument
    costs: CostModel
    max_positions: int = 10


def us_market(data_dir: Path, max_positions: int = 10, universe_file: Path | None = None) -> MarketConfig:
    universe: UniverseSource = (FileUniverse(universe_file) if universe_file
                                else CachedUniverse(FallbackUniverse(WikipediaSp500(), DatasetsSp500(), min_count=400),
                                                 data_dir / "universe_us.csv"))
    return MarketConfig(
        key="us", label="미장", price_source=YahooPriceSource(), universe=universe,
        benchmark=Instrument("SPY", "SPDR S&P 500 ETF"), costs=US_COSTS, max_positions=max_positions,
    )


def kr_market(data_dir: Path, max_positions: int = 10, top: int = 200, include_kosdaq: int = 0,
              universe_file: Path | None = None) -> MarketConfig:
    if universe_file:
        universe: UniverseSource = FileUniverse(universe_file)
    else:
        sources: list[UniverseSource] = [NaverMarketCap("KOSPI", top)]
        if include_kosdaq > 0:
            sources.append(NaverMarketCap("KOSDAQ", include_kosdaq))
        universe = CachedUniverse(CompositeUniverse(*sources), data_dir / "universe_kr.csv")
    return MarketConfig(
        key="kr", label="국장", price_source=NaverPriceSource(), universe=universe,
        benchmark=Instrument("069500", "KODEX 200"), costs=KR_COSTS, max_positions=max_positions,
    )
