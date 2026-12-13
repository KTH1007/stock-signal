"""상태와 백테스트 통계를 JSON 파일로 저장한다."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from signalapp.domain import MarketState, Position
from signalapp.ports import StateStore, StatsStore


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


class JsonStateStore(StateStore):
    def __init__(self, directory: Path):
        self.directory = directory

    def _path(self, market: str) -> Path:
        return self.directory / f"state_{market}.json"

    def load(self, market: str) -> MarketState:
        p = self._path(market)
        if not p.exists():
            return MarketState()
        d = json.loads(p.read_text(encoding="utf-8"))
        last = d.get("last_bar_date")
        return MarketState(
            last_bar_date=date.fromisoformat(last) if last else None,
            positions=[Position.from_dict(x) for x in d.get("positions", [])],
        )

    def save(self, market: str, state: MarketState) -> None:
        d = {
            "last_bar_date": state.last_bar_date.isoformat() if state.last_bar_date else None,
            "positions": [p.to_dict() for p in state.positions],
        }
        _atomic_write(self._path(market), json.dumps(d, ensure_ascii=False, indent=2))


class JsonStatsStore(StatsStore):
    def __init__(self, directory: Path):
        self.directory = directory

    def _path(self, market: str) -> Path:
        return self.directory / f"stats_{market}.json"

    def load(self, market: str) -> dict | None:
        p = self._path(market)
        if not p.exists():
            return None
        return json.loads(p.read_text(encoding="utf-8"))

    def save(self, market: str, payload: dict) -> None:
        _atomic_write(self._path(market), json.dumps(payload, ensure_ascii=False, indent=2))
