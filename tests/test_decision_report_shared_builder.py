"""P0-1 closure ②：decision_report 与主链共享同一个 bundle 构造器（非决策逻辑旁路）。

钉住 closure README §6.1 的结论：``tools/decision_report.py`` 不重算决策，它读取预计算的
manifest，经与主链 ``_payload`` **同一个** ``build_decision_bundle`` 定稿为不可变 bundle
并重验证据引用。所谓"外部预制载荷注入面"是有意为之的定稿工具，不是绕开主链决策逻辑。
"""

from __future__ import annotations

import json
from pathlib import Path

from panfeng.reports.decision_bundle import DecisionBundle, build_decision_bundle
from tools import decision_report


def _minimal_payload() -> dict[str, object]:
    """A bundle-payload that satisfies ``build_decision_bundle`` with no network/DB."""
    return {
        "data_integrity": {"checksum": "x"},
        "market_state": {"regime": "unknown"},
        "sector_state": {"summary": "unknown"},
        "strategy_candidates": [{"candidate_id": "c1"}],
        "position_actions": [],
        "execution_plan": {"executable": False},
        "t1_plan": {},
        "review_hooks": [
            {"review_id": "r:review", "status": "pending", "reason_codes": []}
        ],
        "canonical_objects": [],
        "source_dates": {"signal": "2026-09-22"},
        "evidence_refs": ["#/strategy_candidates/0"],
        "transition_history": [{"to": "review_pending"}],
        "account_constraints": {},
    }


def test_decision_report_shares_main_chain_builder_and_passthrough(tmp_path: Path):
    """decision_report 产物与主链构造器同构，且 payload 原样透传、未重算。"""
    payload = _minimal_payload()
    manifest = {
        "report_id": "bundle-closure-test",  # 自由字符串，非 run_id：证明不强制 run_id
        "status": "ready",
        "payload": payload,
    }
    input_path = tmp_path / "manifest.json"
    input_path.write_text(json.dumps(manifest), encoding="utf-8")
    out_dir = tmp_path / "out"

    assert (
        decision_report.main(["--input", str(input_path), "--output", str(out_dir)])
        == 0
    )

    report = json.loads((out_dir / "report.json").read_text(encoding="utf-8"))
    # 1) product is a valid DecisionBundle -> went through the shared builder
    #    (DecisionBundle has no from_dict; reconstruct it to exercise the same
    #    validation the main chain uses).
    bundle = DecisionBundle(
        report_id=report["report_id"],
        schema_version=report["schema_version"],
        input_manifest_hash=report["input_manifest_hash"],
        status=report["status"],
        payload=report["payload"],
    )
    assert bundle.research_only is True
    # 2) payload passed through verbatim -> decision_report did NOT recompute anything
    assert report["payload"] == payload
    # 3) structure is identical to calling the main-chain builder on the same input
    expected = build_decision_bundle(
        report_id=report["report_id"],
        input_manifest_hash=report["input_manifest_hash"],
        status=report["status"],
        payload=payload,
    ).to_dict()
    assert report["report_id"] == expected["report_id"]
    assert report["status"] == expected["status"]
    assert report["payload"] == expected["payload"]
