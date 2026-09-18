from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import threading
from typing import Any

import pytest

from panfeng.automation.v2_pipeline import freeze_v2_fact_input
from panfeng.data.facts import DailyBarFact, FrozenRunInputManifest
from panfeng.data.time_context import TimeContext, TradingCalendar

from panfeng.automation.heartbeat import (
    CommandResult,
    build_command_plan,
    make_heartbeat_result,
    render_heartbeat_text,
    run_heartbeat,
    select_probe_candidates,
    validate_heartbeat_result,
    write_heartbeat_artifacts,
)
from panfeng.automation.heartbeat import _write_probe_immutable
from tools import heartbeat as heartbeat_cli


def _result(**overrides):
    values: dict[str, Any] = {
        "trade_date": "2026-08-27",
        "session": "intraday",
        "run_id": "2026-08-27-intraday-20260827T023000000000Z",
        "generated_at": datetime(2026, 8, 27, 2, 30, tzinfo=timezone.utc),
        "status": "completed",
        "decision_status": "ready",
        "steps": [{"layer": "report", "status": "succeeded", "returncode": 0}],
        "artifacts": {"report": "data/reports/daily/report.json"},
        "data_integrity": {"blocked": []},
        "final_actions": [
            {"text": "保持观察", "executable": False, "reason_codes": ["watch_only"]}
        ],
        "errors": [],
    }
    values.update(overrides)
    return make_heartbeat_result(**values)


def test_heartbeat_envelope_and_failed_actions_invariant():
    result = _result(
        status="failed",
        decision_status="unavailable",
        final_actions=[{"text": "forbidden"}],
    )
    assert result["schema_version"] == 1
    assert result["automation_type"] == "heartbeat_daily_report"
    assert result["research_only"] is True
    assert result["final_actions"] == []


def test_heartbeat_text_has_exact_five_sections_and_report_wording():
    rendered = render_heartbeat_text(_result())
    assert rendered.count("【") == 5
    assert "【运行状态】" in rendered
    assert "【失败层】" in rendered
    assert "【数据完整性】" in rendered
    assert "【最终动作】" in rendered
    assert "【工件】" in rendered
    assert "保持观察" in rendered
    assert "executable=False" in rendered


def test_heartbeat_immutable_artifacts_are_idempotent_and_conflict(tmp_path: Path):
    result = _result()
    paths = write_heartbeat_artifacts(tmp_path / "run", result, project_root=tmp_path)
    assert paths["json"] == "run/heartbeat.json"
    write_heartbeat_artifacts(tmp_path / "run", result, project_root=tmp_path)
    changed = _result(decision_status="blocked")
    with pytest.raises(ValueError, match="immutable"):
        write_heartbeat_artifacts(tmp_path / "run", changed, project_root=tmp_path)
    payload = json.loads(
        (tmp_path / "run" / "heartbeat.json").read_text(encoding="utf-8")
    )
    assert payload["decision_status"] == "ready"


def test_heartbeat_rejects_nan_and_bounded_command_output():
    with pytest.raises(ValueError):
        validate_heartbeat_result(
            {**_result(), "data_integrity": {"value": float("nan")}}
        )
    command = CommandResult(
        1, stdout=b'{"coverage": 3, "token": "secret"}', stderr=b"x" * 1000
    )
    from panfeng.automation.heartbeat import summarize_command_output

    summary = summarize_command_output(command, allow=("coverage",))
    assert summary["coverage"] == 3
    assert "token" not in summary
    assert len(summary["stderr"]) <= 240


@pytest.mark.parametrize(
    ("hour", "minute", "expected"),
    [(9, 29, "preopen"), (9, 30, "intraday"), (14, 59, "intraday"), (15, 0, "close")],
)
def test_heartbeat_cli_default_session_uses_shanghai_clock(
    hour: int, minute: int, expected: str
):
    local = datetime(2026, 8, 29, hour, minute, tzinfo=heartbeat_cli.SHANGHAI)
    assert heartbeat_cli._default_session(local) == expected


def test_heartbeat_cli_run_id_and_generated_at_must_match():
    trade_date = datetime(2026, 8, 27, tzinfo=timezone.utc).date()
    run_id = "2026-08-27-intraday-20260827T023000000000Z"
    generated, resolved = heartbeat_cli._identity(
        run_id, None, trade_date, "intraday", datetime.now(timezone.utc)
    )
    assert resolved == run_id
    assert generated == datetime(2026, 8, 27, 2, 30, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="same UTC timestamp"):
        heartbeat_cli._identity(
            run_id,
            "2026-08-27T02:31:00+00:00",
            trade_date,
            "intraday",
            datetime.now(timezone.utc),
        )


def test_probe_selection_cap_zero_is_empty_and_preserves_order():
    scan = {
        "candidates": [
            {
                "code": "000426.SZ",
                "classification": "tomorrow_confirm",
                "reason_codes": ["intraday_confirmation_missing"],
            },
            {
                "code": "000426.SZ",
                "classification": "tomorrow_confirm",
                "reason_codes": ["intraday_confirmation_missing"],
            },
            {
                "code": "002185.SZ",
                "classification": "watch_only",
                "reason_codes": ["intraday_confirmation_missing"],
            },
            {
                "code": "601899.SH",
                "classification": "tomorrow_confirm",
                "reason_codes": ["intraday_confirmation_missing"],
            },
        ]
    }
    assert select_probe_candidates(scan, cap=0) == []
    assert select_probe_candidates(scan, cap=5) == ["000426.SZ", "601899.SH"]


def test_probe_selection_rejects_path_traversal_code():
    scan = {
        "candidates": [
            {
                "code": "../../escape",
                "classification": "tomorrow_confirm",
                "reason_codes": ["intraday_confirmation_missing"],
            }
        ]
    }
    assert select_probe_candidates(scan, cap=5) == []


def test_probe_selection_fills_cap_with_candidates_missing_intraday_evidence():
    scan = {
        "candidates": [
            {
                "code": "000426.SZ",
                "classification": "reject",
                "reason_codes": ["retreat"],
                "source_status": {"intraday": {"allowed": False}},
            },
            {
                "code": "002185.SZ",
                "classification": "tomorrow_confirm",
                "reason_codes": ["intraday_confirmation_missing"],
                "source_status": {"intraday": {"allowed": False}},
            },
        ]
    }

    assert select_probe_candidates(scan, cap=2) == ["002185.SZ", "000426.SZ"]


def test_command_plan_refresh_modes_and_lookback_are_exact(tmp_path: Path):
    common: dict[str, Any] = {
        "trade_date": "2026-08-27",
        "session": "close",
        "root": tmp_path,
        "db": tmp_path / "db.duckdb",
        "watchlist": tmp_path / "watchlist.yaml",
        "automation_config": tmp_path / "automation.yaml",
        "output_root": tmp_path / "reports",
        "run_dir": tmp_path / "run",
        "generated_at": datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        "history_lookback_calendar_days": 400,
    }
    none = build_command_plan(refresh="none", **common)
    primary = build_command_plan(refresh="primary", **common)
    all_mode = build_command_plan(refresh="all", **common)
    assert not any(
        "fetch_" in arg or "a_share_intraday_probe" in arg
        for cmd in none
        for arg in cmd
    )
    assert primary[0][1:3] == ["tools/fetch_hithink.py", "--date"]
    assert primary[1][1] == "tools/fetch_akshare.py"
    assert primary[1][primary[1].index("--asset-type") + 1] == "etf"
    assert all_mode[0][1] == "tools/fetch_hithink.py"
    assert all_mode[1][1] == "tools/fetch_akshare.py"
    assert "--asset-type" not in all_mode[1]
    assert "2025-07-23" in primary[0]
    assert "2025-07-23" in all_mode[1]
    custom = build_command_plan(
        refresh="primary", **{**common, "history_lookback_calendar_days": 10}
    )
    assert "2026-08-17" in custom[0]


def test_run_heartbeat_passes_custom_lookback_to_refresh_plan(tmp_path: Path):
    run_dir = (
        tmp_path
        / "automation"
        / "2026-08-27"
        / "2026-08-27-close-20260827T030000000000Z"
    )
    output_root = tmp_path / "reports" / "daily"
    runner = _HeartbeatRunner(run_dir, output_root)
    run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="primary",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        output_root=output_root,
        run_dir=run_dir,
        generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        max_probe_candidates=0,
        history_lookback_calendar_days=10,
        runner=runner,
    )
    refresh_call = runner.calls[0]
    assert refresh_call[refresh_call.index("--start-date") + 1] == "2026-08-17"


def test_primary_refresh_runs_hithink_then_etf_fallback_before_signal_input(
    tmp_path: Path,
):
    run_dir = (
        tmp_path
        / "automation"
        / "2026-08-27"
        / "2026-08-27-close-20260827T030000000000Z"
    )
    output_root = tmp_path / "reports" / "daily"
    runner = _HeartbeatRunner(run_dir, output_root)

    result = run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="primary",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        output_root=output_root,
        run_dir=run_dir,
        generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        max_probe_candidates=0,
        runner=runner,
    )

    assert [call[1] for call in runner.calls[:3]] == [
        "tools/fetch_hithink.py",
        "tools/fetch_akshare.py",
        "tools/build_signal_input.py",
    ]
    assert runner.calls[1][runner.calls[1].index("--asset-type") + 1] == "etf"
    assert [step["layer"] for step in result["steps"][:3]] == [
        "data_refresh",
        "data_refresh",
        "signal_input",
    ]


def test_refresh_uses_post_refresh_cutoff_without_changing_run_identity(
    tmp_path: Path,
):
    run_started_at = datetime(2026, 8, 27, 3, tzinfo=timezone.utc)
    refresh_finished_at = datetime(2026, 8, 27, 3, 0, 2, tzinfo=timezone.utc)
    run_dir = (
        tmp_path
        / "automation"
        / "2026-08-27"
        / "2026-08-27-close-20260827T030000000000Z"
    )
    output_root = tmp_path / "reports" / "daily"
    runner = _HeartbeatRunner(run_dir, output_root)

    result = run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="primary",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        output_root=output_root,
        run_dir=run_dir,
        generated_at=run_started_at,
        max_probe_candidates=0,
        runner=runner,
        clock=lambda: refresh_finished_at,
    )

    signal_input_calls = [
        call
        for call in runner.calls
        if any("build_signal_input.py" in item for item in call)
    ]
    report_call = next(
        call for call in runner.calls if any("daily_report.py" in item for item in call)
    )
    assert signal_input_calls
    assert all(
        call[call.index("--generated-at") + 1] == refresh_finished_at.isoformat()
        for call in signal_input_calls
    )
    assert (
        report_call[report_call.index("--generated-at") + 1]
        == refresh_finished_at.isoformat()
    )
    assert result["generated_at"] == run_started_at.isoformat()


class _HeartbeatRunner:
    def __init__(
        self,
        run_dir: Path,
        output_root: Path,
        *,
        pre_scan_failure: bool = False,
        probe_failure: bool = False,
    ):
        self.calls: list[list[str]] = []
        self.run_dir = run_dir
        self.output_root = output_root
        self.pre_scan_failure = pre_scan_failure
        self.probe_failure = probe_failure

    def run(self, argv, *, cwd):
        argv = list(argv)
        self.calls.append(argv)
        joined = " ".join(argv)
        if "build_signal_input.py" in joined:
            output_path = Path(argv[argv.index("--output-json") + 1])
            output_path.parent.mkdir(parents=True, exist_ok=True)
            project_root = self.run_dir.parents[2]
            raw_path = project_root / "data" / "raw" / "fixture" / "000426.SZ.json"
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            raw_path.write_text(
                json.dumps(
                    {
                        "source": "hithink",
                        "command": "market.history",
                        "request_key": "history:000426.SZ:2026-08-27:2026-08-27",
                        "requested_at": "2026-08-27T07:00:00+00:00",
                        "ok": True,
                        "payload": {"ok": True},
                    },
                    sort_keys=True,
                ),
                encoding="utf-8",
            )
            raw_hash = "sha256:" + hashlib.sha256(raw_path.read_bytes()).hexdigest()
            universe = FrozenRunInputManifest.freeze(
                run_id=f"{self.run_dir.name}:universe",
                payload={
                    "schema_version": 1,
                    "artifact_type": "point_in_time_universe",
                    "as_of": "2026-08-27",
                    "watchlist": {
                        "version": "sha256:" + "a" * 64,
                        "path": "watchlist.yaml",
                    },
                    "members": [
                        {
                            "thscode": "000426.SZ",
                            "asset_type": "stock",
                            "valid_from": "2026-08-27",
                            "valid_to": None,
                            "listed": True,
                            "groups": ["metals"],
                        }
                    ],
                    "excluded": [],
                },
            )
            fact_input = freeze_v2_fact_input(
                run_id=self.run_dir.name,
                trade_date="2026-08-27",
                time_context=TimeContext(
                    trade_date=date(2026, 8, 27),
                    session="close",
                    as_of=datetime.fromisoformat("2026-08-27T15:05:00+08:00"),
                    checked_at=datetime.fromisoformat("2026-08-27T15:10:00+08:00"),
                    calendar=TradingCalendar({"2026-08-27": ("close",)}),
                ),
                universe_manifest=universe,
                facts=(
                    DailyBarFact(
                        fact_key="000426.SZ:hithink:daily_history:2026-08-27:forward",
                        thscode="000426.SZ",
                        asset_type="stock",
                        data_kind="daily_history",
                        source="hithink",
                        requested_at=datetime.fromisoformat(
                            "2026-08-27T15:00:00+08:00"
                        ),
                        checked_at=datetime.fromisoformat("2026-08-27T15:09:00+08:00"),
                        as_of=datetime.fromisoformat("2026-08-27T15:09:00+08:00"),
                        data_date="2026-08-27",
                        timezone="Asia/Shanghai",
                        requested_adjust="forward",
                        effective_adjust="forward",
                        raw_path=str(raw_path),
                        raw_content_hash=raw_hash,
                        close=10.0,
                        volume=1000,
                    ),
                ),
                project_root=project_root,
                mode="close",
            )
            output_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "artifact_type": "signal_input",
                        "trade_date": "2026-08-27",
                        "rows": [
                            {
                                "code": "000426.SZ",
                                "asset_type": "stock",
                                "gates": {
                                    "daily": {
                                        "status": "available",
                                        "allowed": True,
                                        "reason": "daily source is available",
                                        "observations": [
                                            {
                                                "source": "hithink",
                                                "provider": "hithink-finance",
                                                "last_success_at": "2026-08-27T02:55:00+00:00",
                                                "data_date": "2026-08-27",
                                                "effective_adjust": "forward",
                                                "error": None,
                                            }
                                        ],
                                    },
                                    "intraday": {
                                        "status": "available",
                                        "allowed": True,
                                        "reason": "intraday source is available",
                                    },
                                },
                            }
                        ],
                        "fact_input": fact_input.to_payload(),
                    }
                ),
                encoding="utf-8",
            )
        elif "signal-scan-pre.json" in joined:
            if self.pre_scan_failure:
                return CommandResult(3, stderr=b"bad pre scan /private/secret")
            (self.run_dir / "signal-scan-pre.json").write_text(
                json.dumps(
                    {
                        "candidates": [
                            {
                                "code": "000426.SZ",
                                "classification": "tomorrow_confirm",
                                "reason_codes": ["intraday_confirmation_missing"],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
        elif "a_share_intraday_probe.py" in joined:
            if self.probe_failure:
                return CommandResult(4, stderr=b"probe failed")
            return CommandResult(0, stdout=b'{"ok":true,"thscode":"000426.SZ"}\n')
        elif "daily_report.py" in joined:
            report_path = (
                self.output_root / "2026-08-27" / self.run_dir.name / "report.json"
            )
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(
                json.dumps(
                    {
                        "decision_status": "blocked",
                        "data_integrity": {"status": "blocked"},
                        "final_actions": [
                            {
                                "action_type": "no_action",
                                "executable": False,
                                "text": "无动作",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
        return CommandResult(0)


def test_heartbeat_persists_v2_decision_from_frozen_signal_input(tmp_path: Path):
    result, _ = _run_with_fake(tmp_path)
    report_id = "2026-08-27-close-20260827T030000000000Z"
    v2_path = tmp_path / "data" / "reports" / "v2" / report_id / "report.json"

    assert result["decision_status"] == "ready"
    assert result["artifacts"]["v2_decision"] == (
        f"data/reports/v2/{report_id}/report.json"
    )
    assert result["final_actions"][0]["action_type"] == "no_action"
    assert result["final_actions"][0]["executable"] is False
    assert json.loads(v2_path.read_text(encoding="utf-8"))["schema_version"] == 2


def test_same_run_id_reuses_persisted_heartbeat_without_rerunning_commands(
    tmp_path: Path,
):
    first, _ = _run_with_fake(tmp_path)
    run_dir = (
        tmp_path
        / "automation"
        / "2026-08-27"
        / "2026-08-27-close-20260827T030000000000Z"
    )
    write_heartbeat_artifacts(run_dir, first, project_root=tmp_path)
    rejecting_runner = _HeartbeatRunner(
        run_dir,
        tmp_path / "reports" / "daily",
        pre_scan_failure=True,
        probe_failure=True,
    )

    second = run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        output_root=tmp_path / "reports" / "daily",
        run_dir=run_dir,
        generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        max_probe_candidates=1,
        runner=rejecting_runner,
    )

    assert second == first
    assert rejecting_runner.calls == []


def test_persisted_heartbeat_rejects_missing_v2_decision_without_rerun(
    tmp_path: Path,
):
    first, _ = _run_with_fake(tmp_path)
    run_dir = (
        tmp_path
        / "automation"
        / "2026-08-27"
        / "2026-08-27-close-20260827T030000000000Z"
    )
    write_heartbeat_artifacts(run_dir, first, project_root=tmp_path)
    v2_path = (
        tmp_path
        / "data"
        / "reports"
        / "v2"
        / "2026-08-27-close-20260827T030000000000Z"
        / "report.json"
    )
    v2_path.unlink()
    rejecting_runner = _HeartbeatRunner(
        run_dir,
        tmp_path / "reports" / "daily",
        pre_scan_failure=True,
        probe_failure=True,
    )

    with pytest.raises(ValueError, match="persisted heartbeat v2 decision is invalid"):
        run_heartbeat(
            trade_date="2026-08-27",
            session="close",
            refresh="none",
            root=tmp_path,
            db=tmp_path / "db.duckdb",
            watchlist=tmp_path / "watchlist.yaml",
            automation_config=tmp_path / "automation.yaml",
            output_root=tmp_path / "reports" / "daily",
            run_dir=run_dir,
            generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
            max_probe_candidates=1,
            runner=rejecting_runner,
        )

    assert rejecting_runner.calls == []


def test_v2_publication_conflict_is_referenced_and_never_falls_back_to_v1_action(
    tmp_path: Path,
):
    run_id = "2026-08-27-close-20260827T030000000000Z"
    conflict_path = tmp_path / "data" / "reports" / "v2" / run_id / "report.json"
    conflict_path.parent.mkdir(parents=True)
    conflict_path.write_text('{"conflicting":true}\n', encoding="utf-8")

    result, _ = _run_with_fake(tmp_path)

    assert result["decision_status"] == "blocked"
    assert result["final_actions"] == []
    assert "v2_decision_failed" in result["errors"]
    assert result["artifacts"]["v2_decision_conflict"] == (
        f"data/reports/v2/{run_id}/report.json"
    )


def test_simultaneous_v1_and_v2_failures_return_fail_closed_heartbeat(
    tmp_path: Path,
):
    run_id = "2026-08-27-close-20260827T030000000000Z"
    conflict_path = tmp_path / "data" / "reports" / "v2" / run_id / "report.json"
    conflict_path.parent.mkdir(parents=True)
    conflict_path.write_text('{"conflicting":true}\n', encoding="utf-8")
    run_dir = tmp_path / "automation" / "2026-08-27" / run_id
    output_root = tmp_path / "reports" / "daily"
    runner = _GenericReportFailureRunner(run_dir, output_root)

    result = run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        output_root=output_root,
        run_dir=run_dir,
        generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        max_probe_candidates=1,
        runner=runner,
    )

    assert result["status"] == "failed"
    assert result["decision_status"] == "unavailable"
    assert result["final_actions"] == []
    assert "daily_report_failed" in result["errors"]
    assert "v2_decision_failed" in result["errors"]


class _ProbeRejectingReportRunner(_HeartbeatRunner):
    """Simulate strict report validation rejecting an optional probe."""

    def run(self, argv, *, cwd):
        joined = " ".join(argv)
        if "daily_report.py" in joined and "--probe-json" in joined:
            self.calls.append(list(argv))
            return CommandResult(
                2,
                stderr=b"probe artifact source[0] quote_time must be within a trading session time",
            )
        return super().run(argv, cwd=cwd)


class _GenericReportFailureRunner(_HeartbeatRunner):
    """Keep unrelated report failures fatal even when probes were collected."""

    def run(self, argv, *, cwd):
        joined = " ".join(argv)
        if "daily_report.py" in joined:
            self.calls.append(list(argv))
            return CommandResult(2, stderr=b"database is locked")
        return super().run(argv, cwd=cwd)


def _run_with_fake(tmp_path: Path, *, pre_scan_failure=False, probe_failure=False):
    run_dir = (
        tmp_path
        / "automation"
        / "2026-08-27"
        / "2026-08-27-close-20260827T030000000000Z"
    )
    output_root = tmp_path / "reports" / "daily"
    runner = _HeartbeatRunner(
        run_dir,
        output_root,
        pre_scan_failure=pre_scan_failure,
        probe_failure=probe_failure,
    )
    result = run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        output_root=output_root,
        run_dir=run_dir,
        generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        max_probe_candidates=1,
        runner=runner,
    )
    return result, runner


def test_pre_scan_failure_skips_final_scan_and_reports_without_optional_signal(
    tmp_path: Path,
):
    result, runner = _run_with_fake(tmp_path, pre_scan_failure=True)
    joined = [" ".join(call) for call in runner.calls]
    assert result["status"] == "degraded"
    assert result["failed_layer"] == "pre_scan"
    assert not any("signal-input-final.json" in call for call in joined)
    assert not any("signal-scan.json" in call for call in joined)
    report_call = next(
        call for call in runner.calls if any("daily_report.py" in item for item in call)
    )
    assert "--signal-json" not in report_call
    assert result["data_integrity"]["status"] == "blocked"
    assert "v2_decision_failed" in result["data_integrity"]["reason_codes"]


def test_failed_probe_is_not_passed_to_final_builder(tmp_path: Path):
    result, runner = _run_with_fake(tmp_path, probe_failure=True)
    final_call = next(
        call
        for call in runner.calls
        if any("signal-input-final.json" in item for item in call)
    )
    assert "--probe-json" not in final_call
    assert result["status"] == "degraded"
    assert result["failed_layer"] == "probe"


def test_invalid_optional_probe_retries_report_without_probe(tmp_path: Path):
    run_dir = (
        tmp_path
        / "automation"
        / "2026-08-27"
        / "2026-08-27-close-20260827T030000000000Z"
    )
    output_root = tmp_path / "reports" / "daily"
    runner = _ProbeRejectingReportRunner(run_dir, output_root)
    result = run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        output_root=output_root,
        run_dir=run_dir,
        generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        max_probe_candidates=1,
        runner=runner,
    )
    report_calls = [
        " ".join(call)
        for call in runner.calls
        if any("daily_report.py" in item for item in call)
    ]
    assert len(report_calls) == 2
    assert "--probe-json" in report_calls[0]
    assert "--probe-json" not in report_calls[1]
    assert result["status"] == "degraded"
    assert result["failed_layer"] == "probe"
    assert result["errors"] == ["probe_artifact_rejected"]
    assert result["data_integrity"]["status"] == "ready"
    assert result["final_actions"][0]["action_type"] == "no_action"


def test_generic_report_failure_is_not_masked_by_probe_fallback(tmp_path: Path):
    run_dir = (
        tmp_path
        / "automation"
        / "2026-08-27"
        / "2026-08-27-close-20260827T030000000000Z"
    )
    output_root = tmp_path / "reports" / "daily"
    runner = _GenericReportFailureRunner(run_dir, output_root)
    result = run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        output_root=output_root,
        run_dir=run_dir,
        generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        max_probe_candidates=1,
        runner=runner,
    )
    report_calls = [
        " ".join(call)
        for call in runner.calls
        if any("daily_report.py" in item for item in call)
    ]
    assert len(report_calls) == 1
    assert result["status"] == "degraded"
    assert result["failed_layer"] == "daily_report"
    assert result["decision_status"] == "ready"
    assert result["final_actions"][0]["action_type"] == "no_action"
    assert result["final_actions"][0]["executable"] is False


def test_heartbeat_bundle_concurrent_conflict_keeps_one_payload(tmp_path: Path):
    barrier = threading.Barrier(2)
    outcomes: list[object] = []

    def writer(value: str) -> None:
        barrier.wait()
        try:
            outcomes.append(
                write_heartbeat_artifacts(
                    tmp_path / "run",
                    _result(decision_status=value),
                    project_root=tmp_path,
                )
            )
        except Exception as exc:  # noqa: BLE001 - assert one bounded immutable conflict
            outcomes.append(exc)

    threads = [
        threading.Thread(target=writer, args=("ready",)),
        threading.Thread(target=writer, args=("blocked",)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sum(isinstance(value, dict) for value in outcomes) == 1
    assert sum(isinstance(value, ValueError) for value in outcomes) == 1
    persisted = json.loads(
        (tmp_path / "run" / "heartbeat.json").read_text(encoding="utf-8")
    )
    assert persisted["decision_status"] in {"ready", "blocked"}


def test_heartbeat_bundle_concurrent_identical_writers_are_idempotent(tmp_path: Path):
    barrier = threading.Barrier(2)
    result = _result()
    outcomes: list[object] = []

    def writer() -> None:
        barrier.wait()
        try:
            outcomes.append(
                write_heartbeat_artifacts(
                    tmp_path / "run", result, project_root=tmp_path
                )
            )
        except Exception as exc:  # noqa: BLE001 - surfaced if the lock is not idempotent
            outcomes.append(exc)

    threads = [threading.Thread(target=writer), threading.Thread(target=writer)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert all(isinstance(value, dict) for value in outcomes)


def test_probe_artifact_concurrent_conflict_is_immutable(tmp_path: Path):
    barrier = threading.Barrier(2)
    outcomes: list[object] = []
    path = tmp_path / "run" / "probes" / "000426.SZ.json"

    def writer(payload: bytes) -> None:
        barrier.wait()
        try:
            _write_probe_immutable(path, payload)
            outcomes.append(None)
        except Exception as exc:  # noqa: BLE001 - assert immutable conflict
            outcomes.append(exc)

    threads = [
        threading.Thread(target=writer, args=(b'{"ok":true}\n',)),
        threading.Thread(target=writer, args=(b'{"ok":false}\n',)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sum(value is None for value in outcomes) == 1
    assert sum(isinstance(value, ValueError) for value in outcomes) == 1
    assert path.read_bytes() in {b'{"ok":true}\n', b'{"ok":false}\n'}
