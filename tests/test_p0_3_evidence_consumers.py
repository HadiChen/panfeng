"""P0-3 验收：bundle 消费侧的规范 SignalEvidence 聚合入口。

`candidate["evidence"]` 是运营超集键（不在 `StrategyCandidate` 字段集内，
DTO 往返不携带），`extract_signal_evidence` 是消费方（复盘/模拟结算/报表）
读取证据的单一入口：严格 from_dict、按确定性 evidence_id 去重（同一观测
支撑该行路由出的每个 setup）、无证据的旧产物返回空。
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from panfeng.reports.decision_bundle import extract_signal_evidence


def _evidence(evidence_id: str, kind: str = "structure") -> dict[str, object]:
    return {
        "object_type": "signal_evidence",
        "evidence_id": evidence_id,
        "kind": kind,
        "status": "available",
        "as_of": "2026-09-22T07:00:00+00:00",
        "generated_at": "2026-09-22T07:30:00+00:00",
        "source": "signal_input",
        "data_date": "2026-09-22",
        "confidence": 0.8,
        "is_hard_constraint": False,
        "evidence_refs": ["fact:signal_input:2026-09-22:600000.SH"],
        "research_only": True,
    }


def test_aggregates_evidence_across_candidates() -> None:
    payload = {
        "strategy_candidates": [
            {"candidate_id": "c1", "evidence": [_evidence("ev:a:structure")]},
            {
                "candidate_id": "c2",
                "evidence": [
                    _evidence("ev:a:structure"),  # 同观测支撑另一 setup → 去重
                    _evidence("ev:a:divergence", kind="divergence"),
                ],
            },
        ]
    }
    parsed = extract_signal_evidence(payload)
    assert [item.evidence_id for item in parsed] == [
        "ev:a:structure",
        "ev:a:divergence",
    ]
    assert parsed[0].kind.value == "structure"


def test_legacy_candidates_without_evidence_yield_empty() -> None:
    assert (
        extract_signal_evidence(
            {"strategy_candidates": [{"candidate_id": "c1", "symbol": "600000.SH"}]}
        )
        == ()
    )
    assert extract_signal_evidence({}) == ()


def test_strict_parse_rejects_bad_evidence() -> None:
    bad = {
        "strategy_candidates": [
            {"candidate_id": "c1", "evidence": [{"evidence_id": "x"}]}
        ]
    }
    with pytest.raises(ValueError, match="canonical SignalEvidence"):
        extract_signal_evidence(bad)


def test_accepts_dto_instances_directly() -> None:
    from panfeng.contracts import SignalEvidence

    record = SignalEvidence.from_dict(
        cast(dict[str, Any], _evidence("ev:b:market", "market"))
    )
    parsed = extract_signal_evidence(
        {"strategy_candidates": [{"candidate_id": "c1", "evidence": [record]}]}
    )
    assert parsed == (record,)
