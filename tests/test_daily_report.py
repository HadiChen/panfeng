from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import importlib
import json
from dataclasses import replace
from datetime import date, datetime, timezone
import shutil
from pathlib import Path
import threading
from types import SimpleNamespace
from typing import Any

import pytest

from panfeng.data.source_status import evaluate, observe, source_gate_to_dict
from panfeng.reports.daily import build_daily_report
from panfeng.reports.render import render_daily_markdown
from panfeng.reports.snapshot import ReportSnapshot


UTC = timezone.utc
TRADE_DATE = date(2026, 8, 26)
TRADE_DATE_TEXT = TRADE_DATE.isoformat()
GENERATED_AT = "2026-08-26T07:10:00+00:00"
REPORT_ID = "2026-08-26-close-20260826T071000123456Z"


@contextmanager
def _fake_open_snapshot_store(path: Path):
    yield SimpleNamespace(path=Path(path), read_only=True)


def _gate_dict(
    *,
    sources: list[str],
    checked_at: datetime,
    data_date: str,
    status: str = "available",
) -> dict[str, Any]:
    observations = []
    for source in sources:
        observations.append(
            observe(
                source,
                ok=True,
                checked_at=checked_at,
                last_success_at=checked_at,
                data_date=data_date,
            )
        )
    gate = evaluate(observations, require_dual=len(sources) > 1)
    payload = source_gate_to_dict(
        gate,
        required_sources=frozenset(
            {"hithink"} if len(sources) == 1 else {"tencent", "akshare"}
        ),
        expected_data_date=data_date,
    )
    payload["status"] = status
    return payload


def _candidate(
    code: str,
    *,
    classification: str,
    signal_stage: str,
    action_strength: str,
    reason_codes: list[str],
    daily_gate: dict[str, Any],
    intraday_gate: dict[str, Any],
    entry_band: dict[str, float] | None = None,
    t1_plan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "code": code,
        "name": f"name-{code}",
        "signal_stage": signal_stage,
        "action_strength": action_strength,
        "classification": classification,
        "entry_band": entry_band,
        "no_chase": classification != "today_actionable",
        "pressure": 12.5,
        "invalidation": 9.5,
        "t1_plan": t1_plan,
        "market_regime": "trend",
        "sector_stage": "right_side_confirmed",
        "indicators": {"close": 11.0, "ma20": 10.5, "ma60": 9.2},
        "source_status": {"daily": daily_gate, "intraday": intraday_gate},
        "reason_codes": reason_codes,
    }


def _snapshot(
    *,
    candidates: list[dict[str, Any]],
    data_integrity: dict[str, Any] | None = None,
    market_state: dict[str, Any] | None = None,
    sector_rotation: dict[str, Any] | None = None,
    fixed_watchlist: tuple[dict[str, Any], ...] = (),
    review: dict[str, Any] | None = None,
) -> ReportSnapshot:
    inputs = {
        "project_root": "<project>",
        "database": {
            "path": "data/panfeng.duckdb",
            "sha256": "d" * 64,
            "schema_version": None,
            "compatibility": "duckdb",
            "audit_capability": "read_only",
            "status": "present",
        },
        "watchlist_path": {
            "path": "configs/watchlist.yaml",
            "sha256": "w" * 64,
            "schema_version": None,
            "compatibility": "yaml",
            "audit_capability": "complete",
            "status": "present",
            "kind": "watchlist_path",
            "content": {"group_a": ["002185.SZ"]},
        },
        "signal_artifact": {
            "status": "present",
            "path": "data/reports/daily/2026-08-26/signal.json",
            "sha256": "s" * 64,
            "schema_version": 1,
            "compatibility": "versioned",
            "audit_capability": "complete",
            "artifact_type": "signal_scan",
            "content": {"trade_date": TRADE_DATE_TEXT},
        },
        "probe_artifacts": (),
        "watchlist": {"group_a": ("002185.SZ",)},
        "symbols": ("002185.SZ",),
    }
    return ReportSnapshot(
        schema_version=1,
        trade_date=TRADE_DATE_TEXT,
        generated_at=GENERATED_AT,
        inputs=inputs,
        data_integrity=data_integrity
        or {
            "status": "ready",
            "blocked_sections": (),
            "reason_codes": (),
            "source_gates": {},
            "failed_ingestions": (),
        },
        market_state=market_state
        or {
            "symbol": "000001.SH",
            "name": "benchmark",
            "state": "trend",
            "verified": True,
            "data_date": TRADE_DATE_TEXT,
            "source": "hithink",
            "checked_at": GENERATED_AT,
            "last_success_at": GENERATED_AT,
            "indicators": {"close": 1.0, "ma20": 1.0, "ma60": 1.0},
            "reason_codes": (),
        },
        sector_rotation=sector_rotation
        or {
            "leading": (),
            "retreating": (),
            "overheated": (),
            "unavailable": (),
        },
        opportunity_pool={
            "candidate_count": len(candidates),
            "actionable_count": sum(
                item["classification"] == "today_actionable" for item in candidates
            ),
            "blocked_count": sum(
                any(
                    code in {"daily_source_blocked", "intraday_confirmation_missing"}
                    for code in item["reason_codes"]
                )
                for item in candidates
            ),
            "candidates": tuple(candidates),
        },
        fixed_watchlist=fixed_watchlist,
        review=review
        or {
            "status": "not_available",
            "review_id": None,
            "reason_codes": ("review_artifact_missing",),
            "missed_signals": (),
            "false_positives": (),
        },
    )


def test_root_contract_and_finite_json():
    report = build_daily_report(
        _snapshot(candidates=[]),
        report_id=REPORT_ID,
        session="close",
    )

    assert set(report) == {
        "schema_version",
        "report_type",
        "research_only",
        "offline",
        "report_id",
        "session",
        "trade_date",
        "generated_at",
        "decision_status",
        "inputs",
        "data_integrity",
        "market_state",
        "sector_rotation",
        "opportunity_pool",
        "fixed_watchlist",
        "final_actions",
        "review",
        "warnings",
        "artifact_header",
    }
    assert report["schema_version"] == 1
    # P3-2 / TODO:761: 每个新日报工件必须带完整公共头
    header = report["artifact_header"]
    assert header["run_id"] == REPORT_ID
    assert header["schema_version"] == 1
    assert header["status"] == report["decision_status"]
    assert set(header) == {
        "schema_version",
        "run_id",
        "upstream",
        "algorithm_version",
        "created_at",
        "status",
        "errors",
    }
    assert report["report_type"] == "daily_decision_report"
    assert report["research_only"] is True
    assert report["offline"] is True
    assert report["report_id"] == REPORT_ID
    assert report["session"] == "close"
    assert report["trade_date"] == TRADE_DATE_TEXT
    assert report["generated_at"] == GENERATED_AT
    assert report["opportunity_pool"]["candidate_count"] == 0
    assert json.dumps(report, ensure_ascii=False, allow_nan=False)


def test_akshare_daily_source_can_back_an_executable_candidate():
    checked = datetime(2026, 8, 26, 8, tzinfo=UTC)
    akshare_gate = source_gate_to_dict(
        evaluate(
            [
                observe(
                    "akshare",
                    ok=True,
                    checked_at=checked,
                    requested_adjust="qfq",
                    effective_adjust="qfq",
                    data_date=TRADE_DATE_TEXT,
                )
            ]
        ),
        required_sources=frozenset({"akshare"}),
        expected_data_date=TRADE_DATE_TEXT,
    )
    candidate = _candidate(
        "159652.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["range_ma5_pullback"],
        daily_gate=akshare_gate,
        intraday_gate=_gate_dict(
            sources=["tencent", "akshare"],
            checked_at=checked,
            data_date=TRADE_DATE_TEXT,
        ),
        entry_band={"low": 10.1, "high": 10.5},
        t1_plan={"buy_day": "today", "sell_earliest": "next_trading_day", "note": "ok"},
    )

    report = build_daily_report(
        _snapshot(candidates=[candidate]), report_id=REPORT_ID, session="close"
    )

    assert report["decision_status"] == "ready"
    assert report["final_actions"][0]["executable"] is True


@pytest.mark.parametrize(
    ("label", "snapshot", "expected_status"),
    [
        (
            "ready_no_op",
            _snapshot(
                candidates=[
                    _candidate(
                        "002185.SZ",
                        classification="watch_only",
                        signal_stage="pre_launch",
                        action_strength="small_watch",
                        reason_codes=["sector_prelaunch"],
                        daily_gate=_gate_dict(
                            sources=["hithink"],
                            checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                            data_date=TRADE_DATE_TEXT,
                        ),
                        intraday_gate=_gate_dict(
                            sources=["tencent", "akshare"],
                            checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                            data_date=TRADE_DATE_TEXT,
                        ),
                    ),
                    _candidate(
                        "600183.SH",
                        classification="reject",
                        signal_stage="retreat",
                        action_strength="delete",
                        reason_codes=["retreat"],
                        daily_gate=_gate_dict(
                            sources=["hithink"],
                            checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                            data_date=TRADE_DATE_TEXT,
                        ),
                        intraday_gate=_gate_dict(
                            sources=["tencent", "akshare"],
                            checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                            data_date=TRADE_DATE_TEXT,
                        ),
                    ),
                ]
            ),
            "ready",
        ),
        (
            "partial_sector_gap",
            _snapshot(
                candidates=[
                    _candidate(
                        "002185.SZ",
                        classification="today_actionable",
                        signal_stage="right_side_confirmed",
                        action_strength="actionable",
                        reason_codes=["range_ma5_pullback"],
                        daily_gate=_gate_dict(
                            sources=["hithink"],
                            checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                            data_date=TRADE_DATE_TEXT,
                        ),
                        intraday_gate=_gate_dict(
                            sources=["tencent", "akshare"],
                            checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                            data_date=TRADE_DATE_TEXT,
                        ),
                        entry_band={"low": 10.1, "high": 10.5},
                        t1_plan={
                            "buy_day": "today",
                            "sell_earliest": "next_trading_day",
                            "note": "ok",
                        },
                    )
                ],
                data_integrity={
                    "status": "partial",
                    "blocked_sections": ("sector_rotation",),
                    "reason_codes": ("benchmark_missing",),
                    "source_gates": {},
                    "failed_ingestions": (),
                },
            ),
            "partial",
        ),
        (
            "partial_other_candidate_blocked",
            _snapshot(
                candidates=[
                    _candidate(
                        "002185.SZ",
                        classification="today_actionable",
                        signal_stage="right_side_confirmed",
                        action_strength="actionable",
                        reason_codes=["range_ma5_pullback"],
                        daily_gate=_gate_dict(
                            sources=["hithink"],
                            checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                            data_date=TRADE_DATE_TEXT,
                        ),
                        intraday_gate=_gate_dict(
                            sources=["tencent", "akshare"],
                            checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                            data_date=TRADE_DATE_TEXT,
                        ),
                        entry_band={"low": 10.1, "high": 10.5},
                        t1_plan={
                            "buy_day": "today",
                            "sell_earliest": "next_trading_day",
                            "note": "ok",
                        },
                    ),
                    _candidate(
                        "600183.SH",
                        classification="tomorrow_confirm",
                        signal_stage="right_side_confirmed",
                        action_strength="small_watch",
                        reason_codes=["intraday_confirmation_missing"],
                        daily_gate=_gate_dict(
                            sources=["hithink"],
                            checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                            data_date=TRADE_DATE_TEXT,
                        ),
                        intraday_gate={
                            "status": "single_source",
                            "allowed": False,
                            "reason": "dual-source confirmation is incomplete",
                            "observations": [],
                        },
                    ),
                ]
            ),
            "partial",
        ),
        (
            "blocked_missing_signal",
            _snapshot(
                candidates=[],
                data_integrity={
                    "status": "blocked",
                    "blocked_sections": ("opportunity_pool",),
                    "reason_codes": ("signal_artifact_missing",),
                    "source_gates": {},
                    "failed_ingestions": (
                        {
                            "section": "opportunity_pool",
                            "status": "blocked",
                            "reason": "signal_artifact_missing",
                        },
                    ),
                },
            ),
            "blocked",
        ),
        (
            "blocked_all_downgraded",
            _snapshot(
                candidates=[
                    _candidate(
                        "002185.SZ",
                        classification="tomorrow_confirm",
                        signal_stage="right_side_confirmed",
                        action_strength="small_watch",
                        reason_codes=["intraday_confirmation_missing", "alpha"],
                        daily_gate=_gate_dict(
                            sources=["hithink"],
                            checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                            data_date=TRADE_DATE_TEXT,
                        ),
                        intraday_gate={
                            "status": "single_source",
                            "allowed": False,
                            "reason": "dual-source confirmation is incomplete",
                            "observations": [],
                        },
                    ),
                    _candidate(
                        "600183.SH",
                        classification="watch_only",
                        signal_stage="pre_launch",
                        action_strength="small_watch",
                        reason_codes=["sector_prelaunch"],
                        daily_gate=_gate_dict(
                            sources=["hithink"],
                            checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                            data_date=TRADE_DATE_TEXT,
                        ),
                        intraday_gate=_gate_dict(
                            sources=["tencent", "akshare"],
                            checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                            data_date=TRADE_DATE_TEXT,
                        ),
                    ),
                ]
            ),
            "blocked",
        ),
    ],
)
def test_decision_status_matrix(
    label: str, snapshot: ReportSnapshot, expected_status: str
):
    report = build_daily_report(snapshot, report_id=REPORT_ID, session="close")

    assert report["decision_status"] == expected_status, label
    assert (
        report["opportunity_pool"]["candidate_count"]
        == snapshot.opportunity_pool["candidate_count"]
    )


def test_priority_and_non_executable_actions():
    snapshot = _snapshot(
        candidates=[
            _candidate(
                "002185.SZ",
                classification="today_actionable",
                signal_stage="right_side_confirmed",
                action_strength="actionable",
                reason_codes=["range_ma5_pullback"],
                daily_gate=_gate_dict(
                    sources=["hithink"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                intraday_gate=_gate_dict(
                    sources=["tencent", "akshare"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                entry_band={"low": 10.1, "high": 10.5},
                t1_plan={
                    "buy_day": "today",
                    "sell_earliest": "next_trading_day",
                    "note": "ok",
                },
            ),
            _candidate(
                "600183.SH",
                classification="watch_only",
                signal_stage="pre_launch",
                action_strength="small_watch",
                reason_codes=["sector_prelaunch"],
                daily_gate=_gate_dict(
                    sources=["hithink"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                intraday_gate=_gate_dict(
                    sources=["tencent", "akshare"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
            ),
            _candidate(
                "159652.SZ",
                classification="tomorrow_confirm",
                signal_stage="right_side_confirmed",
                action_strength="small_watch",
                reason_codes=["actionable_cap"],
                daily_gate=_gate_dict(
                    sources=["hithink"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                intraday_gate=_gate_dict(
                    sources=["tencent", "akshare"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
            ),
        ]
    )

    report = build_daily_report(snapshot, report_id=REPORT_ID, session="close")
    actions = report["final_actions"]

    assert [item["action_type"] for item in actions] == [
        "actionable",
        "watch",
        "confirm",
    ]
    assert [item["code"] for item in actions] == ["002185.SZ", "600183.SH", "159652.SZ"]
    assert actions[0]["executable"] is True
    assert "entry_band" in actions[0]
    assert "t1_plan" in actions[0]
    assert actions[1]["executable"] is False
    assert actions[2]["executable"] is False
    assert "entry_band" not in actions[1]
    assert "t1_plan" not in actions[1]
    assert "entry_band" not in actions[2]
    assert "t1_plan" not in actions[2]


def test_final_actions_deep_copy_attached_nested_values():
    snapshot = _snapshot(
        candidates=[
            _candidate(
                "002185.SZ",
                classification="today_actionable",
                signal_stage="right_side_confirmed",
                action_strength="actionable",
                reason_codes=["range_ma5_pullback"],
                daily_gate=_gate_dict(
                    sources=["hithink"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                intraday_gate=_gate_dict(
                    sources=["tencent", "akshare"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                entry_band={"low": 10.1, "high": 10.5},
                t1_plan={
                    "buy_day": "today",
                    "sell_earliest": "next_trading_day",
                    "note": "ok",
                },
            )
        ]
    )
    report = build_daily_report(snapshot, report_id=REPORT_ID, session="close")

    report["final_actions"][0]["entry_band"]["low"] = 99.9
    report["final_actions"][0]["t1_plan"]["note"] = "mutated"

    candidate = report["opportunity_pool"]["candidates"][0]
    assert candidate["entry_band"]["low"] == 10.1
    assert candidate["t1_plan"]["note"] == "ok"


@pytest.mark.parametrize(
    ("label", "fixed_watchlist"),
    [
        (
            "action",
            (
                {
                    "code": "002185.SZ",
                    "name": "嘉元科技",
                    "asset_type": "stock",
                    "groups": ("group_a",),
                    "data_date": TRADE_DATE_TEXT,
                    "source": "hithink",
                    "close": 11.2,
                    "signal_classification": "today_actionable",
                    "watch_status": "action",
                    "reason_codes": ("range_ma5_pullback",),
                },
            ),
        ),
        (
            "confirm",
            (
                {
                    "code": "002185.SZ",
                    "name": "嘉元科技",
                    "asset_type": "stock",
                    "groups": ("group_a",),
                    "data_date": TRADE_DATE_TEXT,
                    "source": "hithink",
                    "close": 11.2,
                    "signal_classification": "tomorrow_confirm",
                    "watch_status": "confirm",
                    "reason_codes": ("intraday_confirmation_missing",),
                },
            ),
        ),
        (
            "watch",
            (
                {
                    "code": "600183.SH",
                    "name": "海螺水泥",
                    "asset_type": "stock",
                    "groups": ("group_a",),
                    "data_date": TRADE_DATE_TEXT,
                    "source": "hithink",
                    "close": 22.1,
                    "signal_classification": "watch_only",
                    "watch_status": "watch",
                    "reason_codes": ("sector_prelaunch",),
                },
            ),
        ),
        (
            "remove",
            (
                {
                    "code": "600183.SH",
                    "name": "海螺水泥",
                    "asset_type": "stock",
                    "groups": ("group_a",),
                    "data_date": TRADE_DATE_TEXT,
                    "source": "hithink",
                    "close": 22.1,
                    "signal_classification": "reject",
                    "watch_status": "remove",
                    "reason_codes": ("retreat",),
                },
            ),
        ),
        (
            "not_evaluated_watch",
            (
                {
                    "code": "159652.SZ",
                    "name": "ETF Alpha",
                    "asset_type": "etf",
                    "groups": ("etfs",),
                    "data_date": TRADE_DATE_TEXT,
                    "source": "hithink",
                    "close": 10.3,
                    "signal_classification": "not_evaluated",
                    "watch_status": "watch",
                    "reason_codes": ("signal_not_evaluated",),
                },
            ),
        ),
        (
            "not_evaluated_unavailable",
            (
                {
                    "code": "159652.SZ",
                    "name": "ETF Alpha",
                    "asset_type": "etf",
                    "groups": ("etfs",),
                    "data_date": None,
                    "source": None,
                    "close": None,
                    "signal_classification": "not_evaluated",
                    "watch_status": "unavailable",
                    "reason_codes": (
                        "signal_not_evaluated",
                        "watchlist_data_unavailable",
                    ),
                },
            ),
        ),
    ],
)
def test_fixed_watchlist_mapping_contract_is_preserved(
    label: str, fixed_watchlist: tuple[dict[str, Any], ...]
):
    report = build_daily_report(
        _snapshot(candidates=[], fixed_watchlist=fixed_watchlist),
        report_id=REPORT_ID,
        session="close",
    )

    expected = []
    for row in fixed_watchlist:
        expected.append(
            {
                **row,
                "groups": list(row["groups"]),
                "reason_codes": list(row["reason_codes"]),
            }
        )
    assert report["fixed_watchlist"] == expected, label


@pytest.mark.parametrize(
    "generated_at",
    ["2026-08-26T07:10:00", "not-a-time"],
)
def test_daily_report_rejects_naive_or_invalid_generated_at(generated_at: str):
    manual_snapshot = replace(_snapshot(candidates=[]), generated_at=generated_at)

    with pytest.raises(ValueError, match="generated_at"):
        build_daily_report(manual_snapshot, report_id=REPORT_ID, session="close")


def test_more_than_two_today_actionable_candidates_still_caps_executable_actions():
    snapshot = _snapshot(
        candidates=[
            _candidate(
                "002185.SZ",
                classification="today_actionable",
                signal_stage="right_side_confirmed",
                action_strength="actionable",
                reason_codes=["first_blocked"],
                daily_gate=_gate_dict(
                    sources=["hithink"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                intraday_gate={
                    "status": "single_source",
                    "allowed": False,
                    "reason": "dual-source confirmation is incomplete",
                    "observations": [],
                },
            ),
            _candidate(
                "600183.SH",
                classification="today_actionable",
                signal_stage="right_side_confirmed",
                action_strength="actionable",
                reason_codes=["second_blocked"],
                daily_gate=_gate_dict(
                    sources=["hithink"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                intraday_gate={
                    "status": "single_source",
                    "allowed": False,
                    "reason": "dual-source confirmation is incomplete",
                    "observations": [],
                },
            ),
            _candidate(
                "159652.SZ",
                classification="today_actionable",
                signal_stage="right_side_confirmed",
                action_strength="actionable",
                reason_codes=["third"],
                daily_gate=_gate_dict(
                    sources=["hithink"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                intraday_gate=_gate_dict(
                    sources=["tencent", "akshare"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                entry_band={"low": 30.1, "high": 30.5},
                t1_plan={
                    "buy_day": "today",
                    "sell_earliest": "next_trading_day",
                    "note": "ok",
                },
            ),
            _candidate(
                "300001.SZ",
                classification="watch_only",
                signal_stage="pre_launch",
                action_strength="small_watch",
                reason_codes=["fill"],
                daily_gate=_gate_dict(
                    sources=["hithink"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                intraday_gate=_gate_dict(
                    sources=["tencent", "akshare"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
            ),
        ]
    )

    report = build_daily_report(snapshot, report_id=REPORT_ID, session="close")
    actions = report["final_actions"]

    assert len(actions) == 3
    assert [item["code"] for item in actions] == ["002185.SZ", "600183.SH", "159652.SZ"]
    assert [item["executable"] for item in actions] == [False, False, True]
    assert actions[2]["action_type"] == "actionable"
    assert "entry_band" in actions[2]
    assert "t1_plan" in actions[2]


def test_more_than_two_executable_today_actionable_caps_third_to_non_executable():
    snapshot = _snapshot(
        candidates=[
            _candidate(
                "002185.SZ",
                classification="today_actionable",
                signal_stage="right_side_confirmed",
                action_strength="actionable",
                reason_codes=["one"],
                daily_gate=_gate_dict(
                    sources=["hithink"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                intraday_gate=_gate_dict(
                    sources=["tencent", "akshare"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                entry_band={"low": 10.1, "high": 10.5},
                t1_plan={
                    "buy_day": "today",
                    "sell_earliest": "next_trading_day",
                    "note": "ok",
                },
            ),
            _candidate(
                "600183.SH",
                classification="today_actionable",
                signal_stage="right_side_confirmed",
                action_strength="actionable",
                reason_codes=["two"],
                daily_gate=_gate_dict(
                    sources=["hithink"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                intraday_gate=_gate_dict(
                    sources=["tencent", "akshare"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                entry_band={"low": 20.1, "high": 20.5},
                t1_plan={
                    "buy_day": "today",
                    "sell_earliest": "next_trading_day",
                    "note": "ok",
                },
            ),
            _candidate(
                "159652.SZ",
                classification="today_actionable",
                signal_stage="right_side_confirmed",
                action_strength="actionable",
                reason_codes=["three"],
                daily_gate=_gate_dict(
                    sources=["hithink"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                intraday_gate=_gate_dict(
                    sources=["tencent", "akshare"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                entry_band={"low": 30.1, "high": 30.5},
                t1_plan={
                    "buy_day": "today",
                    "sell_earliest": "next_trading_day",
                    "note": "ok",
                },
            ),
            _candidate(
                "300001.SZ",
                classification="watch_only",
                signal_stage="pre_launch",
                action_strength="small_watch",
                reason_codes=["fill"],
                daily_gate=_gate_dict(
                    sources=["hithink"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                intraday_gate=_gate_dict(
                    sources=["tencent", "akshare"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
            ),
        ]
    )

    report = build_daily_report(snapshot, report_id=REPORT_ID, session="close")
    actions = report["final_actions"]

    assert len(actions) == 3
    assert [item["code"] for item in actions] == ["002185.SZ", "600183.SH", "159652.SZ"]
    assert [item["executable"] for item in actions] == [True, True, False]
    assert "entry_band" in actions[0]
    assert "entry_band" in actions[1]
    assert "entry_band" not in actions[2]
    assert "t1_plan" not in actions[2]


def test_malformed_source_status_is_rejected_without_attribute_error():
    broken = _snapshot(
        candidates=[
            {
                **_candidate(
                    "002185.SZ",
                    classification="today_actionable",
                    signal_stage="right_side_confirmed",
                    action_strength="actionable",
                    reason_codes=["range_ma5_pullback"],
                    daily_gate=_gate_dict(
                        sources=["hithink"],
                        checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                        data_date=TRADE_DATE_TEXT,
                    ),
                    intraday_gate=_gate_dict(
                        sources=["tencent", "akshare"],
                        checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                        data_date=TRADE_DATE_TEXT,
                    ),
                    entry_band={"low": 10.1, "high": 10.5},
                    t1_plan={
                        "buy_day": "today",
                        "sell_earliest": "next_trading_day",
                        "note": "ok",
                    },
                ),
                "source_status": "broken",
            }
        ]
    )

    with pytest.raises(ValueError, match="source_status"):
        build_daily_report(broken, report_id=REPORT_ID, session="close")


def test_healthy_no_op_returns_single_no_action():
    report = build_daily_report(
        _snapshot(
            candidates=[
                _candidate(
                    "002185.SZ",
                    classification="watch_only",
                    signal_stage="pre_launch",
                    action_strength="small_watch",
                    reason_codes=["sector_prelaunch"],
                    daily_gate=_gate_dict(
                        sources=["hithink"],
                        checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                        data_date=TRADE_DATE_TEXT,
                    ),
                    intraday_gate=_gate_dict(
                        sources=["tencent", "akshare"],
                        checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                        data_date=TRADE_DATE_TEXT,
                    ),
                ),
                _candidate(
                    "600183.SH",
                    classification="reject",
                    signal_stage="retreat",
                    action_strength="delete",
                    reason_codes=["retreat"],
                    daily_gate=_gate_dict(
                        sources=["hithink"],
                        checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                        data_date=TRADE_DATE_TEXT,
                    ),
                    intraday_gate=_gate_dict(
                        sources=["tencent", "akshare"],
                        checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                        data_date=TRADE_DATE_TEXT,
                    ),
                ),
            ]
        ),
        report_id=REPORT_ID,
        session="close",
    )

    assert report["decision_status"] == "ready"
    assert report["final_actions"] == [
        {
            "rank": 1,
            "action_type": "no_action",
            "code": None,
            "classification": "no_eligible_action",
            "executable": False,
            "summary": "今日无可执行买入候选，继续观察。",
            "reason_codes": ["no_eligible_action"],
            "evidence_refs": ["#/opportunity_pool"],
        }
    ]


def test_blocked_no_action_is_distinct_from_healthy_no_op():
    report = build_daily_report(
        _snapshot(
            candidates=[
                _candidate(
                    "002185.SZ",
                    classification="tomorrow_confirm",
                    signal_stage="right_side_confirmed",
                    action_strength="small_watch",
                    reason_codes=["intraday_confirmation_missing", "alpha"],
                    daily_gate=_gate_dict(
                        sources=["hithink"],
                        checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                        data_date=TRADE_DATE_TEXT,
                    ),
                    intraday_gate={
                        "status": "single_source",
                        "allowed": False,
                        "reason": "dual-source confirmation is incomplete",
                        "observations": [],
                    },
                )
            ]
        ),
        report_id=REPORT_ID,
        session="close",
    )

    action = report["final_actions"][0]
    assert report["decision_status"] == "blocked"
    assert action["action_type"] == "no_action"
    assert action["classification"] == "blocked_summary"
    assert action["executable"] is False
    assert "不建议买入" in action["summary"]
    assert action["reason_codes"] == ["intraday_confirmation_missing", "alpha"]


def test_report_is_independent_from_input_mutation_and_reason_order_is_stable():
    raw_candidate = _candidate(
        "002185.SZ",
        classification="tomorrow_confirm",
        signal_stage="right_side_confirmed",
        action_strength="small_watch",
        reason_codes=["beta", "alpha"],
        daily_gate=_gate_dict(
            sources=["hithink"],
            checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
            data_date=TRADE_DATE_TEXT,
        ),
        intraday_gate={
            "status": "single_source",
            "allowed": False,
            "reason": "dual-source confirmation is incomplete",
            "observations": [],
        },
    )
    snapshot = _snapshot(candidates=[raw_candidate])
    report = build_daily_report(snapshot, report_id=REPORT_ID, session="close")

    raw_candidate["classification"] = "reject"
    raw_candidate["reason_codes"][0] = "mutated"

    assert (
        report["opportunity_pool"]["candidates"][0]["classification"]
        == "tomorrow_confirm"
    )
    assert report["final_actions"][0]["reason_codes"] == ["beta", "alpha"]


def test_daily_markdown_renderer_preserves_parity_escapes_and_optional_sections():
    snapshot = _snapshot(
        candidates=[
            _candidate(
                "002185.SZ",
                classification="today_actionable",
                signal_stage="right_side_confirmed",
                action_strength="actionable",
                reason_codes=["alpha|beta", "gamma`delta", "line\nbreak"],
                daily_gate=_gate_dict(
                    sources=["hithink"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                intraday_gate=_gate_dict(
                    sources=["tencent", "akshare"],
                    checked_at=datetime(2026, 8, 26, 8, tzinfo=UTC),
                    data_date=TRADE_DATE_TEXT,
                ),
                entry_band={"low": 10.1, "high": 10.5},
                t1_plan={
                    "buy_day": "today",
                    "sell_earliest": "next_trading_day",
                    "note": "plan|`<>\nline",
                },
            ),
        ],
        fixed_watchlist=(),
        review={
            "status": "not_available",
            "review_id": None,
            "review_date": None,
            "evaluation_horizon_trading_days": None,
            "summary": None,
            "missed_signals": (),
            "false_positives": (),
            "reason_codes": ("review_artifact_missing",),
        },
    )
    report = build_daily_report(snapshot, report_id=REPORT_ID, session="close")
    report["report_id"] = "report-`|<>()[]\nA"
    report["decision_status"] = "partial"
    report["data_integrity"] = {
        **report["data_integrity"],
        "status": "partial",
        "blocked_sections": ("sector_rotation", "opportunity_pool"),
        "reason_codes": ("blocked|code", "line\nbreak"),
    }
    report["market_state"] = {
        **report["market_state"],
        "source": "hithink|market",
        "checked_at": "2026-08-26T07:00:00+00:00",
        "last_success_at": "2026-08-26T07:01:00+00:00",
    }
    report["sector_rotation"] = {
        "leading": ("lead|1",),
        "retreating": (),
        "overheated": ("hot`2",),
        "unavailable": ("missing\nline",),
    }
    report["opportunity_pool"] = {
        **report["opportunity_pool"],
        "candidate_count": 1,
        "actionable_count": 1,
        "blocked_count": 0,
    }
    report["opportunity_pool"]["candidates"][0]["name"] = "name|`<>()[]\nline"
    report["opportunity_pool"]["candidates"][0]["reason_codes"] = [
        "alpha|beta",
        "gamma`delta",
        "line\nbreak",
    ]
    report["opportunity_pool"]["candidates"][0]["source_status"]["daily"]["reason"] = (
        "daily|reason"
    )
    report["opportunity_pool"]["candidates"][0]["source_status"]["intraday"][
        "reason"
    ] = "intraday|reason"
    report["final_actions"][0]["summary"] = "可执行 `today` | <buy>\nnext"
    report["final_actions"][0]["reason_codes"] = ["reason|1", "reason`2", "reason\n3"]
    report["final_actions"][0]["evidence_refs"] = [
        "#/opportunity_pool/candidates/0",
        "#/opportunity_pool/candidates/0/source_status/daily",
    ]
    report["warnings"] = ["warn|`<>()[]\nline"]
    before = deepcopy(report)

    markdown = render_daily_markdown(report)
    rendered_again = render_daily_markdown(report)

    assert report == before
    assert markdown == rendered_again
    assert "# Daily Decision Report" in markdown
    assert "report-`|<>()[]" not in markdown
    assert "report-&#96;\\|&lt;&gt;\\(\\)\\[\\]" in markdown
    assert "partial" in markdown
    assert "## Sector Rotation" in markdown
    assert "## Opportunity Pool" in markdown
    assert "candidate_count" in markdown
    assert "actionable_count" in markdown
    assert "blocked_count" in markdown
    assert "alpha\\|beta" in markdown
    assert "gamma&#96;delta" in markdown
    assert "line break" in markdown
    assert "plan\\|&#96;&lt;&gt;" in markdown
    assert "hithink\\|market" in markdown
    assert "2026-08-26T07:00:00" in markdown
    assert "2026-08-26T07:01:00" in markdown
    assert "reason\\|1" in markdown
    assert "reason&#96;2" in markdown
    assert "warn\\|&#96;&lt;&gt;\\(\\)\\[\\]" in markdown
    assert "review_artifact_missing" in markdown
    assert "null" in markdown
    assert "[]" in markdown


def test_daily_markdown_renderer_handles_missing_optional_opportunity_pool():
    report = build_daily_report(
        _snapshot(candidates=[]), report_id=REPORT_ID, session="close"
    )
    report["opportunity_pool"] = None

    markdown = render_daily_markdown(report)

    assert "## Opportunity Pool" in markdown
    assert "candidate_count" in markdown
    assert "null" in markdown
    assert "\\[\\]" in markdown


def test_daily_markdown_renderer_rejects_non_mapping_candidate_rows():
    report = build_daily_report(
        _snapshot(candidates=[]), report_id=REPORT_ID, session="close"
    )
    report["opportunity_pool"] = {
        "candidate_count": 1,
        "actionable_count": 0,
        "blocked_count": 0,
        "candidates": ["bad-row"],
    }

    with pytest.raises(ValueError, match="render rows must be mappings"):
        render_daily_markdown(report)


def _cli_snapshot(status: str) -> ReportSnapshot:
    snapshot = _snapshot(candidates=[])
    inputs = dict(snapshot.inputs)
    inputs["signal_artifact"] = {
        "status": "missing",
        "path": None,
        "sha256": None,
        "schema_version": None,
        "compatibility": "missing",
        "audit_capability": "missing",
        "artifact_type": None,
        "content": None,
    }
    return replace(
        snapshot,
        generated_at="2026-08-26T07:10:00+00:00",
        inputs=inputs,
        data_integrity={
            "status": status,
            "blocked_sections": (),
            "reason_codes": ("signal_artifact_missing",) if status == "blocked" else (),
            "source_gates": {},
            "failed_ingestions": (),
        },
        opportunity_pool={
            "candidate_count": 0,
            "actionable_count": 0,
            "blocked_count": 0,
            "candidates": (),
        },
    )


def test_report_artifacts_validate_identifiers_and_project_relative_paths(tmp_path):
    artifacts = importlib.import_module("panfeng.reports.artifacts")
    now = datetime(2026, 8, 26, 7, 10, 0, 123456, tzinfo=UTC)

    report_id = artifacts.make_report_id(TRADE_DATE, "close", now)

    assert report_id == "2026-08-26-close-20260826T071000123456Z"
    assert (
        artifacts.validate_report_id(report_id, trade_date=TRADE_DATE, session="close")
        == report_id
    )
    assert (
        artifacts.project_relative_path(
            tmp_path / "bundle" / "report.json", project_root=tmp_path
        )
        == "bundle/report.json"
    )

    invalid_ids = [
        "",
        "2026-08-26-close-20260826T071000123456Z/",
        "../2026-08-26-close-20260826T071000123456Z",
        "2026-08-26-close-\n20260826T071000123456Z",
        "2026-08-26-preopen-20260826T071000123456Z",
        "2026-08-25-close-20260826T071000123456Z",
    ]
    for raw in invalid_ids:
        with pytest.raises(ValueError):
            artifacts.validate_report_id(raw, trade_date=TRADE_DATE, session="close")

    outside = artifacts.project_relative_path(
        tmp_path.parent / "outside.json", project_root=tmp_path
    )
    assert outside.startswith("external/")


def test_atomic_write_immutable_uses_same_directory_temp_and_replace(
    tmp_path, monkeypatch
):
    artifacts = importlib.import_module("panfeng.reports.artifacts")
    target = tmp_path / "nested" / "report.json"
    calls: list[tuple[Path, Path]] = []
    original_replace = Path.replace

    def instrument(self: Path, other: Path) -> Path:
        calls.append((self, other))
        assert self.parent == other.parent
        assert self.name.endswith(".tmp")
        return original_replace(self, other)

    monkeypatch.setattr(Path, "replace", instrument)

    artifacts.atomic_write_immutable(target, b"hello\n")

    assert target.read_bytes() == b"hello\n"
    assert len(calls) == 1
    assert not list(target.parent.glob("*.tmp"))


def test_write_daily_bundle_is_idempotent_and_conflict_safe(tmp_path, monkeypatch):
    artifacts = importlib.import_module("panfeng.reports.artifacts")
    snapshot = _snapshot(candidates=[])
    report = build_daily_report(snapshot, report_id=REPORT_ID, session="close")
    markdown = render_daily_markdown(report)
    run_dir = tmp_path / "data" / "reports" / "daily" / TRADE_DATE_TEXT / REPORT_ID

    calls: list[Path] = []
    original_atomic = artifacts.atomic_write_immutable

    def recording(path: Path, content: bytes) -> None:
        calls.append(path)
        original_atomic(path, content)

    monkeypatch.setattr(artifacts, "atomic_write_immutable", recording)

    first = artifacts.write_daily_bundle(run_dir, snapshot.to_dict(), report, markdown)
    assert first["run_dir"] == run_dir
    assert (run_dir / "snapshot.json").exists()
    assert (run_dir / "report.json").exists()
    assert (run_dir / "report.md").exists()
    assert len(calls) == 3

    second = artifacts.write_daily_bundle(run_dir, snapshot.to_dict(), report, markdown)
    assert second["run_dir"] == run_dir
    assert len(calls) == 3

    mutated_report = dict(report)
    mutated_report["decision_status"] = "partial"
    with pytest.raises(ValueError):
        artifacts.write_daily_bundle(
            run_dir, snapshot.to_dict(), mutated_report, markdown
        )

    assert len(calls) == 3
    assert (
        json.loads((run_dir / "report.json").read_text(encoding="utf-8"))[
            "decision_status"
        ]
        == "ready"
    )

    for name in ("snapshot.json.tmp", "report.json.tmp", "report.md.tmp"):
        (run_dir / name).write_text("temp", encoding="utf-8")

    third = artifacts.write_daily_bundle(run_dir, snapshot.to_dict(), report, markdown)
    assert third["run_dir"] == run_dir
    assert len(calls) == 3
    assert not list(run_dir.glob("*.tmp"))


def test_write_daily_bundle_rejects_non_finite_numbers(tmp_path):
    artifacts = importlib.import_module("panfeng.reports.artifacts")
    run_dir = tmp_path / "data" / "reports" / "daily" / TRADE_DATE_TEXT / REPORT_ID

    with pytest.raises(ValueError):
        artifacts.write_daily_bundle(
            run_dir,
            {"schema_version": 1, "trade_date": TRADE_DATE_TEXT, "bad": float("nan")},
            {"schema_version": 1, "report_id": REPORT_ID, "bad": 1},
            "ok\n",
        )

    assert not run_dir.exists() or not any(run_dir.iterdir())


def test_write_daily_bundle_rolls_back_when_mid_write_fails(tmp_path, monkeypatch):
    artifacts = importlib.import_module("panfeng.reports.artifacts")
    snapshot = _snapshot(candidates=[])
    report = build_daily_report(snapshot, report_id=REPORT_ID, session="close")
    markdown = render_daily_markdown(report)
    run_dir = tmp_path / "data" / "reports" / "daily" / TRADE_DATE_TEXT / REPORT_ID
    original = artifacts.atomic_write_immutable
    calls: list[Path] = []

    def fail_on_second_write(path: Path, content: bytes) -> None:
        calls.append(path)
        if len(calls) == 2:
            raise RuntimeError("simulated mid-write failure")
        original(path, content)

    monkeypatch.setattr(artifacts, "atomic_write_immutable", fail_on_second_write)

    with pytest.raises(RuntimeError, match="mid-write failure"):
        artifacts.write_daily_bundle(run_dir, snapshot.to_dict(), report, markdown)

    assert not (run_dir / "snapshot.json").exists()
    assert not (run_dir / "report.json").exists()
    assert not (run_dir / "report.md").exists()
    assert not list(run_dir.glob("*.tmp"))
    assert len(calls) == 2


def test_write_daily_bundle_concurrent_conflicting_writers_keep_single_consistent_bundle(
    tmp_path, monkeypatch
):
    artifacts = importlib.import_module("panfeng.reports.artifacts")
    snapshot = _snapshot(candidates=[])
    report = build_daily_report(snapshot, report_id=REPORT_ID, session="close")
    markdown = render_daily_markdown(report)
    snapshot_alt = dict(snapshot.to_dict())
    snapshot_alt["generated_at"] = "2026-08-26T07:11:00+00:00"
    report_alt = dict(report)
    report_alt["decision_status"] = "partial"
    markdown_alt = "writer-b\n"
    run_dir = tmp_path / "data" / "reports" / "daily" / TRADE_DATE_TEXT / REPORT_ID

    first_started = threading.Event()
    second_waiting = threading.Event()
    release_first = threading.Event()
    original_atomic = artifacts.atomic_write_immutable

    def blocking_atomic(path: Path, content: bytes) -> None:
        if threading.current_thread().name == "writer-a" and not first_started.is_set():
            first_started.set()
            assert release_first.wait(timeout=1)
        original_atomic(path, content)

    def waiting_lock(path: Path) -> None:
        if threading.current_thread().name == "writer-b":
            second_waiting.set()

    monkeypatch.setattr(artifacts, "atomic_write_immutable", blocking_atomic)
    monkeypatch.setattr(artifacts, "_lock_wait", waiting_lock)
    monkeypatch.setattr(artifacts, "LOCK_TIMEOUT_SECONDS", 0.05)

    results: dict[str, object] = {}

    def writer(
        name: str,
        snapshot_payload: dict[str, object],
        report_payload: dict[str, object],
        markdown_payload: str,
    ) -> None:
        try:
            results[name] = artifacts.write_daily_bundle(
                run_dir, snapshot_payload, report_payload, markdown_payload
            )
        except Exception as exc:  # pragma: no cover - asserted via result type
            results[name] = exc

    first = threading.Thread(
        target=writer,
        name="writer-a",
        args=("writer_a", snapshot.to_dict(), report, markdown),
    )
    second = threading.Thread(
        target=writer,
        name="writer-b",
        args=("writer_b", snapshot_alt, report_alt, markdown_alt),
    )

    first.start()
    assert first_started.wait(timeout=1)
    second.start()
    assert second_waiting.wait(timeout=1)
    second.join(timeout=1)
    release_first.set()
    first.join(timeout=1)

    assert isinstance(results["writer_a"], dict)
    assert isinstance(results["writer_b"], Exception)
    assert any(
        token in str(results["writer_b"])
        for token in ("immutable bundle conflict", "bundle lock busy")
    )
    assert (
        json.loads((run_dir / "snapshot.json").read_text(encoding="utf-8"))
        == snapshot.to_dict()
    )
    assert json.loads((run_dir / "report.json").read_text(encoding="utf-8")) == report
    assert (run_dir / "report.md").read_text(encoding="utf-8") == markdown
    assert not list(run_dir.glob("*.tmp"))


def test_write_daily_bundle_concurrent_identical_writers_are_idempotent(
    tmp_path, monkeypatch
):
    artifacts = importlib.import_module("panfeng.reports.artifacts")
    snapshot = _snapshot(candidates=[])
    report = build_daily_report(snapshot, report_id=REPORT_ID, session="close")
    markdown = render_daily_markdown(report)
    run_dir = tmp_path / "data" / "reports" / "daily" / TRADE_DATE_TEXT / REPORT_ID

    first_started = threading.Event()
    second_waiting = threading.Event()
    write_calls: list[tuple[str, str]] = []
    original_atomic = artifacts.atomic_write_immutable
    original_wait = artifacts._lock_wait

    # The timeouts below only synchronise the two threads; nothing here is a
    # timing assertion.  One second was not enough under a loaded machine -
    # starting a thread and reaching the lock could take longer, and the test
    # then failed for taking its time rather than for being wrong.
    handshake_timeout = 30.0

    # The handshake deliberately makes writer-a *hold the bundle lock* until
    # writer-b shows up.  The production lock budget is only 1 second, so on a
    # loaded machine writer-b hit `_BundleBusyError` roughly half the time and
    # the test failed for being slow instead of for being wrong.  Widen the
    # budget to match the handshake: this test is about idempotency, not about
    # how fast the lock is surrendered.
    monkeypatch.setattr(artifacts, "LOCK_TIMEOUT_SECONDS", handshake_timeout)

    def blocking_atomic(path: Path, content: bytes) -> None:
        write_calls.append((threading.current_thread().name, path.name))
        if threading.current_thread().name == "writer-a" and not first_started.is_set():
            first_started.set()
            assert second_waiting.wait(timeout=handshake_timeout)
        original_atomic(path, content)

    def waiting_lock(path: Path) -> None:
        if threading.current_thread().name == "writer-b":
            second_waiting.set()
        original_wait(path)

    monkeypatch.setattr(artifacts, "atomic_write_immutable", blocking_atomic)
    monkeypatch.setattr(artifacts, "_lock_wait", waiting_lock)

    results: dict[str, object] = {}

    def writer(name: str) -> None:
        try:
            results[name] = artifacts.write_daily_bundle(
                run_dir, snapshot.to_dict(), report, markdown
            )
        except Exception as exc:  # pragma: no cover - asserted via result type
            results[name] = exc

    first = threading.Thread(target=writer, name="writer-a", args=("writer_a",))
    second = threading.Thread(target=writer, name="writer-b", args=("writer_b",))

    first.start()
    assert first_started.wait(timeout=handshake_timeout)
    second.start()
    first.join(timeout=handshake_timeout)
    second.join(timeout=handshake_timeout)

    assert isinstance(results["writer_a"], dict)
    assert isinstance(results["writer_b"], dict)
    assert len(write_calls) == 3
    assert (
        json.loads((run_dir / "snapshot.json").read_text(encoding="utf-8"))
        == snapshot.to_dict()
    )
    assert json.loads((run_dir / "report.json").read_text(encoding="utf-8")) == report
    assert (run_dir / "report.md").read_text(encoding="utf-8") == markdown
    assert not list(run_dir.glob("*.tmp"))


@pytest.mark.parametrize("status", ["ready", "partial", "blocked"])
def test_daily_report_cli_indexes_only_after_bundle_exists(
    tmp_path, monkeypatch, status, capsys
):
    module = importlib.import_module("tools.daily_report")
    snapshot = _cli_snapshot(status)
    output_root = tmp_path / "daily"
    db_path = tmp_path / "panfeng.duckdb"
    db_path.write_bytes(b"")
    watchlist_path = tmp_path / "watchlist.yaml"
    signal_path = tmp_path / "signal.json"
    probe_path = tmp_path / "probe.json"

    watchlist_path.write_text("group_a:\n  - 002185.SZ\n", encoding="utf-8")
    signal_path.write_text('{"signal": true}\n', encoding="utf-8")
    probe_path.write_text('{"probe": true}\n', encoding="utf-8")

    build_calls: list[dict[str, object]] = []

    def fake_build_report_snapshot(*args, **kwargs):
        build_calls.append({"args": args, "kwargs": kwargs})
        return snapshot

    monkeypatch.setattr(module, "build_report_snapshot", fake_build_report_snapshot)

    class FakeStore:
        def __init__(self, path: Path):
            self.path = Path(path)
            self.calls: list[tuple[dict[str, object], list[dict[str, object]]]] = []

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def index_daily_report(self, run, signals):
            assert (
                output_root / TRADE_DATE_TEXT / REPORT_ID / "snapshot.json"
            ).exists()
            assert (output_root / TRADE_DATE_TEXT / REPORT_ID / "report.json").exists()
            assert (output_root / TRADE_DATE_TEXT / REPORT_ID / "report.md").exists()
            self.calls.append((dict(run), [dict(item) for item in signals]))

    fake_store = FakeStore(db_path)
    monkeypatch.setattr(module, "DuckDBStore", lambda path: fake_store)
    monkeypatch.setattr(
        module,
        "open_snapshot_store",
        lambda *_args, **_kwargs: _fake_open_snapshot_store(db_path),
    )

    exit_code = module.main(
        [
            "--db",
            str(db_path),
            "--watchlist",
            str(watchlist_path),
            "--signal-json",
            str(signal_path),
            "--probe-json",
            str(probe_path),
            "--output-root",
            str(output_root),
            "--date",
            TRADE_DATE_TEXT,
            "--session",
            "close",
            "--generated-at",
            "2026-08-26T07:10:00.123456+00:00",
            "--report-id",
            REPORT_ID,
        ]
    )
    stdout = capsys.readouterr().out.strip()

    assert exit_code == 0
    assert len(build_calls) == 1
    assert fake_store.calls
    run, signals = fake_store.calls[0]
    assert run["report_id"] == REPORT_ID
    assert run["trade_date"] == TRADE_DATE
    assert run["session"] == "close"
    assert run["decision_status"] == status
    assert isinstance(run["snapshot_path"], str) and run["snapshot_path"]
    assert isinstance(run["json_path"], str) and run["json_path"]
    assert isinstance(run["markdown_path"], str) and run["markdown_path"]
    assert signals == []
    payload = json.loads(
        (output_root / TRADE_DATE_TEXT / REPORT_ID / "report.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["decision_status"] == status
    assert payload["final_actions"][0]["action_type"] == "no_action"
    assert payload["final_actions"][0]["executable"] is False
    assert json.loads(stdout)["decision_status"] == status


def test_daily_report_cli_builds_from_read_only_snapshot_and_indexes_with_fresh_writer_store(
    tmp_path, monkeypatch, capsys
):
    module = importlib.import_module("tools.daily_report")
    snapshot = _cli_snapshot("blocked")
    output_root = tmp_path / "daily"
    db_path = tmp_path / "panfeng.duckdb"
    db_path.write_bytes(b"live-db")
    snapshot_db_path = tmp_path / "snapshots" / "daily-report-snapshot.duckdb"
    snapshot_db_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_db_path.write_bytes(b"snapshot-db")
    watchlist_path = tmp_path / "watchlist.yaml"
    watchlist_path.write_text("group_a:\n  - 002185.SZ\n", encoding="utf-8")

    created_stores = []
    build_calls = []
    index_calls = []

    class FakeStore:
        def __init__(self, path: Path, *, read_only: bool = False):
            self.path = Path(path)
            self.read_only = read_only
            self.connection = object()
            created_stores.append((self.path, self.read_only))

        def close(self):
            return None

        def index_daily_report(self, run, signals):
            index_calls.append(
                {
                    "path": self.path,
                    "read_only": self.read_only,
                    "run": dict(run),
                    "signals": [dict(item) for item in signals],
                }
            )

    def fake_build_report_snapshot(store, **kwargs):
        build_calls.append(
            {
                "path": store.path,
                "read_only": store.read_only,
                "kwargs": kwargs,
            }
        )
        return snapshot

    monkeypatch.setattr(module, "build_report_snapshot", fake_build_report_snapshot)
    monkeypatch.setattr(module, "DuckDBStore", FakeStore)
    monkeypatch.setattr(
        module,
        "open_snapshot_store",
        lambda *_args, **_kwargs: _fake_open_snapshot_store(snapshot_db_path),
    )

    exit_code = module.main(
        [
            "--db",
            str(db_path),
            "--watchlist",
            str(watchlist_path),
            "--output-root",
            str(output_root),
            "--date",
            TRADE_DATE_TEXT,
            "--session",
            "close",
            "--generated-at",
            "2026-08-26T07:10:00.123456+00:00",
            "--report-id",
            REPORT_ID,
        ]
    )
    stdout = capsys.readouterr().out.strip()

    assert exit_code == 0
    assert build_calls == [
        {
            "path": snapshot_db_path,
            "read_only": True,
            "kwargs": build_calls[0]["kwargs"],
        }
    ]
    assert index_calls and index_calls[0]["path"] == db_path
    assert index_calls[0]["read_only"] is False
    assert created_stores == [(db_path, False)]
    assert json.loads(stdout)["indexed"] is True


def test_daily_report_cli_accepts_trade_date_alias_and_rejects_conflicts(
    tmp_path, monkeypatch, capsys
):
    module = importlib.import_module("tools.daily_report")
    snapshot = _cli_snapshot("blocked")
    db_path = tmp_path / "panfeng.duckdb"
    db_path.write_bytes(b"")
    watchlist_path = tmp_path / "watchlist.yaml"
    output_root = tmp_path / "daily"

    watchlist_path.write_text("group_a:\n  - 002185.SZ\n", encoding="utf-8")
    monkeypatch.setattr(
        module, "build_report_snapshot", lambda *args, **kwargs: snapshot
    )
    monkeypatch.setattr(
        module,
        "open_snapshot_store",
        lambda *_args, **_kwargs: _fake_open_snapshot_store(db_path),
    )

    class FakeStore:
        def __init__(self, path: Path):
            self.path = Path(path)

        def close(self):
            return None

        def index_daily_report(self, run, signals):
            return None

    monkeypatch.setattr(module, "DuckDBStore", lambda path: FakeStore(path))

    ok_exit = module.main(
        [
            "--db",
            str(db_path),
            "--watchlist",
            str(watchlist_path),
            "--output-root",
            str(output_root),
            "--trade-date",
            TRADE_DATE_TEXT,
            "--session",
            "close",
            "--generated-at",
            "2026-08-26T07:10:00.123456+00:00",
        ]
    )
    ok_stdout = capsys.readouterr().out.strip()
    assert ok_exit == 0
    assert json.loads(ok_stdout)["decision_status"] == "blocked"

    conflict_exit = module.main(
        [
            "--db",
            str(db_path),
            "--watchlist",
            str(watchlist_path),
            "--output-root",
            str(output_root),
            "--date",
            TRADE_DATE_TEXT,
            "--trade-date",
            "2026-08-25",
            "--session",
            "close",
            "--generated-at",
            "2026-08-26T07:10:00.123456+00:00",
        ]
    )
    conflict_stderr = capsys.readouterr().err.strip()
    assert conflict_exit != 0
    assert "--date" in conflict_stderr or "conflict" in conflict_stderr


def test_daily_report_cli_preserves_bundle_when_index_fails(
    tmp_path, monkeypatch, capsys
):
    module = importlib.import_module("tools.daily_report")
    snapshot = _cli_snapshot("blocked")
    output_root = tmp_path / "daily"
    db_path = tmp_path / "panfeng.duckdb"
    db_path.write_bytes(b"")
    watchlist_path = tmp_path / "watchlist.yaml"

    watchlist_path.write_text("group_a:\n  - 002185.SZ\n", encoding="utf-8")

    monkeypatch.setattr(
        module, "build_report_snapshot", lambda *args, **kwargs: snapshot
    )
    monkeypatch.setattr(
        module,
        "open_snapshot_store",
        lambda *_args, **_kwargs: _fake_open_snapshot_store(db_path),
    )

    class FakeStore:
        def __init__(self, path: Path):
            self.path = Path(path)

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def index_daily_report(self, run, signals):
            assert (
                output_root / TRADE_DATE_TEXT / REPORT_ID / "snapshot.json"
            ).exists()
            assert (output_root / TRADE_DATE_TEXT / REPORT_ID / "report.json").exists()
            assert (output_root / TRADE_DATE_TEXT / REPORT_ID / "report.md").exists()
            raise RuntimeError("index failed")

    monkeypatch.setattr(module, "DuckDBStore", lambda path: FakeStore(path))

    exit_code = module.main(
        [
            "--db",
            str(db_path),
            "--watchlist",
            str(watchlist_path),
            "--output-root",
            str(output_root),
            "--date",
            TRADE_DATE_TEXT,
            "--session",
            "close",
            "--generated-at",
            "2026-08-26T07:10:00.123456+00:00",
            "--report-id",
            REPORT_ID,
        ]
    )
    stderr = capsys.readouterr().err.strip()

    assert exit_code != 0
    assert stderr.startswith("error:")
    assert "Traceback" not in stderr
    assert (output_root / TRADE_DATE_TEXT / REPORT_ID / "snapshot.json").exists()
    assert (output_root / TRADE_DATE_TEXT / REPORT_ID / "report.json").exists()
    assert (output_root / TRADE_DATE_TEXT / REPORT_ID / "report.md").exists()


def test_daily_report_cli_rejects_malformed_signal_json_without_traceback(
    tmp_path, capsys
):
    module = importlib.import_module("tools.daily_report")
    db_path = tmp_path / "panfeng.duckdb"
    db_path.write_bytes(b"")
    watchlist_path = tmp_path / "watchlist.yaml"
    signal_path = tmp_path / "signal.json"
    output_root = tmp_path / "daily"

    watchlist_path.write_text("group_a:\n  - 002185.SZ\n", encoding="utf-8")
    signal_path.write_text(
        '{"schema_version": 1, "artifact_type": "signal_scan", "trade_date": "2026-08-26", "candidate_count": NaN, "actionable_count": 0, "blocked_count": 0, "candidates": []}\n',
        encoding="utf-8",
    )

    exit_code = module.main(
        [
            "--db",
            str(db_path),
            "--watchlist",
            str(watchlist_path),
            "--signal-json",
            str(signal_path),
            "--output-root",
            str(output_root),
            "--date",
            TRADE_DATE_TEXT,
            "--session",
            "close",
            "--generated-at",
            "2026-08-26T07:10:00.123456+00:00",
        ]
    )
    stderr = capsys.readouterr().err.strip()

    assert exit_code != 0
    assert stderr.startswith("error:")
    assert "Traceback" not in stderr
    assert not output_root.exists() or not any(output_root.iterdir())


def test_daily_report_cli_rejects_invalid_report_input_without_creating_db(
    tmp_path, capsys
):
    module = importlib.import_module("tools.daily_report")
    db_path = tmp_path / "missing.duckdb"
    watchlist_path = tmp_path / "watchlist.yaml"
    output_root = tmp_path / "daily"

    watchlist_path.write_text("group_a:\n  - 002185.SZ\n", encoding="utf-8")

    exit_code = module.main(
        [
            "--db",
            str(db_path),
            "--watchlist",
            str(watchlist_path),
            "--output-root",
            str(output_root),
            "--date",
            TRADE_DATE_TEXT,
            "--report-id",
            "2026-08-25-close-20260826T071000123456Z",
            "--session",
            "close",
            "--generated-at",
            "2026-08-26T07:10:00.123456+00:00",
        ]
    )
    stderr = capsys.readouterr().err.strip()

    assert exit_code != 0
    assert "Traceback" not in stderr
    assert not db_path.exists()


def test_daily_report_cli_rejects_missing_db_without_creating_file(tmp_path, capsys):
    module = importlib.import_module("tools.daily_report")
    db_path = tmp_path / "missing.duckdb"
    watchlist_path = tmp_path / "watchlist.yaml"
    output_root = tmp_path / "daily"

    watchlist_path.write_text("group_a:\n  - 002185.SZ\n", encoding="utf-8")

    exit_code = module.main(
        [
            "--db",
            str(db_path),
            "--watchlist",
            str(watchlist_path),
            "--output-root",
            str(output_root),
            "--date",
            TRADE_DATE_TEXT,
            "--report-id",
            REPORT_ID,
            "--session",
            "close",
            "--generated-at",
            "2026-08-26T07:10:00.123456+00:00",
        ]
    )
    stderr = capsys.readouterr().err.strip()

    assert exit_code != 0
    assert "Traceback" not in stderr
    assert not db_path.exists()


def test_daily_report_cli_does_not_touch_network_or_fetch_layers(tmp_path, monkeypatch):
    module = importlib.import_module("tools.daily_report")
    snapshot = _cli_snapshot("blocked")
    db_path = tmp_path / "panfeng.duckdb"
    db_path.write_bytes(b"")
    watchlist_path = tmp_path / "watchlist.yaml"
    output_root = tmp_path / "daily"

    watchlist_path.write_text("group_a:\n  - 002185.SZ\n", encoding="utf-8")
    monkeypatch.setattr(
        module, "build_report_snapshot", lambda *args, **kwargs: snapshot
    )
    monkeypatch.setattr(
        module,
        "open_snapshot_store",
        lambda *_args, **_kwargs: _fake_open_snapshot_store(db_path),
    )

    class FakeStore:
        def __init__(self, path: Path):
            self.path = Path(path)

        def close(self):
            return None

        def index_daily_report(self, run, signals):
            return None

    monkeypatch.setattr(module, "DuckDBStore", lambda path: FakeStore(path))

    import socket
    import urllib.request
    import tools.a_share_intraday_probe as probe_module

    def boom(*_args, **_kwargs):
        raise AssertionError("network/fetch path should not be reached")

    monkeypatch.setattr(socket, "socket", boom)
    monkeypatch.setattr(urllib.request, "urlopen", boom, raising=False)
    monkeypatch.setattr(probe_module, "fetch_tencent", boom)
    monkeypatch.setattr(probe_module, "fetch_eastmoney", boom)

    exit_code = module.main(
        [
            "--db",
            str(db_path),
            "--watchlist",
            str(watchlist_path),
            "--output-root",
            str(output_root),
            "--date",
            TRADE_DATE_TEXT,
            "--session",
            "close",
            "--generated-at",
            "2026-08-26T07:10:00.123456+00:00",
        ]
    )

    assert exit_code == 0
    assert (output_root / TRADE_DATE_TEXT / REPORT_ID / "report.json").exists()


def test_daily_report_cli_real_duckdb_smoke_writes_blocked_report(tmp_path, capsys):
    module = importlib.import_module("tools.daily_report")
    from panfeng.config import load_config

    config = load_config()
    db_path = tmp_path / "panfeng.duckdb"
    shutil.copy2(config.storage.database, db_path)
    output_root = tmp_path / "reports"
    generated_at = datetime.now(timezone.utc)
    report_id = importlib.import_module("panfeng.reports.artifacts").make_report_id(
        TRADE_DATE,
        "close",
        generated_at,
    )

    exit_code = module.main(
        [
            "--db",
            str(db_path),
            "--watchlist",
            str(config.root / "configs" / "watchlist.yaml"),
            "--output-root",
            str(output_root),
            "--date",
            TRADE_DATE_TEXT,
            "--session",
            "close",
            "--generated-at",
            generated_at.isoformat(),
            "--report-id",
            report_id,
        ]
    )
    stdout = capsys.readouterr().out.strip()

    assert exit_code == 0
    payload = json.loads(
        (output_root / TRADE_DATE_TEXT / report_id / "report.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["schema_version"] == 1
    assert payload["decision_status"] == "blocked"
    assert payload["offline"] is True
    assert len(payload["final_actions"]) == 1
    assert payload["final_actions"][0]["action_type"] == "no_action"
    assert payload["final_actions"][0]["executable"] is False
    assert (output_root / TRADE_DATE_TEXT / report_id / "snapshot.json").exists()
    assert (output_root / TRADE_DATE_TEXT / report_id / "report.md").exists()
    assert json.loads(stdout)["decision_status"] == "blocked"
