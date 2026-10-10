"""P0-2 验收 #109：规范 `strategy_candidate` DTO（构造/不可变/往返/时区/ISO/稳定ID/必填证据 + 反例）。

钉住规范契约（TODO.md:109）：候选不再是无名 dict，而是强类型、不可变、可 JSON 往返、
带 `object_type=strategy_candidate` 的 `StrategyCandidate`。本文件覆盖 P0-2 第 124/125 行的
DTO 测试要求中与 `strategy_candidate` 相关的部分：构造、不可变性、JSON 往返、时区、ISO 日期、
有限数值、稳定 ID、必填证据引用，以及反例（非法枚举、候选时效分类误装账户动作分类、缺必填、
generated_at 晚于 trade_date、object_type 错误）。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, cast

import pytest

from panfeng.automation.v2_pipeline import build_v2_candidates_from_signal_input
from panfeng.contracts import (
    CandidateClassification,
    Classification,
    EvidenceStatus,
    SourceGate,
    StrategyCandidate,
    StructureStage,
    strategy_candidate_json_schema,
)

TZ = timezone.utc
GENERATED_AT = datetime(2026, 9, 22, 7, 30, tzinfo=TZ)
TRADE_DATE = "2026-09-22"


# ---- 主链投影补齐规范必需键（P2-1c 批次 1，TODO:107）--------------------------


def _signal_row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "code": "000603.SZ",
        "name": "sample",
        "trade_date": "2026-09-10",
        "close": 100.0,
        "ma5": 99.0,
        "ma20": 98.0,
        "ma60": 105.0,
        "ma5_slope_pct_5d": 0.2,
        "ma20_slope_pct_5d": 0.0,
        "ma60_slope_pct_5d": -0.1,
        "ma_convergence_score": 2.0,
    }
    row.update(overrides)
    return row


def test_main_chain_candidate_carries_canonical_identity_keys() -> None:
    (cand,) = build_v2_candidates_from_signal_input({"rows": [_signal_row()]})
    assert cand["object_type"] == "strategy_candidate"
    assert cand["symbol"] == "000603.SZ"
    assert cand["strategy_version"] == "1.0.0"
    assert cand["signal_stage"] == cand["structure_stage"]
    assert cand["trade_date"] == "2026-09-10"
    # 缺省 generated_at 确定性回退：trade_date 的 UTC 午夜（回放字节稳定）
    assert cand["generated_at"] == "2026-09-10T00:00:00+00:00"
    # 空 provenance 行合成可追溯的 signal_input 事实引用
    assert cand["evidence_refs"] == ["fact:signal_input:2026-09-10:000603.SZ"]


def test_main_chain_candidate_generated_at_param_is_pinned() -> None:
    at = datetime(2026, 9, 10, 10, 30, tzinfo=timezone.utc)
    (cand,) = build_v2_candidates_from_signal_input(
        {"rows": [_signal_row()]}, generated_at=at
    )
    assert cand["generated_at"] == "2026-09-10T10:30:00+00:00"


def test_main_chain_candidate_missing_trade_date_is_refused() -> None:
    with pytest.raises(ValueError, match="trade_date is required"):
        build_v2_candidates_from_signal_input({"rows": [_signal_row(trade_date=None)]})


def test_main_chain_candidate_falls_back_to_payload_trade_date() -> None:
    # 真实 signal_input 的行不带行级 trade_date；回退到 payload 顶层日期。
    (cand,) = build_v2_candidates_from_signal_input(
        {"trade_date": "2026-09-10", "rows": [_signal_row(trade_date=None)]}
    )
    assert cand["trade_date"] == "2026-09-10"
    assert cand["generated_at"] == "2026-09-10T00:00:00+00:00"


def test_main_chain_candidate_is_canonical_strategy_candidate() -> None:
    # 批次 2 后主链候选 dict 直接满足 StrategyCandidate.from_dict（规范
    # setup mapping / snapshot 归位），无需手工包装。
    (cand,) = build_v2_candidates_from_signal_input({"rows": [_signal_row()]})
    dto = StrategyCandidate.from_dict(cast(dict[str, Any], cand))
    assert dto.symbol == "000603.SZ"
    assert dto.strategy_version == "1.0.0"
    assert dto.trade_date == "2026-09-10"
    assert dto.evidence_refs == ("fact:signal_input:2026-09-10:000603.SZ",)
    assert dto.setup["setup_type"] == cand["setup_type"]
    assert dto.setup["setup_status"] == cand["setup_status"]
    # snapshot 归位：risk_snapshot 携带 risk 层实际评估的输入字段
    # （本行无风险输入字段时为空 dict，规范校验仍通过）
    assert dto.risk_snapshot is not None and isinstance(dto.risk_snapshot, dict)
    assert dto.structure_snapshot is not None
    assert (
        dto.structure_snapshot["structure_transition"] == cand["structure_transition"]
    )
    # TODO:109 剩余字段：迁移历史显式记录；强度无信号源保持 None 不伪造
    assert dto.transition_history[0]["transition"] == cand["structure_transition"]
    assert dto.action_strength is None


def test_main_chain_candidate_carries_canonical_evidence() -> None:
    # P0-3：候选携带行观测投影出的规范 SignalEvidence（EvidenceKind 词表），
    # 可直接 from_dict 往返；evidence_id 确定性。
    from panfeng.contracts import SignalEvidence as SignalEvidenceDto

    (cand,) = build_v2_candidates_from_signal_input({"rows": [_signal_row()]})
    cand_any = cast(dict[str, Any], cand)
    evidence = cand_any["evidence"]
    assert isinstance(evidence, list) and evidence
    kinds = set()
    for item in evidence:
        dto = SignalEvidenceDto.from_dict(cast(dict[str, Any], item))
        kinds.add(dto.kind.value)
        assert dto.source == "signal_input"
        assert dto.data_date == "2026-09-10"
    # 最小行观测：structure（evaluation 跑过）+ market/sector（若有）
    assert "structure" in kinds
    structure = next(
        SignalEvidenceDto.from_dict(cast(dict[str, Any], item))
        for item in evidence
        if SignalEvidenceDto.from_dict(cast(dict[str, Any], item)).kind.value
        == "structure"
    )
    assert 0.0 <= structure.confidence <= 1.0


def test_main_chain_candidate_accepts_source_gate_param() -> None:
    gate = SourceGate(
        gate_id="gate:2026-09-10",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("fact:1",),
    )
    (cand,) = build_v2_candidates_from_signal_input(
        {"rows": [_signal_row()]}, source_gate=gate
    )
    cand_any = cast(dict[str, Any], cand)
    assert cand_any["source_gate"]["gate_id"] == "gate:2026-09-10"
    dto = StrategyCandidate.from_dict(cast(dict[str, Any], cand))
    assert dto.source_gate is not None
    assert dto.source_gate.gate_id == "gate:2026-09-10"


def _gate() -> SourceGate:
    return SourceGate(
        gate_id=f"source-gate:{TRADE_DATE}",
        status=EvidenceStatus.AVAILABLE,
        reason="sources available",
        evidence_refs=("fact:2026-09-22",),
    )


def _valid() -> StrategyCandidate:
    return StrategyCandidate(
        candidate_id="600000.SH:2026-09-22:breakout_follow",
        symbol="600000.SH",
        name="测试",
        strategy_id="breakout_follow",
        strategy_version="1.0.0",
        signal_stage=StructureStage.TREND_EXTENSION,
        candidate_classification=CandidateClassification.TOMORROW_CONFIRM,
        setup={
            "setup_type": "breakout_follow",
            "setup_status": "signal",
            "setup_evaluation": {"score": 0.7},
        },
        evidence_refs=("ev:1", "ev:2"),
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        asset_type="stock",
        action_strength=0.7,
        structure_snapshot={"ma5_slope_pct_5d": 1.0},
        risk_snapshot={"var": 0.03},
        source_gate=_gate(),
        transition_history=(
            {"stage": "base_building", "at": "2026-09-21T15:00:00+00:00"},
        ),
    )


def test_construction_and_immutability() -> None:
    cand = _valid()
    assert cand.object_type == "strategy_candidate"
    assert cand.signal_stage is StructureStage.TREND_EXTENSION
    assert cand.candidate_classification is CandidateClassification.TOMORROW_CONFIRM
    # 不可变：冻结 dataclass
    with pytest.raises(Exception):
        cand.symbol = "xxx"  # type: ignore[misc]


def test_to_dict_from_dict_round_trip_is_stable() -> None:
    cand = _valid()
    payload = cand.to_dict()
    assert payload["object_type"] == "strategy_candidate"
    restored = StrategyCandidate.from_dict(payload)
    assert restored == cand
    assert restored.digest() == cand.digest()
    # 序列化形状包含规范字段
    for key in (
        "candidate_id",
        "symbol",
        "strategy_id",
        "strategy_version",
        "signal_stage",
        "candidate_classification",
        "setup",
        "evidence_refs",
        "trade_date",
        "generated_at",
        "asset_type",
        "action_strength",
        "structure_snapshot",
        "risk_snapshot",
        "source_gate",
        "transition_history",
    ):
        assert key in payload


def test_generated_at_must_be_timezone_aware() -> None:
    cand = _valid()
    with pytest.raises(ValueError):
        StrategyCandidate(
            candidate_id=cand.candidate_id,
            symbol=cand.symbol,
            strategy_id=cand.strategy_id,
            strategy_version=cand.strategy_version,
            signal_stage=cand.signal_stage,
            candidate_classification=cand.candidate_classification,
            setup=cand.setup,
            evidence_refs=cand.evidence_refs,
            trade_date=TRADE_DATE,
            generated_at=datetime(2026, 9, 22, 7, 30),  # 无时区
        )


def test_trade_date_must_be_iso() -> None:
    with pytest.raises(ValueError):
        StrategyCandidate(
            candidate_id="c",
            symbol="600000.SH",
            strategy_id="s",
            strategy_version="1",
            signal_stage=StructureStage.UNKNOWN,
            candidate_classification=CandidateClassification.WATCH_ONLY,
            setup={"x": 1},
            evidence_refs=("e",),
            trade_date="09/22/2026",  # 非 ISO
            generated_at=GENERATED_AT,
        )


def test_generated_at_cannot_be_after_trade_date() -> None:
    with pytest.raises(ValueError):
        StrategyCandidate(
            candidate_id="c",
            symbol="600000.SH",
            strategy_id="s",
            strategy_version="1",
            signal_stage=StructureStage.UNKNOWN,
            candidate_classification=CandidateClassification.WATCH_ONLY,
            setup={"x": 1},
            evidence_refs=("e",),
            trade_date=TRADE_DATE,
            generated_at=datetime(2026, 9, 23, 7, 30, tzinfo=TZ),  # 晚于 trade_date
        )


def test_evidence_refs_required() -> None:
    with pytest.raises(ValueError):
        StrategyCandidate(
            candidate_id="c",
            symbol="600000.SH",
            strategy_id="s",
            strategy_version="1",
            signal_stage=StructureStage.UNKNOWN,
            candidate_classification=CandidateClassification.WATCH_ONLY,
            setup={"x": 1},
            evidence_refs=(),  # 空
            trade_date=TRADE_DATE,
            generated_at=GENERATED_AT,
        )


def test_illegal_enum_rejected() -> None:
    with pytest.raises(ValueError):
        StrategyCandidate(
            candidate_id="c",
            symbol="600000.SH",
            strategy_id="s",
            strategy_version="1",
            signal_stage="not_a_stage",  # type: ignore[arg-type]  # 非法结构阶段
            candidate_classification=CandidateClassification.WATCH_ONLY,
            setup={"x": 1},
            evidence_refs=("e",),
            trade_date=TRADE_DATE,
            generated_at=GENERATED_AT,
        )


def test_candidate_classification_must_be_time_validity_not_account_action() -> None:
    # 反例：账户动作分类 confirmed_entry 混装进候选时效分类位（TODO.md:95 禁止）
    with pytest.raises(ValueError):
        StrategyCandidate(
            candidate_id="c",
            symbol="600000.SH",
            strategy_id="s",
            strategy_version="1",
            signal_stage=StructureStage.UNKNOWN,
            candidate_classification=Classification.CONFIRMED_ENTRY,  # type: ignore[arg-type]
            setup={"x": 1},
            evidence_refs=("e",),
            trade_date=TRADE_DATE,
            generated_at=GENERATED_AT,
        )


def test_from_dict_rejects_wrong_object_type_and_missing_field() -> None:
    payload = _valid().to_dict()
    bad = dict(payload)
    bad["object_type"] = "action_plan"
    with pytest.raises(ValueError):
        StrategyCandidate.from_dict(bad)

    missing = dict(payload)
    del missing["strategy_id"]
    with pytest.raises(ValueError):
        StrategyCandidate.from_dict(missing)


def test_json_schema_is_well_formed() -> None:
    schema = strategy_candidate_json_schema()
    assert schema["title"] == "Panfeng v2 StrategyCandidate"
    assert schema["properties"]["object_type"] == {"const": "strategy_candidate"}
    for required in (
        "candidate_id",
        "symbol",
        "signal_stage",
        "candidate_classification",
        "setup",
        "evidence_refs",
        "trade_date",
        "generated_at",
    ):
        assert required in schema["required"]
