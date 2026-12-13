"""종목 목록 후보 소스 점검(임시)."""
from __future__ import annotations

import json
import re

import requests

UA_BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
UA_BOT = "stock-signal-bot/0.1 (personal research script; python-requests)"


def show(label, fn):
    try:
        print(label, fn())
    except Exception as e:
        print(label, "error", repr(e)[:300])


def run() -> None:
    def wiki(ua):
        r = requests.get("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", headers={"User-Agent": ua}, timeout=20)
        return r.status_code, len(r.content), 'id="constituents"' in r.text

    show("wiki browser-ua:", lambda: wiki(UA_BROWSER))
    show("wiki bot-ua:", lambda: wiki(UA_BOT))

    def datasets():
        r = requests.get("https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv", timeout=20)
        lines = r.text.splitlines()
        return r.status_code, len(lines), lines[:3]

    show("datasets csv:", datasets)

    def m_naver():
        r = requests.get("https://m.stock.naver.com/api/stocks/marketValue/KOSPI", params={"page": 1, "pageSize": 5},
                         headers={"User-Agent": UA_BROWSER}, timeout=15)
        try:
            j = r.json()
        except Exception:
            return r.status_code, r.text[:200]
        stocks = j.get("stocks", [])
        return r.status_code, list(j.keys()), json.dumps(stocks[:2], ensure_ascii=False)[:900]

    show("m.naver marketValue:", m_naver)

    def new_page():
        r = requests.get("https://finance.naver.com/sise/sise_market_sum.naver", params={"sosok": 0, "page": 1},
                         headers={"User-Agent": UA_BROWSER}, timeout=15)
        t = r.content.decode("utf-8", errors="replace")
        codes = re.findall(r'"(?:itemCode|code|stockCode)"\s*:\s*"([0-9A-Z]{6})"', t)
        hrefs = re.findall(r'/item/main\.naver\?code=([0-9A-Z]{6})', t)
        i = t.find("005930")
        return (r.status_code, "__NEXT_DATA__" in t, len(codes), codes[:5], len(hrefs),
                t[max(0, i - 200):i + 200].replace("\n", " ") if i >= 0 else "no 005930")

    show("sise new page:", new_page)
