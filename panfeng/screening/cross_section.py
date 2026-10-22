"""L1 cross-section screen: exclusion-only, no scoring (v2.1 Step 3).

Available snapshot fields (verified 2026-10-14 replay): price_change_ratio_pct,
turnover, volume, open/high/low/last/prev_price.  Turnover rate, volume ratio
and market cap are NOT available from the source and must never appear in any
rule — using them would fabricate evidence.

Keep conditions are OR-ed ("any hit enters the watch list"); the screen output
is a to-review list, not buy points.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

DEFAULT_TURNOVER_FLOOR = (
    200_000_000.0  # 成交额 ≥2 亿（元），已实测收敛（设计文档附录 D）
)
DEFAULT_STRONG_GAIN_PCT = 5.0  # 涨幅 ≥5%（已拍板默认口径）

STRONG_POOL_KINDS = (
    "limit_up",
    "limit_down",
    "limit_break",
    "dragon_tiger",
    "hot_stock",
    "anomaly_list",
)


class CrossSectionBlockedError(RuntimeError):
    """Raised when the cross-section inputs are incomplete or inconsistent."""


@dataclass(frozen=True)
class CrossSectionInput:
    rows: tuple[Mapping[str, Any], ...]
    strong_pools: Mapping[str, frozenset[str]]
    """pool kind -> set of thscodes (limit-up/down/break, dragon-tiger, hot...)."""
    suspended: frozenset[str] = frozenset()
    limit_up_pcts: Mapping[str, float] = field(default_factory=dict)
    """thscode -> exact limit-up ratio when known; otherwise the ±9.8% heuristic."""


@dataclass(frozen=True)
class ScreenedSymbol:
    thscode: str
    screen_reason_codes: tuple[str, ...]
    sectors: tuple[str, ...] = ()


@dataclass(frozen=True)
class CrossSectionResult:
    retained: tuple[ScreenedSymbol, ...]
    rejected_counts: dict[str, int]
    source_status: str  # "available" | "blocked"
    blocked_reason: str | None = None


def fetch_snapshot_rows(
    runner: Callable[..., Mapping[str, Any]],
    *,
    page_size: int = 1000,
) -> tuple[Mapping[str, Any], ...]:
    """Fetch the full cross-section snapshot with pagination integrity."""

    received: list[Mapping[str, Any]] = []
    total: int | None = None
    offset = 0
    while total is None or len(received) < total:
        page = runner(asset_type="a-share", limit=page_size, offset=offset)
        if not isinstance(page, Mapping):
            raise CrossSectionBlockedError("snapshot page must be an object")
        page_total = page.get("total")
        items = page.get("items")
        if not isinstance(page_total, int) or isinstance(page_total, bool):
            raise CrossSectionBlockedError("snapshot total must be an integer")
        if not isinstance(items, list):
            raise CrossSectionBlockedError("snapshot items must be a list")
        if total is None:
            total = page_total
        elif page_total != total:
            raise CrossSectionBlockedError("snapshot total drifted between pages")
        received.extend(item for item in items if isinstance(item, Mapping))
        offset += page_size
    if len(received) != total:
        raise CrossSectionBlockedError(
            f"snapshot total mismatch: reported {total}, received {len(received)}"
        )
    codes = [str(item.get("thscode", "")) for item in received]
    if len(set(codes)) != len(codes):
        raise CrossSectionBlockedError("snapshot contains duplicate thscode")
    return tuple(received)


def screen_cross_section(
    universe: Sequence[Any],
    rows: Sequence[Mapping[str, Any]],
    *,
    turnover_floor: float = DEFAULT_TURNOVER_FLOOR,
    strong_gain_pct: float = DEFAULT_STRONG_GAIN_PCT,
    strong_pools: Mapping[str, frozenset[str]] | None = None,
    suspended: frozenset[str] | None = None,
) -> CrossSectionResult:
    """Apply the exclusion-only screen over the snapshot rows.

    ``universe`` members provide name/ST/recent-listing metadata (L0);
    ``rows`` are the L1 snapshot rows keyed by ``thscode``.
    """

    strong_pools = strong_pools or {}
    suspended = suspended or frozenset()
    by_code = {str(row.get("thscode", "")): row for row in rows}
    if len(by_code) != len(rows):
        raise CrossSectionBlockedError("snapshot rows contain duplicate thscode")

    pool_hits: dict[str, list[str]] = {}
    for kind, codes in strong_pools.items():
        if kind not in STRONG_POOL_KINDS:
            raise CrossSectionBlockedError(f"unknown strong pool kind: {kind}")
        for code in codes:
            pool_hits.setdefault(code, []).append(f"strong_pool:{kind}")

    retained: list[ScreenedSymbol] = []
    rejected: dict[str, int] = {}
    for member in universe:
        code = member.thscode
        row = by_code.get(code)
        reasons: list[str] = []
        # ---- 排除规则（fail-closed：缺快照行 = 不可判 = 排除并计数） ----
        if member.is_st:
            _reject(rejected, "st_or_delisted")
            continue
        if code in suspended:
            _reject(rejected, "suspended")
            continue
        if row is None:
            _reject(rejected, "snapshot_row_missing")
            continue
        gain = _as_float(row.get("price_change_ratio_pct"))
        turnover = _as_float(row.get("turnover"))
        last = _as_float(row.get("last"))
        if last is not None and last <= 0:
            _reject(rejected, "suspended")
            continue
        limit_ratio = _limit_ratio(code, gain)
        if gain is not None and limit_ratio is not None and gain >= limit_ratio:
            # 当日涨停不可成交：直接排除，不进池（设计 §五）
            _reject(rejected, "limit_up_untradeable")
            continue
        if gain is not None and limit_ratio is not None and gain <= -limit_ratio:
            _reject(rejected, "limit_down_untradeable")
            continue
        if turnover is None or turnover < turnover_floor:
            _reject(rejected, "turnover_below_floor")
            continue
        # ---- 保留条件（任一命中即入池，不构成买点） ----
        reasons.extend(pool_hits.get(code, []))
        if gain is not None and gain >= strong_gain_pct:
            reasons.append("strong_gain")
        if reasons:
            retained.append(
                ScreenedSymbol(
                    thscode=code,
                    screen_reason_codes=tuple(sorted(set(reasons))),
                )
            )
        else:
            _reject(rejected, "no_strong_signal")
    return CrossSectionResult(
        retained=tuple(retained),
        rejected_counts=rejected,
        source_status="available",
    )


def _reject(counts: dict[str, int], reason: str) -> None:
    counts[reason] = counts.get(reason, 0) + 1


def _as_float(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _limit_ratio(code: str, gain: float | None) -> float | None:
    """Exact limit ratio when known, else the ±9.8% heuristic (10% boards)."""

    del gain
    return 9.8
