"""Factor family P2-1 Task 5: daily extended factor ranking reports.

Wraps ``compute_extended_factors`` over a whole trade date and writes one
byte-idempotent JSON artifact per date under ``data/reports/factors/<date>/``.
There is deliberately **no composite score** (v2.1「不做总分系统」): each
factor gets its own cross-sectional percentile rank, mirroring the batch 37
factor_rank design.  Re-running the same date over the same inputs yields the
same bytes (deterministic ordering, injected clock).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from panfeng.factors.compute import (
    FACTOR_HIGHER_IS_BETTER,
    FACTOR_NAMES,
    compute_extended_factors,
    factor_status,
)
from panfeng.factors.pit_calendar import PIT_ASOF_NOTE, PIT_SOURCE

HistoryProvider = Callable[[str, date], Sequence[Mapping[str, object]]]
FundamentalsProvider = Callable[[str, date], Mapping[str, Any] | None]
ValuationProvider = Callable[[str, date], Mapping[str, Any] | None]

MIN_SECTION_SYMBOLS = 3


class FactorReportBlockedError(RuntimeError):
    """Raised when the cross-section is too thin to rank honestly."""


@dataclass(frozen=True)
class FactorDailyReport:
    as_of: date
    status: str  # "complete" | "blocked"
    blocked_reason: str | None
    rows: tuple[dict[str, Any], ...]
    rejected_counts: Mapping[str, int]
    # 财报快照源；为 PIT_SOURCE 时 to_dict 必须携带法定披露口径说明。
    fundamentals_source: str | None = None

    def to_dict(self) -> dict[str, Any]:
        asof_note = PIT_ASOF_NOTE if self.fundamentals_source == PIT_SOURCE else None
        return {
            "schema_version": 1,
            "family": "cross_sectional_factor",
            "as_of_date": self.as_of.isoformat(),
            "status": self.status,
            "blocked_reason": self.blocked_reason,
            "rejected_counts": dict(self.rejected_counts),
            "fundamentals_source": self.fundamentals_source,
            "fundamentals_asof_note": asof_note,
            "rows": list(self.rows),
        }


def _percentile_ranks(values: list[float]) -> list[float]:
    """Average-rank percentile in [0, 1] (1 = best end of the given order)."""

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


def build_daily_factor_report(
    *,
    symbols: Sequence[str],
    as_of: date,
    history_provider: HistoryProvider,
    valuation_provider: ValuationProvider,
    fundamentals_provider: FundamentalsProvider,
    benchmark_by_date: Mapping[date, float] | None = None,
    min_symbols: int = MIN_SECTION_SYMBOLS,
    fundamentals_source: str | None = None,
) -> FactorDailyReport:
    rows: list[dict[str, Any]] = []
    rejected: dict[str, int] = {}
    for thscode in sorted(symbols):
        history = history_provider(thscode, as_of) or []
        if len(history) < 21:
            rejected["insufficient_history"] = (
                rejected.get("insufficient_history", 0) + 1
            )
            continue
        values = compute_extended_factors(
            history,
            benchmark_by_date=benchmark_by_date,
            valuation=valuation_provider(thscode, as_of),
            fundamentals=fundamentals_provider(thscode, as_of),
        )
        status = factor_status(values)
        if status == "unknown":
            rejected["factors_unknown"] = rejected.get("factors_unknown", 0) + 1
            continue
        rows.append(
            {
                "thscode": thscode,
                "evidence_status": status,
                "factor_values": values,
                "factor_percentiles": {},
            }
        )
    if len(rows) < min_symbols:
        return FactorDailyReport(
            as_of=as_of,
            status="blocked",
            blocked_reason=(
                f"cross-section too thin: {len(rows)} ranked symbols < {min_symbols}"
            ),
            rows=(),
            rejected_counts=rejected,
            fundamentals_source=fundamentals_source,
        )
    for name in FACTOR_NAMES:
        present = [
            (index, row["factor_values"][name])
            for index, row in enumerate(rows)
            if row["factor_values"].get(name) is not None
        ]
        # 单个非缺失值给满分位是纯噪声（无横截面信息）：保持缺省
        if len(present) < 2:
            continue
        higher_better = FACTOR_HIGHER_IS_BETTER[name]
        ordered_values = [value if higher_better else -value for _, value in present]
        percentiles = _percentile_ranks(ordered_values)
        for (index, _), pct in zip(present, percentiles):
            rows[index]["factor_percentiles"][name] = round(pct, 6)
    return FactorDailyReport(
        as_of=as_of,
        status="complete",
        blocked_reason=None,
        rows=tuple(rows),
        rejected_counts=rejected,
        fundamentals_source=fundamentals_source,
    )


def render_report_bytes(report: FactorDailyReport) -> bytes:
    payload = report.to_dict()
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    payload["content_digest"] = f"sha256:{digest}"
    return (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")


def write_daily_report(
    root: Path | str,
    report: FactorDailyReport,
) -> Path:
    directory = Path(root) / report.as_of.isoformat()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "ranking.json"
    path.write_bytes(render_report_bytes(report))
    return path
