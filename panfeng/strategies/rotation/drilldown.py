"""Rotation family Task 5: strong-industry -> member-stock drill-down.

Filter-only semantics: for each lead-tier industry, member stocks are handed
to the **existing trend family** evaluator (injected).  The rotation layer can
only *narrow* the trend family's output — it never widens, upgrades or
re-scores a stock.  An industry with no persisted constituents reports
``no_constituents`` instead of guessing members, and an empty cross-section
produces an empty report (fail-closed), never a fabricated candidate.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

#: Trend-family evaluator contract: ``evaluate(thscode) -> row | None``.
#: Returning None means "no candidate"; any row is the trend family's own
#: verdict and is passed through verbatim.
TrendEvaluator = Callable[[str], Mapping[str, Any] | None]

DEFAULT_TOP_INDUSTRIES = 5


@dataclass(frozen=True)
class DrilldownReport:
    as_of_date: date
    run_id: str
    industries: tuple[dict[str, Any], ...]
    coverage: dict[str, Any]
    status: str  # "complete" | "blocked"
    blocked_reason: str | None
    generated_at: datetime

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "family": "industry_rotation",
            "kind": "drilldown",
            "run_id": self.run_id,
            "as_of_date": self.as_of_date.isoformat(),
            "generated_at": self.generated_at.isoformat(),
            "industries": [dict(item) for item in self.industries],
            "coverage": dict(self.coverage),
            "status": self.status,
            "blocked_reason": self.blocked_reason,
            "research_only": True,
            "offline": True,
        }


def drill_down(
    *,
    as_of: date,
    run_id: str,
    lead_industries: Sequence[str],
    constituents_by_industry: Mapping[str, Sequence[str]],
    evaluate_symbol: TrendEvaluator,
    names: Mapping[str, str] | None = None,
    top_industries: int = DEFAULT_TOP_INDUSTRIES,
    generated_at: datetime | None = None,
) -> DrilldownReport:
    """Evaluate trend-family candidates inside the lead industries.

    ``lead_industries`` is the ordered ranking (strongest first); only the
    first ``top_industries`` entries are drilled.  Symbols missing from
    ``constituents_by_industry`` are skipped (recorded), and a symbol the
    trend family rejects stays rejected — this layer adds no signal.
    """

    generated = generated_at or datetime.now(timezone.utc)
    selected = list(lead_industries)[:top_industries]
    coverage = {
        "lead_industries_total": len(lead_industries),
        "industries_drilled": len(selected),
        "industries_without_constituents": [
            code for code in selected if not constituents_by_industry.get(code)
        ],
        "note": (
            "constituents come from persisted sector_memberships; a missing "
            "industry is reported, never populated by guessing"
        ),
    }
    industries: list[dict[str, Any]] = []
    for code in selected:
        members = sorted(set(constituents_by_industry.get(code, ())))
        entry: dict[str, Any] = {
            "thscode": code,
            "name": (names or {}).get(code, "unknown"),
            "constituent_count": len(members),
            "candidates": [],
            "rejected_counts": {},
            "status": "complete",
        }
        if not members:
            entry["status"] = "no_constituents"
            industries.append(entry)
            continue
        for symbol in members:
            row = evaluate_symbol(symbol)
            if row is None:
                entry["rejected_counts"]["no_candidate"] = (
                    entry["rejected_counts"].get("no_candidate", 0) + 1
                )
                continue
            entry["candidates"].append(dict(row))
        if not entry["candidates"]:
            entry["status"] = "no_candidates"
        industries.append(entry)
    return DrilldownReport(
        as_of_date=as_of,
        run_id=run_id,
        industries=tuple(industries),
        coverage=coverage,
        status="complete",
        blocked_reason=None,
        generated_at=generated,
    )
