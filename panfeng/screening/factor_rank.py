"""Cross-sectional factor ranking + frozen artifact (batch 37, P3-1a).

Research-only output: per-factor ranks, tier assignment (lead/mid/lag by
median rank — no weighted composite score, per the v2.1 "no total-score
system" boundary), crowding context, tier sector exposure, tier-migration
turnover proxy and an in-sample/out-of-sample IC validation.  The artifact
never carries buy points, position sizes, stops or account actions.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import json
import re
from typing import Any

from panfeng.regime.market_regime import market_regime
from panfeng.screening.factors import (
    DATA_GATED_FACTORS,
    FACTOR_HIGHER_IS_BETTER,
    FACTOR_NAMES,
    FACTOR_WINDOW,
    compute_factors,
)
from panfeng.screening.sector_map import SectorMap

FACTOR_RANK_SCHEMA_VERSION = 1
FACTOR_RANK_ARTIFACT_PREFIX = "factor-rank-"
#: Below this many ranked symbols a cross-section is meaningless — blocked.
MIN_SECTION_SYMBOLS = 3
#: OOS decay flag: sign flip or |IC| shrinks below half of in-sample.
IC_DECAY_RATIO = 0.5
IC_HORIZON = 5
IC_SPLIT_RATIO = 0.7
TIER_NAMES = ("lead", "mid", "lag")


class FactorRankBlockedError(RuntimeError):
    """Raised when the cross-section cannot be produced honestly."""


HistoryProvider = Callable[[str], Sequence[Mapping[str, Any]]]


# ---------------- per-date factor panel (OOS validation input) -------------


def _factor_panel(
    histories: Mapping[str, Sequence[Mapping[str, Any]]],
    benchmark_by_date: Mapping[date, float],
) -> dict[date, dict[str, dict[str, float]]]:
    """date -> symbol -> {factor: value} using trailing windows only."""

    panel: dict[date, dict[str, dict[str, float]]] = {}
    for symbol, history in histories.items():
        rows = list(history)
        for end in range(FACTOR_WINDOW + 1, len(rows) + 1):
            window = rows[end - (FACTOR_WINDOW + 1) : end]
            values = compute_factors(window, benchmark_by_date=benchmark_by_date)
            row_date = _as_date(window[-1].get("trade_date"))
            bucket = panel.setdefault(row_date, {})
            bucket[symbol] = {
                name: value for name, value in values.items() if value is not None
            }
    return panel


def _forward_returns(
    histories: Mapping[str, Sequence[Mapping[str, Any]]], horizon: int
) -> dict[date, dict[str, float]]:
    forward: dict[date, dict[str, float]] = {}
    for symbol, history in histories.items():
        rows = list(history)
        for index in range(len(rows) - horizon):
            start = _as_date(rows[index].get("trade_date"))
            base = _finite(rows[index].get("close"))
            later = _finite(rows[index + horizon].get("close"))
            if base is None or later is None or base <= 0:
                continue
            forward.setdefault(start, {})[symbol] = (later / base - 1.0) * 100.0
    return forward


def validate_factor_oos(
    histories: Mapping[str, Sequence[Mapping[str, Any]]],
    benchmark_by_date: Mapping[date, float],
    *,
    benchmark_frame: Any = None,
    horizon: int = IC_HORIZON,
    split_ratio: float = IC_SPLIT_RATIO,
) -> dict[str, Any]:
    """In-sample vs out-of-sample IC (spearman) per factor, with decay flag.

    ``benchmark_frame`` is the benchmark daily frame (chronological) used to
    attribute each date to a broad-market regime (trend/range/weak); dates
    without a regime are excluded from the regime breakdown only.
    """

    panel = _factor_panel(histories, benchmark_by_date)
    forward = _forward_returns(histories, horizon)
    common = sorted(set(panel) & set(forward))
    if len(common) < 10:
        raise FactorRankBlockedError(
            f"factor OOS validation needs >=10 dated cross-sections, got {len(common)}"
        )
    regimes = _benchmark_regimes(benchmark_frame, common)
    split_index = int(len(common) * split_ratio)
    per_factor: dict[str, dict[str, Any]] = {}
    for factor_name in FACTOR_NAMES:
        ics_in: list[float] = []
        ics_out: list[float] = []
        regime_ics: dict[str, list[float]] = {}
        for position, day in enumerate(common):
            values = {
                symbol: fact
                for symbol, fact in panel[day].items()
                if factor_name in fact
            }
            paired = {
                symbol: (values[symbol][factor_name], forward[day][symbol])
                for symbol in forward[day]
                if symbol in values
            }
            if len(paired) < 3:
                continue
            ic = _spearman(
                [pair[0] for pair in paired.values()],
                [pair[1] for pair in paired.values()],
            )
            if ic is None:
                continue
            (ics_in if position < split_index else ics_out).append(ic)
            regime = regimes.get(day)
            if regime:
                regime_ics.setdefault(regime, []).append(ic)
            if not ics_in and ics_out:
                # 早期样本全部落在 OOS 侧不会发生（split_ratio<1），防御性跳过。
                continue
        ic_in = _mean(ics_in)
        ic_out = _mean(ics_out)
        decayed = _ic_decayed(ic_in, ic_out)
        per_factor[factor_name] = {
            "ic_in_sample": ic_in,
            "ic_out_of_sample": ic_out,
            "ic_dates_in": len(ics_in),
            "ic_dates_out": len(ics_out),
            "decayed": decayed,
            "by_regime": {
                regime: _mean(values) for regime, values in sorted(regime_ics.items())
            },
        }
    return {"horizon": horizon, "split_ratio": split_ratio, "factors": per_factor}


def _ic_decayed(ic_in: float | None, ic_out: float | None) -> bool | None:
    if ic_in is None or ic_out is None:
        return None
    if ic_in == 0:
        return None
    if (ic_in > 0) != (ic_out > 0):
        return True
    return abs(ic_out) < abs(ic_in) * IC_DECAY_RATIO


def _benchmark_regimes(benchmark_frame: Any, days: Sequence[date]) -> dict[date, str]:
    if benchmark_frame is None:
        return {}
    try:
        series = market_regime(benchmark_frame)
    except Exception:  # noqa: BLE001 - regime 缺失只降级，不让验证崩溃
        return {}
    lookup: dict[date, str] = {}
    frame = benchmark_frame.reset_index(drop=True)
    for position, value in enumerate(series):
        if position >= len(frame):
            break
        raw_date = frame.iloc[position].get("trade_date")
        try:
            lookup[_as_date(raw_date)] = str(value)
        except (TypeError, ValueError):
            continue
    return {day: lookup[day] for day in days if day in lookup}


def _spearman(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    if len(xs) != len(ys) or len(xs) < 3:
        return None
    rank_x = _ranks(xs)
    rank_y = _ranks(ys)
    return _pearson(rank_x, rank_y)


def _ranks(values: Sequence[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        average = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = average
        i = j + 1
    return ranks


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    n = len(xs)
    if n < 2:
        return None
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    if var_x <= 0 or var_y <= 0:
        return None
    return cov / ((var_x**0.5) * (var_y**0.5))


def _mean(values: Sequence[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


# ---------------- ranking orchestration ----------------


@dataclass(frozen=True)
class FactorRanking:
    as_of_date: date
    run_id: str
    universe_digest: str
    rows: tuple[dict[str, Any], ...]
    rejected_counts: dict[str, int]
    crowding_context: dict[str, Any]
    tier_sector_exposure: dict[str, Any]
    tier_migration: dict[str, Any] | None
    oos_validation: dict[str, Any] | None
    status: str  # "complete" | "blocked"
    blocked_reason: str | None
    generated_at: datetime

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": FACTOR_RANK_SCHEMA_VERSION,
            "run_id": self.run_id,
            "as_of_date": self.as_of_date.isoformat(),
            "generated_at": self.generated_at.isoformat(),
            "universe_digest": self.universe_digest,
            "factors": {
                name: {"higher_is_better": FACTOR_HIGHER_IS_BETTER[name]}
                for name in FACTOR_NAMES
            },
            "data_gated_factors": dict(sorted(DATA_GATED_FACTORS.items())),
            "rows": [dict(row) for row in self.rows],
            "rejected_counts": dict(sorted(self.rejected_counts.items())),
            "crowding_context": self.crowding_context,
            "tier_sector_exposure": self.tier_sector_exposure,
            "tier_migration": self.tier_migration,
            "oos_validation": self.oos_validation,
            "status": self.status,
            "research_only": True,
            "offline": True,
            **(
                {"blocked_reason": self.blocked_reason}
                if self.blocked_reason is not None
                else {}
            ),
        }


def build_factor_ranking(
    *,
    symbols: Sequence[str],
    history_provider: HistoryProvider,
    benchmark_by_date: Mapping[date, float],
    as_of: date,
    run_id: str,
    generated_at: datetime | None = None,
    sector_map: SectorMap | None = None,
    prior_tiers: Mapping[str, str] | None = None,
    oos_validation: Mapping[str, Any] | None = None,
) -> FactorRanking:
    """Rank the in-scope cross-section; too few ranked symbols = blocked."""

    generated = generated_at or datetime.now(timezone.utc)
    digest_payload = json.dumps(sorted(symbols), separators=(",", ":")).encode("utf-8")
    universe_digest = "sha256:" + hashlib.sha256(digest_payload).hexdigest()

    factor_rows: list[dict[str, Any]] = []
    rejected: dict[str, int] = {}
    for symbol in symbols:
        history = history_provider(symbol) or []
        if len(history) < FACTOR_WINDOW + 1:
            rejected["insufficient_history"] = (
                rejected.get("insufficient_history", 0) + 1
            )
            continue
        values = compute_factors(history, benchmark_by_date=benchmark_by_date)
        if all(value is None for value in values.values()):
            rejected["factors_unknown"] = rejected.get("factors_unknown", 0) + 1
            continue
        factor_rows.append({"thscode": symbol, "factor_values": values})
    if len(factor_rows) < MIN_SECTION_SYMBOLS:
        return FactorRanking(
            as_of_date=as_of,
            run_id=run_id,
            universe_digest=universe_digest,
            rows=(),
            rejected_counts=rejected,
            crowding_context={},
            tier_sector_exposure={"status": "unavailable"},
            tier_migration=None,
            oos_validation=None,
            status="blocked",
            blocked_reason=(
                f"cross-section too thin: {len(factor_rows)} ranked symbols "
                f"< {MIN_SECTION_SYMBOLS}"
            ),
            generated_at=generated,
        )

    _assign_ranks_and_tiers(factor_rows)

    crowding = {
        name: _crowding_stats(
            [
                row["factor_values"][name]
                for row in factor_rows
                if row["factor_values"].get(name) is not None
            ]
        )
        for name in FACTOR_NAMES
    }
    tier_exposure = _tier_sector_exposure(factor_rows, sector_map)
    migration = _tier_migration(factor_rows, prior_tiers)

    return FactorRanking(
        as_of_date=as_of,
        run_id=run_id,
        universe_digest=universe_digest,
        rows=tuple(factor_rows),
        rejected_counts=rejected,
        crowding_context=crowding,
        tier_sector_exposure=tier_exposure,
        tier_migration=migration,
        oos_validation=dict(oos_validation) if oos_validation else None,
        status="complete",
        blocked_reason=None,
        generated_at=generated,
    )


def _assign_ranks_and_tiers(rows: list[dict[str, Any]]) -> None:
    for name in FACTOR_NAMES:
        present = [row for row in rows if row["factor_values"].get(name) is not None]
        if not present:
            continue
        values = [row["factor_values"][name] for row in present]
        averaged = _ranks(values)  # 升序并列平均，1 = 最小值
        n = len(values)
        for row, ascending_rank in zip(present, averaged):
            row.setdefault("ranks", {})[name] = (
                (n + 1 - ascending_rank)
                if FACTOR_HIGHER_IS_BETTER[name]
                else ascending_rank
            )
    medians: list[tuple[float, dict[str, Any]]] = []
    for row in rows:
        ranks = [value for value in row.get("ranks", {}).values()]
        row["median_rank"] = _mean(ranks)
        if row["median_rank"] is not None:
            medians.append((row["median_rank"], row))
    medians.sort(key=lambda item: item[0])
    total = len(medians)
    third = max(1, total // 3)
    # 边界不切开并列组：并列中位数必须同档，否则 tier 是排序噪声。
    lead_end = min(third, total)
    while lead_end < total and medians[lead_end][0] == medians[lead_end - 1][0]:
        lead_end += 1
    lag_start = max(total - third, lead_end)
    while lag_start > lead_end and medians[lag_start][0] == medians[lag_start - 1][0]:
        lag_start -= 1
    for position, (_, row) in enumerate(medians):
        if position < lead_end:
            row["tier"] = "lead"
        elif position >= lag_start:
            row["tier"] = "lag"
        else:
            row["tier"] = "mid"
    for row in rows:
        row["reason_codes"] = [f"tier:{row.get('tier')}"]


def _crowding_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0}
    ordered = sorted(values)
    n = len(ordered)

    def percentile(p: float) -> float:
        index = min(n - 1, int(p * (n - 1)))
        return ordered[index]

    p10 = percentile(0.10)
    p90 = percentile(0.90)
    extreme = sum(1 for value in values if value <= p10 or value >= p90)
    return {
        "n": n,
        "p10": p10,
        "p50": percentile(0.50),
        "p90": p90,
        "extreme_share": round(extreme / n, 4),
    }


def _tier_sector_exposure(
    rows: list[dict[str, Any]], sector_map: SectorMap | None
) -> dict[str, Any]:
    if sector_map is None:
        return {"status": "unavailable"}
    exposure: dict[str, dict[str, int]] = {}
    for row in rows:
        tier = row.get("tier")
        if tier is None:
            continue
        sectors = sector_map.sectors_for(row["thscode"]) or ("<no_sector>",)
        bucket = exposure.setdefault(tier, {})
        for sector in sectors:
            bucket[sector] = bucket.get(sector, 0) + 1
    return {"status": "available", "tiers": exposure}


def _tier_migration(
    rows: list[dict[str, Any]], prior_tiers: Mapping[str, str] | None
) -> dict[str, Any] | None:
    if not prior_tiers:
        return None
    current = {row["thscode"]: row.get("tier") for row in rows if row.get("tier")}
    shared = [code for code in current if code in prior_tiers]
    if not shared:
        return {"overlap_ratio": 0.0, "compared": 0}
    stayed = sum(1 for code in shared if current[code] == prior_tiers[code])
    return {
        "overlap_ratio": round(len(shared) / max(len(current), 1), 4),
        "tier_stay_ratio": round(stayed / len(shared), 4),
        "compared": len(shared),
    }


def factor_rank_artifact_name(as_of: date) -> str:
    return f"{FACTOR_RANK_ARTIFACT_PREFIX}{as_of.isoformat().replace('-', '')}.json"


def render_factor_rank_artifact(ranking: FactorRanking) -> bytes:
    text = json.dumps(
        ranking.to_dict(),
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
        allow_nan=False,
    )
    return f"{text}\n".encode("utf-8")


_FACTOR_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_FACTOR_REQUIRED_FIELDS = frozenset(
    {
        "schema_version",
        "run_id",
        "as_of_date",
        "generated_at",
        "universe_digest",
        "factors",
        "data_gated_factors",
        "rows",
        "rejected_counts",
        "crowding_context",
        "tier_sector_exposure",
        "status",
        "research_only",
        "offline",
    }
)


def load_factor_rank_artifact(path: str) -> dict[str, Any]:
    """Fail-closed load of one frozen factor-rank artifact."""

    from pathlib import Path

    from panfeng.screening.guards import (
        ObservationOnlyViolation,
        validate_observation_only,
    )

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or set(payload) < _FACTOR_REQUIRED_FIELDS:
        raise FactorRankBlockedError("factor rank artifact is missing required fields")
    if payload.get("research_only") is not True or payload.get("offline") is not True:
        raise FactorRankBlockedError(
            "factor rank artifact must be research-only offline"
        )
    if not _FACTOR_DATE_RE.fullmatch(str(payload.get("as_of_date", ""))):
        raise FactorRankBlockedError("factor rank as_of_date is invalid")
    try:
        validate_observation_only(payload)
    except ObservationOnlyViolation as exc:
        raise FactorRankBlockedError(str(exc)) from exc
    return payload


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        result = float(value)
        if result != result or result in (float("inf"), float("-inf")):
            return None
        return result
    return None


def _as_date(value: object) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value).strip())
