"""명령줄 진입점.

  python -m signalapp backtest --market us      과거 데이터로 전략 성과 계산(주 1회 권장)
  python -m signalapp run --market kr           오늘 신호 계산 후 폰으로 알림(장 마감 후)
  python -m signalapp run --market us --dry-run 알림 대신 화면 출력, 상태 저장 안 함
  python -m signalapp test-notify               알림이 폰에 오는지 확인
"""
from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

from signalapp import report
from signalapp.adapters.notifiers import ConsoleNotifier, NtfyNotifier, TelegramNotifier
from signalapp.adapters.storage import JsonStateStore, JsonStatsStore
from signalapp.markets import MarketConfig, kr_market, us_market
from signalapp.ports import Notifier
from signalapp.services import BacktestService, SignalService
from signalapp.strategies import RegimeFilter, default_strategies


def load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def build_notifier(kind: str) -> Notifier:
    if kind == "ntfy":
        return NtfyNotifier(os.environ.get("SIGNAL_NTFY_TOPIC", ""),
                            os.environ.get("SIGNAL_NTFY_SERVER", "https://ntfy.sh"))
    if kind == "telegram":
        return TelegramNotifier(os.environ.get("SIGNAL_TELEGRAM_TOKEN", ""),
                                os.environ.get("SIGNAL_TELEGRAM_CHAT_ID", ""))
    return ConsoleNotifier()


def build_market(key: str, data_dir: Path) -> MarketConfig:
    max_pos = int(os.environ.get("SIGNAL_MAX_POSITIONS", "10"))
    if key == "us":
        f = os.environ.get("SIGNAL_US_UNIVERSE_FILE")
        return us_market(data_dir, max_pos, Path(f) if f else None)
    f = os.environ.get("SIGNAL_KR_UNIVERSE_FILE")
    return kr_market(data_dir, max_pos, int(os.environ.get("SIGNAL_KR_TOP", "200")),
                     int(os.environ.get("SIGNAL_KR_KOSDAQ_TOP", "0")), Path(f) if f else None)


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    p = argparse.ArgumentParser(prog="signalapp", description="미장/국장 매매 신호 알림 (주문 기능 없음)")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backtest")
    b.add_argument("--market", choices=["us", "kr"], required=True)
    b.add_argument("--years", type=int, default=15)
    r = sub.add_parser("run")
    r.add_argument("--market", choices=["us", "kr"], required=True)
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--force", action="store_true", help="이미 처리한 날짜여도 다시 계산")
    r.add_argument("--ignore-regime", action="store_true", help="점검용, --dry-run과 함께만: 시장 필터 무시")
    sub.add_parser("test-notify")
    sub.add_parser("diag")
    args = p.parse_args(argv)
    if getattr(args, "ignore_regime", False) and not args.dry_run:
        p.error("--ignore-regime은 --dry-run과 함께만 쓸 수 있습니다")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    data_dir = Path(os.environ.get("SIGNAL_DATA_DIR", "data"))
    report_dir = Path(os.environ.get("SIGNAL_REPORT_DIR", "reports"))
    notifier_kind = os.environ.get("SIGNAL_NOTIFIER", "console")
    strategies = default_strategies()
    state_store, stats_store = JsonStateStore(data_dir), JsonStatsStore(data_dir)

    if args.cmd == "diag":
        from signalapp import diag
        diag.run()
        return 0

    if args.cmd == "test-notify":
        from signalapp import DISCLAIMER
        build_notifier(notifier_kind).send("매매 신호 알림 테스트", f"알림이 잘 오는지 확인용입니다.\n\n{DISCLAIMER}")
        return 0

    market = build_market(args.market, data_dir)
    try:
        _run_command(args, market, strategies, state_store, stats_store, notifier_kind)
    except Exception as e:
        # 데이터 소스 장애 등으로 실패하면 조용히 넘어가지 않도록 폰으로도 알린다
        if not getattr(args, "dry_run", False):
            try:
                build_notifier(notifier_kind).send(
                    f"{market.label} 신호 앱 실행 실패",
                    f"{args.cmd} 실행 중 오류가 났습니다: {type(e).__name__}: {str(e)[:300]}\n"
                    "오늘 신호가 빠졌을 수 있습니다. GitHub Actions 기록을 확인해 주세요.")
                marker = os.environ.get("SIGNAL_ALERTED_FILE")
                if marker:  # 워크플로의 실패 알림 단계가 같은 실패를 두 번 알리지 않도록 표시
                    Path(marker).write_text("1")
            except Exception:
                logging.exception("실패 알림도 보내지 못했습니다")
        raise
    report.write(report_dir / f"{market.key}.html",
                 report.render(market.label, stats_store.load(market.key), state_store.load(market.key), strategies))
    return 0


def _run_command(args, market, strategies, state_store, stats_store, notifier_kind) -> None:
    if args.cmd == "backtest":
        payload = BacktestService(market, strategies, RegimeFilter(), stats_store).run(args.years)
        for key, st in payload["strategies"].items():
            print(f"{market.label} {key}: 거래 {st['trades']}회, 승률 {st['win_rate'] * 100:.0f}%, "
                  f"평균 {st['avg_return'] * 100:+.2f}%, 계좌 연 {st['portfolio_cagr'] * 100:+.1f}% "
                  f"MDD {st['portfolio_mdd'] * 100:.1f}% / 지수 연 {st['benchmark_cagr'] * 100:+.1f}% "
                  f"MDD {st['benchmark_mdd'] * 100:.1f}%")
    else:
        notifier = ConsoleNotifier() if args.dry_run else build_notifier(notifier_kind)
        quiet = os.environ.get("SIGNAL_NOTIFY_QUIET", "1") not in ("0", "false", "no")
        SignalService(market, strategies, RegimeFilter(), state_store, stats_store, notifier,
                      notify_quiet=quiet).run(
            force=args.force, save=not args.dry_run, ignore_regime=args.ignore_regime)
