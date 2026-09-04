from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Sequence

VALID_ASSET_TYPES = frozenset({"stock"})


@dataclass(frozen=True)
class UniverseMember:
    symbol: str
    asset_type: str
    valid_from: date
    valid_to: date | None = None
    listed: bool = True
    evidence_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.symbol, str) or not self.symbol.strip():
            raise ValueError("symbol must be a non-empty string")
        if not isinstance(self.asset_type, str) or not self.asset_type.strip():
            raise ValueError("asset_type must be a non-empty string")
        if not isinstance(self.valid_from, date):
            raise ValueError("valid_from must be a date")
        if self.valid_to is not None and not isinstance(self.valid_to, date):
            raise ValueError("valid_to must be a date or None")
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError("valid_to cannot precede valid_from")
        if not isinstance(self.listed, bool):
            raise ValueError("listed must be boolean")
        object.__setattr__(self, "symbol", self.symbol.strip())
        object.__setattr__(self, "asset_type", self.asset_type.strip())
        object.__setattr__(self, "evidence_refs", _string_tuple(self.evidence_refs))


@dataclass(frozen=True)
class UniverseExclusion:
    symbol: str
    reason: str
    asset_type: str
    valid_from: date
    valid_to: date | None
    listed: bool


@dataclass(frozen=True)
class UniverseSelection:
    as_of: date
    members: tuple[UniverseMember, ...]
    excluded: tuple[UniverseExclusion, ...]
    research_only: bool = True

    @property
    def symbols(self) -> tuple[str, ...]:
        return tuple(member.symbol for member in self.members)


def point_in_time_universe(
    members: tuple[UniverseMember, ...],
    as_of: date,
) -> tuple[str, ...]:
    return build_validation_universe(members, as_of).symbols


def build_validation_universe(
    members: Sequence[UniverseMember],
    as_of: date,
    *,
    allowed_asset_types: Sequence[str] = ("stock",),
) -> UniverseSelection:
    if not isinstance(as_of, date):
        raise ValueError("as_of must be a date")
    allowed = frozenset(item.strip() for item in allowed_asset_types if item.strip())
    if not allowed:
        raise ValueError("allowed_asset_types must not be empty")

    included: list[UniverseMember] = []
    excluded: list[UniverseExclusion] = []
    seen: set[str] = set()
    for member in members:
        if member.symbol in seen:
            continue
        seen.add(member.symbol)
        reason = _membership_reason(member, as_of=as_of, allowed_asset_types=allowed)
        if reason is None:
            included.append(member)
            continue
        excluded.append(
            UniverseExclusion(
                symbol=member.symbol,
                reason=reason,
                asset_type=member.asset_type,
                valid_from=member.valid_from,
                valid_to=member.valid_to,
                listed=member.listed,
            )
        )
    included.sort(key=lambda item: item.symbol)
    excluded.sort(key=lambda item: item.symbol)
    return UniverseSelection(
        as_of=as_of, members=tuple(included), excluded=tuple(excluded)
    )


def _membership_reason(
    member: UniverseMember,
    *,
    as_of: date,
    allowed_asset_types: frozenset[str],
) -> str | None:
    if member.asset_type not in allowed_asset_types:
        return "asset_type_excluded"
    if not member.listed:
        return "delisted"
    if member.valid_from > as_of:
        return "future_constituent"
    if member.valid_to is not None and as_of > member.valid_to:
        return "delisted"
    return None


def _string_tuple(values: Sequence[str]) -> tuple[str, ...]:
    result = []
    for value in values:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("evidence_refs must contain non-empty strings")
        result.append(value.strip())
    return tuple(result)
