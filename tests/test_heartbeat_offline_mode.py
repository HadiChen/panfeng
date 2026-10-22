"""P0-1 closure ④ 跟进：run_heartbeat 对 offline / review 跳过联网抓取、复用冻结输入。

钉住：``--session offline`` / ``review`` 现在从 CLI 可达（closure ④ 已放开入口），且
``run_heartbeat`` 对这类会话**不再抓取**实时数据、也不重建 signal-input，而是要求 run 目录里
已有冻结的 ``signal-input-final.json`` 直接进主链决策。这与 offline/review 的语义一致
（离线回放 / 历史复盘本应不联网）。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pytest

from panfeng.automation.heartbeat import CommandResult, run_heartbeat


@dataclass
class _FakeV2:
    available: bool = True
    v2_decision_path: str = "x"
    v2_decision_conflict_path: object = None
    position_states: list[object] = tuple()  # type: ignore[assignment]
    report_actions: list[object] = tuple()  # type: ignore[assignment]
    decision_status: str = "ready"
    data_integrity: dict[str, object] = tuple()  # type: ignore[assignment]
    # 批次 43 新字段：假对象不产出观察区/状态变化工件。
    observation_zones: tuple[object, ...] = ()
    position_state_changes: dict[str, object] | None = None
    observation_zones_path: str | None = None
    position_state_changes_path: str | None = None


class _Recorder:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def run(self, argv: list[str], cwd: object = None) -> CommandResult:
        self.calls.append(argv)
        return CommandResult(0)


def _run_dir(tmp_path: Path) -> Path:
    run_dir = (
        tmp_path
        / "data"
        / "reports"
        / "v2"
        / "2026-09-22"
        / "2026-09-22-offline-closure"
    )
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def test_offline_run_skips_fetch_and_replays_frozen_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    run_dir = _run_dir(tmp_path)
    # Frozen signal input must already exist for an offline run.
    (run_dir / "signal-input-final.json").write_text("{}", encoding="utf-8")

    captured: dict[str, object] = {}
    recorder = _Recorder()

    def fake_run_v2_decision(**kwargs: object):
        captured.update(kwargs)
        return _FakeV2()

    monkeypatch.setattr(
        "panfeng.automation.heartbeat.run_v2_decision", fake_run_v2_decision
    )
    # _load_tradability would open the local duckdb; stub it to avoid touching disk.
    monkeypatch.setattr(
        "panfeng.automation.heartbeat._load_tradability", lambda *a, **k: {}
    )

    result = run_heartbeat(
        trade_date="2026-09-22",
        session="offline",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "data" / "panfeng.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        run_dir=run_dir,
        generated_at=datetime(2026, 9, 22, 7, 30, tzinfo=timezone.utc),
        runner=recorder,
    )

    # No subprocess at all: no fetch, no build_signal_input, no probe.
    assert recorder.calls == []
    # The v2 decision is invoked with the offline session, reading the frozen input.
    assert captured.get("session") == "offline"
    assert result["session"] == "offline"
    assert result["status"] == "completed"


def test_offline_run_without_frozen_input_raises(tmp_path: Path):
    run_dir = _run_dir(tmp_path)  # no signal-input-final.json written
    with pytest.raises(ValueError, match="offline"):
        run_heartbeat(
            trade_date="2026-09-22",
            session="offline",
            refresh="none",
            root=tmp_path,
            db=tmp_path / "data" / "panfeng.duckdb",
            watchlist=tmp_path / "watchlist.yaml",
            automation_config=tmp_path / "automation.yaml",
            run_dir=run_dir,
            generated_at=datetime(2026, 9, 22, 7, 30, tzinfo=timezone.utc),
        )
