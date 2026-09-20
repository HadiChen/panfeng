"""Per-symbol suspension windows, and the single question they answer.

A suspension is a **window**, not a flag on one day: the data source reports a
start date plus an end date, and the symbol cannot be traded anywhere inside
it.  Modelling it as a window is also what makes the data safe to use — the
upstream query parameter that selects the report is not something we can pin
down, so we take the explicit start/end fields and never infer membership from
"which query returned this row".

``end_date`` of ``None`` means "had not resumed as of the observation": an open
window.  ``expected_resume_date`` is recorded but deliberately **not** used for
judgement — it is an expectation, and treating an expectation as a fact is
exactly how a locked lot gets reported as sellable while it cannot be sold.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from types import MappingProxyType


SOURCE_REPORTED = "reported"
SOURCE_INFERRED = "inferred"
_SOURCES = (SOURCE_REPORTED, SOURCE_INFERRED)


@dataclass(frozen=True)
class SuspensionWindow:
    """One suspension, inclusive on both ends.

    ``source_kind`` matters more than it looks.  ``reported`` is what the data
    source literally said.  ``inferred`` is this project's own guess, made from
    a symbol having no bar on a session when the market traded - which is also
    what a failed fetch looks like.  Keeping them distinguishable is what lets
    a reader tell hard evidence from caution, and lets a better data source
    replace the inferred half without disturbing the rest.
    """

    symbol: str
    start_date: date
    end_date: date | None = None
    expected_resume_date: date | None = None
    duration_kind: str = ""
    reason: str = ""
    source_kind: str = SOURCE_REPORTED

    def __post_init__(self) -> None:
        if not self.symbol:
            raise ValueError("suspension window needs a symbol")
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("suspension window ends before it starts")
        if self.source_kind not in _SOURCES:
            raise ValueError(f"suspension source_kind must be one of {_SOURCES}")

    def covers(self, trade_date: date) -> bool:
        if trade_date < self.start_date:
            return False
        return self.end_date is None or trade_date <= self.end_date

    @property
    def is_open(self) -> bool:
        """Still suspended as of the observation, with no known resumption."""
        return self.end_date is None

    @property
    def is_inferred(self) -> bool:
        """Guessed from a missing bar, not stated by the data source."""
        return self.source_kind == SOURCE_INFERRED


@dataclass(frozen=True)
class SuspensionCalendar:
    """Suspension windows grouped by symbol."""

    windows: tuple[SuspensionWindow, ...] = ()
    _by_symbol: Mapping[str, tuple[SuspensionWindow, ...]] = field(
        init=False, repr=False, compare=False, default_factory=dict
    )

    def __post_init__(self) -> None:
        grouped: dict[str, list[SuspensionWindow]] = {}
        for item in self.windows:
            grouped.setdefault(item.symbol, []).append(item)
        object.__setattr__(
            self,
            "_by_symbol",
            MappingProxyType({key: tuple(value) for key, value in grouped.items()}),
        )

    def is_suspended(self, symbol: str, trade_date: date) -> bool:
        """Whether ``symbol`` cannot trade on ``trade_date``.

        An unknown symbol is reported as *not* suspended.  That is not a guess:
        suspension is the exception, and with no window covering the date we
        have no evidence of one.  Whether the calendar is complete enough to
        trust is a separate question, owned by whoever loads it — not by this
        predicate, which must stay answerable from the windows alone.
        """
        return any(item.covers(trade_date) for item in self._by_symbol.get(symbol, ()))

    def windows_for(self, symbol: str) -> tuple[SuspensionWindow, ...]:
        return self._by_symbol.get(symbol, ())


__all__ = ["SuspensionCalendar", "SuspensionWindow"]
