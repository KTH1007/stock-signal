from datetime import date

import numpy as np
import pandas as pd

from signalapp import DISCLAIMER
from signalapp.adapters.notifiers import ConsoleNotifier
from signalapp.adapters.storage import JsonStateStore, JsonStatsStore
from signalapp.costs import CostModel
from signalapp.domain import Instrument, Side
from signalapp.markets import MarketConfig
from signalapp.message import build_messages
from signalapp.services import BacktestService, SignalService
from signalapp.strategies import PullbackRsi2, RegimeFilter, default_strategies
from tests.conftest import FakePrices, FakeUniverse, make_bars


def _market(prices, items):
    return MarketConfig("kr", "국장", prices, FakeUniverse(items), Instrument("BENCH", "지수"),
                        CostModel(0.0, 0.0), max_positions=5)


def _data(n_extra_closes):
    up = list(np.linspace(100, 160, 260))
    bench = make_bars(list(np.linspace(100, 200, 260 + len(n_extra_closes))))
    aaa = make_bars(up + n_extra_closes)
    flat = make_bars(list(np.full(260 + len(n_extra_closes), 50.0)))
    return {"BENCH": bench, "AAA": aaa, "BBB": flat}


ITEMS = [Instrument("AAA", "에이"), Instrument("BBB", "비")]


def _service(tmp_path, data, today, notifier=None, strategies=None):
    m = _market(FakePrices(data), ITEMS)
    return SignalService(m, strategies or [PullbackRsi2()], RegimeFilter(), JsonStateStore(tmp_path),
                         JsonStatsStore(tmp_path), notifier or ConsoleNotifier(), today=today)


def test_buy_then_sell_flow(tmp_path):
    notifier = ConsoleNotifier()
    day1 = _data([150.0])
    today = day1["AAA"].index[-1].date()
    sigs = _service(tmp_path, day1, today, notifier).run()
    assert [(s.instrument.symbol, s.side) for s in sigs] == [("AAA", Side.BUY)]
    assert DISCLAIMER in notifier.sent[0][1]
    assert "백테스트 통계 없음" in notifier.sent[0][1]
    assert JsonStateStore(tmp_path).load("kr").positions[0].symbol == "AAA"

    # 같은 날 다시 돌리면 아무것도 하지 않는다
    assert _service(tmp_path, day1, today, notifier).run() == []

    day2 = _data([150.0, 140.0])
    sigs2 = _service(tmp_path, day2, day2["AAA"].index[-1].date(), notifier).run()
    assert sigs2 == []  # 아직 5일선 아래

    day3 = _data([150.0, 140.0, 170.0])
    sigs3 = _service(tmp_path, day3, day3["AAA"].index[-1].date(), notifier).run()
    assert [(s.instrument.symbol, s.side) for s in sigs3] == [("AAA", Side.SELL)]
    assert JsonStateStore(tmp_path).load("kr").positions == []


def test_regime_off_blocks_buy(tmp_path):
    data = _data([150.0])
    n = len(data["BENCH"])
    data["BENCH"] = make_bars(list(np.full(n - 1, 200.0)) + [100.0])
    sigs = _service(tmp_path, data, data["AAA"].index[-1].date()).run()
    assert sigs == []


def test_stale_symbol_is_skipped(tmp_path):
    data = _data([150.0])
    data["AAA"] = data["AAA"].iloc[:-1]
    assert _service(tmp_path, data, data["BENCH"].index[-1].date()).run() == []


def test_dry_run_does_not_save(tmp_path):
    data = _data([150.0])
    _service(tmp_path, data, data["AAA"].index[-1].date()).run(save=False)
    assert JsonStateStore(tmp_path).load("kr").last_bar_date is None


def test_backtest_then_signal_has_stats(tmp_path):
    rng = np.random.default_rng(7)
    n = 900
    walk = 100 * np.exp(np.cumsum(rng.normal(0.0006, 0.02, n)))
    data = {"BENCH": make_bars(np.linspace(100, 300, n)), "AAA": make_bars(walk),
            "BBB": make_bars(100 * np.exp(np.cumsum(rng.normal(0.0004, 0.015, n))))}
    today = data["AAA"].index[-1].date()
    m = _market(FakePrices(data), ITEMS)
    payload = BacktestService(m, default_strategies(), RegimeFilter(), JsonStatsStore(tmp_path),
                              today=today).run(years=2)
    for key in ("breakout", "pullback"):
        st = payload["strategies"][key]
        assert st["trades"] > 0
        assert 0.0 <= st["win_rate"] <= 1.0
        assert st["portfolio_mdd"] <= 0.0
        assert set(payload["symbols"][key]) == {"AAA", "BBB"}
    # 마지막 봉을 강제로 매수 신호로 만든다
    data["AAA"] = make_bars(list(np.linspace(100, 160, n - 1)) + [158.0])
    notifier = ConsoleNotifier()
    sigs = SignalService(m, [PullbackRsi2()], RegimeFilter(), JsonStateStore(tmp_path), JsonStatsStore(tmp_path),
                         notifier, today=today).run()
    assert sigs and sigs[0].strategy_stats is not None and sigs[0].symbol_stats is not None
    assert "전략 전체" in notifier.sent[0][1]


def test_messages_split_and_keep_disclaimer():
    from signalapp.domain import Signal
    sigs = [Signal("us", Instrument(f"S{i}", f"종목{i}"), "pullback", "눌림목 반등", Side.BUY,
                   date(2024, 1, 2), 10.0, "근거 " * 30) for i in range(40)]
    msgs = build_messages("미장", sigs, max_length=1000)
    assert len(msgs) > 1
    assert all(DISCLAIMER in body for _, body in msgs)
    assert all(len(body) <= 1000 for _, body in msgs)
    assert msgs[0][0].startswith("미장 2024-01-02 매수 40 매도 0 (1/")


def test_ignore_regime_for_preview(tmp_path):
    data = _data([150.0])
    n = len(data["BENCH"])
    data["BENCH"] = make_bars(list(np.full(n - 1, 200.0)) + [100.0])
    sigs = _service(tmp_path, data, data["AAA"].index[-1].date()).run(save=False, ignore_regime=True)
    assert [s.side for s in sigs] == [Side.BUY]


def test_buy_alerts_limited_to_free_slots(tmp_path):
    up = list(np.linspace(100, 160, 260))
    n = 261
    data = {"BENCH": make_bars(list(np.linspace(100, 200, n)))}
    items = []
    for i, drop in enumerate([150.0, 140.0, 155.0]):  # 낙폭이 클수록 RSI가 낮아 점수가 높다
        data[f"S{i}"] = make_bars(up + [drop])
        items.append(Instrument(f"S{i}", f"s{i}"))
    m = MarketConfig("kr", "국장", FakePrices(data), FakeUniverse(items), Instrument("BENCH", "지수"),
                     CostModel(0.0, 0.0), max_positions=2)
    sigs = SignalService(m, [PullbackRsi2()], RegimeFilter(), JsonStateStore(tmp_path), JsonStatsStore(tmp_path),
                         ConsoleNotifier(), today=data["S0"].index[-1].date()).run()
    assert sorted(s.instrument.symbol for s in sigs) == ["S0", "S1"]
    assert len(JsonStateStore(tmp_path).load("kr").positions) == 2


def test_trading_session_cutoff():
    from datetime import datetime, timezone
    from signalapp.markets import KR_SESSION, US_SESSION
    # 2026-12-14 12:30 KST (장중) -> 전날까지만 확정
    assert str(KR_SESSION.last_complete_date(datetime(2026, 12, 14, 3, 30, tzinfo=timezone.utc))) == "2026-12-13"
    # 16:10 KST -> 오늘 확정
    assert str(KR_SESSION.last_complete_date(datetime(2026, 12, 14, 7, 10, tzinfo=timezone.utc))) == "2026-12-14"
    # 미국 장 마감 뒤(17:30 ET)
    assert str(US_SESSION.last_complete_date(datetime(2026, 12, 14, 22, 30, tzinfo=timezone.utc))) == "2026-12-14"
    # 미국 장중(11:00 ET)
    assert str(US_SESSION.last_complete_date(datetime(2026, 12, 14, 16, 0, tzinfo=timezone.utc))) == "2026-12-13"


def test_in_progress_bar_is_ignored(tmp_path):
    """장중에 돌려도 확정 전 오늘 일봉은 쓰지 않고, 마감 뒤 실행이 건너뛰지 않는다."""
    import dataclasses
    from datetime import datetime, time as dtime
    from zoneinfo import ZoneInfo
    from signalapp.markets import TradingSession
    data = _data([150.0])
    last = data["AAA"].index[-1].date()
    session = TradingSession("Asia/Seoul", dtime(15, 30))
    m = dataclasses.replace(_market(FakePrices(data), ITEMS), session=session)
    store = JsonStateStore(tmp_path)

    def svc(hour):
        now = datetime.combine(last, dtime(hour, 0), tzinfo=ZoneInfo("Asia/Seoul"))
        return SignalService(m, [PullbackRsi2()], RegimeFilter(), store, JsonStatsStore(tmp_path),
                             ConsoleNotifier(), today=last, now=now)

    assert svc(12).run() == []  # 장중: 급락한 오늘 봉은 아직 반영 안 함
    assert store.load("kr").last_bar_date < last
    sigs = svc(17).run()  # 마감 뒤: 오늘 봉으로 계산
    assert [(s.instrument.symbol, s.side) for s in sigs] == [("AAA", Side.BUY)]


class _Recorder(ConsoleNotifier):
    def __init__(self):
        super().__init__()
        self.sent = []

    def send(self, title, body):
        self.sent.append((title, body))


def test_quiet_day_sends_short_notice(tmp_path):
    data = _data([])  # 조건에 맞는 종목 없음
    today = data["AAA"].index[-1].date()
    rec = _Recorder()
    m = _market(FakePrices(data), ITEMS)
    svc = SignalService(m, [PullbackRsi2()], RegimeFilter(), JsonStateStore(tmp_path), JsonStatsStore(tmp_path),
                        rec, today=today, notify_quiet=True)
    assert svc.run() == []
    assert len(rec.sent) == 1 and "신호 없음" in rec.sent[0][0]
    assert svc.run() == [] and len(rec.sent) == 1  # 같은 날 재실행은 건너뛰어 두 번 보내지 않음


def test_quiet_notice_off_by_default(tmp_path):
    data = _data([])
    today = data["AAA"].index[-1].date()
    rec = _Recorder()
    m = _market(FakePrices(data), ITEMS)
    SignalService(m, [PullbackRsi2()], RegimeFilter(), JsonStateStore(tmp_path), JsonStatsStore(tmp_path),
                  rec, today=today).run()
    assert rec.sent == []


def test_ntfy_messages_fit_byte_limit():
    """ntfy는 본문 4096바이트 제한이라, 한글 신호 20개도 바이트 기준으로 나눠야 한다."""
    from signalapp.adapters.notifiers import NtfyNotifier
    from signalapp.domain import Signal
    n = NtfyNotifier("t")
    sigs = [Signal("us", Instrument(f"S{i}", f"한글종목이름{i}"), "breakout", "추세 돌파", Side.BUY,
                   date(2024, 1, 2), 10.0, "55일 최고 종가를 넘어선 한글 근거 문장 " * 3) for i in range(20)]
    msgs = build_messages("미장", sigs, n.max_length, n.measure)
    assert len(msgs) > 1
    assert all(len(body.encode("utf-8")) <= 4096 for _, body in msgs)
    assert sum(body.count("[매수]") for _, body in msgs) == 20
