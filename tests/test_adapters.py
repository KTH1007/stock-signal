from datetime import date
from pathlib import Path

import pandas as pd
import pytest
import requests

from signalapp.adapters.notifiers import ConsoleNotifier, NtfyNotifier, TelegramNotifier
from signalapp.adapters.prices import normalize, parse_naver_chart
from signalapp.adapters.storage import JsonStateStore, JsonStatsStore
from signalapp.adapters.universe import (CachedUniverse, FallbackUniverse, NaverMarketCap, is_common_stock,
                                         parse_naver_market_value, read_csv, write_csv)
from signalapp.domain import Instrument, MarketState, Position
from tests.conftest import FakeUniverse

FIX = Path(__file__).parent / "fixtures"


def test_parse_naver_chart():
    df = parse_naver_chart((FIX / "naver_chart.xml").read_text(encoding="utf-8"))
    assert list(df.columns) == ["Open", "High", "Low", "Close", "Volume"]
    assert len(df) == 3
    assert pd.isna(df["Open"].iloc[0])          # 시가 0은 결측으로
    assert df["Close"].iloc[-1] == 56800
    assert df.index[-1] == pd.Timestamp("2024-12-04")


def test_normalize_drops_tz_and_duplicates():
    idx = pd.DatetimeIndex(["2024-01-02 00:00", "2024-01-02 00:00", "2024-01-03"]).tz_localize("America/New_York")
    df = pd.DataFrame({"Open": [1, 1, 2], "High": [1, 1, 2], "Low": [1, 1, 2], "Close": [1, 1.5, 2],
                       "Volume": [1, 1, 1]}, index=idx)
    out = normalize(df)
    assert out.index.tz is None and len(out) == 2 and out["Close"].iloc[0] == 1.5


def _market_value():
    import json
    return json.loads((FIX / "naver_market_value.json").read_text(encoding="utf-8"))


def test_parse_naver_market_value_and_filter():
    items = parse_naver_market_value(_market_value())
    assert [i.symbol for i in items] == ["005930", "000660", "005935", "0126Z0", "123410"]  # ETF 제외
    kept = [i.symbol for i in items if is_common_stock(i)]
    assert kept == ["005930", "000660", "0126Z0"]


class JsonResp:
    def __init__(self, payload, status=200):
        self.payload, self.status_code = payload, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self.payload


class PagedSession:
    def __init__(self, pages):
        self.pages, self.headers, self.calls = pages, {}, []

    def get(self, url, params=None, timeout=None):
        self.calls.append(params["page"])
        return JsonResp(self.pages[params["page"] - 1] if params["page"] <= len(self.pages) else {"stocks": []})


def test_naver_market_cap_pages_until_top():
    sess = PagedSession([_market_value(), _market_value()])
    items = NaverMarketCap("KOSPI", top=5, session=sess).instruments()
    assert len(items) == 5 and sess.calls == [1, 2]
    sess2 = PagedSession([_market_value()])
    assert len(NaverMarketCap("KOSPI", top=50, session=sess2).instruments()) == 3  # 빈 페이지에서 멈춤


def test_fallback_universe():
    class Boom(FakeUniverse):
        def instruments(self):
            raise ConnectionError("503")

    few = FakeUniverse([Instrument("A", "a")])
    many = FakeUniverse([Instrument(str(i), str(i)) for i in range(5)])
    assert len(FallbackUniverse(Boom([]), few, many, min_count=3).instruments()) == 5
    import pytest
    with pytest.raises(RuntimeError):
        FallbackUniverse(Boom([]), Boom([])).instruments()


def test_cached_universe_falls_back(tmp_path):
    cache = tmp_path / "u.csv"
    good = CachedUniverse(FakeUniverse([Instrument("A", "에이")]), cache)
    assert good.instruments()[0].symbol == "A"

    class Broken(FakeUniverse):
        def instruments(self):
            raise ConnectionError("down")

    assert CachedUniverse(Broken([]), cache).instruments()[0].name == "에이"


def test_csv_roundtrip(tmp_path):
    p = tmp_path / "x.csv"
    write_csv(p, [Instrument("005930", "삼성전자")])
    assert read_csv(p) == [Instrument("005930", "삼성전자")]


def test_state_store_roundtrip(tmp_path):
    store = JsonStateStore(tmp_path)
    assert store.load("kr").positions == []
    st = MarketState(date(2024, 1, 5), [Position("005930", "pullback", date(2024, 1, 4), 70000.0)])
    store.save("kr", st)
    back = store.load("kr")
    assert back.last_bar_date == date(2024, 1, 5)
    assert back.positions[0].signal_close == 70000.0


def test_stats_store_roundtrip(tmp_path):
    s = JsonStatsStore(tmp_path)
    assert s.load("us") is None
    s.save("us", {"a": 1})
    assert s.load("us") == {"a": 1}


class FakeResponse:
    def __init__(self, status_code=200, headers=None):
        self.status_code = status_code
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Error")


class FakeSession:
    def __init__(self, statuses=None):
        self.posts = []
        self.statuses = list(statuses or [])

    def post(self, url, json=None, timeout=None):
        self.posts.append((url, json))
        return FakeResponse(self.statuses.pop(0) if self.statuses else 200)


def test_ntfy_posts_json_with_unicode_title():
    sess = FakeSession()
    NtfyNotifier("my-secret-topic", session=sess).send("국장 신호", "본문")
    url, body = sess.posts[0]
    assert url == "https://ntfy.sh"
    assert body["topic"] == "my-secret-topic" and body["title"] == "국장 신호"


def test_telegram_posts():
    sess = FakeSession()
    TelegramNotifier("tok", "42", session=sess).send("제목", "본문")
    url, body = sess.posts[0]
    assert url.endswith("/bottok/sendMessage") and body["chat_id"] == "42" and "본문" in body["text"]


def test_console_notifier_records():
    c = ConsoleNotifier()
    c.send("t", "b")
    assert c.sent == [("t", "b")]


def test_ntfy_requires_topic():
    import pytest
    with pytest.raises(ValueError):
        NtfyNotifier("")


class ChartSession:
    """종목마다 다른 응답: 정상, 예외, 빈 응답."""

    def __init__(self):
        self.headers = {}

    def get(self, url, params=None, timeout=None):
        sym = params["symbol"]
        if sym == "DOWN":
            raise ConnectionError("down")

        class R:
            status_code = 200
            text = (FIX / "naver_chart.xml").read_text(encoding="utf-8") if sym == "005930" else "<protocol/>"

            def raise_for_status(self):
                pass
        return R()


def test_naver_price_source_survives_failures():
    from signalapp.adapters.prices import NaverPriceSource
    src = NaverPriceSource(pause_sec=0, session=ChartSession())
    out = src.daily_bars(["005930", "DOWN", "999990"], date(2024, 1, 1))
    assert list(out) == ["005930"]


def test_yahoo_retries_missing(monkeypatch):
    from signalapp.adapters import prices
    calls = []

    def fake(self, symbols, start):
        calls.append(list(symbols))
        bars = pd.DataFrame({"Open": [1.0], "High": [1.0], "Low": [1.0], "Close": [1.0], "Volume": [1.0]},
                            index=pd.DatetimeIndex(["2024-01-02"]))
        return {s: bars for s in symbols if not (s == "SPY" and len(calls) == 1)}

    monkeypatch.setattr(prices.YahooPriceSource, "_download", fake)
    out = prices.YahooPriceSource(retry_pause_sec=0).daily_bars(["SPY", "AAPL"], date(2024, 1, 1))
    assert set(out) == {"SPY", "AAPL"} and calls == [["SPY", "AAPL"], ["SPY"]]


def test_ntfy_retries_on_server_error_then_succeeds():
    sess = FakeSession([500, 429, 200])
    NtfyNotifier("t", session=sess, backoff_sec=0).send("제목", "본문")
    assert len(sess.posts) == 3


def test_ntfy_gives_up_after_retries():
    sess = FakeSession([500, 500, 500])
    with pytest.raises(requests.HTTPError):
        NtfyNotifier("t", session=sess, retries=2, backoff_sec=0).send("제목", "본문")
    assert len(sess.posts) == 3


def test_ntfy_does_not_retry_client_error():
    sess = FakeSession([400])
    with pytest.raises(requests.HTTPError):
        NtfyNotifier("t", session=sess, backoff_sec=0).send("제목", "본문")
    assert len(sess.posts) == 1
