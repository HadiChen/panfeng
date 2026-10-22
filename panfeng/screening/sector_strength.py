"""Sector strength ranking over in-DB indices (batch 38, P3-1b).

Research-only output: stage/relative-strength ranking of the indices that are
actually in ``index_daily_bars`` (coverage disclosed — the full industry
catalog is NOT in the DB), pairwise correlation of 20-day returns,
acceleration-climax chase-risk flags, benchmark confirmation (retreat =>
``risk_off`` note), limit-up ladder/leader concentration and ETF research
notes.  No direction weights presented as account actions; the artifact never
carries buy points, position sizes, stops or account actions.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
import json
import re
from typing import Any

from panfeng.indicators.rsi import rsi
from panfeng.regime.sector_stage import classify_sector_stage

SECTOR_STRENGTH_SCHEMA_VERSION = 1
SECTOR_STRENGTH_ARTIFACT_PREFIX = "sector-strength-"
DEFAULT_BENCHMARK = "000001.SH"
CORRELATION_WINDOW = 20
RS_WINDOW = 20


class SectorStrengthBlockedError(RuntimeError):
    """Raised when the sector-strength cross-section cannot be produced."""


@dataclass(frozen=True)
class SectorStrength:
    as_of_date: date
    run_id: str
    rows: tuple[dict[str, Any], ...]
    correlation_matrix: dict[str, Any]
    leader_concentration: dict[str, Any]
    benchmark_confirmation: dict[str, Any]
    etf_notes: dict[str, Any]
    coverage: dict[str, Any]
    status: str  # "complete" | "blocked"
    blocked_reason: str | None
    generated_at: datetime

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SECTOR_STRENGTH_SCHEMA_VERSION,
            "run_id": self.run_id,
            "as_of_date": self.as_of_date.isoformat(),
            "generated_at": self.generated_at.isoformat(),
            "rows": [dict(row) for row in self.rows],
            "correlation_matrix": self.correlation_matrix,
            "leader_concentration": self.leader_concentration,
            "benchmark_confirmation": self.benchmark_confirmation,
            "etf_notes": self.etf_notes,
            "coverage": self.coverage,
            "status": self.status,
            "research_only": True,
            "offline": True,
            **(
                {"blocked_reason": self.blocked_reason}
                if self.blocked_reason is not None
                else {}
            ),
        }


def build_sector_strength(
    *,
    index_closes: Mapping[str, Sequence[float]],
    as_of: date,
    run_id: str,
    benchmark: str = DEFAULT_BENCHMARK,
    limit_up_pool: Sequence[Mapping[str, Any]] = (),
    sector_by_symbol: Mapping[str, Sequence[str]] | None = None,
    etf_closes: Mapping[str, Sequence[float]] | None = None,
    generated_at: datetime | None = None,
) -> SectorStrength:
    """Rank in-DB indices by stage/relative strength; fail closed when thin.

    ``index_closes`` maps thscode -> chronological closes (oldest first);
    every index needs at least ``RS_WINDOW + 1`` closes to participate.
    ``sector_by_symbol`` (optional) attributes limit-up symbols to sectors for
    the leader-concentration check; without it the check reports
    ``unavailable`` instead of guessing.
    """

    generated = generated_at or datetime.now(timezone.utc)
    if benchmark not in index_closes or len(index_closes[benchmark]) < RS_WINDOW + 1:
        raise SectorStrengthBlockedError(
            f"benchmark {benchmark} missing or shorter than {RS_WINDOW + 1} closes"
        )
    benchmark_closes = list(index_closes[benchmark])

    rows: list[dict[str, Any]] = []
    for code, closes in sorted(index_closes.items()):
        if code == benchmark:
            continue
        row = _rank_row(code, closes, benchmark_closes)
        rows.append(row)
    ranked = [row for row in rows if row["status"] == "available"]
    if len(ranked) < 1:
        return SectorStrength(
            as_of_date=as_of,
            run_id=run_id,
            rows=tuple(rows),
            correlation_matrix={"status": "unavailable"},
            leader_concentration={"status": "unavailable"},
            benchmark_confirmation=_benchmark_row(benchmark_closes),
            etf_notes={"status": "unavailable"},
            coverage=_coverage(index_closes, benchmark, rows),
            status="blocked",
            blocked_reason="no index produced an available stage row",
            generated_at=generated,
        )
    ranked.sort(key=lambda row: (-(row["relative_strength"] or 0.0), row["thscode"]))
    for position, row in enumerate(ranked, start=1):
        row["rank"] = position
        row["reason_codes"] = [f"stage:{row['sector_stage']}"]

    correlation = _correlation_matrix(index_closes, benchmark)
    confirmation = _benchmark_row(benchmark_closes)
    if confirmation.get("sector_stage") == "retreat":
        confirmation["risk_off"] = True
    elif confirmation.get("sector_stage") == "unavailable":
        confirmation["risk_off"] = None
    else:
        confirmation["risk_off"] = False

    return SectorStrength(
        as_of_date=as_of,
        run_id=run_id,
        rows=tuple(ranked + [row for row in rows if row["status"] != "available"]),
        correlation_matrix=correlation,
        leader_concentration=_leader_concentration(limit_up_pool, sector_by_symbol),
        benchmark_confirmation=confirmation,
        etf_notes=_etf_notes(etf_closes or {}, benchmark_closes),
        coverage=_coverage(index_closes, benchmark, rows),
        status="complete",
        blocked_reason=None,
        generated_at=generated,
    )


def _rank_row(
    code: str, closes: Sequence[float], benchmark_closes: Sequence[float]
) -> dict[str, Any]:
    if len(closes) < RS_WINDOW + 1:
        return {
            "thscode": code,
            "status": "unavailable",
            "reason_codes": ["insufficient_history"],
        }
    window = [float(value) for value in closes[-(RS_WINDOW + 1) :]]
    bench_window = [float(value) for value in benchmark_closes[-(RS_WINDOW + 1) :]]
    if any(value <= 0 for value in window) or any(value <= 0 for value in bench_window):
        return {
            "thscode": code,
            "status": "unavailable",
            "reason_codes": ["non_positive_close"],
        }
    ma5 = sum(window[-5:]) / 5.0
    ma20 = sum(window[-20:]) / 20.0
    ret_5d = (window[-1] / window[-6] - 1.0) * 100.0
    ret_20d = (window[-1] / window[0] - 1.0) * 100.0
    relative_strength = (
        (window[-1] / window[0]) / (bench_window[-1] / bench_window[0]) - 1.0
    ) * 100.0
    rsi_value = _rsi14(closes)
    stage_row = {
        "close": window[-1],
        "ma5": ma5,
        "ma20": ma20,
        "relative_strength": relative_strength,
        "rsi14": rsi_value,
    }
    stage = classify_sector_stage(_SeriesLike(stage_row))
    return {
        "thscode": code,
        "status": "available",
        "close": window[-1],
        "ma5": ma5,
        "ma20": ma20,
        "relative_strength": round(relative_strength, 4),
        "ret_5d": round(ret_5d, 4),
        "ret_20d": round(ret_20d, 4),
        "rsi14": rsi_value,
        "sector_stage": stage,
        "chase_risk": stage == "acceleration_climax",
    }


class _SeriesLike:
    """Minimal Mapping for ``classify_sector_stage`` without a pandas row."""

    def __init__(self, data: Mapping[str, Any]) -> None:
        self._data = dict(data)

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def __getitem__(self, key: str) -> Any:
        return self._data[key]


def _rsi14(closes: Sequence[float]) -> float | None:
    try:
        import pandas as pd

        series = rsi(pd.Series([float(v) for v in closes]), 14)
        value = series.iloc[-1]
        if value != value:  # NaN
            return None
        return round(float(value), 4)
    except Exception:  # noqa: BLE001 - RSI 缺失 = unknown，不让排序崩溃
        return None


def _correlation_matrix(
    index_closes: Mapping[str, Sequence[float]], benchmark: str
) -> dict[str, Any]:
    codes = sorted(
        code
        for code, closes in index_closes.items()
        if len(closes) >= CORRELATION_WINDOW + 1
    )
    if len(codes) < 2:
        return {"status": "unavailable", "window": CORRELATION_WINDOW}
    returns = {
        code: [
            (closes[i] / closes[i - 1] - 1.0)
            for i in range(len(closes) - CORRELATION_WINDOW + 1, len(closes))
        ]
        for code, closes in ((code, index_closes[code]) for code in codes)
    }
    matrix: dict[str, dict[str, float | None]] = {}
    for left in codes:
        matrix[left] = {}
        for right in codes:
            if left == right:
                matrix[left][right] = 1.0
                continue
            matrix[left][right] = _pearson(returns[left], returns[right])
    return {
        "status": "available",
        "window": CORRELATION_WINDOW,
        "includes_benchmark": benchmark in codes,
        "matrix": matrix,
    }


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    n = min(len(xs), len(ys))
    if n < 3:
        return None
    xs, ys = list(xs[-n:]), list(ys[-n:])
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    if var_x <= 0 or var_y <= 0:
        return None
    return round(cov / ((var_x**0.5) * (var_y**0.5)), 4)


def _leader_concentration(
    limit_up_pool: Sequence[Mapping[str, Any]],
    sector_by_symbol: Mapping[str, Sequence[str]] | None,
) -> dict[str, Any]:
    if not limit_up_pool:
        return {"status": "unavailable", "reason": "limit_up_pool empty"}
    total = len(limit_up_pool)
    ladder_counts = [
        count
        for count in (_as_int(row.get("continue_day_cnt")) for row in limit_up_pool)
        if count is not None
    ]
    ladder_ge2 = sum(1 for count in ladder_counts if count >= 2)
    max_ladder = max(ladder_counts, default=0)
    result: dict[str, Any] = {
        "status": "available",
        "limit_up_count": total,
        "ladder_ge2_count": ladder_ge2,
        "ladder_ge2_share": round(ladder_ge2 / total, 4),
        "max_ladder_days": max_ladder,
    }
    if sector_by_symbol is None:
        result["sector_top1_share"] = None
        result["sector_attribution"] = "unavailable"
        return result
    attributed = 0
    sector_counts: dict[str, int] = {}
    for row in limit_up_pool:
        thscode = str(row.get("thscode", ""))
        sectors = sector_by_symbol.get(thscode)
        if not sectors:
            continue
        attributed += 1
        for sector in sectors:
            sector_counts[sector] = sector_counts.get(sector, 0) + 1
    if attributed == 0:
        result["sector_top1_share"] = None
        result["sector_attribution"] = "no_limit_up_symbol_attributed"
        return result
    top1 = max(sector_counts.values())
    result["sector_top1_share"] = round(top1 / attributed, 4)
    result["sector_attribution"] = "available"
    result["attributed_count"] = attributed
    return result


def _etf_notes(
    etf_closes: Mapping[str, Sequence[float]], benchmark_closes: Sequence[float]
) -> dict[str, Any]:
    if not etf_closes:
        return {"status": "unavailable", "reason": "no ETF closes provided"}
    notes: list[dict[str, Any]] = []
    for code, closes in sorted(etf_closes.items()):
        if len(closes) < RS_WINDOW + 1:
            notes.append(
                {
                    "thscode": code,
                    "status": "unavailable",
                    "reason_codes": ["insufficient_history"],
                }
            )
            continue
        window = [float(value) for value in closes[-(RS_WINDOW + 1) :]]
        bench = [float(value) for value in benchmark_closes[-(RS_WINDOW + 1) :]]
        relative = ((window[-1] / window[0]) / (bench[-1] / bench[0]) - 1.0) * 100.0
        notes.append(
            {
                "thscode": code,
                "status": "available",
                "relative_strength": round(relative, 4),
                "ret_20d": round((window[-1] / window[0] - 1.0) * 100.0, 4),
            }
        )
    return {
        "status": "available",
        "data_gap": (
            "research note only: ETF rotation needs (a) a target-ETF universe "
            "ingestion segment and (b) backtest engine support for fund bars; "
            "both are out of scope for this batch"
        ),
        "etfs": notes,
    }


def _benchmark_row(benchmark_closes: Sequence[float]) -> dict[str, Any]:
    row = _rank_row(DEFAULT_BENCHMARK, benchmark_closes, benchmark_closes)
    row.pop("rank", None)
    return row


def _coverage(
    index_closes: Mapping[str, Sequence[float]],
    benchmark: str,
    rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    available = sum(1 for row in rows if row.get("status") == "available")
    return {
        "in_db_indices": len(index_closes),
        "benchmarks": [benchmark],
        "ranked": available,
        "note": (
            "the full industry catalog (320 .TI indices) is not ingested into "
            "index_daily_bars; expanding coverage is a separate data batch"
        ),
    }


def sector_strength_artifact_name(as_of: date) -> str:
    return f"{SECTOR_STRENGTH_ARTIFACT_PREFIX}{as_of.isoformat().replace('-', '')}.json"


def render_sector_strength_artifact(strength: SectorStrength) -> bytes:
    text = json.dumps(
        strength.to_dict(),
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
        allow_nan=False,
    )
    return f"{text}\n".encode("utf-8")


_SECTOR_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SECTOR_REQUIRED_FIELDS = frozenset(
    {
        "schema_version",
        "run_id",
        "as_of_date",
        "generated_at",
        "rows",
        "correlation_matrix",
        "leader_concentration",
        "benchmark_confirmation",
        "etf_notes",
        "coverage",
        "status",
        "research_only",
        "offline",
    }
)


def load_sector_strength_artifact(path: str) -> dict[str, Any]:
    """Fail-closed load of one frozen sector-strength artifact."""

    from pathlib import Path

    from panfeng.screening.guards import (
        ObservationOnlyViolation,
        validate_observation_only,
    )

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or set(payload) < _SECTOR_REQUIRED_FIELDS:
        raise SectorStrengthBlockedError(
            "sector strength artifact is missing required fields"
        )
    if payload.get("research_only") is not True or payload.get("offline") is not True:
        raise SectorStrengthBlockedError(
            "sector strength artifact must be research-only offline"
        )
    if not _SECTOR_DATE_RE.fullmatch(str(payload.get("as_of_date", ""))):
        raise SectorStrengthBlockedError("sector strength as_of_date is invalid")
    try:
        validate_observation_only(payload)
    except ObservationOnlyViolation as exc:
        raise SectorStrengthBlockedError(str(exc)) from exc
    return payload


def _as_int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value == int(value):
        return int(value)
    return None
