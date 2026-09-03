"""Additive v2 research contracts and compatibility helpers."""

from panfeng.v2.compat import (
    AdaptedV1Candidate,
    AdaptedV1FinalAction,
    AdaptedV1Report,
    adapt_v1_candidate,
    adapt_v1_final_action,
    adapt_v1_report,
)
from panfeng.v2.contracts import (
    ActionDirective,
    ActionType,
    CANONICAL_OBJECT_TYPES,
    Classification,
    DecisionStatus,
    EvidenceStatus,
    RiskOverlay,
    SetupType,
    SignalEvidence,
    SourceGate,
    StructureStage,
    validate_action_combination,
)
from panfeng.v2.research import ResearchThesis, SectorView


__all__ = [
    "ActionDirective",
    "ActionType",
    "AdaptedV1Candidate",
    "AdaptedV1FinalAction",
    "AdaptedV1Report",
    "CANONICAL_OBJECT_TYPES",
    "Classification",
    "DecisionStatus",
    "EvidenceStatus",
    "ResearchThesis",
    "RiskOverlay",
    "SectorView",
    "SetupType",
    "SignalEvidence",
    "SourceGate",
    "StructureStage",
    "adapt_v1_candidate",
    "adapt_v1_final_action",
    "adapt_v1_report",
    "validate_action_combination",
]
