"""Research-only versioned contracts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from panfeng.contracts import (
    CANONICAL_OBJECT_TYPES,
    DecisionStatus,
    SourceGate,
    _coerce_date,
    _coerce_enum,
    _coerce_float,
    _coerce_timestamp,
    _string_tuple,
    _text,
    _timestamp_text,
)


def _version(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError("version must be a positive integer")
    return value


def research_thesis_json_schema() -> dict[str, Any]:
    """JSON Schema（draft 2020-12）for :class:`ResearchThesis`.

    TODO.md:94 点名十类契约的统一 JSON Schema；本函数与
    ``sector_view_json_schema`` 补齐 research 层两类。键级 parity 由
    ``tests/test_p0_2_contract_schemas_complete.py`` 钉住。
    """

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Panfeng v2 ResearchThesis",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "object_type",
            "thesis_id",
            "version",
            "title",
            "scope",
            "horizon",
            "assumptions",
            "invalidation_conditions",
            "status",
            "created_at",
            "evidence_refs",
            "research_only",
        ],
        "properties": {
            "object_type": {"const": "research_thesis"},
            "thesis_id": {"type": "string", "minLength": 1},
            "version": {"type": "integer", "minimum": 1},
            "title": {"type": "string", "minLength": 1},
            "scope": {"type": "string", "minLength": 1},
            "horizon": {"type": "string", "minLength": 1},
            "assumptions": {"type": "array", "items": {"type": "string"}},
            "invalidation_conditions": {
                "type": "array",
                "items": {"type": "string"},
            },
            "status": {
                "type": "string",
                "enum": [s.value for s in DecisionStatus],
            },
            "created_at": {"type": "string", "format": "date-time"},
            "evidence_refs": {"type": "array", "items": {"type": "string"}},
            "research_only": {"const": True},
        },
    }


def sector_view_json_schema() -> dict[str, Any]:
    """JSON Schema（draft 2020-12）for :class:`SectorView`."""

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Panfeng v2 SectorView",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "object_type",
            "view_id",
            "thesis_id",
            "sector_id",
            "version",
            "trade_date",
            "market_regime",
            "sector_stage",
            "breadth_evidence",
            "core_symbols",
            "source_gate",
            "evidence_refs",
            "status",
            "as_of",
            "generated_at",
            "research_only",
        ],
        "properties": {
            "object_type": {"const": "sector_view"},
            "view_id": {"type": "string", "minLength": 1},
            "thesis_id": {"type": "string", "minLength": 1},
            "sector_id": {"type": "string", "minLength": 1},
            "version": {"type": "integer", "minimum": 1},
            "trade_date": {"type": "string", "format": "date"},
            "market_regime": {"type": "string", "minLength": 1},
            "sector_stage": {"type": "string", "minLength": 1},
            # 缺相对强度时键不出现（to_dict 条件包含），不是 null。
            "relative_strength": {"type": "number"},
            "breadth_evidence": {"type": "array", "items": {"type": "string"}},
            "core_symbols": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": 1,
            },
            "source_gate": {"type": "object"},
            "evidence_refs": {"type": "array", "items": {"type": "string"}},
            "status": {
                "type": "string",
                "enum": [s.value for s in DecisionStatus],
            },
            "as_of": {"type": "string", "format": "date-time"},
            "generated_at": {"type": "string", "format": "date-time"},
            "research_only": {"const": True},
        },
    }


@dataclass(frozen=True)
class ResearchThesis:
    thesis_id: str
    version: int
    title: str
    scope: str
    horizon: str
    assumptions: tuple[str, ...]
    invalidation_conditions: tuple[str, ...]
    status: DecisionStatus
    created_at: datetime
    evidence_refs: tuple[str, ...]
    research_only: bool = True
    object_type: str = field(
        default=CANONICAL_OBJECT_TYPES["research_thesis"], init=False
    )

    def __post_init__(self) -> None:
        object.__setattr__(self, "thesis_id", _text(self.thesis_id, "thesis_id"))
        object.__setattr__(self, "version", _version(self.version))
        object.__setattr__(self, "title", _text(self.title, "title"))
        object.__setattr__(self, "scope", _text(self.scope, "scope"))
        object.__setattr__(self, "horizon", _text(self.horizon, "horizon"))
        object.__setattr__(
            self,
            "assumptions",
            _string_tuple(self.assumptions, field_name="assumptions"),
        )
        object.__setattr__(
            self,
            "invalidation_conditions",
            _string_tuple(
                self.invalidation_conditions,
                field_name="invalidation_conditions",
            ),
        )
        object.__setattr__(
            self, "status", _coerce_enum(self.status, DecisionStatus, "status")
        )
        object.__setattr__(
            self, "created_at", _coerce_timestamp(self.created_at, "created_at")
        )
        object.__setattr__(
            self,
            "evidence_refs",
            _string_tuple(self.evidence_refs, field_name="evidence_refs"),
        )
        if self.research_only is not True:
            raise ValueError("research_only must remain true")

    def to_dict(self) -> dict[str, Any]:
        return {
            "object_type": self.object_type,
            "thesis_id": self.thesis_id,
            "version": self.version,
            "title": self.title,
            "scope": self.scope,
            "horizon": self.horizon,
            "assumptions": list(self.assumptions),
            "invalidation_conditions": list(self.invalidation_conditions),
            "status": self.status.value,
            "created_at": _timestamp_text(self.created_at),
            "evidence_refs": list(self.evidence_refs),
            "research_only": True,
        }


@dataclass(frozen=True)
class SectorView:
    view_id: str
    thesis_id: str
    sector_id: str
    version: int
    trade_date: str
    market_regime: str
    sector_stage: str
    relative_strength: float | None
    breadth_evidence: tuple[str, ...]
    core_symbols: tuple[str, ...]
    source_gate: SourceGate
    evidence_refs: tuple[str, ...]
    status: DecisionStatus
    as_of: datetime
    generated_at: datetime
    research_only: bool = True
    object_type: str = field(default=CANONICAL_OBJECT_TYPES["sector_view"], init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "view_id", _text(self.view_id, "view_id"))
        object.__setattr__(self, "thesis_id", _text(self.thesis_id, "thesis_id"))
        object.__setattr__(self, "sector_id", _text(self.sector_id, "sector_id"))
        object.__setattr__(self, "version", _version(self.version))
        object.__setattr__(
            self, "trade_date", _coerce_date(self.trade_date, "trade_date")
        )
        object.__setattr__(
            self, "market_regime", _text(self.market_regime, "market_regime")
        )
        object.__setattr__(
            self, "sector_stage", _text(self.sector_stage, "sector_stage")
        )
        if self.relative_strength is not None:
            object.__setattr__(
                self,
                "relative_strength",
                _coerce_float(self.relative_strength, field_name="relative_strength"),
            )
        object.__setattr__(
            self,
            "breadth_evidence",
            _string_tuple(
                self.breadth_evidence,
                field_name="breadth_evidence",
                allow_empty=True,
            ),
        )
        object.__setattr__(
            self,
            "core_symbols",
            _string_tuple(self.core_symbols, field_name="core_symbols"),
        )
        if not isinstance(self.source_gate, SourceGate):
            raise ValueError("source_gate must be a SourceGate")
        object.__setattr__(
            self,
            "evidence_refs",
            _string_tuple(self.evidence_refs, field_name="evidence_refs"),
        )
        object.__setattr__(
            self, "status", _coerce_enum(self.status, DecisionStatus, "status")
        )
        as_of = _coerce_timestamp(self.as_of, "as_of")
        generated_at = _coerce_timestamp(self.generated_at, "generated_at")
        if generated_at < as_of:
            raise ValueError("generated_at cannot be earlier than as_of")
        object.__setattr__(self, "as_of", as_of)
        object.__setattr__(self, "generated_at", generated_at)
        if self.research_only is not True:
            raise ValueError("research_only must remain true")

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "object_type": self.object_type,
            "view_id": self.view_id,
            "thesis_id": self.thesis_id,
            "sector_id": self.sector_id,
            "version": self.version,
            "trade_date": self.trade_date,
            "market_regime": self.market_regime,
            "sector_stage": self.sector_stage,
            "breadth_evidence": list(self.breadth_evidence),
            "core_symbols": list(self.core_symbols),
            "source_gate": self.source_gate.to_dict(),
            "evidence_refs": list(self.evidence_refs),
            "status": self.status.value,
            "as_of": _timestamp_text(self.as_of),
            "generated_at": _timestamp_text(self.generated_at),
            "research_only": True,
        }
        if self.relative_strength is not None:
            payload["relative_strength"] = self.relative_strength
        return payload


# ---------------------------------------------------------------------------
# P2-5：消息/资金/业绩叙述、行业标签模板、叙事置信度、行为风险提醒
# ---------------------------------------------------------------------------

#: 消息/资金/业绩叙述的三种合法来源类别；全部只作方向解释。
NARRATIVE_KINDS = ("funds", "news", "earnings")

#: 缺任一追溯要素（原始来源/发布时间/影响路径）时的强制状态。
NARRATIVE_UNVERIFIED = "unverified"
NARRATIVE_VERIFIED = "verified"


@dataclass(frozen=True)
class ResearchNarrative:
    """一条资金/消息/业绩的**方向解释**。

    纪律（P2-5）：叙述只能解释方向，不能提升信号阶段。``source`` /
    ``published_at`` / ``impact_path`` 是可核验性的三要素 —— 缺任何一项，
    状态**强制**为 ``unverified``（不信任调用方自报的 verified），而
    unverified 的叙述永远不允许提升信号阶段（:func:`narrative_promotes_stage`）。
    """

    narrative_id: str
    kind: str
    direction: str
    subject: str
    summary: str
    source: str | None
    published_at: str | None
    impact_path: str | None
    created_at: datetime
    evidence_refs: tuple[str, ...]
    status: str = NARRATIVE_VERIFIED
    research_only: bool = True
    object_type: str = "research_narrative"

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "narrative_id", _text(self.narrative_id, "narrative_id")
        )
        if self.kind not in NARRATIVE_KINDS:
            raise ValueError(f"kind must be one of {NARRATIVE_KINDS}")
        if self.direction not in {"bullish", "bearish", "neutral"}:
            raise ValueError("direction must be bullish/bearish/neutral")
        object.__setattr__(self, "subject", _text(self.subject, "subject"))
        object.__setattr__(self, "summary", _text(self.summary, "summary"))
        source = self.source.strip() if isinstance(self.source, str) else None
        published = (
            self.published_at.strip() if isinstance(self.published_at, str) else None
        )
        impact = self.impact_path.strip() if isinstance(self.impact_path, str) else None
        object.__setattr__(self, "source", source or None)
        object.__setattr__(self, "published_at", published or None)
        object.__setattr__(self, "impact_path", impact or None)
        object.__setattr__(
            self, "created_at", _coerce_timestamp(self.created_at, "created_at")
        )
        object.__setattr__(
            self,
            "evidence_refs",
            _string_tuple(self.evidence_refs, field_name="evidence_refs"),
        )
        # 三要素缺一即强制 unverified：状态不是自报的，是核验出来的。
        verifiable = all((source, published, impact))
        if self.status not in {NARRATIVE_VERIFIED, NARRATIVE_UNVERIFIED}:
            raise ValueError("status must be verified or unverified")
        if self.status == NARRATIVE_VERIFIED and not verifiable:
            object.__setattr__(self, "status", NARRATIVE_UNVERIFIED)
        if self.research_only is not True:
            raise ValueError("research_only must remain true")

    def to_dict(self) -> dict[str, Any]:
        return {
            "object_type": self.object_type,
            "narrative_id": self.narrative_id,
            "kind": self.kind,
            "direction": self.direction,
            "subject": self.subject,
            "summary": self.summary,
            "source": self.source,
            "published_at": self.published_at,
            "impact_path": self.impact_path,
            "created_at": _timestamp_text(self.created_at),
            "evidence_refs": list(self.evidence_refs),
            "status": self.status,
            "research_only": True,
        }


def narrative_promotes_stage(narrative: ResearchNarrative) -> bool:
    """叙述能否提升信号阶段：只有三要素齐全的 verified 才可以。"""

    return narrative.status == NARRATIVE_VERIFIED


#: 四个行业标签 → 各自的研究问题与证伪模板。只选择研究问题，
#: 绝不进入评分、必需条件或买点加分。
INDUSTRY_RESEARCH_TEMPLATES: dict[str, dict[str, tuple[str, ...]]] = {
    "technology": {
        "research_questions": (
            "技术路线是否仍在主升级周期",
            "订单/收入兑现是否跟得上叙事",
        ),
        "falsification_templates": (
            "核心产品出货/收入连续两季低于预期",
            "技术路线被主流客户放弃",
        ),
    },
    "pharma": {
        "research_questions": (
            "在研管线的临床进度与适应症空间",
            "集采/医保谈判对存量品种的冲击",
        ),
        "falsification_templates": (
            "关键临床读出失败或大幅推迟",
            "核心品种纳入集采且降价超预期",
        ),
    },
    "consumer": {
        "research_questions": (
            "终端动销与渠道库存健康度",
            "提价能力与成本传导",
        ),
        "falsification_templates": (
            "动销连续走弱且渠道库存累积",
            "提价后份额明显流失",
        ),
    },
    "cyclical": {
        "research_questions": (
            "供需拐点与库存周期位置",
            "产能投放节奏",
        ),
        "falsification_templates": (
            "产品价格跌破行业现金成本",
            "新增产能集中释放压垮价差",
        ),
    },
}


def industry_template(tag: str) -> dict[str, tuple[str, ...]]:
    """按行业标签取研究问题与证伪模板；未知标签直接拒绝，不猜默认。"""

    if not isinstance(tag, str) or not tag.strip():
        raise ValueError("industry tag must be a non-empty string")
    key = tag.strip().lower()
    if key not in INDUSTRY_RESEARCH_TEMPLATES:
        raise ValueError(f"unknown industry tag: {tag!r}")
    return INDUSTRY_RESEARCH_TEMPLATES[key]


def narrative_confidence(base: float, *, macro_available: bool) -> float:
    """宏观资料缺失只降叙事置信度 —— 降的是置信度，不是方向，也不是门禁。"""

    if (
        isinstance(base, bool)
        or not isinstance(base, (int, float))
        or not 0.0 <= base <= 1.0
    ):
        raise ValueError("base confidence must be within [0, 1]")
    if macro_available:
        return float(base)
    return round(float(base) * 0.5, 6)


#: 行为提醒的四种强制展示件（TODO：证据、反证、失效位、次日计划）。
_REQUIRED_REMINDER_DISPLAY = (
    "evidence",
    "counter_evidence",
    "invalidation_ref",
    "next_day_plan_ref",
)


def _reminder(kind: str, trigger: str, **display: object) -> dict[str, object]:
    reminder: dict[str, object] = {"kind": kind, "trigger": trigger}
    reminder.update(display)
    missing = [key for key in _REQUIRED_REMINDER_DISPLAY if not reminder.get(key)]
    if missing:
        raise ValueError(f"behavioral reminder {kind} missing display: {missing}")
    return reminder


def behavioral_reminders(
    *,
    position_actions: Sequence[Mapping[str, Any]] | None,
    candidates: Sequence[Mapping[str, Any]] | None,
    conflict_resolutions: Sequence[Mapping[str, Any]] | None,
) -> tuple[dict[str, object], ...]:
    """从既有决策产物**确定性**触发行为风险提醒（P2-5）。

    触发全部基于 payload 里已有的字段，不做任何心理假设；提醒只要求展示
    （证据/反证/失效位/次日计划四件套），绝不改变动作、评分或门禁。
    缺段（None）与空段同义：没有输入就没有触发。
    """

    reminders: list[dict[str, object]] = []

    for candidate in candidates or ():
        if not isinstance(candidate, Mapping):
            continue
        candidate_id = (
            candidate.get("candidate_id") or candidate.get("code") or "unknown"
        )
        # fail-closed：acceleration_risk == "unknown" 是"未评估"（证据缺失），
        # 不是风险信号 —— 缺失证据不产生行为结论，只有明确的风险读数才触发。
        if candidate.get("acceleration_risk") in {"suspected", "confirmed"}:
            reminders.append(
                _reminder(
                    "recency_bias",
                    f"acceleration_risk={candidate.get('acceleration_risk')}",
                    evidence=f"#/strategy_candidates/{candidate_id}",
                    counter_evidence="recent acceleration is mean-reverting evidence, not continuation proof",
                    invalidation_ref=f"#/strategy_candidates/{candidate_id}/invalidation_price",
                    next_day_plan_ref="#/execution_plan",
                )
            )
        reasons = candidate.get("reason_codes")
        if not isinstance(reasons, (list, tuple)):
            reasons = ()
        for reason in reasons:
            if reason == "price_extended_no_chase":
                reminders.append(
                    _reminder(
                        "fomo_risk",
                        "price_extended_no_chase",
                        evidence=f"#/strategy_candidates/{candidate_id}",
                        counter_evidence="chasing an extended price has asymmetric downside",
                        invalidation_ref=f"#/strategy_candidates/{candidate_id}/invalidation_price",
                        next_day_plan_ref="#/execution_plan",
                    )
                )

    for action in position_actions or ():
        if not isinstance(action, Mapping):
            continue
        if action.get("invalidation_breached") is True and action.get(
            "action_type"
        ) not in ("exit", "reduce"):
            reminders.append(
                _reminder(
                    "loss_aversion",
                    "invalidation_breached_without_exit",
                    evidence=f"#/position_actions/{action.get('symbol', '')}",
                    counter_evidence="holding through a breached invalidation is hope, not a plan",
                    invalidation_ref=f"#/position_actions/{action.get('symbol', '')}/invalidation_price",
                    next_day_plan_ref="#/execution_plan",
                )
            )

    if conflict_resolutions:
        reminders.append(
            _reminder(
                "confirmation_bias",
                "conflicting_evidence_present",
                evidence="#/conflict_resolutions",
                counter_evidence="conflicting sources were adjudicated; read both sides before acting",
                invalidation_ref="#/execution_plan",
                next_day_plan_ref="#/t1_plan",
            )
        )

    return tuple(reminders)


def build_sector_view(
    *,
    view_id: str,
    thesis_id: str,
    sector_id: str,
    version: int,
    trade_date: str,
    market_regime: str | None,
    sector_stage: str | None,
    relative_strength: float | None,
    breadth_evidence: tuple[str, ...] | list[str],
    core_symbols: tuple[str, ...] | list[str],
    source_gate: SourceGate,
    evidence_refs: tuple[str, ...] | list[str],
    status: DecisionStatus,
    as_of: datetime,
    generated_at: datetime,
) -> SectorView:
    """把管道现成产物组装成 SectorView；缺失一律 unknown，不猜测。"""

    return SectorView(
        view_id=view_id,
        thesis_id=thesis_id,
        sector_id=sector_id,
        version=version,
        trade_date=trade_date,
        market_regime=market_regime or "unknown",
        sector_stage=sector_stage or "unavailable",
        relative_strength=relative_strength,
        breadth_evidence=tuple(breadth_evidence),
        core_symbols=tuple(core_symbols),
        source_gate=source_gate,
        evidence_refs=tuple(evidence_refs),
        status=status,
        as_of=as_of,
        generated_at=generated_at,
    )


__all__ = [
    "INDUSTRY_RESEARCH_TEMPLATES",
    "NARRATIVE_KINDS",
    "NARRATIVE_UNVERIFIED",
    "NARRATIVE_VERIFIED",
    "ResearchNarrative",
    "ResearchThesis",
    "SectorView",
    "behavioral_reminders",
    "build_sector_view",
    "industry_template",
    "narrative_confidence",
    "narrative_promotes_stage",
]
