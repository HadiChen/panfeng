from __future__ import annotations
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class UniverseMember:
    symbol: str
    asset_type: str
    valid_from: date
    valid_to: date | None = None
    listed: bool = True


def point_in_time_universe(
    members: tuple[UniverseMember, ...], as_of: date
) -> tuple[str, ...]:
    symbols = [
        m.symbol
        for m in members
        if m.listed
        and m.valid_from <= as_of
        and (m.valid_to is None or as_of <= m.valid_to)
        and m.asset_type in {"stock", "etf"}
    ]
    return tuple(sorted(set(symbols)))
