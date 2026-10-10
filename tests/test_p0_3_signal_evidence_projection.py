"""P0-3 验收：候选行观测 → 规范 SignalEvidence 投影（词表统一第一批）。

`contracts.EvidenceKind` 注释指出的已知缺口——生产链不构造 SignalEvidence、
`RiskAssessment.evidence_families` 用另一套粗词表——由本投影开始收口。
钉住投影规则：

1. 只为行内真实观测产 kind，绝不产 unknown 填充对象；
2. structure 置信度 = evaluation 条件通过率（passed / 非.unknown 检查数），
   presence 类观测（market/sector/volatility/intraday/divergence）记 1.0；
3. evidence_id 确定性（ev:{code}:{trade_date}:{kind}），同行重放同 ID；
4. 证据引用可追溯（行 provenance，缺省合成 signal_input 事实引用）。
"""

from __future__ import annotations

from datetime import datetime, timezone

from panfeng.automation.evidence import build_signal_evidence
from panfeng.contracts import EvidenceKind, EvidenceStatus, SignalEvidence
from panfeng.strategies.setup_evaluator import SetupEvaluation, SetupType

TZ = timezone.utc
AS_OF = datetime(2026, 9, 22, 7, 0, tzinfo=TZ)
GEN_AT = datetime(2026, 9, 22, 7, 30, tzinfo=TZ)


def _evaluation(*states: str) -> SetupEvaluation:
    return SetupEvaluation(
        setup=SetupType.TREND_RECLAIM_VWAP,
        status="signal",
        trigger_price=10.2,
        invalidation_price=9.8,
        no_chase=False,
        reason_codes=(),
        required=(),
        supporting=(),
        veto=(),
        t1_required=False,
        conditions=tuple(
            {"name": f"cond_{i}", "state": state} for i, state in enumerate(states)
        ),
    )


def _row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "code": "600000.SH",
        "trade_date": "2026-09-22",
        "market_regime": "trend",
        "sector_stage": "leading",
        "atr_pct": 2.1,
        "divergence_grade": "early_warning",
        "probe_window_end": "10:00",
    }
    row.update(overrides)
    return row


def test_projects_only_observed_kinds() -> None:
    evidence = build_signal_evidence(
        _row(),
        evaluation=_evaluation("passed", "passed", "unknown"),
        as_of=AS_OF,
        generated_at=GEN_AT,
    )
    kinds = {item.kind for item in evidence}
    assert kinds == {
        EvidenceKind.STRUCTURE,
        EvidenceKind.DIVERGENCE,
        EvidenceKind.INTRADAY,
        EvidenceKind.SECTOR,
        EvidenceKind.MARKET,
        EvidenceKind.VOLATILITY,
    }


def test_absence_of_observation_emits_nothing() -> None:
    bare = {
        "code": "600000.SH",
        "trade_date": "2026-09-22",
    }
    evidence = build_signal_evidence(
        bare, evaluation=None, as_of=AS_OF, generated_at=GEN_AT
    )
    assert evidence == ()


def test_structure_confidence_is_condition_pass_rate() -> None:
    # 2 passed / 3 checked（unknown 不计分母）→ 2/3
    (structure,) = [
        item
        for item in build_signal_evidence(
            _row(),
            evaluation=_evaluation("passed", "failed", "unknown", "passed"),
            as_of=AS_OF,
            generated_at=GEN_AT,
        )
        if item.kind is EvidenceKind.STRUCTURE
    ]
    assert structure.status is EvidenceStatus.AVAILABLE
    assert structure.confidence == pytest_approx(2 / 3)


def test_evidence_ids_are_deterministic_and_round_trip() -> None:
    row = _row()
    first = build_signal_evidence(
        row, evaluation=_evaluation("passed"), as_of=AS_OF, generated_at=GEN_AT
    )
    second = build_signal_evidence(
        row, evaluation=_evaluation("passed"), as_of=AS_OF, generated_at=GEN_AT
    )
    assert [item.evidence_id for item in first] == [item.evidence_id for item in second]
    for item in first:
        assert item.evidence_id.startswith("ev:600000.SH:2026-09-22:")
        assert SignalEvidence.from_dict(item.to_dict()) == item
        assert item.research_only is True
        assert item.source == "signal_input"
        assert item.data_date == "2026-09-22"


def test_evidence_refs_fall_back_to_traceable_signal_input_fact() -> None:
    bare = {"code": "600000.SH", "trade_date": "2026-09-22", "market_regime": "trend"}
    (market,) = build_signal_evidence(
        bare, evaluation=None, as_of=AS_OF, generated_at=GEN_AT
    )
    assert market.evidence_refs == ("fact:signal_input:2026-09-22:600000.SH",)


def test_row_provenance_refs_are_carried() -> None:
    row = _row(
        structure_provenance=["fact:daily:2026-09-22:600000.SH"],
        intraday_provenance=["fact:intraday:2026-09-22:600000.SH"],
    )
    evidence = build_signal_evidence(
        row, evaluation=None, as_of=AS_OF, generated_at=GEN_AT
    )
    assert {item.evidence_refs for item in evidence} == {
        ("fact:daily:2026-09-22:600000.SH", "fact:intraday:2026-09-22:600000.SH")
    }


def pytest_approx(value: float) -> object:
    import pytest

    return pytest.approx(value)
