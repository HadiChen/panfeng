"""P0-2 验收 #94：十类契约的 JSON Schema 覆盖补齐。

`panfeng/contracts.py` 已为 8 类核心契约导出 `*_json_schema()`（draft
2020-12），但 TODO 行 94 点名统一定义的十类契约里，`research_thesis`、
`sector_view`、`decision_bundle` 三类只有强类型 DTO、没有导出的 JSON
Schema。本文件钉住补齐后的状态（红灯起步：三个 schema 函数不存在时全部
失败）：

1. 三个 schema 函数存在且形制合法（draft 2020-12 / additionalProperties
   False / required 非空）；
2. **键级 parity**——DTO `to_dict()` 产出的每个键都在 schema properties 里
   （防 schema 漏声明），schema required 的每个键都在 `to_dict()` 里
   （防 schema 过严）。这是不依赖 `jsonschema` 库的漂移守卫：库未装也不是
   声明依赖，项目既有 schema 测试同样只做结构断言；
3. 反例仍由强类型层拒绝——`schema_version != 2` 的 bundle、非正整数的
   `version`、`research_only` 非真，构造即抛错（fail-closed 的真闸门）。
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from panfeng.contracts import DecisionStatus, EvidenceStatus, SourceGate
from panfeng.reports.decision_bundle import build_decision_bundle
from panfeng.reports.decision_bundle import (
    decision_bundle_json_schema as _bundle_schema,
)
from panfeng.research import ResearchThesis, SectorView
from panfeng.research import research_thesis_json_schema as _thesis_schema
from panfeng.research import sector_view_json_schema as _sector_schema


TZ = timezone.utc
AS_OF = datetime(2026, 9, 22, 7, 0, tzinfo=TZ)
GEN_AT = datetime(2026, 9, 22, 7, 30, tzinfo=TZ)


def _gate() -> SourceGate:
    return SourceGate(
        gate_id="g:1",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("fact:1",),
    )


def _thesis() -> ResearchThesis:
    return ResearchThesis(
        thesis_id="thesis:1",
        version=1,
        title="退潮末期反转观察",
        scope="symbol",
        horizon="t+3",
        assumptions=("缩量止跌",),
        invalidation_conditions=("跌破前低",),
        status=DecisionStatus.READY,
        created_at=AS_OF,
        evidence_refs=("fact:1",),
    )


def _sector_view() -> SectorView:
    return SectorView(
        view_id="view:1",
        thesis_id="thesis:1",
        sector_id="semi",
        version=1,
        trade_date="2026-09-22",
        market_regime="trend",
        sector_stage="repair",
        relative_strength=0.4,
        breadth_evidence=("fact:1",),
        core_symbols=("600000.SH",),
        source_gate=_gate(),
        evidence_refs=("fact:2",),
        status=DecisionStatus.READY,
        as_of=AS_OF,
        generated_at=GEN_AT,
    )


def _bundle_payload() -> dict[str, object]:
    return {
        "data_integrity": {"status": "ready", "reason_codes": []},
        "market_state": {"status": "unknown", "trade_date": "2026-09-22"},
        "sector_state": {"status": "unknown", "trade_date": "2026-09-22"},
        "strategy_candidates": [],
        "position_actions": [],
        "execution_plan": {"executable": False, "blocks": []},
        "t1_plan": {"status": "not_applicable", "scenarios": []},
        "review_hooks": [],
        "canonical_objects": [],
        "source_dates": {"facts": "2026-09-22", "signal": "2026-09-22"},
        "evidence_refs": [],
        "transition_history": [],
        "account_constraints": {"cash_available": 100000},
    }


def _bundle():
    return build_decision_bundle(
        report_id="report-2026-09-22-close-1",
        input_manifest_hash="sha256:" + "a" * 64,
        status="ready",
        payload=_bundle_payload(),
    )


def _assert_key_parity(schema: dict, produced: dict) -> None:
    properties = schema["properties"]
    undeclared = sorted(set(produced) - set(properties))
    assert not undeclared, f"to_dict() 产出 schema 未声明的键: {undeclared}"
    missing_required = sorted(set(schema["required"]) - set(produced))
    assert not missing_required, (
        f"schema required 的键不在 to_dict() 里: {missing_required}"
    )


def _assert_well_formed(schema: dict, title: str) -> None:
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["title"] == title
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert schema["required"]


# ---- research_thesis ---------------------------------------------------------


def test_research_thesis_schema_well_formed_and_covers_to_dict() -> None:
    schema = _thesis_schema()
    _assert_well_formed(schema, "Panfeng v2 ResearchThesis")
    assert schema["properties"]["object_type"] == {"const": "research_thesis"}
    assert schema["properties"]["research_only"] == {"const": True}
    assert schema["properties"]["version"] == {"type": "integer", "minimum": 1}
    _assert_key_parity(schema, _thesis().to_dict())


def test_research_thesis_counterexamples_fail_closed() -> None:
    with pytest.raises(ValueError):  # version 必须为正整数
        ResearchThesis(
            thesis_id="t",
            version=0,
            title="x",
            scope="symbol",
            horizon="t+1",
            assumptions=(),
            invalidation_conditions=(),
            status=DecisionStatus.READY,
            created_at=AS_OF,
            evidence_refs=(),
        )
    with pytest.raises(ValueError):  # research_only 必须为真
        ResearchThesis(
            thesis_id="t",
            version=1,
            title="x",
            scope="symbol",
            horizon="t+1",
            assumptions=(),
            invalidation_conditions=(),
            status=DecisionStatus.READY,
            created_at=AS_OF,
            evidence_refs=(),
            research_only=False,
        )


# ---- sector_view --------------------------------------------------------------


def test_sector_view_schema_well_formed_and_covers_to_dict() -> None:
    schema = _sector_schema()
    _assert_well_formed(schema, "Panfeng v2 SectorView")
    assert schema["properties"]["object_type"] == {"const": "sector_view"}
    assert schema["properties"]["research_only"] == {"const": True}
    _assert_key_parity(schema, _sector_view().to_dict())


def test_sector_view_generated_at_cannot_predate_as_of() -> None:
    with pytest.raises(ValueError):
        SectorView(
            view_id="v",
            thesis_id="t",
            sector_id="semi",
            version=1,
            trade_date="2026-09-22",
            market_regime="trend",
            sector_stage="repair",
            relative_strength=None,
            breadth_evidence=(),
            core_symbols=("600000.SH",),
            source_gate=_gate(),
            evidence_refs=(),
            status=DecisionStatus.READY,
            as_of=GEN_AT,
            generated_at=AS_OF,
        )


# ---- decision_bundle ----------------------------------------------------------


def test_decision_bundle_schema_well_formed_and_covers_to_dict() -> None:
    schema = _bundle_schema()
    _assert_well_formed(schema, "Panfeng v2 DecisionBundle")
    assert schema["properties"]["schema_version"] == {"const": 2}
    assert schema["properties"]["research_only"] == {"const": True}
    assert schema["properties"]["offline"] == {"const": True}
    assert schema["properties"]["status"]["enum"] == ["ready", "partial", "blocked"]
    # 顶层 envelope 与 payload 十二个必备分区都在 required 里
    assert {
        "report_id",
        "schema_version",
        "input_manifest_hash",
        "status",
        "payload",
    } <= set(schema["required"])
    for section in (
        "data_integrity",
        "market_state",
        "sector_state",
        "strategy_candidates",
        "position_actions",
        "execution_plan",
        "t1_plan",
        "review_hooks",
        "canonical_objects",
        "source_dates",
        "evidence_refs",
        "transition_history",
        "account_constraints",
    ):
        assert section in schema["properties"]["payload"]["required"], section
    _assert_key_parity(schema, _bundle().to_dict())


def test_decision_bundle_schema_version_is_pinned_to_two() -> None:
    with pytest.raises(ValueError, match="schema_version must be 2"):
        build_decision_bundle(
            report_id="r",
            input_manifest_hash="sha256:" + "a" * 64,
            status="ready",
            payload=_bundle_payload(),
            schema_version=3,
        )


def test_decision_bundle_missing_payload_section_is_refused() -> None:
    payload = _bundle_payload()
    del payload["t1_plan"]  # type: ignore[union-attr]
    with pytest.raises(ValueError, match="payload missing required sections"):
        build_decision_bundle(
            report_id="r",
            input_manifest_hash="sha256:" + "a" * 64,
            status="ready",
            payload=payload,
        )
