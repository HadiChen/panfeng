from __future__ import annotations

import hashlib
import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import cast

import pytest

from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.reports.decision_bundle import (
    build_decision_bundle,
    render_decision_markdown,
)
from panfeng.portfolio.t1 import (
    FLAT_OPEN,
    HIGH_OPEN,
    LOW_OPEN,
    NextDayScenario,
    NextDayScenarios,
)
from panfeng.reports.execution_plan import project_execution_plan
from panfeng.risk.action_plan import build_action_plan
from panfeng.validation.preregistration import load_preregistration_binding


TZ = ZoneInfo("Asia/Shanghai")


def ts(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 9, day, hour, minute, tzinfo=TZ)


def next_day_scenarios() -> NextDayScenarios:
    """All three openings; a new lot owes a plan for each one."""

    def one(kind: str) -> NextDayScenario:
        return NextDayScenario(
            kind,
            trigger="开盘形态确认",
            wait="等待承接确认",
            cancel="板块同步转弱",
            invalidation="跌破失效位离场",
            becomes_sellable="次日开盘起可卖",
        )

    return NextDayScenarios(
        gap_up=one(HIGH_OPEN),
        flat_open=one(FLAT_OPEN),
        gap_down=one(LOW_OPEN),
    )


def portfolio_snapshot():
    ledger = LotLedger(starting_cash=Decimal("10000"))
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-old",
            symbol="600000.SH",
            side="buy",
            quantity=500,
            price=Decimal("10"),
            executed_at=ts(1, 10),
            role="trading",
            strategy_id="trend_follow",
            reconciliation_source="broker_import",
        )
    )
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-today",
            symbol="600000.SH",
            side="buy",
            quantity=500,
            price=Decimal("10"),
            executed_at=ts(2, 10),
            role="trading",
            strategy_id="trend_follow",
            reconciliation_source="broker_import",
        )
    )
    return ledger.snapshot_at(ts(2, 14))


def bundle_payload(*, executable: bool = True) -> dict[str, object]:
    action_plan = build_action_plan(
        action_plan_id="action:600000.SH:1",
        action="open",
        classification="confirmed_entry",
        entry_band=(10.0, 10.5),
        no_chase=False,
        pressure=11.0,
        invalidation=9.5,
        position_precondition="flat",
        evidence_refs=("evidence:entry",),
        blocking_reasons=() if executable else ("source_blocked",),
        generated_at=ts(4, 15),
        as_of=ts(4, 14, 55),
        source="hithink",
        data_date="2026-09-04",
        confidence=0.8,
    )
    execution_plan = project_execution_plan(
        action_plan,
        portfolio_snapshot(),
        size=200,
        intraday_evidence_status="available" if executable else "diverged",
        next_day_plan="high_open" if executable else "flat_open",
        next_day_scenarios=next_day_scenarios(),
        # 批次 43：open 计划必须带策略条件（SETUP_SPECS 语义），否则执行计划
        # 被 fail-closed 门禁判为不可执行，本夹具就不再构造"可执行计划"。
        strategy_conditions={"required": ("close", "ma5")},
    )
    payload: dict[str, object] = {
        "data_integrity": {
            "status": "ready" if executable else "partial",
            "reason_codes": () if executable else ("intraday_evidence_blocked",),
        },
        "market_state": {
            "trade_date": "2026-09-04",
            "source_date": "2026-09-04",
            "status": "trend",
        },
        "sector_state": {
            "trade_date": "2026-09-04",
            "source_date": "2026-09-04",
            "status": "trend_extension",
        },
        "strategy_candidates": (
            {
                "object_type": "strategy_candidate",
                "candidate_id": "candidate:600000.SH:1",
                "version": 2,
                "source_date": "2026-09-04",
            },
        ),
        "position_actions": (action_plan.to_dict(),),
        "execution_plan": execution_plan.to_dict(),
        "t1_plan": {
            "high_open": "hold",
            "flat_open": "watch",
            "low_open": "trim",
        },
        "review_hooks": (
            {
                "hook_id": "review:next-open",
                "reason": "intraday_evidence_blocked" if not executable else "ok",
            },
        ),
        "canonical_objects": (
            {
                "object_type": "action_plan",
                "object_id": "action:600000.SH:1",
                "version": 2,
            },
            {
                "object_type": "holding_account",
                "object_id": "account:demo",
                "version": 2,
            },
        ),
        "source_dates": {
            "signal": "2026-09-04",
            "portfolio": "2026-09-04",
        },
        "evidence_refs": (
            "#/strategy_candidates/0",
            "#/execution_plan",
        ),
        "transition_history": (
            {
                "from": "candidate",
                "to": "execution_ready",
                "reason": "fresh_setup",
            },
        ),
        "account_constraints": {
            "cash_available": 10000,
            "sellable_quantity": 500,
            "locked_quantity": 500,
        },
    }
    return payload


def test_decision_bundle_renders_canonical_sections_and_is_deterministic():
    bundle = build_decision_bundle(
        report_id="bundle-2026-09-04-1",
        input_manifest_hash="sha256:1111111111111111111111111111111111111111111111111111111111111111",
        status="ready",
        payload=bundle_payload(),
    )
    other = build_decision_bundle(
        report_id="bundle-2026-09-04-1",
        input_manifest_hash="sha256:1111111111111111111111111111111111111111111111111111111111111111",
        status="ready",
        payload=bundle_payload(),
    )

    payload = bundle.to_dict()
    markdown = render_decision_markdown(bundle)

    assert bundle.schema_version == 2
    assert payload["schema_version"] == 2
    assert payload["research_only"] is True
    assert payload["offline"] is True
    assert payload["source_dates"]["signal"] == "2026-09-04"
    assert payload["execution_plan"]["next_day_plan"] == "high_open"
    assert payload["canonical_objects"][0]["object_type"] == "action_plan"
    assert payload["account_constraints"]["sellable_quantity"] == 500
    assert "# Decision Bundle" in markdown
    assert "bundle-2026-09-04-1" in markdown
    assert bundle.digest() == other.digest()
    with pytest.raises(TypeError):
        bundle.payload["account_constraints"]["sellable_quantity"] = 0


def test_decision_bundle_rejects_executable_actions_when_report_is_partial_or_blocked():
    payload = bundle_payload(executable=True)
    payload["data_integrity"] = {
        "status": "partial",
        "reason_codes": ("intraday_evidence_blocked",),
    }

    with pytest.raises(
        ValueError, match="blocked/partial report cannot contain an executable action"
    ):
        build_decision_bundle(
            report_id="bundle-2026-09-04-2",
            input_manifest_hash="sha256:2222222222222222222222222222222222222222222222222222222222222222",
            status="partial",
            payload=payload,
        )


def test_decision_bundle_preserves_candidate_observations_but_binds_registered_scope():
    root = Path(__file__).resolve().parents[1]
    binding = load_preregistration_binding(
        "docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json",
        project_root=root,
    )
    payload = bundle_payload()
    payload["strategy_candidates"] = (
        {
            "object_type": "strategy_candidate",
            "candidate_id": "candidate:600000.SH:registered",
            "strategy_id": "ma5_pullback_right_side",
            "strategy_version": "1.0.0",
            "market_regime": "range",
            "sector_stage": "rotation",
            "setup": "ma5_pullback_right_side",
            "position": "starter_only",
            "version": 2,
            "source_date": "2026-09-09",
        },
    )
    payload["review_hooks"] = (
        {
            "hook_id": "paper:forward",
            "signal_at": "2026-09-09T09:35:00+08:00",
            "forward_window": {
                "start": "2026-09-09",
                "end": "2026-09-10",
                "status": "pending",
            },
        },
    )
    payload["source_dates"] = {
        "signal": "2026-09-09",
        "portfolio": "2026-09-09",
    }

    bundle = build_decision_bundle(
        report_id="bundle-2026-09-09-bound",
        input_manifest_hash="sha256:" + "3" * 64,
        status="ready",
        payload=payload,
        strategy_identity={
            "strategy_id": binding.strategy_id,
            "strategy_version": binding.strategy_version,
        },
        lifecycle_scope=dict(binding.lifecycle_scope),
        preregistration_artifact=binding.reference(),
    )

    report = bundle.to_dict()
    assert report["strategy_candidates"][0]["market_regime"] == "range"
    assert report["strategy_candidates"][0]["sector_stage"] == "rotation"
    assert report["strategy_identity"] == {
        "strategy_id": "ma5_pullback_right_side",
        "strategy_version": "1.0.0",
    }
    assert report["lifecycle_scope"] == {
        "market_regime": "trend_or_range",
        "sector_stage": "not_applicable",
        "setup": "ma5_pullback_right_side",
        "position": "starter_only",
    }
    assert report["preregistration_artifact"] == binding.reference()


def test_decision_bundle_rejects_registered_forward_evidence_on_or_before_boundary():
    root = Path(__file__).resolve().parents[1]
    binding = load_preregistration_binding(
        "docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json",
        project_root=root,
    )
    payload = bundle_payload()
    payload["strategy_candidates"] = (
        {
            "object_type": "strategy_candidate",
            "candidate_id": "candidate:600000.SH:boundary",
            "strategy_id": "ma5_pullback_right_side",
            "strategy_version": "1.0.0",
            "market_regime": "trend",
            "sector_stage": "right_side_confirmed",
            "setup": "ma5_pullback_right_side",
            "position": "starter_only",
            "version": 2,
            "source_date": "2026-09-08",
        },
    )
    payload["review_hooks"] = ()
    payload["source_dates"] = {
        "signal": "2026-09-08",
        "portfolio": "2026-09-08",
    }

    with pytest.raises(ValueError, match="forward evidence must start after"):
        build_decision_bundle(
            report_id="bundle-2026-09-08-bound",
            input_manifest_hash="sha256:" + "4" * 64,
            status="ready",
            payload=payload,
            strategy_identity={
                "strategy_id": binding.strategy_id,
                "strategy_version": binding.strategy_version,
            },
            lifecycle_scope=dict(binding.lifecycle_scope),
            preregistration_artifact=binding.reference(),
        )


def test_decision_bundle_rejects_registered_candidate_outside_bound_contract():
    root = Path(__file__).resolve().parents[1]
    binding = load_preregistration_binding(
        "docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json",
        project_root=root,
    )
    payload = bundle_payload()
    payload["source_dates"] = {"signal": "2026-09-09", "portfolio": "2026-09-09"}
    payload["review_hooks"] = ()
    payload["strategy_candidates"] = (
        {
            "object_type": "strategy_candidate",
            "candidate_id": "candidate:registered",
            "strategy_id": binding.strategy_id,
            "strategy_version": binding.strategy_version,
            "market_regime": "range",
            "sector_stage": "rotation",
            "setup": binding.lifecycle_scope["setup"],
            "position": binding.lifecycle_scope["position"],
        },
        {
            "object_type": "strategy_candidate",
            "candidate_id": "candidate:other",
            "strategy_id": "other_strategy",
            "strategy_version": "1.0.0",
            "market_regime": "trend",
            "sector_stage": "right_side_confirmed",
            "setup": "other_setup",
            "position": "full",
        },
    )
    payload["evidence_refs"] = ("#/strategy_candidates/1",)

    with pytest.raises(ValueError, match="registered candidate"):
        build_decision_bundle(
            report_id="bundle-candidate-other-strategy",
            input_manifest_hash="sha256:" + "5" * 64,
            status="ready",
            payload=payload,
            strategy_identity={
                "strategy_id": binding.strategy_id,
                "strategy_version": binding.strategy_version,
            },
            lifecycle_scope=dict(binding.lifecycle_scope),
            preregistration_artifact=binding.reference(),
        )

    payload["strategy_candidates"] = (
        {
            "object_type": "strategy_candidate",
            "candidate_id": "candidate:setup-drift",
            "strategy_id": binding.strategy_id,
            "strategy_version": binding.strategy_version,
            "market_regime": "range",
            "sector_stage": "rotation",
            "setup": "other_setup",
            "position": "full",
        },
    )
    payload["evidence_refs"] = ("#/strategy_candidates/0",)
    with pytest.raises(ValueError, match="registered candidate"):
        build_decision_bundle(
            report_id="bundle-candidate-scope-drift",
            input_manifest_hash="sha256:" + "6" * 64,
            status="ready",
            payload=payload,
            strategy_identity={
                "strategy_id": binding.strategy_id,
                "strategy_version": binding.strategy_version,
            },
            lifecycle_scope=dict(binding.lifecycle_scope),
            preregistration_artifact=binding.reference(),
        )


@pytest.mark.parametrize(
    "binding_field",
    ["strategy_identity", "lifecycle_scope", "preregistration_artifact"],
)
def test_decision_report_cli_rejects_partial_registered_binding(
    tmp_path, capsys, binding_field
):
    root = Path(__file__).resolve().parents[1]
    binding = load_preregistration_binding(
        "docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json",
        project_root=root,
    )
    payload = bundle_payload()
    payload["source_dates"] = {"signal": "2026-09-09", "portfolio": "2026-09-09"}
    payload["strategy_candidates"] = (
        {
            "object_type": "strategy_candidate",
            "candidate_id": "candidate:partial-binding",
            "strategy_id": binding.strategy_id,
            "strategy_version": binding.strategy_version,
            "market_regime": "range",
            "sector_stage": "rotation",
            "setup": binding.lifecycle_scope["setup"],
            "position": binding.lifecycle_scope["position"],
        },
    )
    manifest: dict[str, object] = {
        "report_id": f"bundle-partial-{binding_field}",
        "status": "ready",
        "payload": payload,
        binding_field: (
            {
                "strategy_id": binding.strategy_id,
                "strategy_version": binding.strategy_version,
            }
            if binding_field == "strategy_identity"
            else dict(binding.lifecycle_scope)
            if binding_field == "lifecycle_scope"
            else binding.reference()
        ),
    }
    input_path = tmp_path / f"{binding_field}.json"
    input_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")

    module = __import__("tools.decision_report", fromlist=["main"])
    assert (
        module.main(
            [
                "--input",
                str(input_path),
                "--output",
                str(tmp_path / "out"),
                "--refresh",
                "none",
            ],
            project_root=root,
        )
        == 1
    )
    assert (
        "registered decision binding requires all three fields"
        in capsys.readouterr().err
    )


def test_decision_report_cli_revalidates_registered_binding_before_write(
    tmp_path, capsys
):
    root = Path(__file__).resolve().parents[1]
    binding = load_preregistration_binding(
        "docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json",
        project_root=root,
    )
    payload = bundle_payload()
    payload["strategy_candidates"] = (
        {
            "object_type": "strategy_candidate",
            "candidate_id": "candidate:600000.SH:cli",
            "strategy_id": binding.strategy_id,
            "strategy_version": binding.strategy_version,
            "market_regime": "range",
            "sector_stage": "rotation",
            "setup": "ma5_pullback_right_side",
            "position": "starter_only",
            "version": 2,
        },
    )
    payload["source_dates"] = {"signal": "2026-09-09", "portfolio": "2026-09-09"}
    payload["review_hooks"] = (
        {
            "hook_id": "paper:forward",
            "signal_at": "2026-09-09T09:35:00+08:00",
            "forward_window": {
                "start": "2026-09-09",
                "end": "2026-09-10",
                "status": "pending",
            },
        },
    )
    input_path = tmp_path / "decision-bound.json"
    output_dir = tmp_path / "decision-bound"
    manifest = {
        "report_id": "bundle-2026-09-09-cli",
        "status": "ready",
        "payload": payload,
        "preregistration_artifact": {
            **binding.reference(),
            "path": "docs/v2/implementation-plan/scoped-promotion/not-the-anchor.json",
        },
    }
    input_path.write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    module = __import__("tools.decision_report", fromlist=["main"])
    assert (
        module.main(
            [
                "--input",
                str(input_path),
                "--output",
                str(output_dir),
                "--refresh",
                "none",
            ],
            project_root=root,
        )
        == 1
    )
    assert (
        "registered decision binding requires all three fields"
        in capsys.readouterr().err
    )

    manifest.pop("preregistration_artifact")
    input_path.write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    legacy_output = tmp_path / "decision-legacy-replay"
    assert (
        module.main(
            [
                "--input",
                str(input_path),
                "--output",
                str(legacy_output),
                "--refresh",
                "none",
            ],
            project_root=root,
        )
        == 0
    )
    legacy_report = json.loads(
        (legacy_output / "report.json").read_text(encoding="utf-8")
    )
    assert "preregistration_artifact" not in legacy_report

    manifest["strategy_identity"] = {
        "strategy_id": binding.strategy_id,
        "strategy_version": binding.strategy_version,
    }
    manifest["lifecycle_scope"] = dict(binding.lifecycle_scope)
    manifest["preregistration_artifact"] = {
        **binding.reference(),
        "path": "docs/v2/implementation-plan/scoped-promotion/not-the-anchor.json",
    }
    input_path.write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    assert (
        module.main(
            [
                "--input",
                str(input_path),
                "--preregistration-artifact",
                "docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json",
                "--output",
                str(tmp_path / "decision-mismatched-binding"),
                "--refresh",
                "none",
            ],
            project_root=root,
        )
        == 1
    )
    assert "preregistration binding mismatch" in capsys.readouterr().err

    manifest["preregistration_artifact"] = binding.reference()
    input_path.write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    assert (
        module.main(
            [
                "--input",
                str(input_path),
                "--preregistration-artifact",
                "docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json",
                "--output",
                str(output_dir),
                "--refresh",
                "none",
            ],
            project_root=root,
        )
        == 0
    )
    report = json.loads((output_dir / "report.json").read_text(encoding="utf-8"))
    assert report["preregistration_artifact"] == binding.reference()
    assert report["strategy_candidates"][0]["market_regime"] == "range"


def test_decision_report_cli_is_immutable_and_rejects_content_mismatch(
    tmp_path, capsys
):
    module = __import__("tools.decision_report", fromlist=["main"])
    input_path = tmp_path / "decision-input.json"
    output_dir = tmp_path / "decision-output"
    payload = bundle_payload(executable=False)
    input_payload = {
        "report_id": "bundle-2026-09-04-3",
        "status": "partial",
        "payload": payload,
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
    stdout = capsys.readouterr().out
    assert exit_code == 0
    assert stdout == ""
    report_path = output_dir / "report.json"
    markdown_path = output_dir / "report.md"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["report_id"] == "bundle-2026-09-04-3"
    assert report["input_manifest_hash"] == f"sha256:{expected_hash}"
    assert report["schema_version"] == 2
    assert report["execution_plan"]["executable"] is False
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

    payload_section = cast(dict[str, object], input_payload["payload"])
    payload_section["review_hooks"] = (
        {
            "hook_id": "review:next-open",
            "reason": "changed",
        },
    )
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
        json.loads(report_path.read_text(encoding="utf-8"))["report_id"]
        == "bundle-2026-09-04-3"
    )


def test_decision_report_cli_rejects_invalid_input_artifacts(tmp_path, capsys):
    module = __import__("tools.decision_report", fromlist=["main"])
    input_path = tmp_path / "invalid.json"
    output_dir = tmp_path / "out"
    input_path.write_text("{not-json}\n", encoding="utf-8")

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
    stderr = capsys.readouterr().err

    assert exit_code != 0
    assert "decision report blocked:" in stderr
    assert output_dir.exists() is False
