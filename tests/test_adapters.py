from datetime import date
from pathlib import Path

import pandas as pd

from signalapp.adapters.notifiers import ConsoleNotifier, NtfyNotifier, TelegramNotifier
from signalapp.adapters.prices import normalize, parse_naver_chart
from signalapp.adapters.storage import JsonStateStore, JsonStatsStore
from signalapp.adapters.universe import (CachedUniverse, is_common_stock, parse_naver_market_sum, read_csv,
                                         write_csv)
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


def test_parse_naver_market_sum_and_filter():
    items = parse_naver_market_sum((FIX / "naver_market_sum.html").read_text(encoding="utf-8"))
    assert [i.symbol for i in items] == ["005930", "000660", "005935", "0126Z0", "123410"]
    kept = [i.symbol for i in items if is_common_stock(i)]
    assert kept == ["005930", "000660", "0126Z0"]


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
    def raise_for_status(self):
        pass


class FakeSession:
    def __init__(self):
        self.posts = []

    def post(self, url, json=None, timeout=None):
        self.posts.append((url, json))
        return FakeResponse()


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
