"""Versioned, explicit strategy registry for research-only candidates.

This is the single source of truth for *which strategies exist*, *what they are
allowed to consume* and *whether they may enter the decision chain at all*.

Lifecycle (P0-4):

    candidate --+--> active <---> downgraded
                |      ^  ^           ^
                |      |  |           |
                |      |  +-----------+
                |      v
                +--> paused ----+
                                |
                     active/downgraded/paused --> retired  (terminal)

Only ``active`` strategies are *eligible*: everything else is excluded from
candidate generation, risk overlay, conflict resolution, budget, reports, paper
trading and out-of-sample validation.  The default is ``candidate`` rather than
``active`` on purpose -- a strategy that never claimed to be ready must not
silently start producing signals.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


class LifecycleStatus(StrEnum):
    CANDIDATE = "candidate"
    ACTIVE = "active"
    DOWNGRADED = "downgraded"
    PAUSED = "paused"
    RETIRED = "retired"


class ValidationStatus(StrEnum):
    UNVALIDATED = "unvalidated"
    BACKTESTED = "backtested"
    PAPER_TRADING = "paper_trading"
    VALIDATED = "validated"


LIFECYCLE_STATUSES = frozenset(item.value for item in LifecycleStatus)
VALIDATION_STATUSES = frozenset(item.value for item in ValidationStatus)

#: Only this state may enter the production decision chain.
ELIGIBLE_LIFECYCLE_STATUSES = frozenset({LifecycleStatus.ACTIVE.value})

_ALLOWED_TRANSITIONS: Mapping[str, frozenset[str]] = {
    LifecycleStatus.CANDIDATE.value: frozenset(
        {LifecycleStatus.ACTIVE.value, LifecycleStatus.RETIRED.value}
    ),
    LifecycleStatus.ACTIVE.value: frozenset(
        {
            LifecycleStatus.DOWNGRADED.value,
            LifecycleStatus.PAUSED.value,
            LifecycleStatus.RETIRED.value,
        }
    ),
    LifecycleStatus.DOWNGRADED.value: frozenset(
        {
            LifecycleStatus.ACTIVE.value,
            LifecycleStatus.PAUSED.value,
            LifecycleStatus.RETIRED.value,
        }
    ),
    LifecycleStatus.PAUSED.value: frozenset(
        {
            LifecycleStatus.ACTIVE.value,
            LifecycleStatus.DOWNGRADED.value,
            LifecycleStatus.RETIRED.value,
        }
    ),
    LifecycleStatus.RETIRED.value: frozenset(),
}

#: Capital role a strategy may claim.  ``core`` is a long-held account-side
#: claim: a single signal can never assert it, so anything but ``trading`` is
#: rejected at construction time.
CAPITAL_ROLES = frozenset({"trading", "reserve"})


def allowed_transitions(status: str) -> frozenset[str]:
    if status not in _ALLOWED_TRANSITIONS:
        raise ValueError(f"unknown lifecycle status: {status}")
    return _ALLOWED_TRANSITIONS[status]


def can_transition(source: str, target: str) -> bool:
    return target in allowed_transitions(source)


@dataclass(frozen=True)
class FieldRequirement:
    name: str
    role: str = "required"

    def __post_init__(self) -> None:
        if not self.name.strip() or self.role not in {"required", "supporting", "veto"}:
            raise ValueError("invalid field requirement")


@dataclass(frozen=True)
class OutputContract:
    fields: tuple[str, ...]
    research_only: bool = True

    def __post_init__(self) -> None:
        if not self.fields or any(not field.strip() for field in self.fields):
            raise ValueError("output contract requires fields")
        if self.research_only is not True:
            raise ValueError("strategy outputs must remain research-only")


@dataclass(frozen=True)
class StrategyDefinition:
    """Everything one strategy must declare before it may claim a candidate."""

    strategy_id: str
    strategy_version: str
    family: str
    applicable_market_regimes: tuple[str, ...]
    input_requirements: tuple[FieldRequirement, ...]
    output_contract: OutputContract
    lifecycle_status: str = LifecycleStatus.CANDIDATE.value
    applicable_sectors: tuple[str, ...] = ()
    applicable_structures: tuple[str, ...] = ()
    candidate_rules: tuple[str, ...] = ()
    invalidation_policy: tuple[str, ...] = ()
    #: 0 means "no per-session cap declared".
    max_actions_per_session: int = 0
    capital_role: str = "trading"
    validation_status: str = ValidationStatus.UNVALIDATED.value
    evidence_basis: str = "candidate"

    def __post_init__(self) -> None:
        if not self.strategy_id.strip() or not self.strategy_version.strip():
            raise ValueError("strategy id and version are required")
        if not self.family.strip() or not self.applicable_market_regimes:
            raise ValueError("strategy family and regimes are required")
        if self.lifecycle_status not in LIFECYCLE_STATUSES:
            raise ValueError(
                f"lifecycle status must be one of {sorted(LIFECYCLE_STATUSES)}"
            )
        if self.validation_status not in VALIDATION_STATUSES:
            raise ValueError(
                f"validation status must be one of {sorted(VALIDATION_STATUSES)}"
            )
        if self.capital_role not in CAPITAL_ROLES:
            raise ValueError(f"capital role must be one of {sorted(CAPITAL_ROLES)}")
        if self.max_actions_per_session < 0:
            raise ValueError("max_actions_per_session must not be negative")
        if not self.input_requirements:
            raise ValueError("strategy must declare its input requirements")

    @property
    def identity(self) -> tuple[str, str]:
        return (self.strategy_id, self.strategy_version)

    @property
    def is_eligible(self) -> bool:
        return self.lifecycle_status in ELIGIBLE_LIFECYCLE_STATUSES

    def transition_to(self, target: str) -> StrategyDefinition:
        """Return a new definition moved to ``target``, or fail closed.

        A strategy version never mutates in place: moving lifecycle states
        keeps the identity, but every consumer resolves the definition it was
        handed, so an old decision still describes the state it was made under.
        """
        from dataclasses import replace

        if target not in LIFECYCLE_STATUSES:
            raise ValueError(f"unknown lifecycle status: {target}")
        if target == self.lifecycle_status:
            return self
        if not can_transition(self.lifecycle_status, target):
            raise ValueError(
                f"illegal lifecycle transition: {self.lifecycle_status} -> {target}"
            )
        return replace(self, lifecycle_status=target)

    def to_dict(self) -> dict[str, object]:
        return {
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "identity": f"{self.strategy_id}@{self.strategy_version}",
            "family": self.family,
            "lifecycle_status": self.lifecycle_status,
            "eligible": self.is_eligible,
            "validation_status": self.validation_status,
            "capital_role": self.capital_role,
            "max_actions_per_session": self.max_actions_per_session,
            "applicable_market_regimes": list(self.applicable_market_regimes),
            "applicable_sectors": list(self.applicable_sectors),
            "applicable_structures": list(self.applicable_structures),
            "candidate_rules": list(self.candidate_rules),
            "invalidation_policy": list(self.invalidation_policy),
            "input_requirements": [
                {"name": item.name, "role": item.role}
                for item in self.input_requirements
            ],
            "evidence_basis": self.evidence_basis,
        }


class StrategyRegistry:
    def __init__(self, definitions: tuple[StrategyDefinition, ...] = ()) -> None:
        self._definitions: dict[tuple[str, str], StrategyDefinition] = {}
        for definition in definitions:
            self.register(definition)

    def register(self, definition: StrategyDefinition) -> None:
        key = definition.identity
        if key in self._definitions:
            raise ValueError(f"duplicate strategy: {key[0]}@{key[1]}")
        self._definitions[key] = definition

    def get(self, strategy_id: str, strategy_version: str) -> StrategyDefinition:
        try:
            return self._definitions[(strategy_id, strategy_version)]
        except KeyError as exc:
            raise KeyError(
                f"unknown strategy: {strategy_id}@{strategy_version}"
            ) from exc

    def latest(self, strategy_id: str) -> StrategyDefinition:
        """Highest declared version for one strategy id.

        Versions are dotted triples; anything that does not parse sorts below a
        parsed one rather than being silently dropped.
        """
        matches = [
            item
            for item in self._definitions.values()
            if item.strategy_id == strategy_id
        ]
        if not matches:
            raise KeyError(f"unknown strategy: {strategy_id}")

        def sort_key(item: StrategyDefinition) -> tuple[int, tuple[int, ...]]:
            parts = item.strategy_version.split(".")
            if all(part.isdigit() for part in parts):
                return (1, tuple(int(part) for part in parts))
            return (0, ())

        return max(matches, key=sort_key)

    def all(self) -> tuple[StrategyDefinition, ...]:
        return tuple(self._definitions.values())

    def eligible(self) -> tuple[StrategyDefinition, ...]:
        return tuple(item for item in self.all() if item.is_eligible)

    def eligible_ids(self) -> frozenset[str]:
        return frozenset(item.strategy_id for item in self.eligible())

    def is_eligible(self, strategy_id: str) -> bool:
        return strategy_id in self.eligible_ids()

    def as_mapping(self) -> Mapping[tuple[str, str], StrategyDefinition]:
        return dict(self._definitions)
