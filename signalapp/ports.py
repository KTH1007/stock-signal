"""바깥 세계와의 경계(포트). 서비스는 이 인터페이스에만 의존한다(DIP)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date

import pandas as pd

from signalapp.domain import Instrument, MarketState


class PriceSource(ABC):
    """일봉 시세. 반환 DataFrame은 날짜 오름차순 index(tz 없음)와 Open, High, Low, Close, Volume 열."""

    @abstractmethod
    def daily_bars(self, symbols: list[str], start: date) -> dict[str, pd.DataFrame]: ...


class UniverseSource(ABC):
    @abstractmethod
    def instruments(self) -> list[Instrument]: ...


class Notifier(ABC):
    max_length: int = 3500

    def measure(self, text: str) -> int:
        """max_length와 같은 단위로 본문 길이를 잰다. 기본은 글자 수."""
        return len(text)

    @abstractmethod
    def send(self, title: str, body: str) -> None: ...


class StateStore(ABC):
    @abstractmethod
    def load(self, market: str) -> MarketState: ...

    @abstractmethod
    def save(self, market: str, state: MarketState) -> None: ...


class StatsStore(ABC):
    @abstractmethod
    def load(self, market: str) -> dict | None: ...

    @abstractmethod
    def save(self, market: str, payload: dict) -> None: ...
