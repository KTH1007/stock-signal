"""알림 문구 만들기. 모든 알림 끝에 과거 데이터 규칙이라는 안내를 붙인다."""
from __future__ import annotations

from typing import Callable

from signalapp import DISCLAIMER
from signalapp.domain import Side, Signal
from signalapp.indicators import fmt_price


def pct(x: float) -> str:
    return f"{x * 100:+.1f}%"


def format_signal(s: Signal) -> str:
    head = f"[{s.side.label}] {s.instrument.name}({s.instrument.symbol}) - {s.strategy_name}"
    lines = [head, f"  근거: {s.reason}"]
    if s.side is Side.BUY:
        lines.append(f"  기준가: {s.bar_date.isoformat()} 종가 {fmt_price(s.close)}, 다음 장 시작 때 검토")
    else:
        lines.append(f"  {s.bar_date.isoformat()} 종가 {fmt_price(s.close)}, 다음 장 시작 때 매도 검토")
    st = s.symbol_stats
    if st is not None and st.trades > 0:
        small = " (표본 적음)" if st.trades < 10 else ""
        lines.append(
            f"  이 종목 과거: {st.trades}회, 승률 {st.win_rate * 100:.0f}%, 평균 {pct(st.avg_return)}"
            f", 같은 기간 보유만 했으면 {pct(st.buy_hold_return)}{small}"
        )
    elif st is not None:
        lines.append("  이 종목 과거: 이 전략 신호가 나온 적 없음")
    g = s.strategy_stats
    if g is not None and g.trades > 0:
        lines.append(
            f"  전략 전체({g.period_start[:4]}~): {g.trades}회, 승률 {g.win_rate * 100:.0f}%, 평균 {pct(g.avg_return)}"
            f", 계좌 연 {pct(g.portfolio_cagr)} MDD {pct(g.portfolio_mdd)}"
            f" vs 지수 연 {pct(g.benchmark_cagr)} MDD {pct(g.benchmark_mdd)}"
        )
    if st is None and g is None:
        lines.append("  백테스트 통계 없음 (backtest 명령을 먼저 돌려 주세요)")
    return "\n".join(lines)


def build_messages(market_label: str, signals: list[Signal], max_length: int,
                   measure: Callable[[str], int] = len) -> list[tuple[str, str]]:
    """신호를 알림 여러 개로 나눈다. 각 알림 끝에 안내 문구가 붙는다.

    measure는 알림 채널이 길이를 재는 방식이다(ntfy는 UTF-8 바이트, 텔레그램은 글자 수).
    """
    if not signals:
        return []
    ordered = sorted(signals, key=lambda s: (s.side is not Side.SELL, s.strategy_key, s.instrument.symbol))
    footer = f"\n\n{DISCLAIMER}"
    budget = max(200, max_length - measure(footer) - 50)
    chunks: list[list[str]] = [[]]
    size = 0
    for s in ordered:
        block = format_signal(s)
        block_size = measure(block) + 2
        if chunks[-1] and size + block_size > budget:
            chunks.append([])
            size = 0
        chunks[-1].append(block)
        size += block_size
    n_buy = sum(1 for s in signals if s.side is Side.BUY)
    n_sell = len(signals) - n_buy
    date_str = max(s.bar_date for s in signals).isoformat()
    total = len(chunks)
    out = []
    for i, blocks in enumerate(chunks, start=1):
        part = f" ({i}/{total})" if total > 1 else ""
        title = f"{market_label} {date_str} 매수 {n_buy} 매도 {n_sell}{part}"
        out.append((title, "\n\n".join(blocks) + footer))
    return out


def build_quiet_message(market_label: str, bar_date, regime_ok: bool, held: int) -> tuple[str, str]:
    """신호가 없는 날에도 실행이 됐다는 걸 알 수 있게 보내는 짧은 알림."""
    reason = ("시장 필터 통과, 조건에 맞는 종목 없음" if regime_ok
              else "지수가 200일 평균선 아래라 새 매수는 막아 둔 상태")
    title = f"{market_label} {bar_date.isoformat()} 신호 없음"
    body = f"{bar_date.isoformat()} 종가 기준 매수, 매도 신호가 없습니다.\n{reason}\n가상 보유 종목 {held}개"
    return title, body
