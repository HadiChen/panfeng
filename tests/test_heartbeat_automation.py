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
from panfeng.automation.heartbeat import _ingest_minute_bars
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
    runner = _HeartbeatRunner(run_dir)
    run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="primary",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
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
    runner = _HeartbeatRunner(run_dir)

    result = run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="primary",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        run_dir=run_dir,
        generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        max_probe_candidates=0,
        runner=runner,
    )

    assert [call[1] for call in runner.calls[:4]] == [
        "tools/fetch_hithink.py",
        "tools/fetch_akshare.py",
        "tools/fetch_suspension.py",
        "tools/build_signal_input.py",
    ]
    assert runner.calls[1][runner.calls[1].index("--asset-type") + 1] == "etf"
    assert [step["layer"] for step in result["steps"][:4]] == [
        "data_refresh",
        "data_refresh",
        "data_refresh",
        "signal_input",
    ]


def test_a_failed_suspension_fetch_degrades_without_blocking_the_decision(
    tmp_path: Path,
):
    """抓不到停牌日历就降级，但决策照常 —— 停牌是增强，不是前提。

    降级而不是静默：一份陈旧的停牌日历会让停牌标的读成可卖，而那个错误
    不会自己暴露出来。
    """
    run_dir = (
        tmp_path
        / "automation"
        / "2026-08-27"
        / "2026-08-27-close-20260827T030000000000Z"
    )
    runner = _HeartbeatRunner(run_dir, suspension_failure=True)

    result = run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="primary",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        run_dir=run_dir,
        generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        max_probe_candidates=0,
        runner=runner,
    )

    assert result["status"] == "degraded"
    assert result["failed_layer"] == "data_refresh"
    assert "data_refresh_failed" in result["errors"]
    assert result["decision_status"] == "ready"


def test_no_refresh_means_no_suspension_fetch(tmp_path: Path):
    """refresh=none 是完全离线的：不能顺手去联网抓停牌。"""
    _, runner = _run_with_fake(tmp_path)
    joined = [" ".join(call) for call in runner.calls]

    assert not any("fetch_suspension.py" in item for item in joined)
    assert not any("fetch_hithink.py" in item for item in joined)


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
    runner = _HeartbeatRunner(run_dir)

    result = run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="primary",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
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
    assert signal_input_calls
    # Every producer of the v2 input -- including the one that decides the
    # published actions -- must be stamped with the post-refresh cutoff.
    assert all(
        call[call.index("--generated-at") + 1] == refresh_finished_at.isoformat()
        for call in signal_input_calls
    )
    assert result["generated_at"] == run_started_at.isoformat()


def _suspension_stdout() -> bytes:
    """The fetch script's JSON summary, shaped as the heartbeat allowlist reads it."""
    return json.dumps(
        {
            "artifact_type": "suspension_calendar",
            "trade_date": "2026-08-27",
            "rows": 3,
            "rows_written": 3,
            "skipped": 0,
            "status": "ok",
        }
    ).encode("utf-8")


def _probe_stdout(*, quote_time: str = "132900", trade_date: str = "20260827") -> bytes:
    """A structurally valid single-source probe, shaped like real artifacts.

    The heartbeat now runs every probe through the production loader before
    persisting it, so a partial stub is no longer an acceptable fixture.
    Window end times must equal ``quote_time``.
    """
    window = {
        "15m": {"available": True, "points": 15, "start_time": "131500"},
        "30m": {"available": True, "points": 30, "start_time": "130000"},
    }
    for spec in window.values():
        spec["end_time"] = quote_time
    payload = {
        "ok": True,
        "thscode": "000426.SZ",
        "tencent_code": "sz000426",
        "eastmoney_code": "0.000426",
        "trade_date": trade_date,
        "signal_ready": False,
        "schema_version": 1,
        "artifact_type": "intraday_probe",
        "generated_at": "2026-08-27T05:28:21.760937+00:00",
        "validation": {
            "status": "single_source",
            "allowed_for_signal": False,
            "usable_sources": 1,
            "note": "only one source available",
        },
        "sources": [
            {
                "source": "tencent",
                "date": trade_date,
                "quote_time": quote_time,
                "period": "minute",
                "points": 151,
                "last": 41.27,
                "prev_close": 40.69,
                "high": 42.11,
                "high_time": "quote",
                "low": 40.18,
                "low_time": "quote",
                "vwap": 41.0341,
                "last_above_vwap": True,
                "last_vs_low_pct": 2.713,
                "windows": window,
            }
        ],
    }
    return json.dumps(payload).encode("utf-8")


def _frozen_bar_candidate_row() -> dict[str, object]:
    """A signal-input row whose frozen daily bars clear a v2 setup.

    The MA geometry yields ``prelaunch_turn`` -> ``REVERSAL_STARTER`` with every
    required setup condition satisfied (including the TODO 185 momentum/volume
    confirmation, via a positive MACD histogram), so the v2 candidate builder
    turns this frozen-bar row into a ``starter_only`` candidate carrying an
    ``open`` action.
    Used to prove v2 candidates come from the frozen signal-input, not the v1 scan.
    """
    return {
        "code": "000426.SZ",
        "asset_type": "stock",
        "trade_date": "2026-08-27",
        "close": 10.0,
        "ma5": 9.9,
        "ma20": 9.95,
        "ma60": 10.5,
        "ma5_slope_pct_5d": 1.0,
        "ma20_slope_pct_5d": 0.5,
        "ma60_slope_pct_5d": -0.2,
        "ma_convergence_score": 0.5,
        "invalidation_price": 9.0,
        "macd_histogram": 0.2,
        "action_type": "open",
        "has_position": False,
        "sector_stage": "pre_launch",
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


class _HeartbeatRunner:
    """Fake child-process runner.

    Note the probe branch returns a structurally complete ``schema_version=1``
    probe, because the heartbeat now validates probes before persisting them.
    A stub like ``{"ok": true}`` would be rejected by that gate.
    """

    def __init__(
        self,
        run_dir: Path,
        *,
        pre_scan_failure: bool = False,
        probe_failure: bool = False,
        suspension_failure: bool = False,
        signal_input_rows: list[dict[str, object]] | None = None,
        v1_candidates: list[dict[str, object]] | None = None,
    ):
        self.calls: list[list[str]] = []
        self.run_dir = run_dir
        self.pre_scan_failure = pre_scan_failure
        self.probe_failure = probe_failure
        self.suspension_failure = suspension_failure
        # Override hooks used by the batch-8 production-chain tests.  Leaving
        # them None reproduces the historical default artifact (no structure
        # fields in the signal-input row, one v1 probe candidate for 000426.SZ).
        self.signal_input_rows = signal_input_rows
        self.v1_candidates = v1_candidates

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
                        "rows": self._signal_input_rows(),
                        "fact_input": fact_input.to_payload(),
                    }
                ),
                encoding="utf-8",
            )
        elif "signal-scan-pre.json" in joined:
            if self.pre_scan_failure:
                return CommandResult(3, stderr=b"bad pre scan /private/secret")
            (self.run_dir / "signal-scan-pre.json").write_text(
                json.dumps({"candidates": self._v1_candidates()}),
                encoding="utf-8",
            )
        elif "fetch_suspension.py" in joined:
            if self.suspension_failure:
                return CommandResult(5, stderr=b"suspension fetch failed")
            return CommandResult(0, stdout=_suspension_stdout())
        elif "a_share_intraday_probe.py" in joined:
            if self.probe_failure:
                return CommandResult(4, stderr=b"probe failed")
            return CommandResult(0, stdout=_probe_stdout())
        return CommandResult(0)

    def _signal_input_rows(self) -> list[dict[str, object]]:
        """The signal-input rows the fake ``build_signal_input.py`` emits.

        Default reproduces the historical artifact: a single 000426.SZ row with
        no structure fields, which the candidate builder skips -- so the run
        resolves to a no-action decision.  The batch-8 production-chain tests
        override this with structure/risk fields to exercise the with-action and
        data-blocked forms.
        """
        if self.signal_input_rows is not None:
            return [dict(row) for row in self.signal_input_rows]
        return [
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
        ]

    def _v1_candidates(self) -> list[dict[str, object]]:
        """The v1 pre-scan candidates the fake ``signal-scan-pre.json`` emits.

        These are consumed only for probe selection, never for executable
        actions -- the batch-8 isolation tests override them to prove tampering
        here does not move ``final_actions``.
        """
        if self.v1_candidates is not None:
            return [dict(candidate) for candidate in self.v1_candidates]
        return [
            {
                "code": "000426.SZ",
                "classification": "tomorrow_confirm",
                "reason_codes": ["intraday_confirmation_missing"],
            }
        ]


def test_heartbeat_persists_v2_decision_from_frozen_signal_input(tmp_path: Path):
    result, _ = _run_with_fake(tmp_path)
    report_id = "2026-08-27-close-20260827T030000000000Z"
    v2_path = tmp_path / "data" / "reports" / "v2" / report_id / "report.json"

    assert result["decision_status"] == "ready"
    assert result["artifacts"]["v2_decision"] == (
        f"data/reports/v2/{report_id}/report.json"
    )
    # final_actions 是"这次运行想干什么"，no_action 观察行不进信封 ——
    # 但它们必须完整留在 v2 工件里，否则报告就丢了逐标的结论。
    assert result["final_actions"] == []
    payload = json.loads(v2_path.read_text(encoding="utf-8"))
    position_rows = payload["payload"]["position_actions"]
    assert position_rows
    assert all(row["action_type"] == "no_action" for row in position_rows)
    assert payload["schema_version"] == 2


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
        run_dir, pre_scan_failure=True, probe_failure=True
    )

    second = run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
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
        run_dir, pre_scan_failure=True, probe_failure=True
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

    # Without a v2 bundle there is no decision to publish, so the envelope must
    # say "unavailable" rather than reporting a blocked-but-real decision.
    assert result["status"] == "failed"
    assert result["decision_status"] == "unavailable"
    assert result["final_actions"] == []
    assert "v2_decision_failed" in result["errors"]
    assert result["artifacts"]["v2_decision_conflict"] == (
        f"data/reports/v2/{run_id}/report.json"
    )


def test_final_input_failure_and_v2_conflict_return_fail_closed_heartbeat(
    tmp_path: Path,
):
    """A broken v2 input plus a conflicting bundle must not yield any decision.

    Previously this also asserted a v1 failure was preserved alongside; the v1
    report no longer exists, so what remains is the invariant that actually
    matters -- never invent a decision when the v2 source cannot be trusted.
    """
    run_id = "2026-08-27-close-20260827T030000000000Z"
    conflict_path = tmp_path / "data" / "reports" / "v2" / run_id / "report.json"
    conflict_path.parent.mkdir(parents=True)
    conflict_path.write_text('{"conflicting":true}\n', encoding="utf-8")
    run_dir = tmp_path / "automation" / "2026-08-27" / run_id
    runner = _FinalInputFailureRunner(run_dir)

    result = run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        run_dir=run_dir,
        generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        max_probe_candidates=1,
        runner=runner,
    )

    assert result["status"] == "failed"
    assert result["decision_status"] == "unavailable"
    assert result["final_actions"] == []
    assert "final_input_failed" in result["errors"]
    assert "v2_decision_failed" in result["errors"]


class _FinalInputFailureRunner(_HeartbeatRunner):
    """Keep a genuine input failure fatal even when probes were collected."""

    def run(self, argv, *, cwd):
        joined = " ".join(argv)
        if "signal-input-final.json" in joined:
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
    runner = _HeartbeatRunner(
        run_dir,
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
        run_dir=run_dir,
        generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        max_probe_candidates=1,
        runner=runner,
    )
    return result, runner


def test_pre_scan_failure_skips_the_final_input_builder(tmp_path: Path):
    result, runner = _run_with_fake(tmp_path, pre_scan_failure=True)
    joined = [" ".join(call) for call in runner.calls]
    # No pre-scan means no v2 input, and without a v2 bundle there is no
    # decision: the run is failed rather than degraded-with-a-guess.
    assert result["status"] == "failed"
    assert result["decision_status"] == "unavailable"
    assert result["final_actions"] == []
    assert result["failed_layer"] == "pre_scan"
    # Without a usable pre-scan there is no probe selection, so the run must
    # stop before building the v2 input rather than producing half evidence.
    assert not any("signal-input-final.json" in call for call in joined)
    assert not any("signal-scan.json" in call for call in joined)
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


class _OutOfSessionProbeRunner(_HeartbeatRunner):
    """Emit a probe whose quote_time falls outside the trading session."""

    def run(self, argv, *, cwd):
        joined = " ".join(argv)
        if "a_share_intraday_probe.py" in joined:
            self.calls.append(list(argv))
            return CommandResult(0, stdout=_probe_stdout(quote_time="151500"))
        return super().run(argv, cwd=cwd)


def test_out_of_session_probe_is_dropped_and_still_yields_a_decision(
    tmp_path: Path,
):
    """Optional probe evidence must degrade the run, never block the decision.

    The old version of this test proved the property by retrying the v1 report
    without the probe.  The retry is gone with the v1 report, so this now pins
    the same outcome on the gate itself.
    """
    run_dir = (
        tmp_path
        / "automation"
        / "2026-08-27"
        / "2026-08-27-close-20260827T030000000000Z"
    )
    runner = _OutOfSessionProbeRunner(run_dir)
    result = run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        run_dir=run_dir,
        generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        max_probe_candidates=1,
        runner=runner,
    )
    final_call = next(
        call
        for call in runner.calls
        if any("signal-input-final.json" in item for item in call)
    )
    assert "--probe-json" not in final_call
    assert result["failed_layer"] == "probe"
    assert result["errors"] == ["probe_artifact_rejected"]
    assert result["data_integrity"]["status"] == "ready"
    assert result["final_actions"] == []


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


def test_v2_candidates_are_sourced_from_frozen_bars_not_v1_scan(tmp_path: Path):
    """Every v2 candidate comes from the frozen signal-input bars, never v1 scan.

    The v1 pre-scan still runs, but only to pick intraday probe candidates.  When
    the frozen signal-input carries a real (structure-bearing) row for 000426.SZ
    while the v1 scan emits a completely different symbol, the v2 decision must
    build its candidate from the frozen bar and must never adopt the v1 symbol.
    """
    run_id = "2026-08-27-close-20260827T030000000000Z"
    run_dir = tmp_path / "automation" / "2026-08-27" / run_id
    runner = _HeartbeatRunner(
        run_dir,
        signal_input_rows=[_frozen_bar_candidate_row()],
        v1_candidates=[
            {
                "code": "600000.SH",
                "classification": "tomorrow_confirm",
                "reason_codes": ["intraday_confirmation_missing"],
            }
        ],
    )
    result = run_heartbeat(
        trade_date="2026-08-27",
        session="close",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        run_dir=run_dir,
        generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        max_probe_candidates=0,
        runner=runner,
    )

    v2_path = tmp_path / "data" / "reports" / "v2" / run_id / "report.json"
    payload = json.loads(v2_path.read_text(encoding="utf-8"))
    candidate_codes = {
        candidate.get("code") for candidate in payload["payload"]["strategy_candidates"]
    }
    # Only the frozen-bar symbol is a v2 candidate; the v1 scan symbol is absent.
    assert candidate_codes == {"000426.SZ"}
    assert "600000.SH" not in candidate_codes
    # The published decision is the frozen-bar candidate's, and it is ready.
    assert result["decision_status"] == "ready"
    # The frozen-bar candidate is a starter_only open: a real non-no_action row
    # in the report, but blocked (not execution_plan_pending), so the bounded
    # envelope -- "what this run will execute" -- correctly stays empty.
    report_actions = payload["payload"]["position_actions"]
    assert report_actions
    assert all(row["action_type"] != "no_action" for row in report_actions)
    assert result["final_actions"] == []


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


def test_minute_bars_sidecars_are_ingested_idempotently(tmp_path: Path) -> None:
    """Q4 分钟线落库：sidecar → minute_bars 首写即定，重复运行幂等。"""

    from panfeng.storage.duckdb_store import DuckDBStore

    sidecar_dir = tmp_path / "run" / "probes" / "minute-bars"
    sidecar_dir.mkdir(parents=True)
    (sidecar_dir / "000426.SZ.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "thscode": "000426.SZ",
                "trade_date": "20261012",
                "rows": [
                    {
                        "thscode": "000426.SZ",
                        "timestamp": "2026-10-12T09:30:00",
                        "open": 10.0,
                        "high": 10.1,
                        "low": 9.9,
                        "close": 10.0,
                        "volume": 5000,
                        "turnover": 50000.0,
                        "source": "tencent",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    db = tmp_path / "db.duckdb"
    store = DuckDBStore(db)
    store.initialize()
    store.close()

    # 同键覆盖：第二次写入返回行数 1，但内容不变（幂等）。
    assert _ingest_minute_bars(run_dir=tmp_path / "run", db=db) == 1
    assert _ingest_minute_bars(run_dir=tmp_path / "run", db=db) == 1

    check = DuckDBStore(db)
    check.initialize()
    try:
        rows = check.connection.execute(
            "SELECT thscode, volume, source FROM minute_bars"
        ).fetchall()
    finally:
        check.connection.close()
    assert rows == [("000426.SZ", 5000, "tencent")]


def test_tradability_load_failure_refuses_the_run_instead_of_guessing(
    tmp_path: Path,
) -> None:
    """批次49 fail-closed: unreadable tradability evidence raises, never guesses.

    The previous fail-open branch turned a broken evidence store into "nothing
    is halted", which would let orders through on a guess.  The fix makes a
    read error loud: the run refuses rather than trading blind.
    """
    from panfeng.automation.heartbeat import _load_tradability

    broken = tmp_path / "broken.duckdb"
    broken.write_bytes(b"not a duckdb file")

    with pytest.raises(Exception):
        _load_tradability(broken, trade_date="2026-09-24")


def test_tradability_load_without_database_refuses_nothing() -> None:
    """No database configured stays a None — absence of config is not a read error."""
    from panfeng.automation.heartbeat import _load_tradability

    assert _load_tradability(None, trade_date="2026-09-24") is None
