"""Deterministic multi-strategy action conflict resolution."""

from __future__ import annotations
from dataclasses import dataclass
from collections.abc import Sequence


_PRIORITY = {
    "data_integrity": 0,
    "hard_invalidation": 0,
    "exit": 0,
    "risk_veto": 1,
    "hold": 2,
    "confirmed_entry": 3,
    "starter": 4,
    "watch": 5,
}


@dataclass(frozen=True)
class ProposedAction:
    symbol: str
    action: str
    classification: str
    reason_codes: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()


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
        actions, key=lambda item: (_PRIORITY.get(item.classification, 99), item.action)
    )
    winner = ranked[0]
    if (
        len(ranked) > 1
        and _PRIORITY.get(ranked[0].classification, 99)
        == _PRIORITY.get(ranked[1].classification, 99)
        and ranked[0].action != ranked[1].action
    ):
        raise ValueError("unresolved mutually exclusive actions")
    return ConflictDecision(
        winner,
        tuple(ranked[1:]),
        tuple(dict.fromkeys(winner.reason_codes)),
        human_override,
    )
