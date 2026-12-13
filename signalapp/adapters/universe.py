"""대상 종목 목록 어댑터. 받아 온 목록은 파일로 캐시해 두고, 실패하면 캐시를 쓴다."""
from __future__ import annotations

import csv
import logging
import re
from io import StringIO
from pathlib import Path

import requests

from signalapp.adapters.prices import USER_AGENT
from signalapp.domain import Instrument
from signalapp.ports import UniverseSource

log = logging.getLogger(__name__)


def write_csv(path: Path, items: list[Instrument]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "name"])
        for it in items:
            w.writerow([it.symbol, it.name])


def read_csv(path: Path) -> list[Instrument]:
    with path.open(encoding="utf-8") as f:
        return [Instrument(r["symbol"].strip(), r["name"].strip()) for r in csv.DictReader(f)]


class FileUniverse(UniverseSource):
    """직접 만든 CSV(symbol,name). 관심 종목만 보고 싶을 때 쓴다."""

    def __init__(self, path: Path):
        self.path = path

    def instruments(self) -> list[Instrument]:
        return read_csv(self.path)


class CachedUniverse(UniverseSource):
    """받아 오기에 성공하면 캐시를 갱신하고, 실패하면 마지막 캐시를 쓴다."""

    def __init__(self, inner: UniverseSource, cache_path: Path):
        self.inner = inner
        self.cache_path = cache_path

    def instruments(self) -> list[Instrument]:
        try:
            items = self.inner.instruments()
            if items:
                write_csv(self.cache_path, items)
                return items
        except Exception as e:
            log.warning("종목 목록 받아 오기 실패, 캐시 사용: %s", e)
        if self.cache_path.exists():
            return read_csv(self.cache_path)
        raise RuntimeError(f"종목 목록을 받지 못했고 캐시({self.cache_path})도 없습니다")


class WikipediaSp500(UniverseSource):
    """S&P 500 구성 종목(위키백과 영문판). 현재 구성 종목이라 과거 백테스트에 생존 편향이 있다."""

    URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"

    def instruments(self) -> list[Instrument]:
        import pandas as pd

        r = requests.get(self.URL, headers={"User-Agent": USER_AGENT}, timeout=20)
        r.raise_for_status()
        table = pd.read_html(StringIO(r.text), attrs={"id": "constituents"})[0]
        return [
            Instrument(str(s).strip().replace(".", "-"), str(n).strip())
            for s, n in zip(table["Symbol"], table["Security"])
        ]


_NAVER_ROW = re.compile(r'<a href="/item/main\.naver\?code=([0-9A-Z]{6})" class="tltle">([^<]+)</a>')


def parse_naver_market_sum(html: str) -> list[Instrument]:
    return [Instrument(code, name.strip()) for code, name in _NAVER_ROW.findall(html)]


def is_common_stock(item: Instrument) -> bool:
    """우선주(코드 끝자리가 0이 아님)와 스팩을 뺀다."""
    if not item.symbol.endswith("0"):
        return False
    if "스팩" in item.name:
        return False
    return True


class NaverMarketCap(UniverseSource):
    """네이버 금융 시가총액 순위. KOSPI(sosok=0) 또는 KOSDAQ(sosok=1) 상위 top개 보통주."""

    URL = "https://finance.naver.com/sise/sise_market_sum.naver"

    def __init__(self, market: str = "KOSPI", top: int = 200, session: requests.Session | None = None):
        self.sosok = {"KOSPI": 0, "KOSDAQ": 1}[market.upper()]
        self.top = top
        self.session = session or requests.Session()
        self.session.headers.setdefault("User-Agent", USER_AGENT)

    def instruments(self) -> list[Instrument]:
        items: list[Instrument] = []
        page = 1
        while len(items) < self.top and page <= 40:
            r = self.session.get(self.URL, params={"sosok": self.sosok, "page": page}, timeout=15)
            r.raise_for_status()
            html = r.content.decode("euc-kr", errors="replace")
            found = parse_naver_market_sum(html)
            if not found:
                break
            items.extend(i for i in found if is_common_stock(i))
            page += 1
        return items[: self.top]


class CompositeUniverse(UniverseSource):
    def __init__(self, *sources: UniverseSource):
        self.sources = sources

    def instruments(self) -> list[Instrument]:
        seen, out = set(), []
        for s in self.sources:
            for it in s.instruments():
                if it.symbol not in seen:
                    seen.add(it.symbol)
                    out.append(it)
        return out
