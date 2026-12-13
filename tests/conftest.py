from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from signalapp.domain import Instrument
from signalapp.ports import PriceSource, UniverseSource


def make_bars(closes, start="2020-01-01", opens=None) -> pd.DataFrame:
    closes = np.asarray(closes, dtype=float)
    idx = pd.bdate_range(start, periods=len(closes))
    opens = closes if opens is None else np.asarray(opens, dtype=float)
    return pd.DataFrame({"Open": opens, "High": np.maximum(opens, closes) * 1.01,
                         "Low": np.minimum(opens, closes) * 0.99, "Close": closes,
                         "Volume": np.full(len(closes), 1000.0)}, index=idx)


class FakePrices(PriceSource):
    def __init__(self, data: dict[str, pd.DataFrame]):
        self.data = data
        self.calls: list[list[str]] = []

    def daily_bars(self, symbols, start: date):
        self.calls.append(list(symbols))
        return {s: self.data[s][self.data[s].index >= pd.Timestamp(start)] for s in symbols if s in self.data}


class FakeUniverse(UniverseSource):
    def __init__(self, items):
        self.items = items

    def instruments(self):
        return list(self.items)


@pytest.fixture
def uptrend():
    # 260일 완만한 상승
    return np.linspace(100, 160, 260)


@pytest.fixture
def instruments():
    return [Instrument("AAA", "에이"), Instrument("BBB", "비")]
