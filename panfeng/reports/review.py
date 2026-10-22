"""Pure trading-day review evaluation for persisted signal reports."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, time
import math
from typing import Any

from panfeng.reports.signal_candidate import NON_ACTIONABLE_SIGNAL_CLASSIFICATIONS
from panfeng.data.facts import ASSET_TYPES

REVIEW_RESULTS = frozenset(
    {
        "confirmed",
        "missed",
        "not_missed",
        "false_positive",
        "pending",
        "ambiguous",
        "review_blocked",
    }
)
REVIEW_REASON_CODES = frozenset(
    {
        "review_pending_window",
        "review_missing_report_artifact",
        "review_missing_signal_artifact",
        "review_missing_realized_bar",
        "review_missing_probe_artifact",
        "review_schema_mismatch",
        "review_source_blocked",
        "review_gap_above_entry",
        "review_touched_entry",
        "review_never_reached_entry",
        "review_hit_pressure",
        "review_broke_invalidation",
        "review_closed_above_entry",
        "review_closed_below_entry",
        "review_no_follow_through",
        "review_ranked_below_final_actions",
        "review_actionable_cap",
        "review_intraday_confirmation_missing",
        "review_ohlc_path_ambiguous",
        "review_non_actionable_by_design",
    }
)
# 词表单点化（P0-3 批次②）：非行动分类集合由 reports.signal_candidate 统一定义。
NON_ACTIONABLE_CLASSIFICATIONS = NON_ACTIONABLE_SIGNAL_CLASSIFICATIONS
SOURCE_BLOCKING_CODES = frozenset(
    {"daily_source_blocked", "intraday_confirmation_missing"}
)
# P0-2: was a literal copy of data.facts.ASSET_TYPES.
FIXED_WATCHLIST_ASSET_TYPES = frozenset(ASSET_TYPES)


def build_signal_review(
    report: Mapping[str, Any],
    *,
    review_id: str,
    review_date: date,
    generated_at: datetime,
    evaluation_horizon_trading_days: int,
    trading_dates: Sequence[date],
    realized_bars: Mapping[str, Sequence[Mapping[str, Any]]],
    probes: Sequence[Any] = (),
) -> dict[str, Any]:
    """Evaluate persisted signal candidates on a real trading-day window."""
    report_map = _mapping(report, field="report")
    report_id = _string(report_map.get("report_id"), field="report report_id")
    signal_trade_date = _date_value(
        report_map.get("trade_date"), field="report trade_date"
    )
    review_date_value = _plain_date(review_date, field="review_date")
    generated_at_value = _aware_datetime(generated_at, field="generated_at")
    review_id_value = _string(review_id, field="review_id")
    horizon = _positive_int(
        evaluation_horizon_trading_days, field="evaluation_horizon_trading_days"
    )
    calendar = _trading_calendar(trading_dates)
    if signal_trade_date not in calendar:
        raise ValueError("trading_dates must contain the signal trade date")
    if review_date_value < signal_trade_date:
        raise ValueError("review_date must not be before the signal trade date")

    opportunity_pool = _mapping(
        report_map.get("opportunity_pool"), field="report opportunity_pool"
    )
    candidates = _mapping_sequence(
        opportunity_pool.get("candidates"), field="report opportunity_pool candidates"
    )
    final_actions = _mapping_sequence(
        report_map.get("final_actions"), field="report final_actions"
    )
    fixed_watchlist_asset_types = build_fixed_watchlist_asset_type_index(report_map)
    final_codes = {
        _string(action.get("code"), field="final_action code")
        for action in final_actions
        if isinstance(action.get("code"), str) and action.get("executable") is True
    }

    window_dates, window_start, window_end = _window_dates(
        calendar,
        signal_trade_date=signal_trade_date,
        evaluation_horizon_trading_days=horizon,
    )
    probe_index, probe_status, probe_problems = _index_probes(probes)

    reviewed_signals = [
        _review_candidate(
            candidate,
            index=index,
            final_codes=final_codes,
            signal_trade_date=signal_trade_date,
            review_date=review_date_value,
            window_dates=window_dates,
            window_start=window_start,
            window_end=window_end,
            realized_bars=realized_bars,
            probe_index=probe_index,
            probe_problems=probe_problems,
            fixed_watchlist_asset_types=fixed_watchlist_asset_types,
        )
        for index, candidate in enumerate(candidates)
    ]
    summary = _summary(reviewed_signals)
    return {
        "schema_version": 1,
        "report_type": "signal_review",
        "research_only": True,
        "review_id": review_id_value,
        "report_id": report_id,
        "signal_trade_date": signal_trade_date.isoformat(),
        "review_date": review_date_value.isoformat(),
        "evaluation_horizon_trading_days": horizon,
        "generated_at": generated_at_value.isoformat(),
        "source_status": {
            "report": {"status": "available", "reason": "ok"},
            "probe": {
                "status": "available" if probe_status["usable"] else "unavailable",
                "reason": probe_status["reason"],
            },
        },
        "window_start": window_start.isoformat() if window_start is not None else None,
        "window_end": window_end.isoformat() if window_end is not None else None,
        "reviewed_signals": reviewed_signals,
        "missed_signals": [
            row["code"] for row in reviewed_signals if row["review_result"] == "missed"
        ],
        "false_positives": [
            row["code"]
            for row in reviewed_signals
            if row["review_result"] == "false_positive"
        ],
        "ambiguous": [
            row["code"]
            for row in reviewed_signals
            if row["review_result"] == "ambiguous"
        ],
        "pending": [
            row["code"] for row in reviewed_signals if row["review_result"] == "pending"
        ],
        "summary": summary,
    }


def _review_candidate(
    candidate: Mapping[str, Any],
    *,
    index: int,
    final_codes: set[str],
    signal_trade_date: date,
    review_date: date,
    window_dates: tuple[date, ...],
    window_start: date | None,
    window_end: date | None,
    realized_bars: Mapping[str, Sequence[Mapping[str, Any]]],
    probe_index: Mapping[tuple[str, date], list[dict[str, Any]]],
    probe_problems: Mapping[tuple[str, date], str],
    fixed_watchlist_asset_types: Mapping[str, str],
) -> dict[str, Any]:
    candidate_map = _mapping(candidate, field=f"candidate[{index}]")
    code = _string(candidate_map.get("code"), field=f"candidate[{index}] code")
    name = _string(candidate_map.get("name"), field=f"candidate[{index}] name")
    classification = _string(
        candidate_map.get("classification"), field=f"candidate[{index}] classification"
    )
    signal_reason_codes = _validated_reason_list(
        candidate_map.get("reason_codes", ()),
        field=f"candidate[{index}] reason_codes",
        allowed_codes=None,
    )
    was_final_action = code in final_codes
    counterfactual_only = classification in NON_ACTIONABLE_CLASSIFICATIONS
    review_reason_codes = _selection_reason_codes(
        classification=classification,
        signal_reason_codes=signal_reason_codes,
        was_final_action=was_final_action,
    )
    evidence_refs = [f"#/opportunity_pool/candidates/{index}"]

    window_complete = (
        window_start is not None
        and window_end is not None
        and len(window_dates) > 0
        and review_date >= window_end
    )
    evaluation_window = {
        "start_date": window_start.isoformat() if window_start is not None else None,
        "target_end_date": window_end.isoformat() if window_end is not None else None,
        "observed_through_date": window_end.isoformat()
        if window_complete and window_end is not None
        else None,
        "complete": window_complete,
    }

    if not window_complete:
        review_reason_codes.append("review_pending_window")
        return _review_row(
            code=code,
            name=name,
            classification=classification,
            was_final_action=was_final_action,
            result="pending",
            counterfactual_only=counterfactual_only,
            evaluation_window=evaluation_window,
            outcome_date=None,
            outcome_close=None,
            pressure=_optional_number(
                candidate_map.get("pressure"), field=f"candidate[{index}] pressure"
            ),
            invalidation=_optional_number(
                candidate_map.get("invalidation"),
                field=f"candidate[{index}] invalidation",
            ),
            signal_reason_codes=signal_reason_codes,
            review_reason_codes=review_reason_codes,
            evidence_refs=evidence_refs,
        )

    pressure = _optional_number(
        candidate_map.get("pressure"), field=f"candidate[{index}] pressure"
    )
    invalidation = _optional_number(
        candidate_map.get("invalidation"), field=f"candidate[{index}] invalidation"
    )
    entry_band = _entry_band(
        candidate_map.get("entry_band"), field=f"candidate[{index}] entry_band"
    )
    if (
        pressure is None
        or invalidation is None
        or pressure <= 0
        or invalidation <= 0
        or pressure <= invalidation
    ):
        review_reason_codes.append("review_missing_signal_artifact")
        return _review_row(
            code=code,
            name=name,
            classification=classification,
            was_final_action=was_final_action,
            result="review_blocked",
            counterfactual_only=counterfactual_only,
            evaluation_window=evaluation_window,
            outcome_date=None,
            outcome_close=None,
            pressure=pressure,
            invalidation=invalidation,
            signal_reason_codes=signal_reason_codes,
            review_reason_codes=review_reason_codes,
            evidence_refs=evidence_refs,
        )

    bars_by_date, bars_issue = _bars_by_date(
        code,
        candidate=candidate_map,
        bars=realized_bars.get(code, ()),
        fixed_watchlist_asset_types=fixed_watchlist_asset_types,
    )
    if bars_by_date is None:
        review_reason_codes.append(bars_issue or "review_missing_realized_bar")
        result = (
            "pending"
            if bars_issue == "review_missing_realized_bar"
            else "review_blocked"
        )
        return _review_row(
            code=code,
            name=name,
            classification=classification,
            was_final_action=was_final_action,
            result=result,
            counterfactual_only=counterfactual_only,
            evaluation_window=evaluation_window,
            outcome_date=None,
            outcome_close=None,
            pressure=pressure,
            invalidation=invalidation,
            signal_reason_codes=signal_reason_codes,
            review_reason_codes=review_reason_codes,
            evidence_refs=evidence_refs,
        )

    window_bars = {
        current_date: bar
        for current_date, bar in bars_by_date.items()
        if current_date in window_dates
    }
    entry_context = _entry_context(
        entry_band=entry_band, window_dates=window_dates, bars_by_date=window_bars
    )
    review_reason_codes.extend(entry_context["pre_result_codes"])

    for current_date in window_dates:
        if current_date not in bars_by_date:
            review_reason_codes.append("review_missing_realized_bar")
            return _review_row(
                code=code,
                name=name,
                classification=classification,
                was_final_action=was_final_action,
                result="review_blocked",
                counterfactual_only=counterfactual_only,
                evaluation_window=evaluation_window,
                outcome_date=None,
                outcome_close=None,
                pressure=pressure,
                invalidation=invalidation,
                signal_reason_codes=signal_reason_codes,
                review_reason_codes=review_reason_codes,
                evidence_refs=evidence_refs,
            )
        bar = bars_by_date[current_date]
        evidence_refs.append(f"bar:{code}:{current_date.isoformat()}")
        if bar["high"] >= pressure and bar["low"] <= invalidation:
            order = _probe_order(code, current_date, probe_index)
            if order == "pressure_first":
                result = "confirmed" if was_final_action else "missed"
                review_reason_codes.append("review_hit_pressure")
                review_reason_codes.extend(entry_context["post_result_codes"])
                return _review_row(
                    code=code,
                    name=name,
                    classification=classification,
                    was_final_action=was_final_action,
                    result=result,
                    counterfactual_only=counterfactual_only,
                    evaluation_window=evaluation_window,
                    outcome_date=current_date.isoformat(),
                    outcome_close=bar["close"],
                    pressure=pressure,
                    invalidation=invalidation,
                    signal_reason_codes=signal_reason_codes,
                    review_reason_codes=review_reason_codes,
                    evidence_refs=[
                        *evidence_refs,
                        f"probe:{code}:{current_date.isoformat()}",
                    ],
                )
            if order == "invalidation_first":
                result = "false_positive" if was_final_action else "not_missed"
                review_reason_codes.append("review_broke_invalidation")
                review_reason_codes.extend(entry_context["post_result_codes"])
                return _review_row(
                    code=code,
                    name=name,
                    classification=classification,
                    was_final_action=was_final_action,
                    result=result,
                    counterfactual_only=counterfactual_only,
                    evaluation_window=evaluation_window,
                    outcome_date=current_date.isoformat(),
                    outcome_close=bar["close"],
                    pressure=pressure,
                    invalidation=invalidation,
                    signal_reason_codes=signal_reason_codes,
                    review_reason_codes=review_reason_codes,
                    evidence_refs=[
                        *evidence_refs,
                        f"probe:{code}:{current_date.isoformat()}",
                    ],
                )
            review_reason_codes.extend(
                _probe_reason_codes(code, current_date, probe_index, probe_problems)
            )
            review_reason_codes.append("review_ohlc_path_ambiguous")
            review_reason_codes.extend(entry_context["post_result_codes"])
            return _review_row(
                code=code,
                name=name,
                classification=classification,
                was_final_action=was_final_action,
                result="ambiguous",
                counterfactual_only=counterfactual_only,
                evaluation_window=evaluation_window,
                outcome_date=None,
                outcome_close=None,
                pressure=pressure,
                invalidation=invalidation,
                signal_reason_codes=signal_reason_codes,
                review_reason_codes=review_reason_codes,
                evidence_refs=evidence_refs,
            )
        if bar["high"] >= pressure:
            result = "confirmed" if was_final_action else "missed"
            review_reason_codes.append("review_hit_pressure")
            review_reason_codes.extend(entry_context["post_result_codes"])
            return _review_row(
                code=code,
                name=name,
                classification=classification,
                was_final_action=was_final_action,
                result=result,
                counterfactual_only=counterfactual_only,
                evaluation_window=evaluation_window,
                outcome_date=current_date.isoformat(),
                outcome_close=bar["close"],
                pressure=pressure,
                invalidation=invalidation,
                signal_reason_codes=signal_reason_codes,
                review_reason_codes=review_reason_codes,
                evidence_refs=evidence_refs,
            )
        if bar["low"] <= invalidation:
            result = "false_positive" if was_final_action else "not_missed"
            review_reason_codes.append("review_broke_invalidation")
            review_reason_codes.extend(entry_context["post_result_codes"])
            return _review_row(
                code=code,
                name=name,
                classification=classification,
                was_final_action=was_final_action,
                result=result,
                counterfactual_only=counterfactual_only,
                evaluation_window=evaluation_window,
                outcome_date=current_date.isoformat(),
                outcome_close=bar["close"],
                pressure=pressure,
                invalidation=invalidation,
                signal_reason_codes=signal_reason_codes,
                review_reason_codes=review_reason_codes,
                evidence_refs=evidence_refs,
            )

    review_reason_codes.extend(entry_context["missing_result_codes"])
    review_reason_codes.append("review_no_follow_through")
    review_reason_codes.extend(entry_context["post_result_codes"])
    last_date = window_dates[-1]
    last_bar = bars_by_date[last_date]
    return _review_row(
        code=code,
        name=name,
        classification=classification,
        was_final_action=was_final_action,
        result="false_positive" if was_final_action else "not_missed",
        counterfactual_only=counterfactual_only,
        evaluation_window=evaluation_window,
        outcome_date=last_date.isoformat(),
        outcome_close=last_bar["close"],
        pressure=pressure,
        invalidation=invalidation,
        signal_reason_codes=signal_reason_codes,
        review_reason_codes=review_reason_codes,
        evidence_refs=evidence_refs,
    )


def _review_row(
    *,
    code: str,
    name: str,
    classification: str,
    was_final_action: bool,
    result: str,
    counterfactual_only: bool,
    evaluation_window: Mapping[str, Any],
    outcome_date: str | None,
    outcome_close: float | None,
    pressure: float | None,
    invalidation: float | None,
    signal_reason_codes: list[str],
    review_reason_codes: list[str],
    evidence_refs: Sequence[str],
) -> dict[str, Any]:
    if result not in REVIEW_RESULTS:
        raise ValueError("unsupported review result")
    normalized_review_reason_codes = _validated_reason_list(
        review_reason_codes,
        field="review_reason_codes",
        allowed_codes=REVIEW_REASON_CODES,
    )
    return {
        "code": code,
        "name": name,
        "signal_classification": classification,
        "was_final_action": was_final_action,
        "review_result": result,
        "verdict": result,
        "counterfactual_only": counterfactual_only,
        "evaluation_window": dict(evaluation_window),
        "outcome_date": outcome_date,
        "outcome_close": outcome_close,
        "pressure": pressure,
        "invalidation": invalidation,
        "signal_reason_codes": list(signal_reason_codes),
        "review_reason_codes": normalized_review_reason_codes,
        "evidence_refs": list(
            dict.fromkeys(_string(item, field="evidence_ref") for item in evidence_refs)
        ),
        "note": None,
    }


def _selection_reason_codes(
    *,
    classification: str,
    signal_reason_codes: list[str],
    was_final_action: bool,
) -> list[str]:
    codes: list[str] = []
    if not was_final_action:
        if classification == "today_actionable":
            if "actionable_cap" in signal_reason_codes:
                codes.append("review_actionable_cap")
            else:
                codes.append("review_ranked_below_final_actions")
        else:
            codes.append("review_non_actionable_by_design")
    if "actionable_cap" in signal_reason_codes and "review_actionable_cap" not in codes:
        codes.append("review_actionable_cap")
    if "intraday_confirmation_missing" in signal_reason_codes:
        codes.append("review_intraday_confirmation_missing")
    if any(code in SOURCE_BLOCKING_CODES for code in signal_reason_codes):
        codes.append("review_source_blocked")
    return list(dict.fromkeys(codes))


def _entry_context(
    *,
    entry_band: tuple[float, float] | None,
    window_dates: Sequence[date],
    bars_by_date: Mapping[date, Mapping[str, Any]],
) -> dict[str, list[str]]:
    if entry_band is None or len(window_dates) == 0:
        return {
            "pre_result_codes": [],
            "missing_result_codes": [],
            "post_result_codes": [],
        }
    entry_low, entry_high = entry_band
    ordered_dates = sorted(bars_by_date)
    first_bar = bars_by_date[ordered_dates[0]]
    pre_result_codes: list[str] = []
    missing_result_codes: list[str] = []
    post_result_codes: list[str] = []

    if first_bar["open"] > entry_high and first_bar["low"] > entry_high:
        pre_result_codes.append("review_gap_above_entry")

    touched = any(
        bar["high"] >= entry_low and bar["low"] <= entry_high
        for bar in bars_by_date.values()
    )
    if touched:
        pre_result_codes.append("review_touched_entry")
    else:
        missing_result_codes.append("review_never_reached_entry")

    last_bar = bars_by_date[ordered_dates[-1]]
    if last_bar["close"] > entry_high:
        post_result_codes.append("review_closed_above_entry")
    elif last_bar["close"] < entry_low:
        post_result_codes.append("review_closed_below_entry")
    return {
        "pre_result_codes": list(dict.fromkeys(pre_result_codes)),
        "missing_result_codes": list(dict.fromkeys(missing_result_codes)),
        "post_result_codes": list(dict.fromkeys(post_result_codes)),
    }


def _bars_by_date(
    code: str,
    *,
    candidate: Mapping[str, Any],
    bars: Sequence[Mapping[str, Any]] | Any,
    fixed_watchlist_asset_types: Mapping[str, str],
) -> tuple[dict[date, dict[str, Any]] | None, str | None]:
    if not isinstance(bars, Sequence) or isinstance(bars, (str, bytes)):
        return None, "review_missing_realized_bar"
    expected_prefix = _expected_provenance_prefix(
        code,
        candidate=candidate,
        fixed_watchlist_asset_types=fixed_watchlist_asset_types,
    )
    normalized: dict[date, dict[str, Any]] = {}
    for index, item in enumerate(bars):
        bar = _mapping(item, field=f"realized_bars[{code}][{index}]")
        trade_date = _date_value(
            bar.get("trade_date"), field=f"realized_bars[{code}][{index}] trade_date"
        )
        if trade_date in normalized:
            return None, "review_missing_realized_bar"
        open_price = _positive_number(
            bar.get("open"), field=f"realized_bars[{code}][{index}] open"
        )
        high = _positive_number(
            bar.get("high"), field=f"realized_bars[{code}][{index}] high"
        )
        low = _positive_number(
            bar.get("low"), field=f"realized_bars[{code}][{index}] low"
        )
        close = _positive_number(
            bar.get("close"), field=f"realized_bars[{code}][{index}] close"
        )
        source = _string(
            bar.get("source"), field=f"realized_bars[{code}][{index}] source"
        )
        adjust = _string(
            bar.get("adjust"), field=f"realized_bars[{code}][{index}] adjust"
        )
        if source != "hithink" or not adjust:
            return None, "review_missing_realized_bar"
        provenance = bar.get("provenance")
        if not _bar_provenance_matches(
            provenance, expected_trade_date=trade_date, expected_prefix=expected_prefix
        ):
            return None, "review_missing_realized_bar"
        if low > high:
            return None, "review_missing_realized_bar"
        normalized[trade_date] = {
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
        }
    return normalized, None


def _bar_provenance_matches(
    provenance: Any, *, expected_trade_date: date, expected_prefix: str
) -> bool:
    if not isinstance(provenance, str) or not provenance.strip():
        return False
    return provenance == f"{expected_prefix}:{expected_trade_date.isoformat()}"


def build_fixed_watchlist_asset_type_index(report: Mapping[str, Any]) -> dict[str, str]:
    fixed_watchlist = _mapping_sequence(
        report.get("fixed_watchlist"),
        field="report fixed_watchlist",
    )
    result: dict[str, str] = {}
    for index, raw_row in enumerate(fixed_watchlist):
        row = _mapping(raw_row, field=f"report fixed_watchlist[{index}]")
        code = _string(row.get("code"), field=f"report fixed_watchlist[{index}] code")
        asset_type = row.get("asset_type")
        if (
            not isinstance(asset_type, str)
            or asset_type not in FIXED_WATCHLIST_ASSET_TYPES
        ):
            raise ValueError(
                "fixed_watchlist asset_type must be stock, etf, index, or sector_index"
            )
        previous = result.get(code)
        if previous is not None:
            if previous != asset_type:
                raise ValueError(f"conflicting fixed_watchlist asset_type for {code}")
            raise ValueError(f"duplicate fixed_watchlist code: {code}")
        result[code] = asset_type
    return result


def resolve_fixed_watchlist_asset_type(
    code: str,
    *,
    fixed_watchlist_asset_types: Mapping[str, str],
) -> str:
    asset_type = fixed_watchlist_asset_types.get(code)
    if asset_type is None:
        raise ValueError(f"candidate code must exist in fixed_watchlist: {code}")
    return asset_type


def _expected_provenance_prefix(
    code: str,
    *,
    candidate: Mapping[str, Any],
    fixed_watchlist_asset_types: Mapping[str, str],
) -> str:
    asset_type = resolve_fixed_watchlist_asset_type(
        code,
        fixed_watchlist_asset_types=fixed_watchlist_asset_types,
    )
    if asset_type == "etf":
        return "fund_daily_bars"
    return "daily_bars"


def _index_probes(
    probes: Sequence[Any],
) -> tuple[
    dict[tuple[str, date], list[dict[str, Any]]],
    dict[str, Any],
    dict[tuple[str, date], str],
]:
    indexed: dict[tuple[str, date], list[dict[str, Any]]] = {}
    problems: dict[tuple[str, date], str] = {}
    status = {"usable": False, "reason": "missing"}
    if not isinstance(probes, Sequence):
        return indexed, status, problems
    saw_probe = False
    saw_schema_mismatch = False
    saw_diagnostic_only = False
    for probe in probes:
        artifact_type = _artifact_value(probe, "artifact_type")
        if artifact_type != "intraday_probe":
            continue
        saw_probe = True
        schema_version = _artifact_value(probe, "schema_version")
        audit_capability = _artifact_value(probe, "audit_capability")
        content = _artifact_value(probe, "content")
        if schema_version not in {0, 1}:
            saw_schema_mismatch = True
            code_value, probe_date = _probe_identity(content)
            if code_value is not None and probe_date is not None:
                problems[(code_value, probe_date)] = "schema_mismatch"
            continue
        if schema_version == 0 or audit_capability != "complete":
            saw_diagnostic_only = True
            code_value, probe_date = _probe_identity(content)
            if code_value is not None and probe_date is not None:
                problems[(code_value, probe_date)] = "diagnostic_only"
            continue
        if not isinstance(content, Mapping):
            saw_schema_mismatch = True
            continue
        code_value = content.get("thscode")
        trade_date_value = content.get("trade_date")
        validation = content.get("validation")
        if not isinstance(code_value, str) or not isinstance(validation, Mapping):
            saw_schema_mismatch = True
            probe_code, probe_date = _probe_identity(content)
            if probe_code is not None and probe_date is not None:
                problems[(probe_code, probe_date)] = "schema_mismatch"
            continue
        if content.get("signal_ready") is not True:
            continue
        if (
            validation.get("status") != "available"
            or validation.get("allowed_for_signal") is not True
        ):
            continue
        try:
            probe_date = _compact_date_value(trade_date_value, field="probe trade_date")
        except ValueError:
            saw_schema_mismatch = True
            continue
        key = (code_value, probe_date)
        indexed.setdefault(key, []).append(dict(content))
        status = {"usable": True, "reason": "ok"}
    if not status["usable"] and saw_probe:
        if saw_schema_mismatch:
            status["reason"] = "schema_mismatch"
        elif saw_diagnostic_only:
            status["reason"] = "diagnostic_only"
    return indexed, status, problems


def _probe_reason_codes(
    code: str,
    current_date: date,
    probe_index: Mapping[tuple[str, date], list[dict[str, Any]]],
    probe_problems: Mapping[tuple[str, date], str],
) -> list[str]:
    if (code, current_date) in probe_index:
        return []
    problem = probe_problems.get((code, current_date))
    if problem == "schema_mismatch":
        return ["review_schema_mismatch"]
    if problem == "diagnostic_only":
        return []
    return ["review_missing_probe_artifact"]


def _probe_order(
    code: str,
    current_date: date,
    probe_index: Mapping[tuple[str, date], list[dict[str, Any]]],
) -> str | None:
    artifacts = probe_index.get((code, current_date), ())
    if len(artifacts) == 0:
        return None
    for content in artifacts:
        order = _canonical_probe_order(content, current_date=current_date)
        if order is not None:
            return order
    return None


def _canonical_probe_order(
    content: Mapping[str, Any], *, current_date: date
) -> str | None:
    if content.get("signal_ready") is not True:
        return None
    validation = content.get("validation")
    if not isinstance(validation, Mapping):
        return None
    if (
        validation.get("status") != "available"
        or validation.get("allowed_for_signal") is not True
    ):
        return None
    trade_date_text = content.get("trade_date")
    if not isinstance(trade_date_text, str):
        return None
    try:
        trade_date = _compact_date_value(trade_date_text, field="probe trade_date")
    except ValueError:
        return None
    if trade_date != current_date:
        return None
    sources = content.get("sources")
    if not isinstance(sources, Sequence) or isinstance(sources, (str, bytes)):
        return None
    by_source: dict[str, Mapping[str, Any]] = {}
    for source in sources:
        if not isinstance(source, Mapping):
            return None
        source_name = source.get("source")
        if not isinstance(source_name, str):
            return None
        normalized_name = source_name.strip().lower()
        if normalized_name not in {"tencent", "akshare"}:
            return None
        source_date = source.get("date")
        if not isinstance(source_date, str):
            return None
        try:
            if (
                _compact_date_value(source_date, field="probe source date")
                != current_date
            ):
                return None
        except ValueError:
            return None
        if normalized_name in by_source:
            return None
        by_source[normalized_name] = source
    if set(by_source) != {"tencent", "akshare"}:
        return None
    order = _source_order(by_source["tencent"], by_source["akshare"])
    if order is None:
        return None
    return order


def _source_order(tencent: Mapping[str, Any], akshare: Mapping[str, Any]) -> str | None:
    tencent_high = _probe_time(tencent.get("high_time"))
    tencent_low = _probe_time(tencent.get("low_time"))
    akshare_high = _probe_time(akshare.get("high_time"))
    akshare_low = _probe_time(akshare.get("low_time"))
    if None in {tencent_high, tencent_low, akshare_high, akshare_low}:
        return None
    if tencent_high is None:
        raise AssertionError("tencent_high is None")
    if tencent_low is None:
        raise AssertionError("tencent_low is None")
    if akshare_high is None:
        raise AssertionError("akshare_high is None")
    if akshare_low is None:
        raise AssertionError("akshare_low is None")
    if tencent_high != akshare_high or tencent_low != akshare_low:
        return None
    if tencent_high == tencent_low:
        return None
    return "pressure_first" if tencent_high < tencent_low else "invalidation_first"


def _summary(reviewed_signals: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    counts = {
        "total_count": 0,
        "confirmed_count": 0,
        "missed_count": 0,
        "not_missed_count": 0,
        "false_positive_count": 0,
        "pending_count": 0,
        "ambiguous_count": 0,
        "blocked_count": 0,
        "execution_error_count": 0,
    }
    for row in reviewed_signals:
        result = row.get("review_result")
        if result not in REVIEW_RESULTS:
            raise ValueError("unsupported review result")
        counts["total_count"] += 1
        if result == "confirmed":
            counts["confirmed_count"] += 1
        elif result == "missed":
            counts["missed_count"] += 1
        elif result == "not_missed":
            counts["not_missed_count"] += 1
        elif result == "false_positive":
            counts["false_positive_count"] += 1
        elif result == "pending":
            counts["pending_count"] += 1
        elif result == "ambiguous":
            counts["ambiguous_count"] += 1
        elif result == "review_blocked":
            counts["blocked_count"] += 1
        if (
            result in {"missed", "false_positive"}
            and row.get("counterfactual_only") is False
        ):
            counts["execution_error_count"] += 1
    return counts


def _window_dates(
    trading_dates: Sequence[date],
    *,
    signal_trade_date: date,
    evaluation_horizon_trading_days: int,
) -> tuple[tuple[date, ...], date | None, date | None]:
    start_index = trading_dates.index(signal_trade_date)
    future_dates = tuple(item for item in trading_dates[start_index + 1 :])
    if len(future_dates) == 0:
        return (), None, None
    window_start = future_dates[0]
    if len(future_dates) < evaluation_horizon_trading_days:
        return future_dates, window_start, None
    window_dates = future_dates[:evaluation_horizon_trading_days]
    return window_dates, window_dates[0], window_dates[-1]


def _entry_band(value: Any, *, field: str) -> tuple[float, float] | None:
    if value is None:
        return None
    mapping = _mapping(value, field=field)
    low = _positive_number(mapping.get("low"), field=f"{field} low")
    high = _positive_number(mapping.get("high"), field=f"{field} high")
    if high <= low:
        raise ValueError(f"{field} high must be greater than low")
    return low, high


def _artifact_value(artifact: Any, field: str) -> Any:
    if isinstance(artifact, Mapping):
        return artifact.get(field)
    return getattr(artifact, field, None)


def _probe_identity(content: Any) -> tuple[str | None, date | None]:
    if not isinstance(content, Mapping):
        return None, None
    code_value = content.get("thscode")
    trade_date_value = content.get("trade_date")
    if not isinstance(code_value, str):
        return None, None
    try:
        probe_date = _compact_date_value(trade_date_value, field="probe trade_date")
    except ValueError:
        return code_value, None
    return code_value, probe_date


def _validated_reason_list(
    value: Sequence[Any] | Any,
    *,
    field: str,
    allowed_codes: frozenset[str] | None,
) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        if value in (None, ()):
            return []
        raise ValueError(f"{field} must be a sequence")
    items = []
    for item in value:
        code = _string(item, field=field)
        if allowed_codes is not None and code not in allowed_codes:
            raise ValueError(f"{field} contains an unsupported reason code")
        items.append(code)
    return sorted(dict.fromkeys(items))


def _trading_calendar(values: Sequence[date] | Any) -> tuple[date, ...]:
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
        raise ValueError("trading_dates must be a sequence")
    normalized = tuple(_date_value(item, field="trading_dates") for item in values)
    if len(normalized) == 0:
        raise ValueError("trading_dates must not be empty")
    if len(set(normalized)) != len(normalized):
        raise ValueError("trading_dates must not contain duplicates")
    if any(
        left >= right for left, right in zip(normalized, normalized[1:], strict=False)
    ):
        raise ValueError("trading_dates must be strictly increasing")
    return normalized


def _mapping(value: Any, *, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be a mapping")
    return value


def _mapping_sequence(value: Any, *, field: str) -> tuple[Mapping[str, Any], ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise ValueError(f"{field} must be a sequence")
    result = []
    for item in value:
        if not isinstance(item, Mapping):
            raise ValueError(f"{field} must contain mappings")
        result.append(item)
    return tuple(result)


def _string(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _plain_date(value: Any, *, field: str) -> date:
    if isinstance(value, datetime):
        raise ValueError(f"{field} must be a date")
    if not isinstance(value, date):
        raise ValueError(f"{field} must be a date")
    return date.fromisoformat(value.isoformat())


def _date_value(value: Any, *, field: str) -> date:
    if isinstance(value, datetime):
        raise ValueError(f"{field} must be a date")
    if isinstance(value, date):
        return date.fromisoformat(value.isoformat())
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO date") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{field} must be an ISO date")
    return parsed


def _compact_date_value(value: Any, *, field: str) -> date:
    if isinstance(value, str) and len(value) == 8 and value.isdigit():
        return date(int(value[0:4]), int(value[4:6]), int(value[6:8]))
    return _date_value(value, field=field)


def _aware_datetime(value: Any, *, field: str) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError(f"{field} must be timezone-aware")
    return value


def _positive_int(value: Any, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field} must be a positive integer")
    return value


def _optional_number(value: Any, *, field: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a finite number")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a finite number") from exc
    if not math.isfinite(number):
        raise ValueError(f"{field} must be a finite number")
    return number


def _positive_number(value: Any, *, field: str) -> float:
    number = _optional_number(value, field=field)
    if number is None or number <= 0:
        raise ValueError(f"{field} must be a positive number")
    return number


def _probe_time(value: Any) -> time | None:
    if not isinstance(value, str) or len(value) != 6 or not value.isdigit():
        return None
    hour = int(value[0:2])
    minute = int(value[2:4])
    second = int(value[4:6])
    try:
        return time(hour=hour, minute=minute, second=second)
    except ValueError:
        return None


__all__ = ["build_signal_review"]
