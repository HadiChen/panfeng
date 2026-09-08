import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import cast

import pytest

from panfeng.reports.decision_bundle import build_decision_bundle
from panfeng.validation.paper import record_paper_order
from panfeng.validation.preregistration import load_preregistration_binding


def test_paper_order_tracks_signal_fill_and_pending_ambiguous_states():
    at = datetime(2026, 9, 4, 9, 35, tzinfo=timezone.utc)
    assert (
        record_paper_order(
            signal_at=at, symbol="000001.SZ", side="buy", quantity=100, fill=10.0
        ).status
        == "filled"
    )
    assert (
        record_paper_order(
            signal_at=at, symbol="000001.SZ", side="buy", quantity=100, fill=None
        ).status
        == "pending"
    )
    assert (
        record_paper_order(
            signal_at=at,
            symbol="000001.SZ",
            side="buy",
            quantity=100,
            fill=None,
            next_day_path="ambiguous",
        ).status
        == "ambiguous"
    )


def test_paper_order_tracks_t1_lock_next_day_path_and_blocks_live_calls():
    at = datetime(2026, 9, 4, 9, 35, tzinfo=timezone.utc)
    order = record_paper_order(
        signal_at=at,
        symbol="000001.SZ",
        side="buy",
        quantity=100,
        fill=10.0,
        t1_locked_quantity=100,
        next_day_path="hold",
        live_order_calls=0,
    )

    assert order.t1_locked_quantity == 100
    assert order.next_day_path == "hold"
    assert order.live_order_calls == 0


def test_paper_order_rejects_live_order_calls():
    at = datetime(2026, 9, 4, 9, 35, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        record_paper_order(
            signal_at=at,
            symbol="000001.SZ",
            side="buy",
            quantity=100,
            fill=10.0,
            live_order_calls=1,
        )


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"quantity": 50}, "100-share lot"),
        ({"quantity": 100.5}, "positive 100-share lot"),
        ({"fill": -1.0}, "finite and positive"),
        ({"fill": "10.0"}, "fill must be a finite number"),
        ({"t1_locked_quantity": 200}, "t1_locked_quantity"),
        ({"data_status": "unknown"}, "data_status"),
        ({"data_status": None}, "data_status must be a non-empty string"),
    ],
)
def test_paper_order_fails_closed_for_invalid_execution_evidence(kwargs, message):
    values = {
        "signal_at": datetime(2026, 9, 4, 9, 35, tzinfo=timezone.utc),
        "symbol": "000001.SZ",
        "side": "buy",
        "quantity": 100,
        "fill": 10.0,
        **kwargs,
    }
    with pytest.raises(ValueError, match=message):
        record_paper_order(**values)


def _registered_decision_payload(signal_date: str) -> dict[str, object]:
    return {
        "data_integrity": {"status": "ready", "reason_codes": ()},
        "market_state": {"trade_date": signal_date, "status": "range"},
        "sector_state": {"trade_date": signal_date, "status": "rotation"},
        "strategy_candidates": (
            {
                "object_type": "strategy_candidate",
                "candidate_id": "candidate:paper-tracking",
                "strategy_id": "ma5_pullback_right_side",
                "strategy_version": "1.0.0",
                "market_regime": "range",
                "sector_stage": "rotation",
                "setup": "ma5_pullback_right_side",
                "position": "starter_only",
            },
        ),
        "position_actions": (),
        "execution_plan": {"action_type": "no_action", "executable": False},
        "t1_plan": {},
        "review_hooks": (),
        "canonical_objects": (),
        "source_dates": {"signal": signal_date},
        "evidence_refs": ("#/strategy_candidates/0",),
        "transition_history": (),
        "account_constraints": {},
    }


def test_paper_tracking_registered_binding_enforces_boundary_and_reference():
    root = Path(__file__).resolve().parents[1]
    binding = load_preregistration_binding(
        "docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json",
        project_root=root,
    )
    identity = {
        "strategy_id": binding.strategy_id,
        "strategy_version": binding.strategy_version,
    }
    scope = dict(binding.lifecycle_scope)
    reference = binding.reference()
    with pytest.raises(ValueError, match="forward evidence must start after"):
        build_decision_bundle(
            report_id="paper-tracking-boundary",
            input_manifest_hash="sha256:" + "a" * 64,
            status="ready",
            payload=_registered_decision_payload("2026-09-08"),
            strategy_identity=identity,
            lifecycle_scope=scope,
            preregistration_artifact=reference,
        )
    report = build_decision_bundle(
        report_id="paper-tracking-forward",
        input_manifest_hash="sha256:" + "b" * 64,
        status="ready",
        payload=_registered_decision_payload("2026-09-09"),
        strategy_identity=identity,
        lifecycle_scope=scope,
        preregistration_artifact=reference,
    ).to_dict()
    assert report["strategy_candidates"][0]["market_regime"] == "range"
    assert report["preregistration_artifact"] == binding.reference()

    invalid_reference = {**binding.reference(), "path": "../outside.json"}
    with pytest.raises(ValueError):
        build_decision_bundle(
            report_id="paper-tracking-bad-reference",
            input_manifest_hash="sha256:" + "c" * 64,
            status="ready",
            payload=_registered_decision_payload("2026-09-09"),
            strategy_identity=identity,
            lifecycle_scope=scope,
            preregistration_artifact=invalid_reference,
        )


def test_paper_track_cli_is_immutable_and_rejects_content_mismatch(tmp_path, capsys):
    module = __import__("tools.paper_track", fromlist=["main"])
    input_path = tmp_path / "paper-input.json"
    output_dir = tmp_path / "paper-output"
    input_payload = {
        "report_id": "paper-2026-09-04-1",
        "config": {"strategy_id": "ma5_pullback_right_side"},
        "orders": [
            {
                "signal_at": "2026-09-04T09:35:00+00:00",
                "symbol": "000426.SZ",
                "side": "buy",
                "quantity": 100,
                "fill": 10.0,
                "t1_locked_quantity": 100,
                "next_day_path": "hold",
                "live_order_calls": 0,
            },
            {
                "signal_at": "2026-09-04T09:35:00+00:00",
                "symbol": "000603.SZ",
                "side": "buy",
                "quantity": 100,
                "fill": None,
                "next_day_path": "ambiguous",
                "live_order_calls": 0,
            },
        ],
    }
    input_path.write_text(
        json.dumps(input_payload, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    expected_hash = hashlib.sha256(input_path.read_bytes()).hexdigest()

    exit_code = module.main(
        [
            "--input",
            str(input_path),
            "--output",
            str(output_dir),
            "--refresh",
            "none",
        ]
    )
    stdio = capsys.readouterr()
    assert exit_code == 0
    assert stdio.out == ""
    report_path = output_dir / "report.json"
    markdown_path = output_dir / "report.md"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["report_id"] == "paper-2026-09-04-1"
    assert report["input_manifest_hash"] == f"sha256:{expected_hash}"
    assert report["mode"] == "paper"
    assert report["ambiguous"] == 1
    assert report["orders"][0]["t1_locked_quantity"] == 100
    assert markdown_path.exists()

    second_exit = module.main(
        [
            "--input",
            str(input_path),
            "--output",
            str(output_dir),
            "--refresh",
            "none",
        ]
    )
    capsys.readouterr()
    assert second_exit == 0

    orders = cast(list[dict[str, object]], input_payload["orders"])
    orders[0]["next_day_path"] = "false_positive"
    input_path.write_text(
        json.dumps(input_payload, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    mismatch_exit = module.main(
        [
            "--input",
            str(input_path),
            "--output",
            str(output_dir),
            "--refresh",
            "none",
        ]
    )
    mismatch_stderr = capsys.readouterr().err
    assert mismatch_exit != 0
    assert "immutable bundle conflict" in mismatch_stderr
    assert (
        json.loads(report_path.read_text(encoding="utf-8"))["input_manifest_hash"]
        == f"sha256:{expected_hash}"
    )
