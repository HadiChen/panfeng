"""盘前取证预扫（prescan）：只排定盘中 probe 取证名单，不产生交易动作。

本模块是现行系统共享组件，承担的是预扫排序职责，不是策略规则的第二实现；
策略与板块准入的唯一生效点在 ``setup_evaluator.py`` 与 ``automation/v2_pipeline.py``。
改动本模块的选股/排序/阈值会改变 probe 名单及 ``sector_sync`` / ``intraday_vwap``
证据覆盖，须附 probe 覆盖对照证据，不得作为策略口径调整入口。

输出字段保留历史名称以兼容既有工件与读取方；``classification`` 等字段仅用于
预扫排序，不直接产生 ``final_actions``。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
import math
import re
from collections.abc import Iterable, Mapping
from typing import Any

from panfeng.contracts import MarketRegime

from panfeng.data.source_status import SourceGateVerdict, observation_issue
from panfeng.risk.levels import compute_risk_levels


INDICATOR_KEYS = (
    "close",
    "low",
    "ma5",
    "ma20",
    "ma60",
    "rsi6",
    "rsi14",
    "volume_ratio_5",
    "volume_5_vs_prev5_ratio",
    "distance_ma5_pct",
    "distance_ma20_pct",
    "high_20",
    "low_20",
    "prior_high_20",
    "relative_strength",
)
REQUIRED_KEYS = (
    "close",
    "ma5",
    "ma20",
    "rsi14",
    "distance_ma20_pct",
    "market_regime",
    "sector_stage",
)
# P0-2: was a third literal copy of the market-regime vocabulary.
MARKET_STATES = {regime.value for regime in MarketRegime}
SECTOR_STAGES = {
    "pre_launch",
    "right_side_confirmed",
    "repair_watch",
    "acceleration_climax",
    "retreat",
}
SYMBOL_PATTERN = re.compile(r"^[0-9]{6}\.(?:SH|SZ)$")


@dataclass(frozen=True)
class SignalCandidate:
    code: str
    name: str
    signal_stage: str
    action_strength: str
    classification: str
    entry_band: dict[str, float] | None
    no_chase: bool
    pressure: float | None
    invalidation: float | None
    t1_plan: dict[str, str]
    market_regime: str
    sector_stage: str
    indicators: dict[str, Any]
    source_status: dict[str, dict[str, Any]]
    reason_codes: tuple[str, ...]
    _priority: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "name": self.name,
            "signal_stage": self.signal_stage,
            "action_strength": self.action_strength,
            "classification": self.classification,
            "entry_band": self.entry_band,
            "no_chase": self.no_chase,
            "pressure": self.pressure,
            "invalidation": self.invalidation,
            "t1_plan": self.t1_plan,
            "market_regime": self.market_regime,
            "sector_stage": self.sector_stage,
            "indicators": self.indicators,
            "source_status": self.source_status,
            "reason_codes": list(self.reason_codes),
        }


def _number(row: Mapping[str, Any], key: str) -> float | None:
    if isinstance(row.get(key), bool):
        return None
    try:
        value = float(row[key])
    except (KeyError, TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _gate_allowed(
    gate: SourceGateVerdict | None,
    *,
    required_sources: frozenset[str],
    expected_data_date: str | None = None,
) -> bool:
    if (
        not gate
        or not isinstance(gate.allowed, bool)
        or not gate.allowed
        or gate.status != "available"
    ):
        return False
    required = {source.strip().lower() for source in required_sources}
    for item in gate.observations:
        source = item.source.strip().lower()
        issue = observation_issue(item)
        if source in required and (item.status != "available" or issue is not None):
            return False
        # An unavailable supplementary provider is expected during controlled
        # fallback, but malformed or explicitly conflicting metadata remains
        # a hard stop regardless of whether that provider is required.
        if source not in required and (item.status == "conflict" or issue is not None):
            return False
    available_sources = {
        item.source.strip().lower()
        for item in gate.observations
        if item.status == "available" and item.source.strip()
    }
    if not required_sources.issubset(available_sources):
        return False
    if expected_data_date is not None:
        required_dates = {
            item.data_date
            for item in gate.observations
            if item.source.strip().lower() in required_sources
        }
        if required_dates != {expected_data_date}:
            return False
    return True


def _daily_required_sources(
    gate: SourceGateVerdict | None, row: Mapping[str, Any] | None = None
) -> frozenset[str]:
    source = row.get("source") if isinstance(row, Mapping) else None
    if isinstance(source, str) and source.strip().lower() in {"hithink", "akshare"}:
        return frozenset({source.strip().lower()})
    available = {
        item.source.strip().lower()
        for item in (gate.observations if gate is not None else ())
        if item.status == "available" and item.source.strip()
    }
    return (
        frozenset({"akshare"})
        if "akshare" in available and "hithink" not in available
        else frozenset({"hithink"})
    )


def _gate_dict(
    gate: SourceGateVerdict | None,
    *,
    required_sources: frozenset[str],
    expected_data_date: str | None = None,
) -> dict[str, Any]:
    if gate is None:
        return {
            "status": "unavailable",
            "allowed": False,
            "reason": "no source gate supplied",
            "observations": [],
        }
    observations = [
        {
            "source": item.source,
            "status": item.status,
            "checked_at": item.checked_at.isoformat()
            if isinstance(item.checked_at, datetime)
            else None,
            "last_success_at": (
                item.last_success_at.isoformat()
                if isinstance(item.last_success_at, datetime)
                else None
            ),
            "provider": item.provider,
            "requested_adjust": item.requested_adjust,
            "effective_adjust": item.effective_adjust,
            "error": item.error_message,
            "data_date": item.data_date,
        }
        for item in gate.observations
    ]
    return {
        "status": gate.status,
        "allowed": _gate_allowed(
            gate,
            required_sources=required_sources,
            expected_data_date=expected_data_date,
        ),
        "reason": gate.reason,
        "observations": observations,
    }


def _indicators(row: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key in INDICATOR_KEYS:
        value = row.get(key)
        if isinstance(value, bool) or value is None:
            result[key] = value
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            result[key] = None
        else:
            result[key] = round(number, 6) if math.isfinite(number) else None
    return result


def _candidate(
    row: Mapping[str, Any],
    *,
    daily_gate: SourceGateVerdict | None,
    intraday_gate: SourceGateVerdict | None,
    signal_stage: str,
    setup: str | None,
    base_classification: str,
    base_strength: str,
    reason_codes: tuple[str, ...],
    priority: int,
) -> SignalCandidate:
    trade_date = (
        row.get("trade_date") if isinstance(row.get("trade_date"), str) else None
    )
    daily_status = _gate_dict(
        daily_gate,
        required_sources=_daily_required_sources(daily_gate, row),
        expected_data_date=trade_date,
    )
    intraday_status = _gate_dict(
        intraday_gate,
        required_sources=frozenset({"tencent", "akshare"}),
        expected_data_date=trade_date,
    )
    classification = base_classification
    action_strength = base_strength
    reasons = list(reason_codes)
    if base_classification == "today_actionable":
        if not _gate_allowed(
            daily_gate,
            required_sources=_daily_required_sources(daily_gate, row),
            expected_data_date=trade_date,
        ):
            classification = "reject"
            action_strength = "delete"
            reasons.append("daily_source_blocked")
        elif not _gate_allowed(
            intraday_gate,
            required_sources=frozenset({"tencent", "akshare"}),
            expected_data_date=trade_date,
        ):
            classification = "tomorrow_confirm"
            action_strength = "small_watch"
            reasons.append("intraday_confirmation_missing")
    levels = compute_risk_levels(row, setup=setup)
    if base_classification == "today_actionable" and any(
        levels[field] is None for field in ("entry_band", "pressure", "invalidation")
    ):
        classification = "reject"
        action_strength = "delete"
        reasons.append("risk_levels_incomplete")
    elif base_classification == "today_actionable":
        entry_band = levels["entry_band"]
        invalidation = levels["invalidation"]
        pressure = levels["pressure"]
        if not (invalidation < entry_band["low"] < entry_band["high"] < pressure):
            classification = "reject"
            action_strength = "delete"
            reasons.append("risk_levels_invalid")
    executable = classification == "today_actionable"
    entry_band = levels["entry_band"] if executable else None
    t1_plan = (
        levels["t1_plan"]
        if executable
        else {
            "buy_day": "none",
            "sell_earliest": "not_applicable",
            "note": "non-executable classification; wait for required confirmation",
        }
    )
    return SignalCandidate(
        code=str(row.get("code") or ""),
        name=str(row.get("name") or ""),
        signal_stage=signal_stage,
        action_strength=action_strength,
        classification=classification,
        entry_band=entry_band,
        no_chase=levels["no_chase"],
        pressure=levels["pressure"],
        invalidation=levels["invalidation"],
        t1_plan=t1_plan,
        market_regime=str(row.get("market_regime", "unavailable")),
        sector_stage=str(row.get("sector_stage", "unavailable")),
        indicators=_indicators(row),
        source_status={"daily": daily_status, "intraday": intraday_status},
        reason_codes=tuple(dict.fromkeys(reasons)),
        _priority=priority,
    )


def scan_symbol(
    row: Mapping[str, Any],
    *,
    daily_gate: SourceGateVerdict | None,
    intraday_gate: SourceGateVerdict | None,
) -> SignalCandidate:
    """Evaluate one feature row in deterministic, priority-ordered rule order."""

    trade_date = (
        row.get("trade_date") if isinstance(row.get("trade_date"), str) else None
    )
    try:
        parsed_trade_date = (
            date.fromisoformat(trade_date) if trade_date is not None else None
        )
    except ValueError:
        parsed_trade_date = None
    if parsed_trade_date is None or parsed_trade_date.isoformat() != trade_date:
        return _candidate(
            row,
            daily_gate=daily_gate,
            intraday_gate=intraday_gate,
            signal_stage="unavailable",
            setup=None,
            base_classification="reject",
            base_strength="delete",
            reason_codes=("invalid_trade_date",),
            priority=0,
        )
    if not _gate_allowed(
        daily_gate,
        required_sources=_daily_required_sources(daily_gate, row),
        expected_data_date=trade_date,
    ):
        return _candidate(
            row,
            daily_gate=daily_gate,
            intraday_gate=intraday_gate,
            signal_stage="unavailable",
            setup=None,
            base_classification="reject",
            base_strength="delete",
            reason_codes=("daily_source_blocked",),
            priority=0,
        )
    code = row.get("code")
    if not isinstance(code, str) or SYMBOL_PATTERN.fullmatch(code) is None:
        return _candidate(
            row,
            daily_gate=daily_gate,
            intraday_gate=intraday_gate,
            signal_stage="unavailable",
            setup=None,
            base_classification="reject",
            base_strength="delete",
            reason_codes=("invalid_symbol",),
            priority=0,
        )
    missing = [
        key
        for key in REQUIRED_KEYS
        if _number(row, key) is None and key not in {"market_regime", "sector_stage"}
    ]
    missing.extend(key for key in ("market_regime", "sector_stage") if not row.get(key))
    if missing:
        return _candidate(
            row,
            daily_gate=daily_gate,
            intraday_gate=intraday_gate,
            signal_stage="unavailable",
            setup=None,
            base_classification="reject",
            base_strength="delete",
            reason_codes=("missing_indicators",),
            priority=0,
        )
    if any(isinstance(row.get(key), bool) for key in INDICATOR_KEYS):
        return _candidate(
            row,
            daily_gate=daily_gate,
            intraday_gate=intraday_gate,
            signal_stage="unavailable",
            setup=None,
            base_classification="reject",
            base_strength="delete",
            reason_codes=("invalid_indicator_types",),
            priority=0,
        )

    close = _number(row, "close")
    ma5 = _number(row, "ma5")
    ma20 = _number(row, "ma20")
    invalid_prices = [
        key
        for key, value in (("close", close), ("ma5", ma5), ("ma20", ma20))
        if (value or 0) <= 0
    ]
    low_value = _number(row, "low")
    if low_value is not None and close is not None and low_value > close:
        invalid_prices.append("low_above_close")
    if invalid_prices:
        return _candidate(
            row,
            daily_gate=daily_gate,
            intraday_gate=intraday_gate,
            signal_stage="unavailable",
            setup=None,
            base_classification="reject",
            base_strength="delete",
            reason_codes=("invalid_prices",),
            priority=0,
        )

    market = row["market_regime"]
    sector = row["sector_stage"]
    if market not in MARKET_STATES or sector not in SECTOR_STAGES:
        return _candidate(
            row,
            daily_gate=daily_gate,
            intraday_gate=intraday_gate,
            signal_stage="unavailable",
            setup=None,
            base_classification="reject",
            base_strength="delete",
            reason_codes=("invalid_state",),
            priority=0,
        )
    technology_flag = row.get("technology_holding", False)
    if not isinstance(technology_flag, bool):
        return _candidate(
            row,
            daily_gate=daily_gate,
            intraday_gate=intraday_gate,
            signal_stage="unavailable",
            setup=None,
            base_classification="reject",
            base_strength="delete",
            reason_codes=("invalid_flags",),
            priority=0,
        )
    rsi14 = _number(row, "rsi14")
    distance_ma20 = _number(row, "distance_ma20_pct")
    distance_ma5 = _number(row, "distance_ma5_pct")
    low_value = _number(row, "low")
    low_20 = _number(row, "low_20")
    high_20 = _number(row, "high_20")
    invalid_ranges = (
        (low_value is not None and low_value <= 0)
        or (rsi14 is not None and not 0 <= rsi14 <= 100)
        or (low_20 is not None and low_20 <= 0)
        or (high_20 is not None and high_20 <= 0)
        or (low_20 is not None and high_20 is not None and low_20 > high_20)
        or (close is not None and high_20 is not None and close > high_20)
        or (close is not None and low_20 is not None and close < low_20)
    )
    if invalid_ranges:
        return _candidate(
            row,
            daily_gate=daily_gate,
            intraday_gate=intraday_gate,
            signal_stage="unavailable",
            setup=None,
            base_classification="reject",
            base_strength="delete",
            reason_codes=("invalid_indicator_ranges",),
            priority=0,
        )
    distance_conflict = (
        distance_ma20 is not None
        and close is not None
        and ma20 is not None
        and not math.isclose(distance_ma20, (close / ma20 - 1) * 100, abs_tol=0.05)
    ) or (
        distance_ma5 is not None
        and close is not None
        and ma5 is not None
        and not math.isclose(distance_ma5, (close / ma5 - 1) * 100, abs_tol=0.05)
    )
    if distance_conflict:
        return _candidate(
            row,
            daily_gate=daily_gate,
            intraday_gate=intraday_gate,
            signal_stage="unavailable",
            setup=None,
            base_classification="reject",
            base_strength="delete",
            reason_codes=("indicator_conflict",),
            priority=0,
        )
    if sector == "acceleration_climax":
        return _candidate(
            row,
            daily_gate=daily_gate,
            intraday_gate=intraday_gate,
            signal_stage="acceleration_climax",
            setup=None,
            base_classification="reject",
            base_strength="delete",
            reason_codes=("sector_overheated",),
            priority=10,
        )

    if (distance_ma20 is not None and distance_ma20 >= 8) or (
        rsi14 is not None and rsi14 >= 80
    ):
        # 2026-11-05 口径修正（老大拍板）：个股超延展（板块非过热）不再一票
        # 否决。报告层升为 watch_only 小仓试错候选；v2 链里评估全过的超延展
        # 行降级为 chase probe（starter 1/3 风险 + 紧止损）。板块级过热
        # （sector == "acceleration_climax"）已在上方硬拦截。
        return _candidate(
            row,
            daily_gate=daily_gate,
            intraday_gate=intraday_gate,
            signal_stage="acceleration_climax",
            setup=None,
            base_classification="watch_only",
            base_strength="small_watch",
            reason_codes=("overextended", "chase_probe_allowed"),
            priority=90,
        )

    technology = technology_flag
    rsi6 = _number(row, "rsi6")
    if (
        technology
        and market in {"weak", "range"}
        and close is not None
        and ma5 is not None
        and ma20 is not None
        and rsi6 is not None
    ):
        if close > ma5 and rsi6 >= 50 and close <= ma20 * 1.05:
            return _candidate(
                row,
                daily_gate=daily_gate,
                intraday_gate=intraday_gate,
                signal_stage="repair_watch",
                setup="tech_repair",
                base_classification="watch_only",
                base_strength="hold_manage",
                reason_codes=("technology_repair_observation",),
                priority=55,
            )

    if sector == "retreat":
        return _candidate(
            row,
            daily_gate=daily_gate,
            intraday_gate=intraday_gate,
            signal_stage="retreat",
            setup=None,
            base_classification="reject",
            base_strength="delete",
            reason_codes=("retreat",),
            priority=10,
        )

    if sector == "pre_launch":
        # 2026-11-05 口径修正：pre_launch 从 watch_only 升为 tomorrow_confirm
        # 小仓候选 —— 仍不是 today_actionable，今日执行仍要过盘中 source gate。
        return _candidate(
            row,
            daily_gate=daily_gate,
            intraday_gate=intraday_gate,
            signal_stage="pre_launch",
            setup="sector_prelaunch",
            base_classification="tomorrow_confirm",
            base_strength="small_watch",
            reason_codes=("sector_prelaunch", "prelaunch_probe_candidate"),
            priority=60,
        )

    prior_high = _number(row, "prior_high_20")
    if (
        market == "trend"
        and sector == "right_side_confirmed"
        and close is not None
        and prior_high is not None
        and close > prior_high
        and (distance_ma20 or 0) < 8
    ):
        return _candidate(
            row,
            daily_gate=daily_gate,
            intraday_gate=intraday_gate,
            signal_stage="right_side_confirmed",
            setup="trend_breakout",
            base_classification="today_actionable",
            base_strength="actionable",
            reason_codes=("trend_breakout",),
            priority=80,
        )

    low = _number(row, "low")
    if (
        market == "trend"
        and sector == "right_side_confirmed"
        and close is not None
        and ma20 is not None
        and low is not None
    ):
        if low <= ma20 * 1.01 and close >= ma20 and close <= ma20 * 1.03:
            return _candidate(
                row,
                daily_gate=daily_gate,
                intraday_gate=intraday_gate,
                signal_stage="right_side_confirmed",
                setup="trend_pullback",
                base_classification="today_actionable",
                base_strength="actionable",
                reason_codes=("trend_breakout_pullback",),
                priority=78,
            )

    if (
        market == "range"
        and sector in {"right_side_confirmed", "repair_watch"}
        and close is not None
        and ma5 is not None
        and low is not None
    ):
        if low <= ma5 * 1.015 and close >= ma5 and close <= ma5 * 1.03:
            if sector == "repair_watch":
                return _candidate(
                    row,
                    daily_gate=daily_gate,
                    intraday_gate=intraday_gate,
                    signal_stage="repair_watch",
                    setup="range_pullback",
                    base_classification="tomorrow_confirm",
                    base_strength="small_watch",
                    reason_codes=("range_ma5_pullback", "sector_repair_watch_starter"),
                    priority=62,
                )
            return _candidate(
                row,
                daily_gate=daily_gate,
                intraday_gate=intraday_gate,
                signal_stage="right_side_confirmed",
                setup="range_pullback",
                base_classification="today_actionable",
                base_strength="actionable",
                reason_codes=("range_ma5_pullback",),
                priority=75,
            )

    return _candidate(
        row,
        daily_gate=daily_gate,
        intraday_gate=intraday_gate,
        signal_stage="retreat" if sector == "retreat" else "unclassified",
        setup=None,
        base_classification="reject",
        base_strength="delete",
        reason_codes=("retreat" if sector == "retreat" else "no_rule_match",),
        priority=10,
    )


def scan_records(
    rows: Iterable[Mapping[str, Any]],
    *,
    daily_gate: SourceGateVerdict | None,
    intraday_gate: SourceGateVerdict | None,
    max_candidates: int = 5,
    max_actionable: int = 2,
) -> dict[str, Any]:
    for name, value in (
        ("max_candidates", max_candidates),
        ("max_actionable", max_actionable),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{name} must be a non-negative integer")
    candidates = []
    seen_codes: set[str] = set()
    for row in rows:
        code = row.get("code")
        if isinstance(code, str) and code in seen_codes:
            raise ValueError(f"duplicate signal symbol: {code}")
        if isinstance(code, str):
            seen_codes.add(code)
        row_daily_gate = row.get("daily_gate", daily_gate)
        row_intraday_gate = row.get("intraday_gate", intraday_gate)
        candidates.append(
            scan_symbol(
                row,
                daily_gate=row_daily_gate
                if isinstance(row_daily_gate, SourceGateVerdict)
                else None,
                intraday_gate=row_intraday_gate
                if isinstance(row_intraday_gate, SourceGateVerdict)
                else None,
            )
        )
    classification_rank = {
        "today_actionable": 3,
        "tomorrow_confirm": 2,
        "watch_only": 1,
        "reject": 0,
    }
    candidates.sort(
        key=lambda item: (
            -classification_rank.get(item.classification, 0),
            -item._priority,
            item.code,
            item.name,
        )
    )
    selected = candidates[: max(0, min(max_candidates, 5))]
    actionable_seen = 0
    output: list[SignalCandidate] = []
    for candidate in selected:
        if candidate.classification == "today_actionable":
            if actionable_seen >= max(0, min(max_actionable, 2)):
                candidate = replace(
                    candidate,
                    classification="tomorrow_confirm",
                    action_strength="small_watch",
                    entry_band=None,
                    t1_plan={
                        "buy_day": "none",
                        "sell_earliest": "not_applicable",
                        "note": "non-executable classification; wait for required confirmation",
                    },
                    reason_codes=tuple(
                        dict.fromkeys((*candidate.reason_codes, "actionable_cap"))
                    ),
                )
            else:
                actionable_seen += 1
        output.append(candidate)
    return {
        "candidate_count": len(output),
        "actionable_count": sum(
            item.classification == "today_actionable" for item in output
        ),
        "blocked_count": sum(
            any(
                code in {"daily_source_blocked", "intraday_confirmation_missing"}
                for code in item.reason_codes
            )
            for item in output
        ),
        "candidates": [item.to_dict() for item in output],
    }
