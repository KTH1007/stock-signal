"""데이터 소스 점검. 각 소스에 붙어서 응답 코드와 파싱 결과 개수만 출력한다."""
from __future__ import annotations

from datetime import date, timedelta

import requests

from signalapp.adapters.prices import USER_AGENT, NaverPriceSource, YahooPriceSource, parse_naver_chart
from signalapp.adapters.universe import NaverMarketCap, WikipediaSp500, parse_naver_market_sum


def run() -> None:
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    try:
        r = s.get(NaverMarketCap.URL, params={"sosok": 0, "page": 1}, timeout=15)
        html = r.content.decode("euc-kr", errors="replace")
        items = parse_naver_market_sum(html)
        print(f"naver market_sum: status={r.status_code} bytes={len(r.content)} parsed={len(items)} "
              f"has_tltle={'tltle' in html} first={items[:2]}")
        if not items:
            i = html.find("main.naver?code=")
            print("snippet:", html[max(0, i - 120):i + 160].replace("\n", " ") if i >= 0 else html[:300])
    except Exception as e:
        print("naver market_sum error:", repr(e))
    try:
        r = s.get(NaverPriceSource.URL, params={"timeframe": "day", "count": 5, "requestType": 0,
                                                "symbol": "005930"}, timeout=15)
        print(f"naver chart: status={r.status_code} rows={len(parse_naver_chart(r.text))}")
    except Exception as e:
        print("naver chart error:", repr(e))
    try:
        print("wikipedia sp500:", len(WikipediaSp500().instruments()))
    except Exception as e:
        print("wikipedia error:", repr(e))
    try:
        got = YahooPriceSource().daily_bars(["SPY", "AAPL"], date.today() - timedelta(days=20))
        print("yahoo:", {k: len(v) for k, v in got.items()})
    except Exception as e:
        print("yahoo error:", repr(e))
