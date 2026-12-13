"""데이터 소스 점검. 각 소스에 붙어서 응답 코드와 파싱 결과 개수만 출력한다."""
from __future__ import annotations

from datetime import date, timedelta

import requests

from signalapp.adapters.prices import USER_AGENT, NaverPriceSource, YahooPriceSource, parse_naver_chart
from signalapp.adapters.universe import DatasetsSp500, NaverMarketCap, WikipediaSp500


def run() -> None:
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    try:
        items = NaverMarketCap("KOSPI", 200).instruments()
        print(f"naver kospi top: {len(items)} first={items[:3]}")
    except Exception as e:
        print("naver kospi error:", repr(e))
    try:
        r = s.get(NaverPriceSource.URL, params={"timeframe": "day", "count": 5, "requestType": 0,
                                                "symbol": "005930"}, timeout=15)
        print(f"naver chart: status={r.status_code} rows={len(parse_naver_chart(r.text))}")
    except Exception as e:
        print("naver chart error:", repr(e))
    try:
        got = NaverPriceSource(pause_sec=0).daily_bars(["005930", "999990"], date.today() - timedelta(days=20))
        print("naver missing-code check:", {k: len(v) for k, v in got.items()})
    except Exception as e:
        print("naver missing-code error:", repr(e))
    try:
        got = YahooPriceSource(retry_pause_sec=1).daily_bars(["AAPL", "ZZZZQX"], date.today() - timedelta(days=20))
        print("yahoo missing-ticker check:", {k: len(v) for k, v in got.items()})
    except Exception as e:
        print("yahoo missing-ticker error:", repr(e))
    for src in (WikipediaSp500(), DatasetsSp500()):
        try:
            print(type(src).__name__, len(src.instruments()))
        except Exception as e:
            print(type(src).__name__, "error:", repr(e))
    try:
        got = YahooPriceSource().daily_bars(["SPY", "AAPL"], date.today() - timedelta(days=20))
        print("yahoo:", {k: len(v) for k, v in got.items()})
    except Exception as e:
        print("yahoo error:", repr(e))
