"""Direction-only market and sector context.

⚠️ 生产链路当前**未接入**本模块。``build_market_context`` 只被测试调用；v2
决策链的方向判定由 ``panfeng.automation.v2_pipeline._market_context_direction``
承担，口径为三值：``trend -> tailwind`` / ``range -> neutral`` /
``weak -> headwind``（其余含 unknown 一律 headwind，维持 fail-closed）。

保留本模块是因为它写明了完整的方向语义——除了大盘档位，还要叠加板块阶段、
相对强度、市场宽度与核心股同步。接入缺的正是后两项的生产数据源
（``breadth_state`` / ``core_symbol_sync``），它们目前没有实现。在补齐之前，
任何方向口径的改动都必须同步对齐上面那套三值映射，否则两条路径会重新漂移。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from panfeng.contracts import (
    EvidenceStatus,
    SourceGate,
    coerce_date,
    coerce_float,
    coerce_timestamp,
)


@dataclass(frozen=True)
class MarketContext:
    trade_date: str
    source_gate: SourceGate
    market_regime: str
    sector_stage: str
    relative_strength: float | None
    breadth_state: str
    core_symbol_sync: str
    direction: str
    reasons: tuple[str, ...]
    as_of: datetime
    direction_only: bool = True
    creates_buy_point: bool = False


def build_market_context(
    *,
    trade_date: str,
    source_gate: SourceGate,
    market_regime: str,
    sector_stage: str | None,
    relative_strength: float | None,
    breadth_state: str | None,
    core_symbol_sync: bool | str | None,
    as_of: datetime,
) -> MarketContext:
    if not isinstance(source_gate, SourceGate):
        raise ValueError("source_gate must be a SourceGate")
    trade_date_text = coerce_date(trade_date, "trade_date")
    as_of_value = coerce_timestamp(as_of, "as_of")
    normalized_sector = (sector_stage or "unknown").strip() or "unknown"
    normalized_breadth = (breadth_state or "unknown").strip() or "unknown"
    sync_state = _normalize_core_symbol_sync(core_symbol_sync)
    relative_strength_value = (
        None
        if relative_strength is None
        else coerce_float(relative_strength, field_name="relative_strength")
    )
    reasons: list[str] = []

    if source_gate.status is not EvidenceStatus.AVAILABLE:
        reasons.append(f"source_gate_{source_gate.status.value}")
        direction = "unknown"
    elif market_regime in {"unknown", "unavailable"}:
        reasons.append("missing_market_context")
        direction = "unknown"
    elif normalized_sector in {"unknown", "unavailable"}:
        reasons.append("missing_sector_context")
        direction = "unknown"
    elif normalized_breadth == "unknown" or sync_state == "unknown":
        reasons.append("missing_sector_confirmation")
        direction = "unknown"
    elif normalized_sector in {"breakdown", "downtrend"}:
        reasons.append(f"sector_{normalized_sector}")
        direction = "headwind"
    elif (
        market_regime == "weak"
        or (relative_strength_value is not None and relative_strength_value < 0)
        or normalized_breadth == "contracting"
        or sync_state == "not_synchronized"
    ):
        if market_regime == "weak":
            reasons.append("market_weak")
        if relative_strength_value is not None and relative_strength_value < 0:
            reasons.append("relative_strength_negative")
        if normalized_breadth == "contracting":
            reasons.append("breadth_contracting")
        if sync_state == "not_synchronized":
            reasons.append("core_symbols_not_synchronized")
        direction = "headwind"
    elif (
        market_regime == "trend"
        and normalized_sector in {"trend_reclaim", "trend_extension"}
        and relative_strength_value is not None
        and relative_strength_value > 0
        and normalized_breadth == "expanding"
        and sync_state == "synchronized"
    ):
        reasons.append("aligned_market_sector_tailwind")
        direction = "tailwind"
    else:
        reasons.append("mixed_context")
        direction = "neutral"

    return MarketContext(
        trade_date=trade_date_text,
        source_gate=source_gate,
        market_regime=market_regime,
        sector_stage=normalized_sector,
        relative_strength=relative_strength_value,
        breadth_state=normalized_breadth,
        core_symbol_sync=sync_state,
        direction=direction,
        reasons=tuple(reasons),
        as_of=as_of_value,
    )


def _normalize_core_symbol_sync(value: bool | str | None) -> str:
    if value is True:
        return "synchronized"
    if value is False:
        return "not_synchronized"
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"synchronized", "not_synchronized", "unknown"}:
            return normalized
    return "unknown"
