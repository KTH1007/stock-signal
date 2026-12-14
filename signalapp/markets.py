"""시장별 설정. 시장을 추가하려면 MarketConfig를 하나 더 만들면 된다."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from signalapp.adapters.prices import NaverPriceSource, YahooPriceSource
from signalapp.adapters.universe import (CachedUniverse, CompositeUniverse, DatasetsSp500, FallbackUniverse,
                                         FileUniverse, NaverMarketCap, WikipediaSp500)
from signalapp.costs import KR_COSTS, US_COSTS, CostModel
from signalapp.domain import Instrument
from signalapp.ports import PriceSource, UniverseSource


@dataclass(frozen=True)
class TradingSession:
    """장 마감 시각. 장중에 돌리면 오늘 일봉이 아직 확정 전이라 신호 계산에서 빼야 한다."""
    tz: str
    close: time
    settle_minutes: int = 20

    def last_complete_date(self, now: datetime) -> date:
        local = now.astimezone(ZoneInfo(self.tz))
        settled = (datetime.combine(local.date(), self.close) + timedelta(minutes=self.settle_minutes)).time()
        return local.date() if local.time() >= settled else local.date() - timedelta(days=1)


KR_SESSION = TradingSession("Asia/Seoul", time(15, 30))
US_SESSION = TradingSession("America/New_York", time(16, 0))


@dataclass(frozen=True)
class MarketConfig:
    key: str
    label: str
    price_source: PriceSource
    universe: UniverseSource
    benchmark: Instrument
    costs: CostModel
    max_positions: int = 10
    session: TradingSession | None = None


def us_market(data_dir: Path, max_positions: int = 10, universe_file: Path | None = None) -> MarketConfig:
    universe: UniverseSource = (FileUniverse(universe_file) if universe_file
                                else CachedUniverse(FallbackUniverse(WikipediaSp500(), DatasetsSp500(), min_count=400),
                                                 data_dir / "universe_us.csv"))
    return MarketConfig(
        key="us", label="미장", price_source=YahooPriceSource(), universe=universe,
        benchmark=Instrument("SPY", "SPDR S&P 500 ETF"), costs=US_COSTS, max_positions=max_positions,
        session=US_SESSION,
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
        session=KR_SESSION,
    )
