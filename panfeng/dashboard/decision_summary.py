"""Read-only derivation of the decision ``verdict`` and ``blockers``.

These two sections are *presentation projections* of a frozen decision bundle.
They never alter the frozen artifact or its digest: the caller derives them at
read time from the already-frozen payload.  Every rule name comes from real
``reason_codes`` observed in the artifacts; nothing is invented and no business
metric is recomputed.

Discipline (design doc 7.1 / 7.3):

* ``verdict.headline`` is a statement of counts and the dominant blocker, never
  an operation suggestion.  It is generated here (backend) so the browser does
  not re-implement rule priority and drift from the real pipeline.
* ``blockers[].affected`` is the measured number of candidates carrying that
  rule, not an estimate.
* Fail-closed: if any input section has an unexpected shape, derivation returns
  ``None``.  The UI must then show 未取证 rather than 无阻断.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Mapping

from pydantic import Field

from panfeng.dashboard.schemas import DashboardModel

# Fixed layer vocabulary (design doc 7.3).  A blocker's layer is chosen by the
# *reason code*, not by guessing from the candidate's stage words.
_BLOCKER_LAYERS = ("data", "market", "sector", "structure", "setup")

# Exact prefixes of real reason codes -> layer.  Order matters: the longest /
# most specific prefix wins.  Unknown-but-well-formed codes are still reported
# under ``setup`` with their literal rule name so nothing is silently dropped;
# the ``derived`` flag tells consumers this was not a curated mapping.
_RULE_LAYER_PREFIXES: tuple[tuple[str, str], ...] = (
    ("veto:source_conflict", "data"),
    ("missing_required:", "setup"),
    ("condition_unknown:", "setup"),
    ("veto:sector_retreat", "sector"),
    ("veto:sector_overheated", "sector"),
    ("veto:sector_repair_watch", "sector"),
    ("condition_failed:sector_strong_for_breakout", "sector"),
    ("condition_failed:sector_ready_for_range_pullback", "sector"),
    ("condition_failed:sector_sync", "sector"),
    ("sector_intraday_probe_missing", "sector"),
    ("not_synchronized", "sector"),
    ("condition_failed:market_tailwind", "market"),
    ("condition_failed:breakout_holds", "structure"),
    ("condition_failed:trend_breakout", "structure"),
    ("veto:failed_breakout", "structure"),
    ("veto:failed_reclaim_vwap", "structure"),
    ("veto:", "setup"),
    ("condition_failed:", "setup"),
)


class Blocker(DashboardModel):
    layer: str
    rule: str
    current: str
    required: str
    scope: str = "symbol"
    affected: int
    derived: bool = False


class VerdictCounts(DashboardModel):
    confirmed_entry: int = 0
    watch_only: int = 0
    rejected: int = 0


class Verdict(DashboardModel):
    headline: str
    counts: VerdictCounts
    primary_blocker: str | None = None


class DecisionSummaryProjection(DashboardModel):
    verdict: Verdict | None = None
    blockers: list[Blocker] = Field(default_factory=list)
    available: bool = True


# ── R-4：状态带数字（加法投影，不改冻结工件）──────────────────────────────
# 取数验证（2026-11-28，267 份 signal-input-final + 210 份 report.json）：
#   · 决策包候选行只有个股 close/ma20/ma60，没有基准指数 features，也没有
#     market_benchmark 字段 → market_state 的数字在投影层取不到，按方案 10.1
#     降级为「只报状态词 + 明确标注不可复核」，绝不拿个股数字冒充基准。
#   · 板块强度观测在 signal_input 行（sector_* 4 字段），由 v2_decision 的
#     ``_aggregate_sector_state`` 聚合落盘为 ``sector_state.strength``。
#     投影层优先读这个落盘段；存量 210 包（早于 11-28 改动）没有它，回退读
#     候选行。两者都缺 → 逐项 None，是「未取证」，不是 0。
_STRENGTH_FIELDS = (
    "sector_day_change_pct",
    "sector_volume_ratio_5",
    "sector_above_ma5",
    "sector_distance_ma5_pct",
)

#: ``sector_state.strength`` 的落盘键 → 候选行键。
_LANDED_STRENGTH_KEYS = {
    "day_change_pct": "sector_day_change_pct",
    "volume_ratio_5": "sector_volume_ratio_5",
    "above_ma5": "sector_above_ma5",
    "distance_ma5_pct": "sector_distance_ma5_pct",
}


class SectorStrength(DashboardModel):
    stage: str | None = None
    day_change_pct: float | None = None
    volume_ratio_5: float | None = None
    above_ma5: bool | None = None
    distance_ma5_pct: float | None = None
    # 四个观测字段全缺 = 未取证（冻结包早于 11-28 改动），不是「强度为零」。
    strength_available: bool = False


class MarketStateDetail(DashboardModel):
    recheckable: bool = False
    note: str = (
        "冻结决策包只含市场状态词；基准指数的 close/MA20/MA60 不在包内，"
        "本页无法复核该判定。原始判据见 regime/market_regime.py。"
    )


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def derive_state_details(
    payload: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Return enriched (market_state, sector_state) without touching frozen data.

    Both inputs must be mappings, otherwise return ``None`` (fail-closed: the
    caller keeps the raw state rather than inventing a recheckable flag).
    """
    market = _as_mapping(payload.get("market_state"))
    sector = _as_mapping(payload.get("sector_state"))
    if market is None or sector is None:
        return None
    sectors = _as_mapping(sector.get("sectors"))
    candidates_raw = payload.get("strategy_candidates")
    if sectors is None or not isinstance(candidates_raw, (list, tuple)):
        return None

    # 优先读聚合落盘段：每个板块一个权威值，不必从多只候选里猜第一条。
    # 落盘段缺的字段再由候选行补（兼容 11-27 及更早的存量包）。
    strength_by_sector: dict[str, dict[str, object]] = {}
    landed = _as_mapping(sector.get("strength")) or {}
    for code, values in landed.items():
        if not isinstance(code, str) or not isinstance(values, Mapping):
            continue
        bucket = strength_by_sector.setdefault(code, {})
        for landed_key, row_key in _LANDED_STRENGTH_KEYS.items():
            if values.get(landed_key) is not None:
                bucket[row_key] = values[landed_key]
    # 同一板块可能有多只候选；只取第一条非空值，不同板块互不借用。
    for raw in candidates_raw:
        if not isinstance(raw, Mapping):
            return None
        sector_id = raw.get("sector_id")
        if not isinstance(sector_id, str) or not sector_id:
            continue
        bucket = strength_by_sector.setdefault(sector_id, {})
        for key in _STRENGTH_FIELDS:
            if bucket.get(key) is None and raw.get(key) is not None:
                bucket[key] = raw[key]

    details: dict[str, SectorStrength] = {}
    for code, stage in sectors.items():
        bucket = strength_by_sector.get(code, {})
        detail = SectorStrength(
            stage=stage if isinstance(stage, str) else None,
            day_change_pct=_number(bucket.get("sector_day_change_pct")),
            volume_ratio_5=_number(bucket.get("sector_volume_ratio_5")),
            above_ma5=bool(bucket["sector_above_ma5"])
            if isinstance(bucket.get("sector_above_ma5"), bool)
            else None,
            distance_ma5_pct=_number(bucket.get("sector_distance_ma5_pct")),
        )
        detail.strength_available = any(
            value is not None
            for value in (
                detail.day_change_pct,
                detail.volume_ratio_5,
                detail.above_ma5,
                detail.distance_ma5_pct,
            )
        )
        details[code] = detail

    enriched_market = dict(market)
    enriched_market["recheckable"] = False
    enriched_market["note"] = MarketStateDetail().note
    enriched_sector = dict(sector)
    enriched_sector["details"] = {
        code: detail.model_dump() for code, detail in details.items()
    }
    return enriched_market, enriched_sector


def _as_mapping(value: object) -> Mapping[str, Any] | None:
    return value if isinstance(value, Mapping) else None


def _reason_layer(code: str) -> tuple[str, bool]:
    for prefix, layer in _RULE_LAYER_PREFIXES:
        if code == prefix or code.startswith(prefix):
            return layer, False
    return "setup", True


def _split_codes(raw: Any) -> list[str] | None:
    """reason_codes may join several names with commas in the frozen artifacts."""
    if not isinstance(raw, (list, tuple)):
        return None
    codes: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            return None
        prefix = ""
        for part in item.split(","):
            part = part.strip()
            if not part:
                continue
            # 真实工件里复合理由码写成 "missing_required:a,b,c"：逗号后的
            # 续项省略前缀，必须继承首项前缀，否则 b/c 会被当成无来源规则。
            if ":" not in part:
                part = f"{prefix}{part}" if prefix else part
            elif ":" in part:
                prefix = part.split(":", 1)[0] + ":"
            codes.append(part)
    return codes


def derive_decision_summary(
    payload: Mapping[str, Any],
) -> DecisionSummaryProjection | None:
    """Derive verdict + blockers, or ``None`` when the frozen payload is unusable.

    ``None`` is the fail-closed signal: callers must render 未取证, never an
    empty blocker list (which would read as "nothing is blocking").
    """
    candidates_raw = payload.get("strategy_candidates")
    if not isinstance(candidates_raw, (list, tuple)):
        return None
    if any(not isinstance(item, Mapping) for item in candidates_raw):
        return None

    codes_by_candidate: list[list[str]] = []
    counts: Counter[str] = Counter()
    for candidate in candidates_raw:
        classification = candidate.get("classification")
        if isinstance(classification, str) and classification in {
            "confirmed_entry",
            "watch_only",
            "rejected",
        }:
            counts[classification] += 1
        codes = _split_codes(candidate.get("reason_codes"))
        if codes is None:
            return None
        codes_by_candidate.append(codes)

    total = len(candidates_raw)
    confirmed = counts["confirmed_entry"]
    watch = counts["watch_only"]
    rejected = counts["rejected"]
    # 未识别的分类（老工件里的 today_actionable / tomorrow_confirm 等）不能
    # 被塞进「全部观察」里——那会写出假结论。记下数量，headline 改中性表述。
    unclassified = total - confirmed - watch - rejected

    # Count *candidates per rule*, not occurrences: a candidate that repeats a
    # code (or carries two codes of the same rule) is still one affected name.
    affected: Counter[str] = Counter()
    derived_flags: dict[str, bool] = {}
    for codes in codes_by_candidate:
        for code in set(codes):
            layer, derived = _reason_layer(code)
            affected[code] += 1
            derived_flags.setdefault(code, derived)

    blockers = [
        Blocker(
            layer=_reason_layer(code)[0],
            rule=code,
            current=str(code.split(":", 1)[-1]) if ":" in code else code,
            required="!= " + (code.split(":", 1)[-1] if ":" in code else code),
            affected=count,
            derived=derived_flags.get(code, True),
        )
        for code, count in sorted(
            affected.items(), key=lambda item: (-item[1], item[0])
        )
        if code.startswith(
            ("veto:", "condition_failed:", "missing_required:", "condition_unknown:")
        )
    ]

    # The primary blocker must be one of the emitted blockers, else the headline
    # would not be explainable by the blocker list (design doc R-3 acceptance).
    primary = blockers[0].rule if blockers else None
    reason = (
        f"；主因 {primary}（影响 {blockers[0].affected} 只）"
        if primary is not None
        else ""
    )
    if unclassified:
        headline = (
            f"{total} 只候选含 {unclassified} 只未识别分类，"
            "结论未取证；请查看审计与原始 DTO"
        )
    elif confirmed:
        headline = (
            f"{confirmed} 只可开仓；{total} 只候选中 {watch} 只观察、{rejected} 只剔除"
        )
    else:
        headline = f"0 只可开仓；{total} 只候选全部观察{reason}"

    return DecisionSummaryProjection(
        verdict=Verdict(
            headline=headline,
            counts=VerdictCounts(
                confirmed_entry=confirmed,
                watch_only=watch,
                rejected=rejected,
            ),
            primary_blocker=primary,
        ),
        blockers=blockers,
        available=True,
    )
