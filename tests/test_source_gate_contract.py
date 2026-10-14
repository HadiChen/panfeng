from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from panfeng.automation.v2_pipeline import run_minimal_v2_pipeline
from panfeng.contracts import EvidenceStatus, SourceGate
from panfeng.data.source_status import (
    SourceGateError,
    evaluate_executable_gate,
    observe,
    require_executable_gate,
)


UTC = timezone.utc


def _checked() -> datetime:
    return datetime(2026, 9, 3, 7, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("observations", "required_sources", "expected_status"),
    [
        (
            [
                observe(
                    "hithink",
                    ok=True,
                    checked_at=_checked(),
                    data_date="2026-09-03",
                    content_hash="sha256:a",
                ),
                observe(
                    "akshare",
                    ok=True,
                    checked_at=_checked(),
                    data_date="2026-09-03",
                    content_hash="sha256:a",
                ),
            ],
            frozenset({"hithink", "akshare"}),
            "available",
        ),
        (
            [
                observe(
                    "hithink",
                    ok=True,
                    checked_at=_checked(),
                    last_success_at=_checked() - timedelta(days=2),
                    max_age=timedelta(days=1),
                    data_date="2026-09-01",
                )
            ],
            frozenset({"hithink"}),
            "stale",
        ),
        (
            [
                observe(
                    "tencent",
                    ok=True,
                    checked_at=_checked(),
                    data_date="2026-09-03",
                    content_hash="sha256:a",
                )
            ],
            frozenset({"tencent", "akshare"}),
            "single_source",
        ),
        (
            [
                observe(
                    "tencent",
                    ok=True,
                    checked_at=_checked(),
                    data_date="2026-09-03",
                    content_hash="sha256:a",
                ),
                observe(
                    "akshare",
                    ok=True,
                    checked_at=_checked(),
                    data_date="2026-09-03",
                    content_hash="sha256:b",
                ),
            ],
            frozenset({"tencent", "akshare"}),
            "diverged",
        ),
        (
            [
                observe(
                    "hithink",
                    ok=True,
                    checked_at=_checked(),
                    requested_adjust="qfq",
                    effective_adjust="none",
                )
            ],
            frozenset({"hithink"}),
            "conflict",
        ),
        (
            [
                observe(
                    "hithink", ok=False, checked_at=_checked(), error_message="timeout"
                )
            ],
            frozenset({"hithink"}),
            "unavailable",
        ),
    ],
)
def test_executable_source_truth_table(observations, required_sources, expected_status):
    gate = evaluate_executable_gate(observations, required_sources=required_sources)

    assert gate.status == expected_status
    assert gate.allowed is (expected_status == "available")


def test_diverged_intraday_gate_fails_closed():
    gate = evaluate_executable_gate(
        [
            observe(
                "tencent",
                ok=True,
                checked_at=_checked(),
                data_date="2026-09-03",
                content_hash="sha256:a",
            ),
            observe(
                "akshare",
                ok=True,
                checked_at=_checked(),
                data_date="2026-09-03",
                content_hash="sha256:b",
            ),
        ],
        required_sources=frozenset({"tencent", "akshare"}),
    )

    assert gate.status == "diverged"
    with pytest.raises(SourceGateError, match="diverged"):
        require_executable_gate(gate)


# --- 生产链强制：非 available gate 不得生成买点（TODO P0-6 行 245）------------
#
# 两级强制，本文件钉住第二级（run 级）：
#   1. ActionPlan 契约级——``test_p0_2_global_invariants.py`` 已对全部
#      EvidenceStatus  parametrize 钉住「非 available + executable=True 必抛错」；
#   2. run 级——``run_minimal_v2_pipeline`` 在候选生成前检查 gate，非 available
#      整轮 BLOCKED、零候选、唯一动作是不可执行占位。
# 「single_source 只能辅助、diverged 不能生成买点」在这两层都是 fail-closed。


_NON_AVAILABLE_STATUSES = [
    EvidenceStatus.STALE,
    EvidenceStatus.SINGLE_SOURCE,
    EvidenceStatus.DIVERGED,
    EvidenceStatus.CONFLICT,
    EvidenceStatus.UNAVAILABLE,
    EvidenceStatus.UNKNOWN,
]


@pytest.mark.parametrize("status", _NON_AVAILABLE_STATUSES)
def test_non_available_gate_blocks_run_and_emits_no_buy(tmp_path, status):
    gate = SourceGate(
        gate_id="source-gate:blocked",
        status=status,
        reason=f"gate status is {status.value}",
        evidence_refs=("fact:blocked",),
    )

    result = run_minimal_v2_pipeline(
        run_id="2026-09-03-close-gate-blocked",
        trade_date="2026-09-03",
        generated_at=_checked(),
        input_manifest_hash="sha256:" + "d" * 64,
        source_gate=gate,
        output_dir=tmp_path,
        candidate_provider=lambda: (),
    )

    payload = result.bundle.to_dict()["payload"]
    integrity = payload["data_integrity"]
    assert integrity["status"] == "blocked"
    assert integrity["failed_stage"] == "data_checked"
    assert f"source_gate_{status.value}" in integrity["reason_codes"]
    # 候选阶段从未到达：零候选
    assert payload["strategy_candidates"] == []
    # 唯一 fallback 动作不可执行
    assert payload["position_actions"], "blocked run must still publish one action"
    for action in payload["position_actions"]:
        assert action["executable"] is False
        assert action["classification"] == "reject"
