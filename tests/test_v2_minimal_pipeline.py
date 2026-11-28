from __future__ import annotations

import json

from panfeng.reports.decision_bundle import expand_report_sections
import importlib
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from panfeng.contracts import EvidenceStatus, SourceGate


TZ = ZoneInfo("Asia/Shanghai")
GENERATED_AT = datetime(2026, 9, 9, 15, 30, tzinfo=TZ)


def _gate(status: EvidenceStatus) -> SourceGate:
    return SourceGate(
        gate_id="source-gate:2026-09-09",
        status=status,
        reason=(
            "required sources are available"
            if status is EvidenceStatus.AVAILABLE
            else "required source is unavailable"
        ),
        evidence_refs=("fact:2026-09-09",),
    )


def _run_pipeline(**kwargs):
    try:
        module = importlib.import_module("panfeng.automation.v2_pipeline")
    except ModuleNotFoundError:
        pytest.fail("minimal v2 pipeline entrypoint is missing", pytrace=False)
    return module.run_minimal_v2_pipeline(**kwargs)


def _pipeline_module():
    try:
        return importlib.import_module("panfeng.automation.v2_pipeline")
    except ModuleNotFoundError:
        pytest.fail("minimal v2 pipeline entrypoint is missing", pytrace=False)


def test_blocked_chain_persists_schema_v2_no_action_and_skips_candidates(
    tmp_path: Path,
) -> None:
    calls = 0

    def candidate_provider() -> tuple[object, ...]:
        nonlocal calls
        calls += 1
        return ()

    result = _run_pipeline(
        run_id="2026-09-09-close-test",
        trade_date="2026-09-09",
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "1" * 64,
        source_gate=_gate(EvidenceStatus.UNAVAILABLE),
        output_dir=tmp_path / "v2-run",
        candidate_provider=candidate_provider,
    )

    report = expand_report_sections(
        json.loads(result.json_path.read_text(encoding="utf-8"))
    )
    assert calls == 0
    assert result.stage == "data_checked"
    assert report["schema_version"] == 2
    assert report["status"] == "blocked"
    assert report["run_id"] == "2026-09-09-close-test"
    assert report["execution_plan"]["action_type"] == "no_action"
    assert report["execution_plan"]["executable"] is False
    assert report["position_actions"][0]["action_type"] == "no_action"


@pytest.mark.parametrize(
    "status",
    [
        EvidenceStatus.STALE,
        EvidenceStatus.SINGLE_SOURCE,
        EvidenceStatus.DIVERGED,
        EvidenceStatus.CONFLICT,
        EvidenceStatus.UNAVAILABLE,
        EvidenceStatus.UNKNOWN,
    ],
)
def test_non_available_core_source_statuses_fail_closed(
    tmp_path: Path, status: EvidenceStatus
) -> None:
    result = _run_pipeline(
        run_id=f"2026-09-09-close-{status.value}",
        trade_date="2026-09-09",
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "5" * 64,
        source_gate=_gate(status),
        output_dir=tmp_path / status.value,
        candidate_provider=lambda: pytest.fail("blocked source reached candidates"),
    )

    assert result.stage == "data_checked"
    assert result.bundle.status == "blocked"


def test_ready_chain_distinguishes_healthy_no_action_from_blocked(
    tmp_path: Path,
) -> None:
    result = _run_pipeline(
        run_id="2026-09-09-close-ready",
        trade_date="2026-09-09",
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "2" * 64,
        source_gate=_gate(EvidenceStatus.AVAILABLE),
        output_dir=tmp_path / "v2-ready",
        candidate_provider=lambda: (),
    )

    report = expand_report_sections(
        json.loads(result.json_path.read_text(encoding="utf-8"))
    )
    assert result.stage == "review_pending"
    assert report["status"] == "ready"
    assert report["data_integrity"]["status"] == "ready"
    assert report["strategy_candidates"] == []
    assert report["execution_plan"]["action_type"] == "no_action"
    assert report["execution_plan"]["executable"] is False


def test_candidate_stage_failure_persists_partial_without_later_transitions(
    tmp_path: Path,
) -> None:
    def fail_candidates() -> tuple[object, ...]:
        raise RuntimeError("candidate producer failed")

    result = _run_pipeline(
        run_id="2026-09-09-close-partial",
        trade_date="2026-09-09",
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "6" * 64,
        source_gate=_gate(EvidenceStatus.AVAILABLE),
        output_dir=tmp_path / "v2-partial",
        candidate_provider=fail_candidates,
    )

    report = expand_report_sections(
        json.loads(result.json_path.read_text(encoding="utf-8"))
    )
    transitions = [item["to"] for item in report["transition_history"]]
    assert result.stage == "features_ready"
    assert report["status"] == "partial"
    assert "candidates_generated" not in transitions
    assert report["execution_plan"]["executable"] is False


def test_minimal_chain_is_byte_idempotent_and_rejects_conflicting_rewrite(
    tmp_path: Path,
) -> None:
    kwargs = {
        "run_id": "2026-09-09-close-idempotent",
        "trade_date": "2026-09-09",
        "generated_at": GENERATED_AT,
        "input_manifest_hash": "sha256:" + "3" * 64,
        "source_gate": _gate(EvidenceStatus.AVAILABLE),
        "output_dir": tmp_path / "v2-idempotent",
        "candidate_provider": lambda: (),
    }
    first = _run_pipeline(**kwargs)
    before = first.json_path.read_bytes(), first.markdown_path.read_bytes()
    second = _run_pipeline(**kwargs)

    assert before == (
        second.json_path.read_bytes(),
        second.markdown_path.read_bytes(),
    )

    with pytest.raises(ValueError, match="immutable v2 decision artifact conflict"):
        _run_pipeline(**(kwargs | {"input_manifest_hash": "sha256:" + "4" * 64}))


def test_signal_input_source_gate_uses_frozen_daily_gates_not_v1_actions(
    tmp_path: Path,
) -> None:
    input_path = tmp_path / "signal-input-final.json"
    input_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "artifact_type": "signal_input",
                "trade_date": "2026-09-09",
                "rows": [
                    {
                        "code": "600000.SH",
                        "gates": {
                            "daily": {
                                "status": "available",
                                "allowed": True,
                                "reason": "daily source is available",
                                "observations": [
                                    {
                                        "source": "hithink",
                                        "provider": "hithink-finance",
                                        "last_success_at": "2026-09-09T06:30:00+00:00",
                                        "data_date": "2026-09-09",
                                        "effective_adjust": "forward",
                                        "error": None,
                                    }
                                ],
                            },
                            "intraday": {
                                "status": "unavailable",
                                "allowed": False,
                                "reason": "intraday source is unavailable",
                            },
                        },
                    }
                ],
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )

    module = _pipeline_module()
    close_gate = module.source_gate_from_signal_input(
        input_path, trade_date="2026-09-09", mode="close"
    )
    intraday_gate = module.source_gate_from_signal_input(
        input_path, trade_date="2026-09-09", mode="intraday"
    )

    assert close_gate.status is EvidenceStatus.AVAILABLE
    assert close_gate.source_identity == ("hithink:hithink-finance:forward",)
    assert close_gate.last_success_at == datetime.fromisoformat(
        "2026-09-09T06:30:00+00:00"
    )
    assert close_gate.data_date == "2026-09-09"
    assert close_gate.adjustment_mode == "forward"
    assert intraday_gate.status is EvidenceStatus.UNAVAILABLE


def test_mixed_source_dates_fail_closed_instead_of_using_requested_trade_date(
    tmp_path: Path,
) -> None:
    input_path = tmp_path / "mixed-date-input.json"
    rows = []
    for index, source_date in enumerate(("2026-09-09", "2026-09-10")):
        rows.append(
            {
                "code": f"60000{index}.SH",
                "gates": {
                    "daily": {
                        "status": "available",
                        "allowed": True,
                        "reason": "available",
                        "observations": [
                            {
                                "source": "hithink",
                                "provider": "hithink-finance",
                                "last_success_at": "2026-09-09T06:30:00+00:00",
                                "data_date": source_date,
                                "effective_adjust": "forward",
                                "error": None,
                            }
                        ],
                    }
                },
            }
        )
    input_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "artifact_type": "signal_input",
                "trade_date": "2026-09-09",
                "rows": rows,
            }
        ),
        encoding="utf-8",
    )

    gate = _pipeline_module().source_gate_from_signal_input(
        input_path, trade_date="2026-09-09", mode="close"
    )

    assert gate.status is EvidenceStatus.CONFLICT
    assert "source_date_conflict" in gate.reason_codes


def test_available_observation_missing_adjustment_fails_closed(tmp_path: Path) -> None:
    input_path = tmp_path / "missing-adjustment.json"
    input_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "artifact_type": "signal_input",
                "trade_date": "2026-09-09",
                "rows": [
                    {
                        "code": "600000.SH",
                        "gates": {
                            "daily": {
                                "status": "available",
                                "allowed": True,
                                "reason": "available",
                                "observations": [
                                    {
                                        "source": "hithink",
                                        "provider": "hithink-finance",
                                        "last_success_at": "2026-09-09T06:30:00+00:00",
                                        "data_date": "2026-09-09",
                                        "error": None,
                                    }
                                ],
                            }
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    gate = _pipeline_module().source_gate_from_signal_input(
        input_path, trade_date="2026-09-09", mode="close"
    )

    assert gate.status is EvidenceStatus.CONFLICT
    assert "source_identity_incomplete" in gate.reason_codes


def test_stale_supplemental_observation_does_not_override_current_primary(
    tmp_path: Path,
) -> None:
    input_path = tmp_path / "current-primary-with-stale-supplemental.json"
    input_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "artifact_type": "signal_input",
                "trade_date": "2026-09-10",
                "rows": [
                    {
                        "code": "600000.SH",
                        "gates": {
                            "daily": {
                                "status": "available",
                                "allowed": True,
                                "reason": "required source coverage is available",
                                "observations": [
                                    {
                                        "source": "akshare",
                                        "provider": "stock_zh_a_hist_tx",
                                        "last_success_at": "2026-08-31T07:53:00+00:00",
                                        "data_date": "2026-08-28",
                                        "effective_adjust": "qfq",
                                        "error": None,
                                    },
                                    {
                                        "source": "hithink",
                                        "provider": "hithink-finance",
                                        "last_success_at": "2026-09-10T10:05:00+00:00",
                                        "data_date": "2026-09-10",
                                        "effective_adjust": "forward",
                                        "error": None,
                                    },
                                ],
                            }
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    gate = _pipeline_module().source_gate_from_signal_input(
        input_path, trade_date="2026-09-10", mode="close"
    )

    assert gate.status is EvidenceStatus.AVAILABLE
    assert gate.source_identity == ("hithink:hithink-finance:forward",)
    assert gate.data_date == "2026-09-10"
    assert gate.adjustment_mode == "forward"
    assert "supplemental_source_stale" in gate.reason_codes


def test_non_finite_candidate_becomes_partial_audit_artifact(tmp_path: Path) -> None:
    result = _run_pipeline(
        run_id="2026-09-09-close-non-finite-candidate",
        trade_date="2026-09-09",
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "9" * 64,
        source_gate=_gate(EvidenceStatus.AVAILABLE),
        output_dir=tmp_path / "non-finite-candidate",
        candidate_provider=lambda: ({"candidate_id": "bad", "score": float("nan")},),
    )

    report = expand_report_sections(
        json.loads(result.json_path.read_text(encoding="utf-8"))
    )
    assert result.stage == "features_ready"
    assert report["status"] == "partial"
    assert report["data_integrity"]["reason_codes"] == ["candidate_stage_failed"]
