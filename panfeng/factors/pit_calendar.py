"""Conservative legal-disclosure-date point-in-time calendar for fundamentals.

Honesty contract (batch 60):

* hithink ``financials.indicators`` can return a **historical report period**,
  but the values are today's *restated* figures, not the numbers as first
  disclosed.  We cannot reconstruct the real disclosure calendar.
* Therefore the visible date ``as_of_date`` is the **statutory latest
  disclosure date** for that report period: annual/Q1 04-30, interim 08-31,
  Q3 10-31 (mainland A-share rule).  A row is visible only on or after that
  date.  This is conservative: a company may have disclosed earlier, but we
  never pretend a value was known before the legal deadline, so there is no
  look-ahead.
* Rows written with this calendar carry ``source='hithink_pit_restated'`` —
  never the ``hithink`` first-fetch source.  Consumers must opt in to this
  source explicitly; the default factor path keeps first-fetch semantics.

This module is pure (no I/O) so the disclosure rule can be tested exhaustively.
"""

from __future__ import annotations

from datetime import date

PIT_SOURCE = "hithink_pit_restated"

#: Consumer-facing disclosure for the restated-as-of semantics (batch 60
#: honesty contract).  Any artifact or UI surface that reads ``PIT_SOURCE``
#: must carry this note verbatim.
PIT_ASOF_NOTE = (
    "财报因子读 source=hithink_pit_restated：同花顺对历史报告期返回的是今日重述值，"
    "每行以法定最晚披露日（年报/一季报 04-30、中报 08-31、三季报 10-31）作为可见日，"
    "为保守 as-of 口径，非首次披露点对点快照。"
)

#: report period quarter -> (month, day) of the statutory latest disclosure.
_DISCLOSURE = {
    1: (4, 30),  # Q1
    2: (8, 31),  # interim / H1
    3: (10, 31),  # Q3
    4: (4, 30),  # annual, of the FOLLOWING year
}


def parse_report_period(period: str) -> tuple[int, int]:
    """Parse ``YYYY-Q`` (Q in 1..4).  Raise on anything else (fail-closed)."""
    if not isinstance(period, str) or len(period) != 6 or period[4] != "-":
        raise ValueError(f"invalid report_period: {period!r}")
    year_part, quarter_part = period[:4], period[5:]
    if not year_part.isdigit() or not quarter_part.isdigit():
        raise ValueError(f"invalid report_period: {period!r}")
    quarter = int(quarter_part)
    if quarter not in _DISCLOSURE:
        raise ValueError(f"invalid report quarter: {period!r}")
    return int(year_part), quarter


def disclosure_date(period: str) -> date:
    """Statutory latest disclosure date for ``period`` (conservative as-of)."""
    year, quarter = parse_report_period(period)
    month, day = _DISCLOSURE[quarter]
    effective_year = year + 1 if quarter == 4 else year
    return date(effective_year, month, day)


def is_restated_visible(period: str, on: date) -> bool:
    """True only when ``on`` is on/after the legal disclosure date."""
    return on >= disclosure_date(period)
