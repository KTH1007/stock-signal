"""대상 종목 목록 어댑터. 받아 온 목록은 파일로 캐시해 두고, 실패하면 캐시를 쓴다."""
from __future__ import annotations

import csv
import logging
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


def parse_naver_market_value(payload: dict) -> list[Instrument]:
    """네이버 증권 모바일 API(시가총액 순) 응답에서 주식만 뽑는다. ETF 등은 stockEndType이 다르다."""
    out = []
    for s in payload.get("stocks", []):
        if s.get("stockEndType", "stock") != "stock":
            continue
        code = str(s.get("itemCode", "")).strip()
        name = str(s.get("stockName", "")).strip()
        if code and name:
            out.append(Instrument(code, name))
    return out


def is_common_stock(item: Instrument) -> bool:
    """우선주(코드 끝자리가 0이 아님)와 스팩을 뺀다."""
    if not item.symbol.endswith("0"):
        return False
    if "스팩" in item.name:
        return False
    return True


class NaverMarketCap(UniverseSource):
    """네이버 증권 시가총액 순위(모바일 API). KOSPI 또는 KOSDAQ 상위 top개 보통주. 로그인 없음, 비공식."""

    URL = "https://m.stock.naver.com/api/stocks/marketValue/{market}"

    def __init__(self, market: str = "KOSPI", top: int = 200, page_size: int = 100,
                 session: requests.Session | None = None):
        self.market = market.upper()
        if self.market not in ("KOSPI", "KOSDAQ"):
            raise ValueError(f"지원하지 않는 시장: {market}")
        self.top = top
        self.page_size = page_size
        self.session = session or requests.Session()
        self.session.headers.setdefault("User-Agent", USER_AGENT)

    def instruments(self) -> list[Instrument]:
        items: list[Instrument] = []
        page = 1
        while len(items) < self.top and page <= 30:
            r = self.session.get(self.URL.format(market=self.market),
                                 params={"page": page, "pageSize": self.page_size}, timeout=15)
            r.raise_for_status()
            found = parse_naver_market_value(r.json())
            if not found:
                break
            items.extend(i for i in found if is_common_stock(i))
            page += 1
        return items[: self.top]


class FallbackUniverse(UniverseSource):
    """앞 소스가 실패하거나 너무 적게 주면 다음 소스를 쓴다."""

    def __init__(self, *sources: UniverseSource, min_count: int = 1):
        self.sources = sources
        self.min_count = min_count

    def instruments(self) -> list[Instrument]:
        last_error: Exception | None = None
        for s in self.sources:
            try:
                items = s.instruments()
                if len(items) >= self.min_count:
                    return items
                log.warning("%s: %d개만 받아서 다음 소스로", type(s).__name__, len(items))
            except Exception as e:
                last_error = e
                log.warning("%s 실패: %s", type(s).__name__, e)
        raise RuntimeError(f"모든 종목 목록 소스가 실패했습니다: {last_error}")


class DatasetsSp500(UniverseSource):
    """GitHub datasets/s-and-p-500-companies CSV. 위키백과가 안 될 때 대체용."""

    URL = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"

    def instruments(self) -> list[Instrument]:
        r = requests.get(self.URL, headers={"User-Agent": USER_AGENT}, timeout=20)
        r.raise_for_status()
        rows = csv.DictReader(StringIO(r.text))
        return [Instrument(row["Symbol"].strip().replace(".", "-"), row["Security"].strip()) for row in rows]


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
