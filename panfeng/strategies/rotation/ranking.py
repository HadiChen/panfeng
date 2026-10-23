"""Rotation family Task 4: industry relative-strength ranking.

Ranks the THS industry indices that are actually in ``index_daily_bars``
(320 catalog / coverage disclosed) on four independent dimensions:

* ``momentum`` — 5d / 20d / 60d price return of the industry index;
* ``excess`` — 20d industry return minus the equal-weight mean 20d return of
  the whole cross-section (industry-relative, not benchmark-relative, so a
  falling market cannot make every industry look strong);
* ``trend_quality`` — MA structure (close vs MA20/MA60 alignment + MA20 slope);
* ``activity`` — recent turnover vs its own history (None when unknown).

**No composite score** (v2.1「不做总分系统」, same decision as the factor
family): each dimension keeps its own cross-sectional percentile rank and the
tier is the median of the available per-dimension percentiles.  Inventing
weights would be a 拍值 decision with no evidence behind it.

Fail-closed: an index without enough closes, or with a missing benchmark,
is reported ``unknown`` / blocks the run — never scored with a fabricated
number.  Output is research-only: ranks and tiers, no account actions.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

MOMENTUM_WINDOWS = (5, 20, 60)
EXCESS_WINDOW = 20
MIN_CLOSES = 61  # longest window (60d) needs one extra close
TREND_MA_SHORT = 20
TREND_MA_LONG = 60
ACTIVITY_RECENT = 5
ACTIVITY_HISTORY = 20

#: Dimension -> higher percentile means "stronger" (all four are strength
#: dimensions; lower-is-better factors do not exist in this family).
DIMENSIONS = ("momentum_60d", "excess", "trend_quality", "activity")


class IndustryRankingBlockedError(RuntimeError):
    """Raised when the cross-section cannot be ranked honestly."""


@dataclass(frozen=True)
class IndustryRanking:
    as_of_date: date
    run_id: str
    rows: tuple[dict[str, Any], ...]
    coverage: dict[str, Any]
    status: str  # "complete" | "blocked"
    blocked_reason: str | None
    generated_at: datetime

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "family": "industry_rotation",
            "run_id": self.run_id,
            "as_of_date": self.as_of_date.isoformat(),
            "generated_at": self.generated_at.isoformat(),
            "rows": [dict(row) for row in self.rows],
            "coverage": dict(self.coverage),
            "status": self.status,
            "blocked_reason": self.blocked_reason,
            "research_only": True,
            "offline": True,
            "composite_score": None,
            "composite_note": (
                "no composite score by design (v2.1); tiers are the median of "
                "available per-dimension percentiles"
            ),
        }


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def _window_return(closes: Sequence[float], window: int) -> float | None:
    if len(closes) < window + 1:
        return None
    base = closes[-(window + 1)]
    if base <= 0:
        return None
    return closes[-1] / base - 1.0


def _moving_average(closes: Sequence[float], window: int) -> float | None:
    if len(closes) < window:
        return None
    return _mean(closes[-window:])


def _slope(values: Sequence[float]) -> float | None:
    """Simple least-squares slope over ``values`` (per unit of index)."""

    n = len(values)
    if n < 2:
        return None
    mean_x = (n - 1) / 2.0
    mean_y = _mean(values)
    numerator = sum(
        (index - mean_x) * (value - mean_y) for index, value in enumerate(values)
    )
    denominator = sum((index - mean_x) ** 2 for index in range(n))
    if denominator == 0:
        return None
    return numerator / denominator


def _dimension_values(
    closes: Sequence[float],
    turnovers: Sequence[float] | None,
    market_mean_return: float | None,
) -> dict[str, float | None]:
    momentum_20 = _window_return(closes, EXCESS_WINDOW)
    values: dict[str, float | None] = {
        "momentum_60d": _window_return(closes, MOMENTUM_WINDOWS[-1]),
        "excess": (
            momentum_20 - market_mean_return
            if momentum_20 is not None and market_mean_return is not None
            else None
        ),
        "trend_quality": _trend_quality(closes),
        "activity": _activity(closes, turnovers),
    }
    # 5d/20d stay disclosed as raw context next to the 60d percentile.
    values["momentum_5d"] = _window_return(closes, 5)
    values["momentum_20d"] = momentum_20
    return values


def _trend_quality(closes: Sequence[float]) -> float | None:
    """MA alignment score in [-1, 1]; None when the structure is unknown."""

    ma20 = _moving_average(closes, TREND_MA_SHORT)
    ma60 = _moving_average(closes, TREND_MA_LONG)
    if ma20 is None or ma60 is None:
        return None
    last = closes[-1]
    score = 0.0
    score += 1.0 if last > ma20 else -1.0
    score += 1.0 if ma20 > ma60 else -1.0
    slope = _slope(closes[-TREND_MA_LONG:])
    if slope is None:
        return score / 2.0
    scale = ma60 if ma60 > 0 else None
    if scale is None:
        return score / 2.0
    score += 1.0 if slope > 0 else -1.0
    return score / 3.0


def _activity(
    closes: Sequence[float], turnovers: Sequence[float] | None
) -> float | None:
    if turnovers is None or len(turnovers) < ACTIVITY_HISTORY:
        return None
    recent = _mean(turnovers[-ACTIVITY_RECENT:])
    history = _mean(turnovers[-ACTIVITY_HISTORY:])
    if history <= 0:
        return None
    if not closes or closes[-1] <= 0:
        return None
    return recent / history - 1.0


def _percentile_ranks(values: list[float]) -> list[float]:
    """Average-rank percentile in [0, 1] (1 = strongest of the given order)."""

    order = sorted(range(len(values)), key=lambda i: (values[i], i))
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    if len(values) <= 1:
        return [1.0] * len(values)
    return [rank / (len(values) - 1) for rank in ranks]


def _tier(percentiles: Mapping[str, float]) -> str:
    if not percentiles:
        return "unknown"
    median = sorted(percentiles.values())
    middle = len(median) // 2
    if len(median) % 2 == 1:
        value = median[middle]
    else:
        value = (median[middle - 1] + median[middle]) / 2.0
    if value >= 2.0 / 3.0:
        return "lead"
    if value <= 1.0 / 3.0:
        return "lag"
    return "middle"


def build_industry_ranking(
    *,
    index_closes: Mapping[str, Sequence[float]],
    as_of: date,
    run_id: str,
    names: Mapping[str, str] | None = None,
    turnovers: Mapping[str, Sequence[float]] | None = None,
    benchmark: str | None = None,
    min_symbols: int = 3,
    generated_at: datetime | None = None,
) -> IndustryRanking:
    """Rank industry indices; fail closed when the cross-section is thin.

    ``index_closes`` maps thscode -> chronological closes (oldest first).  The
    benchmark (when given) is excluded from the cross-section and only used
    for coverage disclosure.  ``names`` supplies display names; a missing name
    stays ``unknown`` rather than being guessed.
    """

    generated = generated_at or datetime.now(timezone.utc)
    usable = {
        code: list(closes)
        for code, closes in index_closes.items()
        if len(closes) >= MIN_CLOSES
    }
    coverage = {
        "indices_in_scope": len(index_closes),
        "indices_rankable": len(usable),
        "indices_insufficient_history": sorted(set(index_closes) - set(usable)),
        "benchmark": benchmark,
        "benchmark_in_scope": benchmark in index_closes if benchmark else None,
        "note": "coverage is the in-DB index set, not the full 320 catalog",
    }
    if len(usable) < min_symbols:
        return IndustryRanking(
            as_of_date=as_of,
            run_id=run_id,
            rows=(),
            coverage=coverage,
            status="blocked",
            blocked_reason=(
                f"cross-section too thin: {len(usable)} rankable indices "
                f"< {min_symbols}"
            ),
            generated_at=generated,
        )

    # The benchmark is excluded from the cross-section everywhere — including
    # the excess dimension's market mean — per the docstring contract.
    scored_pool: list[tuple[str, Sequence[float]]] = [
        (code, closes)
        for code, closes in sorted(usable.items())
        if benchmark is None or code != benchmark
    ]
    market_returns = [
        _window_return(closes, EXCESS_WINDOW) for _, closes in scored_pool
    ]
    present = [value for value in market_returns if value is not None]
    market_mean = _mean(present) if present else None

    scored: list[tuple[str, dict[str, float | None]]] = []
    for code, closes in scored_pool:
        values = _dimension_values(closes, (turnovers or {}).get(code), market_mean)
        scored.append((code, values))
    if len(scored) < min_symbols:
        return IndustryRanking(
            as_of_date=as_of,
            run_id=run_id,
            rows=(),
            coverage=coverage,
            status="blocked",
            blocked_reason=(
                f"cross-section too thin after benchmark exclusion: "
                f"{len(scored)} < {min_symbols}"
            ),
            generated_at=generated,
        )

    percentiles: dict[str, dict[str, float]] = {code: {} for code, _ in scored}
    for dimension in DIMENSIONS:
        present_rows: list[tuple[int, float]] = []
        for index, (_, values) in enumerate(scored):
            value = values.get(dimension)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                present_rows.append((index, float(value)))
        if len(present_rows) < 2:
            continue
        ordered = [value for _, value in present_rows]
        ranks = _percentile_ranks(ordered)
        for (index, _), pct in zip(present_rows, ranks):
            percentiles[scored[index][0]][dimension] = round(pct, 6)

    rows: list[dict[str, Any]] = []
    for code, values in scored:
        available = percentiles[code]
        if not available:
            evidence_status = "unknown"
        elif len(available) < len(DIMENSIONS):
            evidence_status = "partial"
        else:
            evidence_status = "complete"
        rows.append(
            {
                "thscode": code,
                "name": (names or {}).get(code, "unknown"),
                "evidence_status": evidence_status,
                "dimension_values": {
                    key: (round(value, 6) if value is not None else None)
                    for key, value in values.items()
                },
                "dimension_percentiles": dict(available),
                "tier": _tier(available) if available else "unknown",
            }
        )
    rows.sort(
        key=lambda row: (
            -_median_of(row["dimension_percentiles"].values())
            if row["dimension_percentiles"]
            else -1.0,  # unscored rows sort last, never above ranked ones
            row["thscode"],
        )
    )
    for position, row in enumerate(rows, start=1):
        row["rank"] = position
        row["reason_codes"] = [
            f"tier:{row['tier']}",
            f"evidence:{row['evidence_status']}",
        ]
    return IndustryRanking(
        as_of_date=as_of,
        run_id=run_id,
        rows=tuple(rows),
        coverage=coverage,
        status="complete",
        blocked_reason=None,
        generated_at=generated,
    )


def _median_of(values: Any) -> float:
    items = sorted(values)
    if not items:
        return 0.0
    middle = len(items) // 2
    if len(items) % 2 == 1:
        return items[middle]
    return (items[middle - 1] + items[middle]) / 2.0
