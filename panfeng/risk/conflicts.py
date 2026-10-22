"""Deterministic multi-strategy action conflict resolution."""

from __future__ import annotations
from dataclasses import dataclass
from collections.abc import Sequence

from panfeng.contracts import ActionType, ConflictClassification


_PRIORITY = {
    ConflictClassification.DATA_INTEGRITY: 0,
    ConflictClassification.HARD_INVALIDATION: 1,
    ConflictClassification.EXIT: 2,
    ConflictClassification.RISK_VETO: 3,
    ConflictClassification.HOLD_MANAGE: 4,
    ConflictClassification.CONFIRMED_ENTRY: 5,
    ConflictClassification.STARTER_ONLY: 6,
    ConflictClassification.WATCH_ONLY: 7,
}

_ACTION_PRIORITY = {
    ActionType.EXIT: 0,
    ActionType.REDUCE: 1,
    ActionType.TEMPORARY_EXIT_WATCH: 2,
    ActionType.NO_ACTION: 3,
    ActionType.HOLD: 4,
    ActionType.INVERSE_T: 5,
    ActionType.POSITIVE_T: 5,
    ActionType.ADD: 6,
    ActionType.OPEN: 7,
}

_LEGACY_CLASSIFICATIONS = {
    "hold": ConflictClassification.HOLD_MANAGE,
    "starter": ConflictClassification.STARTER_ONLY,
    "watch": ConflictClassification.WATCH_ONLY,
}


@dataclass(frozen=True)
class ProposedAction:
    symbol: str
    action: ActionType | str
    classification: ConflictClassification | str
    reason_codes: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.symbol, str) or not self.symbol.strip():
            raise ValueError("symbol must be a non-empty string")
        action = (
            self.action
            if isinstance(self.action, ActionType)
            else ActionType(self.action)
        )
        if isinstance(self.classification, ConflictClassification):
            classification = self.classification
        else:
            legacy = _LEGACY_CLASSIFICATIONS.get(str(self.classification))
            classification = (
                legacy
                if legacy is not None
                else ConflictClassification(self.classification)
            )
        object.__setattr__(self, "symbol", self.symbol.strip())
        object.__setattr__(self, "action", action)
        object.__setattr__(self, "classification", classification)

    @property
    def canonical_action(self) -> ActionType:
        if not isinstance(self.action, ActionType):
            raise AssertionError("action is not ActionType")
        return self.action

    @property
    def canonical_classification(self) -> ConflictClassification:
        if not isinstance(self.classification, ConflictClassification):
            raise AssertionError("classification is not ConflictClassification")
        return self.classification


@dataclass(frozen=True)
class ConflictDecision:
    action: ProposedAction
    rejected: tuple[ProposedAction, ...]
    reason_codes: tuple[str, ...]
    human_override: str | None = None
    resolution_rule: str = ""
    winner_evidence_refs: tuple[str, ...] = ()
    suppressed_evidence_refs: tuple[str, ...] = ()
    reconfirmation_conditions: tuple[str, ...] = ()


def resolve_conflicts(
    actions: Sequence[ProposedAction], *, human_override: str | None = None
) -> ConflictDecision:
    if not actions:
        raise ValueError("at least one action is required")
    if len({item.symbol for item in actions}) != 1:
        raise ValueError("actions must target one symbol")
    action_types = {item.canonical_action for item in actions}
    if {
        ActionType.POSITIVE_T,
        ActionType.INVERSE_T,
    }.issubset(action_types):
        raise ValueError("unresolved mutually exclusive actions")
    ranked = sorted(
        actions,
        key=lambda item: (
            _PRIORITY[item.canonical_classification],
            _ACTION_PRIORITY[item.canonical_action],
            item.reason_codes,
            item.evidence_refs,
        ),
    )
    winner = ranked[0]
    rejected = tuple(ranked[1:])
    return ConflictDecision(
        action=winner,
        rejected=rejected,
        reason_codes=tuple(dict.fromkeys(winner.reason_codes)),
        human_override=human_override,
        resolution_rule=f"priority:{winner.canonical_classification.value}",
        winner_evidence_refs=tuple(dict.fromkeys(winner.evidence_refs)),
        suppressed_evidence_refs=tuple(
            dict.fromkeys(ref for item in rejected for ref in item.evidence_refs)
        ),
        reconfirmation_conditions=_reconfirmation_conditions(
            winner.canonical_classification
        ),
    )


def _reconfirmation_conditions(
    classification: ConflictClassification,
) -> tuple[str, ...]:
    if classification is ConflictClassification.DATA_INTEGRITY:
        return ("restore_consistent_sources",)
    if classification is ConflictClassification.HARD_INVALIDATION:
        return ("rebuild_price_structure",)
    if classification in {
        ConflictClassification.EXIT,
        ConflictClassification.RISK_VETO,
    }:
        return ("clear_risk_veto", "reconfirm_setup")
    if classification is ConflictClassification.WATCH_ONLY:
        return ("confirm_required_setup_evidence",)
    return ()
