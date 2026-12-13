from datetime import date

import numpy as np

from signalapp import DISCLAIMER, cli, report
from signalapp.adapters.storage import JsonStatsStore
from signalapp.costs import CostModel
from signalapp.domain import Instrument, MarketState, Position
from signalapp.markets import MarketConfig
from signalapp.services import BacktestService
from signalapp.strategies import RegimeFilter, default_strategies
from tests.conftest import FakePrices, FakeUniverse, make_bars


def _market(n=700):
    import pandas as pd
    rng = np.random.default_rng(1)
    start = (pd.Timestamp.today().normalize() - pd.offsets.BDay(n - 1)).date().isoformat()
    data = {"BENCH": make_bars(np.linspace(100, 200, n), start=start),
            "AAA": make_bars(100 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, n))), start=start)}
    return MarketConfig("us", "미장", FakePrices(data), FakeUniverse([Instrument("AAA", "에이")]),
                        Instrument("BENCH", "지수"), CostModel(0.001, 0.001)), data


def test_report_renders(tmp_path):
    m, data = _market()
    payload = BacktestService(m, default_strategies(), RegimeFilter(), JsonStatsStore(tmp_path),
                              today=data["AAA"].index[-1].date()).run(years=1)
    state = MarketState(date(2024, 1, 2), [Position("AAA", "pullback", date(2024, 1, 2), 10.0)])
    html = report.render("미장", payload, state, default_strategies())
    assert DISCLAIMER in html and "눌림목 반등" in html and "<svg" in html and "AAA" in html
    assert "백테스트 전" in report.render("미장", None, MarketState(), default_strategies())


def test_cli_run_dry(tmp_path, monkeypatch, capsys):
    m, data = _market()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "build_market", lambda key, data_dir: m)
    assert cli.main(["run", "--market", "us", "--dry-run"]) == 0
    assert (tmp_path / "reports" / "us.html").exists()
    assert not (tmp_path / "data" / "state_us.json").exists()
    assert cli.main(["backtest", "--market", "us", "--years", "1"]) == 0
    assert "미장 breakout" in capsys.readouterr().out


def test_cli_failure_sends_alert(tmp_path, monkeypatch):
    import pytest
    from signalapp.adapters.notifiers import ConsoleNotifier
    m, data = _market()
    data.pop("BENCH")  # 기준 ETF 시세가 안 오는 장애
    sent = ConsoleNotifier()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "build_market", lambda key, data_dir: m)
    monkeypatch.setattr(cli, "build_notifier", lambda kind: sent)
    with pytest.raises(RuntimeError):
        cli.main(["run", "--market", "us"])
    assert sent.sent and "실행 실패" in sent.sent[0][0]
