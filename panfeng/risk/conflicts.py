"""Deterministic multi-strategy action conflict resolution."""

from __future__ import annotations
from dataclasses import dataclass
from collections.abc import Sequence

from panfeng.contracts import ActionType, ConflictClassification


_PRIORITY = {
    ConflictClassification.DATA_INTEGRITY: 0,
    ConflictClassification.HARD_INVALIDATION: 0,
    ConflictClassification.EXIT: 0,
    ConflictClassification.RISK_VETO: 1,
    ConflictClassification.HOLD_MANAGE: 2,
    ConflictClassification.CONFIRMED_ENTRY: 3,
    ConflictClassification.STARTER_ONLY: 4,
    ConflictClassification.WATCH_ONLY: 5,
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
        assert isinstance(self.action, ActionType)
        return self.action

    @property
    def canonical_classification(self) -> ConflictClassification:
        assert isinstance(self.classification, ConflictClassification)
        return self.classification


@dataclass(frozen=True)
class ConflictDecision:
    action: ProposedAction
    rejected: tuple[ProposedAction, ...]
    reason_codes: tuple[str, ...]
    human_override: str | None = None


def resolve_conflicts(
    actions: Sequence[ProposedAction], *, human_override: str | None = None
) -> ConflictDecision:
    if not actions:
        raise ValueError("at least one action is required")
    if len({item.symbol for item in actions}) != 1:
        raise ValueError("actions must target one symbol")
    ranked = sorted(
        actions,
        key=lambda item: (
            _PRIORITY[item.canonical_classification],
            item.canonical_action.value,
        ),
    )
    winner = ranked[0]
    if (
        len(ranked) > 1
        and _PRIORITY[ranked[0].canonical_classification]
        == _PRIORITY[ranked[1].canonical_classification]
        and ranked[0].canonical_action is not ranked[1].canonical_action
    ):
        raise ValueError("unresolved mutually exclusive actions")
    return ConflictDecision(
        winner,
        tuple(ranked[1:]),
        tuple(dict.fromkeys(winner.reason_codes)),
        human_override,
    )
