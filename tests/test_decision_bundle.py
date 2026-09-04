from __future__ import annotations

import hashlib
import json
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo
from typing import cast

import pytest

from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.reports.decision_bundle import (
    build_decision_bundle,
    render_decision_markdown,
)
from panfeng.reports.execution_plan import project_execution_plan
from panfeng.risk.action_plan import build_action_plan


TZ = ZoneInfo("Asia/Shanghai")


def ts(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 9, day, hour, minute, tzinfo=TZ)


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
        action="open",
        classification="confirmed_entry",
        entry_band=(10.0, 10.5),
        no_chase=False,
        pressure=11.0,
        invalidation=9.5,
        position_precondition="flat",
        evidence_refs=("evidence:entry",),
        blocking_reasons=() if executable else ("source_blocked",),
    )
    execution_plan = project_execution_plan(
        action_plan,
        portfolio_snapshot(),
        size=200,
        intraday_evidence_status="available" if executable else "diverged",
        next_day_plan="high_open" if executable else "flat_open",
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
        "position_actions": (
            {
                "object_type": "action_plan",
                "action_plan_id": "action:600000.SH:1",
                "version": 2,
                "source_date": "2026-09-04",
            },
        ),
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
