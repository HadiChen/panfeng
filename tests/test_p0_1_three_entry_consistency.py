"""P0-1 验收 #84：心跳任务、CLI 与 dashboard 投影层对同一冻结输入产出语义一致、可关联的结果。

钉死三件事：

1. CLI 入口（``tools/v2_decision.main``）与心跳入口（``automation/heartbeat.run_heartbeat``
   的 offline 冻结回放）都经**唯一**决策服务 ``panfeng.automation.v2_decision.run_v2_decision``
   产出同一份 ``report.json``。二者对同一冻结输入必须字节一致，且 ``report_id == run_id``
   （可关联）。
2. dashboard（只读投影层 ``DecisionProjectionService``）对同一 ``report_id`` 的投影必须与主链
   产物一致，且通过 ``report_id`` 可关联回主链产物（不是另一个来源算出来的）。
3. 牙齿测试：若任一入口偷偷长出自己的决策逻辑（不再调 ``run_v2_decision``），测试立即变红。

选型说明：``decision_api`` 是只读投影层，不产出决策（只加载已写盘的 ``report.json``），
故"API 入口"的真实形态是对主链产物的投影一致性 + 可关联性校验，而非独立跑一遍决策。
离线回放（``session="offline"``）是两条入口都能在无联网、无子进程抓取下抵达同一决策服务的
干净路径；offline 模式允许跨会话 ``run_id``，这里用受控 ``run_id`` 让 ``report_id`` 与存储目录
名一致，便于 dashboard 投影层校验可关联性。

为隔离、不污染真实仓库：冻结输入用 ``freeze_v2_fact_input`` 合成（受控 ``run_id``、原始信封文件
落在 ``tmp_path``），候选行 ``rows`` 复用真实冻结输入的 ``rows`` 以保证候选结构忠实。
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from panfeng.automation.heartbeat import CommandResult, run_heartbeat
from panfeng.automation.v2_pipeline import freeze_v2_fact_input
from panfeng.dashboard.decision_api import (
    DecisionBundleStore,
    DecisionProjectionService,
)
from panfeng.data.facts import (
    DailyBarFact,
    FrozenRunInputManifest,
)
from panfeng.data.time_context import TimeContext, TradingCalendar

REPO_ROOT = Path(__file__).resolve().parents[1]
FROZEN_SRC = (
    REPO_ROOT
    / "docs"
    / "v2"
    / "implementation-plan"
    / "end-to-end"
    / "evidence"
    / "batch-8-core-ready"
    / "2026-09-07"
    / "2026-09-07-close-20260907T073000000000Z"
    / "signal-input-final.json"
)
TRADE_DATE = "2026-09-07"
RUN_ID = "2026-09-07-p0-1-three-entry-consistency"
TZ = ZoneInfo("Asia/Shanghai")
GENERATED_AT = datetime(2026, 9, 7, 7, 30, tzinfo=timezone.utc)


class _OkRunner:
    """Never actually shells out; offline replay must not fetch anything anyway."""

    def run(self, argv: list[str], cwd: object = None) -> CommandResult:  # noqa: ANN001
        return CommandResult(0)


def _time_context() -> TimeContext:
    return TimeContext(
        trade_date=date(2026, 9, 7),
        session="close",
        as_of=datetime(2026, 9, 7, 15, 5, tzinfo=TZ),
        checked_at=datetime(2026, 9, 7, 18, 30, tzinfo=TZ),
        calendar=TradingCalendar({TRADE_DATE: ("close",)}),
    )


def _universe_manifest() -> FrozenRunInputManifest:
    return FrozenRunInputManifest.freeze(
        run_id="universe:2026-09-07",
        payload={
            "schema_version": 1,
            "artifact_type": "point_in_time_universe",
            "as_of": "2026-09-07",
            "watchlist": {
                "version": "sha256:" + "a" * 64,
                "path": "configs/watchlist.yaml",
            },
            "members": [
                {
                    "thscode": "000603.SZ",
                    "asset_type": "stock",
                    "valid_from": "2026-09-07",
                    "valid_to": None,
                    "listed": True,
                    "groups": ["metals"],
                }
            ],
            "excluded": [],
        },
    )


def _raw_file(root: Path) -> tuple[Path, str]:
    path = root / "data" / "raw" / "hithink" / "market.history" / "sample.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "source": "hithink",
                "command": "market.history",
                "request_key": "history:000603.SZ:2026-09-07:2026-09-07",
                "requested_at": "2026-09-07T10:00:00+00:00",
                "ok": True,
                "payload": {"ok": True},
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    return path, digest


def _fact(root: Path) -> DailyBarFact:
    raw_path, raw_hash = _raw_file(root)
    return DailyBarFact(
        fact_key="000603.SZ:hithink:daily_history:2026-09-07:forward",
        thscode="000603.SZ",
        asset_type="stock",
        data_kind="daily_history",
        source="hithink",
        requested_at=datetime(2026, 9, 7, 18, 0, tzinfo=TZ),
        checked_at=datetime(2026, 9, 7, 18, 1, tzinfo=TZ),
        as_of=datetime(2026, 9, 7, 18, 1, tzinfo=TZ),
        data_date="2026-09-07",
        timezone="Asia/Shanghai",
        requested_adjust="forward",
        effective_adjust="forward",
        raw_path=str(raw_path),
        raw_content_hash=raw_hash,
        close=12.5,
        volume=1000,
    )


@pytest.fixture
def replay_dir(tmp_path: Path) -> Path:
    # Synthetic frozen fact input with a controlled run_id so the produced
    # bundle's report_id matches the storage directory name (dashboard friendly)
    # and does not collide with any real production run directory.
    frozen = freeze_v2_fact_input(
        run_id=RUN_ID,
        trade_date=TRADE_DATE,
        time_context=_time_context(),
        universe_manifest=_universe_manifest(),
        facts=(_fact(tmp_path),),
        project_root=tmp_path,
        mode="close",
    )
    # Reuse the real frozen input's candidate rows so the decision structure is
    # faithful; only the fact-input envelope (run_id, raw paths) is synthetic.
    real_signal_input = json.loads(FROZEN_SRC.read_text(encoding="utf-8"))
    rows = real_signal_input.get("rows")
    assert isinstance(rows, list) and rows, "real frozen input must carry rows"

    signal_input = {
        "schema_version": 1,
        "artifact_type": "signal_input",
        "trade_date": TRADE_DATE,
        "mode": "close",
        "rows": rows,
        "fact_input": frozen.to_payload(),
    }
    run_dir = tmp_path / "data" / "reports" / "v2" / RUN_ID
    run_dir.mkdir(parents=True)
    (run_dir / "signal-input-final.json").write_text(
        json.dumps(signal_input), encoding="utf-8"
    )
    return run_dir


def _report_json(run_dir: Path) -> dict:
    return json.loads((run_dir / "report.json").read_text(encoding="utf-8"))


def _patch_tradability(monkeypatch: pytest.MonkeyPatch) -> None:
    # Neutralize the duckdb dependency for an unbound offline replay so the
    # heartbeat entry matches the CLI entry (both pass tradability=None).
    monkeypatch.setattr(
        "panfeng.automation.heartbeat._load_tradability", lambda *a, **k: None
    )


def _run_cli(replay_dir: Path, tmp_path: Path) -> None:
    from tools import v2_decision as cli

    rc = cli.main(
        [
            "--run-dir",
            str(replay_dir),
            "--trade-date",
            TRADE_DATE,
            "--session",
            "offline",
            "--root",
            str(tmp_path),
        ]
    )
    assert rc == 0, "CLI v2 decision must be available on the frozen input"


def _run_heartbeat(replay_dir: Path, tmp_path: Path) -> None:
    run_heartbeat(
        trade_date=TRADE_DATE,
        session="offline",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "data" / "panfeng.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        run_dir=replay_dir,
        generated_at=GENERATED_AT,
        runner=_OkRunner(),
    )


def test_cli_and_heartbeat_produce_consistent_decision_on_same_frozen_input(
    replay_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _patch_tradability(monkeypatch)

    _run_cli(replay_dir, tmp_path)
    cli_report = _report_json(replay_dir)

    _run_heartbeat(replay_dir, tmp_path)
    hb_report = _report_json(replay_dir)

    # Same frozen input + same single decision service => byte-identical artifact.
    assert cli_report == hb_report
    # Correlatable: run_id == report_id on both entries.
    assert cli_report["report_id"] == RUN_ID
    assert hb_report["report_id"] == RUN_ID


def test_dashboard_projection_matches_produced_decision(
    replay_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _patch_tradability(monkeypatch)
    _run_cli(replay_dir, tmp_path)
    decision = _report_json(replay_dir)

    store = DecisionBundleStore(tmp_path / "data" / "reports" / "v2")
    service = DecisionProjectionService(store)
    projection = service.detail(RUN_ID)

    # The read-only API projects the SAME produced decision and is correlatable
    # to it through the report_id (not a second decision computed elsewhere).
    assert projection.report_id == RUN_ID
    assert projection.status.value == decision["status"]
    assert len(projection.strategy_candidates) == len(
        decision["payload"]["strategy_candidates"]
    )
    assert len(projection.position_actions) == len(
        decision["payload"]["position_actions"]
    )


def test_both_entries_route_through_single_decision_service(
    replay_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Teeth: if either entry grew its own decision logic, this fails."""
    _patch_tradability(monkeypatch)

    import panfeng.automation.heartbeat as hb
    import panfeng.automation.v2_decision as svc
    from tools import v2_decision as cli

    calls: list[str] = []
    real = svc.run_v2_decision

    def spy(**kwargs: object):
        calls.append(kwargs.get("session"))  # type: ignore[arg-type]
        return real(**kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(svc, "run_v2_decision", spy)
    monkeypatch.setattr(hb, "run_v2_decision", spy)
    monkeypatch.setattr(cli, "run_v2_decision", spy)

    _run_cli(replay_dir, tmp_path)
    _run_heartbeat(replay_dir, tmp_path)

    # Both entries reach the single shared decision service; no parallel logic.
    assert calls == ["offline", "offline"]
