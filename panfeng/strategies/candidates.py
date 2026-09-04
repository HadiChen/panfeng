"""Candidate lifecycle state machine; deliberately emits no account action."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


STAGES = (
    "candidate",
    "setup_confirmed",
    "risk_covered",
    "capital_available",
    "execution_ready",
)


@dataclass(frozen=True)
class CandidateTransition:
    from_state: str
    to_state: str
    at: datetime
    reason_codes: tuple[str, ...]
    evidence_refs: tuple[str, ...]


class CandidateStateMachine:
    def __init__(
        self,
        *,
        candidate_id: str,
        strategy_id: str,
        strategy_version: str,
        setup: str,
        evidence_refs: tuple[str, ...] = (),
    ) -> None:
        if (
            not candidate_id.strip()
            or not strategy_id.strip()
            or not strategy_version.strip()
        ):
            raise ValueError("candidate identity is required")
        self.candidate_id = candidate_id
        self.strategy_id = strategy_id
        self.strategy_version = strategy_version
        self.setup = setup
        self.state = "candidate"
        self.history: list[CandidateTransition] = []
        self.evidence_refs = tuple(evidence_refs)

    def advance(
        self,
        target: str,
        *,
        at: datetime,
        reason_codes: tuple[str, ...] = (),
        evidence_refs: tuple[str, ...] = (),
    ) -> str:
        if at.tzinfo is None or at.utcoffset() is None:
            raise ValueError("transition timestamp must be timezone-aware")
        if target not in STAGES:
            raise ValueError("invalid candidate state")
        if target == "execution_ready" and not evidence_refs and not self.evidence_refs:
            raise ValueError("execution_ready requires evidence refs")
        if self.state not in STAGES:
            raise ValueError("rejected candidate cannot advance")
        if STAGES.index(target) != STAGES.index(self.state) + 1:
            raise ValueError("candidate state must advance one stage at a time")
        transition = CandidateTransition(
            self.state, target, at, tuple(reason_codes), tuple(evidence_refs)
        )
        self.history.append(transition)
        self.state = target
        self.evidence_refs = tuple(
            dict.fromkeys(self.evidence_refs + tuple(evidence_refs))
        )
        return self.state

    def reject(
        self,
        *,
        at: datetime,
        reason_codes: tuple[str, ...],
        evidence_refs: tuple[str, ...] = (),
    ) -> str:
        if not reason_codes:
            raise ValueError("rejection requires reason codes")
        if at.tzinfo is None or at.utcoffset() is None:
            raise ValueError("transition timestamp must be timezone-aware")
        transition = CandidateTransition(
            self.state, "watch_or_reject", at, tuple(reason_codes), tuple(evidence_refs)
        )
        self.history.append(transition)
        self.state = "watch_or_reject"
        self.evidence_refs = tuple(
            dict.fromkeys(self.evidence_refs + tuple(evidence_refs))
        )
        return self.state

    def snapshot(self) -> dict[str, object]:
        return {
            "candidate_id": self.candidate_id,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "setup": self.setup,
            "state": self.state,
            "evidence_refs": self.evidence_refs,
            "history": tuple(self.history),
        }
