"""백테스트 결과와 현재 가상 보유를 HTML 한 장으로 만든다(폰 브라우저로 열어 볼 수 있음)."""
from __future__ import annotations

import html
from pathlib import Path

from signalapp import DISCLAIMER
from signalapp.domain import MarketState
from signalapp.strategies import Strategy


def _pct(x) -> str:
    return "-" if x is None else f"{x * 100:+.1f}%"


def _svg(series: dict[str, list[list]], width: int = 640, height: int = 220) -> str:
    pts_all = [v for s in series.values() for _, v in s]
    if not pts_all:
        return ""
    lo, hi = min(pts_all), max(pts_all)
    span = (hi - lo) or 1.0
    colors = ["#2563eb", "#16a34a", "#9ca3af"]
    lines, legend = [], []
    for ci, (name, pts) in enumerate(series.items()):
        if len(pts) < 2:
            continue
        n = len(pts) - 1
        coords = " ".join(f"{i / n * (width - 10) + 5:.1f},{height - 20 - (v - lo) / span * (height - 30):.1f}"
                          for i, (_, v) in enumerate(pts))
        color = colors[ci % len(colors)]
        lines.append(f'<polyline fill="none" stroke="{color}" stroke-width="1.5" points="{coords}"/>')
        legend.append(f'<span style="color:{color}">{html.escape(name)}</span>')
    return (f'<svg viewBox="0 0 {width} {height}" width="100%">{"".join(lines)}</svg>'
            f'<div class="legend">{" ".join(legend)}</div>')


def render(label: str, payload: dict | None, state: MarketState, strategies: list[Strategy]) -> str:
    names = {s.key: s.name for s in strategies}
    rows, chart = [], {}
    if payload:
        for key, st in payload.get("strategies", {}).items():
            pf = st.get("profit_factor")
            rows.append(
                "<tr>" + "".join(f"<td>{c}</td>" for c in [
                    html.escape(names.get(key, key)), st["trades"], f"{st['win_rate'] * 100:.0f}%",
                    _pct(st["avg_return"]), "-" if pf is None else f"{pf:.2f}", f"{st['avg_holding_bars']:.1f}",
                    _pct(st["portfolio_cagr"]), _pct(st["portfolio_mdd"]),
                    _pct(st["benchmark_cagr"]), _pct(st["benchmark_mdd"]),
                ]) + "</tr>")
            chart[names.get(key, key)] = payload.get("equity", {}).get(key, [])
        chart["지수 보유"] = payload.get("benchmark", [])
    pos_rows = "".join(
        f"<tr><td>{html.escape(p.symbol)}</td><td>{html.escape(names.get(p.strategy, p.strategy))}</td>"
        f"<td>{p.signal_date}</td><td>{p.signal_close:,.2f}</td></tr>" for p in state.positions)
    period = f"{payload['strategies'][next(iter(payload['strategies']))]['period_start']} ~ " \
             f"{payload['strategies'][next(iter(payload['strategies']))]['period_end']}" if payload and payload.get("strategies") else "백테스트 전"
    assumptions = payload.get("assumptions", {}) if payload else {}
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(label)} 매매 신호</title>
<style>body{{font-family:sans-serif;margin:16px;line-height:1.5}}table{{border-collapse:collapse;font-size:13px}}
td,th{{border:1px solid #ddd;padding:4px 6px;text-align:right}}td:first-child,th:first-child{{text-align:left}}
.warn{{background:#fff7ed;border:1px solid #fdba74;padding:8px;border-radius:6px}}.legend span{{margin-right:12px}}</style>
</head><body>
<h2>{html.escape(label)} 매매 신호</h2>
<p class="warn">{html.escape(DISCLAIMER)} {html.escape(assumptions.get('survivorship_bias', ''))}</p>
<h3>백테스트 ({html.escape(period)})</h3>
<table><tr><th>전략</th><th>거래</th><th>승률</th><th>평균</th><th>손익비</th><th>보유일</th>
<th>계좌 연수익</th><th>계좌 MDD</th><th>지수 연수익</th><th>지수 MDD</th></tr>{''.join(rows)}</table>
<p>체결: {html.escape(str(assumptions.get('fill', '-')))}, 비용 매수 {_pct(assumptions.get('buy_cost'))} 매도 {_pct(assumptions.get('sell_cost'))},
동시 보유 최대 {assumptions.get('max_positions', '-')}종목</p>
{_svg(chart)}
<h3>신호를 따랐다고 가정한 보유</h3>
<table><tr><th>종목</th><th>전략</th><th>신호일</th><th>신호일 종가</th></tr>{pos_rows or '<tr><td colspan="4">없음</td></tr>'}</table>
</body></html>"""


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
