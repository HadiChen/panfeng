from contextlib import contextmanager
from copy import deepcopy
import importlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
import threading
from types import SimpleNamespace
from typing import Any

import pytest

from panfeng.reports.render import render_review_markdown
from panfeng.reports.review import build_signal_review
from panfeng.storage.duckdb_store import DuckDBStore


UTC = timezone.utc
SIGNAL_DATE = date(2026, 8, 26)
REVIEW_DATE = date(2026, 9, 2)
PENDING_REVIEW_DATE = date(2026, 8, 27)
TRADING_DATES = [
    date(2026, 8, 26),
    date(2026, 8, 27),
    date(2026, 8, 29),
    date(2026, 9, 1),
    date(2026, 9, 2),
    date(2026, 9, 3),
]
_DEFAULT_PROVENANCE = object()


@contextmanager
def _fake_open_snapshot_store(path: Path):
    yield SimpleNamespace(path=Path(path), read_only=True)


def _candidate(
    code: str,
    *,
    classification: str,
    signal_stage: str,
    action_strength: str,
    reason_codes: list[str],
    pressure: float | None = 12.0,
    invalidation: float | None = 10.5,
    entry_band: dict[str, float] | None = None,
    no_chase: bool = False,
    market_regime: str = "trend",
    sector_stage: str = "right_side_confirmed",
    t1_plan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "code": code,
        "name": f"name-{code}",
        "signal_stage": signal_stage,
        "action_strength": action_strength,
        "classification": classification,
        "entry_band": entry_band,
        "no_chase": no_chase,
        "pressure": pressure,
        "invalidation": invalidation,
        "t1_plan": t1_plan
        or {
            "buy_day": "today" if classification == "today_actionable" else "none",
            "sell_earliest": "next_trading_day"
            if classification == "today_actionable"
            else "not_applicable",
            "note": "ok" if classification == "today_actionable" else "wait",
        },
        "market_regime": market_regime,
        "sector_stage": sector_stage,
        "indicators": {"close": 11.2, "ma20": 10.8, "ma60": 9.9},
        "source_status": {
            "daily": {
                "status": "available",
                "allowed": True,
                "reason": "ok",
                "observations": [],
            },
            "intraday": {
                "status": "available",
                "allowed": True,
                "reason": "ok",
                "observations": [],
            },
        },
        "reason_codes": list(reason_codes),
    }


def _final_action(
    candidate: dict[str, Any], *, rank: int, executable: bool = True
) -> dict[str, Any]:
    return {
        "rank": rank,
        "action_type": "actionable"
        if candidate["classification"] == "today_actionable"
        else "watch",
        "code": candidate["code"],
        "classification": candidate["classification"],
        "executable": executable,
        "summary": "ok",
        "reason_codes": list(candidate["reason_codes"]),
        "evidence_refs": [f"#/opportunity_pool/candidates/{rank - 1}"],
        "entry_band": deepcopy(candidate.get("entry_band")) if executable else None,
        "t1_plan": deepcopy(candidate.get("t1_plan")) if executable else None,
    }


def _bar(
    trade_date: date,
    *,
    open_price: float,
    high: float,
    low: float,
    close: float,
    source: str = "hithink",
    adjust: str = "none",
    provenance: object = _DEFAULT_PROVENANCE,
) -> dict[str, Any]:
    resolved_provenance = (
        f"daily_bars:{trade_date.isoformat()}"
        if provenance is _DEFAULT_PROVENANCE
        else provenance
    )
    return {
        "trade_date": trade_date.isoformat(),
        "open": open_price,
        "high": high,
        "low": low,
        "close": close,
        "source": source,
        "adjust": adjust,
        "ingested_at": f"{trade_date.isoformat()}T09:30:00+00:00",
        "provenance": resolved_provenance,
    }


def _probe(
    code: str,
    *,
    trade_date: date,
    high_time: str = "100000",
    low_time: str = "103000",
    schema_version: int = 1,
    audit_capability: str = "complete",
    signal_ready: bool = True,
    validation_status: str = "available",
    allowed_for_signal: bool = True,
) -> object:
    content = {
        "ok": True,
        "thscode": code,
        "tencent_code": "sz002185",
        "eastmoney_code": "0.002185",
        "trade_date": trade_date.strftime("%Y%m%d"),
        "validation": {
            "status": validation_status,
            "allowed_for_signal": allowed_for_signal,
            "usable_sources": 2,
        },
        "sources": [
            {
                "source": "tencent",
                "date": trade_date.strftime("%Y%m%d"),
                "quote_time": "150000",
                "period": "1",
                "points": 2,
                "last": 12.0,
                "prev_close": 10.0,
                "high": 12.5,
                "high_time": high_time,
                "low": 9.5,
                "low_time": low_time,
                "vwap": 11.0,
                "last_above_vwap": True,
                "last_vs_low_pct": 5.0,
                "windows": {
                    "15m": {
                        "available": True,
                        "points": 15,
                        "start_time": "093000",
                        "end_time": "101500",
                        "low": 9.5,
                        "high": 12.5,
                        "made_new_low": False,
                        "last_vs_window_low_pct": 5.0,
                        "last_vs_day_low_pct": 5.0,
                        "day_low": 9.5,
                        "day_high": 12.5,
                        "vwap": 11.0,
                        "last_above_window_vwap": True,
                    },
                    "30m": {
                        "available": True,
                        "points": 30,
                        "start_time": "093000",
                        "end_time": "103000",
                        "low": 9.5,
                        "high": 12.5,
                        "made_new_low": False,
                        "last_vs_window_low_pct": 5.0,
                        "last_vs_day_low_pct": 5.0,
                        "day_low": 9.5,
                        "day_high": 12.5,
                        "vwap": 11.0,
                        "last_above_window_vwap": True,
                    },
                },
            },
            {
                "source": "akshare",
                "date": trade_date.strftime("%Y%m%d"),
                "quote_time": "150000",
                "period": "1",
                "points": 2,
                "last": 12.0,
                "prev_close": 10.0,
                "high": 12.5,
                "high_time": high_time,
                "low": 9.5,
                "low_time": low_time,
                "vwap": 11.0,
                "last_above_vwap": True,
                "last_vs_low_pct": 5.0,
                "windows": {
                    "15m": {
                        "available": True,
                        "points": 15,
                        "start_time": "093000",
                        "end_time": "101500",
                        "low": 9.5,
                        "high": 12.5,
                        "made_new_low": False,
                        "last_vs_window_low_pct": 5.0,
                        "last_vs_day_low_pct": 5.0,
                        "day_low": 9.5,
                        "day_high": 12.5,
                        "vwap": 11.0,
                        "last_above_window_vwap": True,
                    },
                    "30m": {
                        "available": True,
                        "points": 30,
                        "start_time": "093000",
                        "end_time": "103000",
                        "low": 9.5,
                        "high": 12.5,
                        "made_new_low": False,
                        "last_vs_window_low_pct": 5.0,
                        "last_vs_day_low_pct": 5.0,
                        "day_low": 9.5,
                        "day_high": 12.5,
                        "vwap": 11.0,
                        "last_above_window_vwap": True,
                    },
                },
            },
        ],
        "signal_ready": True,
        "generated_at": "2026-08-27T08:00:00+00:00",
    }
    content["signal_ready"] = signal_ready
    return type(
        "Artifact",
        (),
        {
            "artifact_type": "intraday_probe",
            "schema_version": schema_version,
            "compatibility": "versioned"
            if schema_version == 1
            else "legacy_unversioned",
            "audit_capability": audit_capability,
            "sha256": "p" * 64,
            "content": content,
        },
    )()


def _report(
    candidates: list[dict[str, Any]],
    *,
    final_actions: list[dict[str, Any]] | None = None,
    trade_date: date = SIGNAL_DATE,
    fixed_watchlist: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    final_actions = final_actions if final_actions is not None else []
    fixed_watchlist_rows = (
        deepcopy(fixed_watchlist)
        if fixed_watchlist is not None
        else [
            {
                "code": str(candidate["code"]),
                "name": f"name-{candidate['code']}",
                "asset_type": "etf"
                if str(candidate["code"]).startswith(("15", "5"))
                else "stock",
                "groups": ["generated"],
                "data_date": trade_date.isoformat(),
                "source": "hithink",
                "close": 11.2,
                "signal_classification": candidate["classification"],
                "watch_status": "watch",
                "reason_codes": ["signal_not_evaluated"],
            }
            for candidate in candidates
        ]
    )
    return {
        "schema_version": 1,
        "report_type": "daily_decision_report",
        "research_only": True,
        "report_id": "2026-08-26-close-20260826T071000123456Z",
        "trade_date": trade_date.isoformat(),
        "session": "close",
        "generated_at": "2026-08-26T07:10:00+00:00",
        "decision_status": "ready",
        "fixed_watchlist": fixed_watchlist_rows,
        "opportunity_pool": {
            "candidate_count": len(candidates),
            "actionable_count": sum(
                item["classification"] == "today_actionable" for item in candidates
            ),
            "blocked_count": sum(
                any(
                    code in {"daily_source_blocked", "intraday_confirmation_missing"}
                    for code in item["reason_codes"]
                )
                for item in candidates
            ),
            "candidates": candidates,
        },
        "final_actions": final_actions,
        "review": {
            "status": "not_available",
            "review_id": None,
            "reason_codes": ["review_artifact_missing"],
            "missed_signals": [],
            "false_positives": [],
        },
    }


def _build_review(
    report: dict[str, Any],
    *,
    review_date: date = REVIEW_DATE,
    horizon: int = 3,
    trading_dates: list[date] = TRADING_DATES,
    realized_bars: dict[str, list[dict[str, Any]]] | None = None,
    probes: list[object] | None = None,
) -> dict[str, Any]:
    return build_signal_review(
        report,
        review_id=f"review-{review_date.isoformat()}-{horizon}",
        review_date=review_date,
        generated_at=datetime.combine(review_date, datetime.min.time(), tzinfo=UTC),
        evaluation_horizon_trading_days=horizon,
        trading_dates=trading_dates,
        realized_bars=realized_bars or {},
        probes=probes or (),
    )


def test_review_contract_calendar_and_renderer_parity_does_not_mutate_inputs():
    final_confirm = _candidate(
        "002185.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["range_ma5_pullback"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    final_false_positive = _candidate(
        "600183.SH",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["trend_breakout"],
        entry_band={"low": 10.9, "high": 11.4},
    )
    final_no_follow_through = _candidate(
        "159652.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["range_ma5_pullback"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    report = _report(
        [final_confirm, final_false_positive, final_no_follow_through],
        final_actions=[
            _final_action(final_confirm, rank=1),
            _final_action(final_false_positive, rank=2),
            _final_action(final_no_follow_through, rank=3),
        ],
    )
    bars = {
        "002185.SZ": [
            _bar(date(2026, 8, 27), open_price=11.7, high=12.6, low=11.6, close=12.4)
        ],
        "600183.SH": [
            _bar(date(2026, 8, 27), open_price=11.2, high=11.4, low=10.2, close=10.3)
        ],
        "159652.SZ": [
            _bar(
                date(2026, 8, 27),
                open_price=11.8,
                high=11.9,
                low=11.6,
                close=11.7,
                provenance="fund_daily_bars:2026-08-27",
            ),
            _bar(
                date(2026, 8, 29),
                open_price=11.7,
                high=11.8,
                low=11.6,
                close=11.65,
                provenance="fund_daily_bars:2026-08-29",
            ),
            _bar(
                date(2026, 9, 1),
                open_price=11.65,
                high=11.7,
                low=11.55,
                close=11.62,
                provenance="fund_daily_bars:2026-09-01",
            ),
        ],
    }
    before_report = deepcopy(report)
    before_bars = deepcopy(bars)

    review = _build_review(report, realized_bars=bars)
    markdown = render_review_markdown(review)

    assert report == before_report
    assert bars == before_bars
    assert json.dumps(review, ensure_ascii=False, allow_nan=False)
    assert review["schema_version"] == 1
    assert review["report_type"] == "signal_review"
    assert review["signal_trade_date"] == "2026-08-26"
    assert review["review_date"] == "2026-09-02"
    assert review["evaluation_horizon_trading_days"] == 3
    assert review["window_start"] == "2026-08-27"
    assert review["window_end"] == "2026-09-01"
    assert review["missed_signals"] == []
    assert review["false_positives"] == ["600183.SH", "159652.SZ"]
    assert review["ambiguous"] == []
    assert review["pending"] == []
    assert review["summary"] == {
        "total_count": 3,
        "confirmed_count": 1,
        "missed_count": 0,
        "not_missed_count": 0,
        "false_positive_count": 2,
        "pending_count": 0,
        "ambiguous_count": 0,
        "blocked_count": 0,
        "execution_error_count": 2,
    }
    assert (
        review["reviewed_signals"][0]["evaluation_window"]["start_date"] == "2026-08-27"
    )
    assert (
        review["reviewed_signals"][0]["evaluation_window"]["target_end_date"]
        == "2026-09-01"
    )
    assert review["reviewed_signals"][0]["evaluation_window"]["complete"] is True
    assert review["reviewed_signals"][0]["review_result"] == "confirmed"
    assert review["reviewed_signals"][0]["review_reason_codes"] == [
        "review_closed_above_entry",
        "review_gap_above_entry",
        "review_hit_pressure",
    ]
    assert review["reviewed_signals"][1]["review_result"] == "false_positive"
    assert (
        "review_broke_invalidation"
        in review["reviewed_signals"][1]["review_reason_codes"]
    )
    assert (
        "review_closed_below_entry"
        in review["reviewed_signals"][1]["review_reason_codes"]
    )
    assert review["reviewed_signals"][2]["review_result"] == "false_positive"
    assert (
        "review_no_follow_through"
        in review["reviewed_signals"][2]["review_reason_codes"]
    )
    assert (
        "review_never_reached_entry"
        in review["reviewed_signals"][2]["review_reason_codes"]
    )
    assert (
        "review_closed_above_entry"
        in review["reviewed_signals"][2]["review_reason_codes"]
    )
    assert review["source_status"]["report"]["status"] == "available"
    assert render_review_markdown(review) == markdown
    assert "# Signal Review" in markdown
    assert "review-2026-09-02-3" in markdown
    assert "evaluation_horizon_trading_days" in markdown
    assert "confirmed_count" in markdown
    assert "false_positive_count" in markdown
    assert "review_hit_pressure" in markdown
    assert "#/opportunity_pool/candidates/0" in markdown


def test_review_window_uses_trading_days_not_natural_days():
    final_candidate = _candidate(
        "002185.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["range_ma5_pullback"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    report = _report(
        [final_candidate], final_actions=[_final_action(final_candidate, rank=1)]
    )
    review = _build_review(
        report,
        review_date=REVIEW_DATE,
        horizon=3,
        trading_dates=TRADING_DATES,
        realized_bars={
            "002185.SZ": [
                _bar(
                    date(2026, 8, 27), open_price=11.3, high=12.6, low=11.2, close=12.4
                ),
                _bar(
                    date(2026, 8, 29), open_price=12.4, high=12.7, low=12.2, close=12.5
                ),
                _bar(
                    date(2026, 9, 1), open_price=12.5, high=12.6, low=12.1, close=12.4
                ),
            ]
        },
    )

    assert review["window_start"] == "2026-08-27"
    assert review["window_end"] == "2026-09-01"
    assert review["reviewed_signals"][0]["evaluation_window"] == {
        "start_date": "2026-08-27",
        "target_end_date": "2026-09-01",
        "observed_through_date": "2026-09-01",
        "complete": True,
    }
    assert review["reviewed_signals"][0]["review_result"] == "confirmed"
    assert (
        review["reviewed_signals"][0]["review_reason_codes"][0]
        == "review_closed_above_entry"
    )


@pytest.mark.parametrize("horizon", [0, -1, True])
def test_review_rejects_non_positive_or_boolean_horizons(horizon):
    candidate = _candidate(
        "002185.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["range_ma5_pullback"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    report = _report([candidate], final_actions=[_final_action(candidate, rank=1)])

    with pytest.raises(ValueError, match="positive integer"):
        _build_review(report, horizon=horizon)


def test_review_result_ordering_and_counterfactual_reason_codes():
    ranked = _candidate(
        "100001.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["range_ma5_pullback"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    actionable_cap = _candidate(
        "100002.SZ",
        classification="tomorrow_confirm",
        signal_stage="right_side_confirmed",
        action_strength="small_watch",
        reason_codes=["actionable_cap"],
    )
    non_actionable = _candidate(
        "100003.SZ",
        classification="watch_only",
        signal_stage="pre_launch",
        action_strength="small_watch",
        reason_codes=["sector_prelaunch"],
        pressure=12.8,
        invalidation=10.1,
    )
    source_blocked = _candidate(
        "100004.SZ",
        classification="reject",
        signal_stage="unavailable",
        action_strength="delete",
        reason_codes=["daily_source_blocked"],
        pressure=12.8,
        invalidation=10.1,
    )
    intraday_missing = _candidate(
        "100005.SZ",
        classification="tomorrow_confirm",
        signal_stage="right_side_confirmed",
        action_strength="small_watch",
        reason_codes=["intraday_confirmation_missing"],
    )
    final_anchor = _candidate(
        "100000.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["trend_breakout"],
        entry_band={"low": 10.8, "high": 11.3},
    )
    report = _report(
        [
            final_anchor,
            ranked,
            actionable_cap,
            non_actionable,
            source_blocked,
            intraday_missing,
        ],
        final_actions=[_final_action(final_anchor, rank=1)],
    )
    bars = {
        "100000.SZ": [
            _bar(date(2026, 8, 27), open_price=11.4, high=12.4, low=11.2, close=12.0)
        ],
        "100001.SZ": [
            _bar(date(2026, 8, 27), open_price=11.4, high=12.3, low=11.1, close=12.1)
        ],
        "100002.SZ": [
            _bar(date(2026, 8, 27), open_price=11.2, high=11.4, low=10.0, close=10.5)
        ],
        "100003.SZ": [
            _bar(date(2026, 8, 27), open_price=11.1, high=12.9, low=10.9, close=12.2)
        ],
        "100004.SZ": [
            _bar(date(2026, 8, 27), open_price=11.1, high=12.9, low=10.9, close=12.2)
        ],
        "100005.SZ": [
            _bar(date(2026, 8, 27), open_price=11.1, high=12.9, low=10.9, close=12.2)
        ],
    }
    review = _build_review(report, realized_bars=bars)
    rows = {item["code"]: item for item in review["reviewed_signals"]}

    assert rows["100000.SZ"]["review_result"] == "confirmed"
    assert rows["100001.SZ"]["review_result"] == "missed"
    assert rows["100001.SZ"]["counterfactual_only"] is False
    assert (
        "review_ranked_below_final_actions" in rows["100001.SZ"]["review_reason_codes"]
    )
    assert rows["100002.SZ"]["review_result"] == "not_missed"
    assert rows["100002.SZ"]["counterfactual_only"] is True
    assert "review_actionable_cap" in rows["100002.SZ"]["review_reason_codes"]
    assert rows["100003.SZ"]["review_result"] == "missed"
    assert rows["100003.SZ"]["counterfactual_only"] is True
    assert "review_non_actionable_by_design" in rows["100003.SZ"]["review_reason_codes"]
    assert rows["100004.SZ"]["review_result"] == "missed"
    assert rows["100004.SZ"]["counterfactual_only"] is True
    assert "review_source_blocked" in rows["100004.SZ"]["review_reason_codes"]
    assert rows["100005.SZ"]["review_result"] == "missed"
    assert rows["100005.SZ"]["counterfactual_only"] is True
    assert (
        "review_intraday_confirmation_missing"
        in rows["100005.SZ"]["review_reason_codes"]
    )
    assert review["summary"] == {
        "total_count": 6,
        "confirmed_count": 1,
        "missed_count": 4,
        "not_missed_count": 1,
        "false_positive_count": 0,
        "pending_count": 0,
        "ambiguous_count": 0,
        "blocked_count": 0,
        "execution_error_count": 1,
    }
    assert review["missed_signals"] == [
        "100001.SZ",
        "100003.SZ",
        "100004.SZ",
        "100005.SZ",
    ]
    assert review["false_positives"] == []


@pytest.mark.parametrize(
    (
        "bars",
        "expected_executable_result",
        "expected_non_executable_result",
        "expected_reason_code",
    ),
    [
        (
            [_bar(date(2026, 8, 27), open_price=11.3, high=12.6, low=11.2, close=12.4)],
            "confirmed",
            "missed",
            "review_hit_pressure",
        ),
        (
            [_bar(date(2026, 8, 27), open_price=11.2, high=11.4, low=10.0, close=10.5)],
            "false_positive",
            "not_missed",
            "review_broke_invalidation",
        ),
    ],
)
def test_review_execution_semantics_require_executable_final_actions(
    bars,
    expected_executable_result,
    expected_non_executable_result,
    expected_reason_code,
):
    actionable = _candidate(
        "110000.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["trend_breakout"],
        entry_band={"low": 10.8, "high": 11.3},
    )
    tomorrow = _candidate(
        "110001.SZ",
        classification="tomorrow_confirm",
        signal_stage="right_side_confirmed",
        action_strength="small_watch",
        reason_codes=["trend_breakout"],
    )
    watch_only = _candidate(
        "110002.SZ",
        classification="watch_only",
        signal_stage="pre_launch",
        action_strength="small_watch",
        reason_codes=["sector_prelaunch"],
    )
    report = _report(
        [actionable, tomorrow, watch_only],
        final_actions=[
            _final_action(actionable, rank=1, executable=True),
            _final_action(tomorrow, rank=2, executable=False),
            _final_action(watch_only, rank=3, executable=False),
        ],
    )

    review = _build_review(
        report,
        realized_bars={
            actionable["code"]: deepcopy(bars),
            tomorrow["code"]: deepcopy(bars),
            watch_only["code"]: deepcopy(bars),
        },
    )
    rows = {item["code"]: item for item in review["reviewed_signals"]}

    assert rows["110000.SZ"]["was_final_action"] is True
    assert rows["110000.SZ"]["review_result"] == expected_executable_result
    assert expected_reason_code in rows["110000.SZ"]["review_reason_codes"]

    assert rows["110001.SZ"]["was_final_action"] is False
    assert rows["110001.SZ"]["counterfactual_only"] is True
    assert rows["110001.SZ"]["review_result"] == expected_non_executable_result
    assert expected_reason_code in rows["110001.SZ"]["review_reason_codes"]

    assert rows["110002.SZ"]["was_final_action"] is False
    assert rows["110002.SZ"]["counterfactual_only"] is True
    assert rows["110002.SZ"]["review_result"] == expected_non_executable_result
    assert expected_reason_code in rows["110002.SZ"]["review_reason_codes"]

    no_action_review = _build_review(
        _report(
            [tomorrow],
            final_actions=[
                {
                    "rank": 1,
                    "action_type": "no_action",
                    "code": None,
                    "classification": "no_eligible_action",
                    "executable": False,
                    "summary": "wait",
                    "reason_codes": ["no_eligible_action"],
                    "evidence_refs": ["#/opportunity_pool"],
                }
            ],
        ),
        realized_bars={tomorrow["code"]: deepcopy(bars)},
    )
    no_action_row = no_action_review["reviewed_signals"][0]
    assert no_action_row["was_final_action"] is False
    assert no_action_row["counterfactual_only"] is True
    assert no_action_row["review_result"] == expected_non_executable_result
    assert expected_reason_code in no_action_row["review_reason_codes"]


def test_review_pending_and_blocked_evidence_conditions():
    pending_candidate = _candidate(
        "200001.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["range_ma5_pullback"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    missing_bar_candidate = _candidate(
        "200002.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["trend_breakout"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    missing_levels_candidate = _candidate(
        "200003.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["trend_breakout"],
        pressure=None,
        invalidation=10.2,
        entry_band={"low": 11.0, "high": 11.5},
    )
    report_pending = _report(
        [pending_candidate], final_actions=[_final_action(pending_candidate, rank=1)]
    )
    pending_review = _build_review(
        report_pending,
        review_date=PENDING_REVIEW_DATE,
        horizon=3,
        realized_bars={
            "200001.SZ": [
                _bar(
                    date(2026, 8, 27), open_price=11.6, high=12.2, low=11.4, close=12.0
                )
            ]
        },
    )
    pending_row = pending_review["reviewed_signals"][0]
    assert pending_row["review_result"] == "pending"
    assert pending_row["evaluation_window"]["complete"] is False
    assert "review_pending_window" in pending_row["review_reason_codes"]

    report_missing_bar = _report(
        [missing_bar_candidate],
        final_actions=[_final_action(missing_bar_candidate, rank=1)],
    )
    blocked_bar_review = _build_review(
        report_missing_bar,
        review_date=REVIEW_DATE,
        horizon=3,
        realized_bars={
            "200002.SZ": [
                _bar(
                    date(2026, 8, 29), open_price=11.6, high=12.2, low=11.4, close=12.0
                )
            ]
        },
    )
    blocked_bar_row = blocked_bar_review["reviewed_signals"][0]
    assert blocked_bar_row["review_result"] == "review_blocked"
    assert "review_missing_realized_bar" in blocked_bar_row["review_reason_codes"]

    report_missing_levels = _report(
        [missing_levels_candidate],
        final_actions=[_final_action(missing_levels_candidate, rank=1)],
    )
    blocked_levels_review = _build_review(
        report_missing_levels,
        review_date=REVIEW_DATE,
        horizon=3,
        realized_bars={
            "200003.SZ": [
                _bar(
                    date(2026, 8, 27), open_price=11.6, high=12.2, low=11.4, close=12.0
                )
            ]
        },
    )
    blocked_levels_row = blocked_levels_review["reviewed_signals"][0]
    assert blocked_levels_row["review_result"] == "review_blocked"
    assert "review_missing_signal_artifact" in blocked_levels_row["review_reason_codes"]


def test_review_ambiguity_requires_probe_order_and_legacy_probe_cannot_disambiguate():
    candidate = _candidate(
        "300001.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["trend_breakout"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    report = _report([candidate], final_actions=[_final_action(candidate, rank=1)])
    bars = {
        "300001.SZ": [
            _bar(date(2026, 8, 27), open_price=11.3, high=12.2, low=10.2, close=11.7)
        ]
    }

    ambiguous_review = _build_review(report, realized_bars=bars)
    ambiguous_row = ambiguous_review["reviewed_signals"][0]
    assert ambiguous_row["review_result"] == "ambiguous"
    assert "review_ohlc_path_ambiguous" in ambiguous_row["review_reason_codes"]
    assert "review_missing_probe_artifact" in ambiguous_row["review_reason_codes"]

    legacy_probe_review = _build_review(
        report,
        realized_bars=bars,
        probes=[
            _probe(
                "300001.SZ",
                trade_date=date(2026, 8, 27),
                schema_version=0,
                audit_capability="diagnostic_only",
            )
        ],
    )
    legacy_probe_row = legacy_probe_review["reviewed_signals"][0]
    assert legacy_probe_row["review_result"] == "ambiguous"
    assert "review_ohlc_path_ambiguous" in legacy_probe_row["review_reason_codes"]

    non_disambiguating_probe_review = _build_review(
        report,
        realized_bars=bars,
        probes=[
            _probe(
                "300001.SZ",
                trade_date=date(2026, 8, 27),
                high_time="quote",
                low_time="quote",
            )
        ],
    )
    non_disambiguating_row = non_disambiguating_probe_review["reviewed_signals"][0]
    assert non_disambiguating_row["review_result"] == "ambiguous"
    assert "review_ohlc_path_ambiguous" in non_disambiguating_row["review_reason_codes"]
    assert "review_schema_mismatch" not in non_disambiguating_row["review_reason_codes"]

    pressure_first_review = _build_review(
        report,
        realized_bars=bars,
        probes=[
            _probe(
                "300001.SZ",
                trade_date=date(2026, 8, 27),
                high_time="093500",
                low_time="103000",
            )
        ],
    )
    pressure_first_row = pressure_first_review["reviewed_signals"][0]
    assert pressure_first_row["review_result"] == "confirmed"
    assert "review_hit_pressure" in pressure_first_row["review_reason_codes"]

    invalidation_first_review = _build_review(
        report,
        realized_bars=bars,
        probes=[
            _probe(
                "300001.SZ",
                trade_date=date(2026, 8, 27),
                high_time="103000",
                low_time="093500",
            )
        ],
    )
    invalidation_first_row = invalidation_first_review["reviewed_signals"][0]
    assert invalidation_first_row["review_result"] == "false_positive"
    assert "review_broke_invalidation" in invalidation_first_row["review_reason_codes"]


def test_review_rejects_missing_provenance_even_with_ingested_at():
    candidate = _candidate(
        "400001.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["trend_breakout"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    report = _report([candidate], final_actions=[_final_action(candidate, rank=1)])
    review = _build_review(
        report,
        realized_bars={
            "400001.SZ": [
                _bar(
                    date(2026, 8, 27),
                    open_price=11.3,
                    high=12.6,
                    low=11.2,
                    close=12.4,
                    provenance=None,
                )
            ]
        },
    )

    row = review["reviewed_signals"][0]
    assert row["review_result"] == "pending"
    assert "review_missing_realized_bar" in row["review_reason_codes"]


@pytest.mark.parametrize(
    ("probe_kwargs", "reason_code"),
    [
        ({"signal_ready": False}, "review_ohlc_path_ambiguous"),
        ({"validation_status": "stale"}, "review_ohlc_path_ambiguous"),
        ({"allowed_for_signal": False}, "review_ohlc_path_ambiguous"),
    ],
)
def test_review_rejects_non_ready_or_stale_probes_for_ohlc_disambiguation(
    probe_kwargs, reason_code
):
    candidate = _candidate(
        "600001.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["trend_breakout"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    report = _report([candidate], final_actions=[_final_action(candidate, rank=1)])
    review = _build_review(
        report,
        realized_bars={
            "600001.SZ": [
                _bar(
                    date(2026, 8, 27), open_price=11.3, high=12.2, low=10.2, close=11.7
                )
            ]
        },
        probes=[_probe("600001.SZ", trade_date=date(2026, 8, 27), **probe_kwargs)],
    )

    row = review["reviewed_signals"][0]
    assert row["review_result"] == "ambiguous"
    assert reason_code in row["review_reason_codes"]


def test_review_requires_provenance_contract_and_treats_mismatch_as_pending():
    candidate = _candidate(
        "700001.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["trend_breakout"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    report = _report([candidate], final_actions=[_final_action(candidate, rank=1)])
    review = _build_review(
        report,
        realized_bars={
            "700001.SZ": [
                _bar(
                    date(2026, 8, 27),
                    open_price=11.3,
                    high=12.6,
                    low=11.2,
                    close=12.4,
                    provenance="fund_daily_bars:2026-08-27",
                ),
            ]
        },
    )

    row = review["reviewed_signals"][0]
    assert row["review_result"] == "pending"
    assert "review_missing_realized_bar" in row["review_reason_codes"]
    assert row["outcome_date"] is None


def test_review_reason_codes_are_canonical_and_input_order_independent():
    candidate_a = _candidate(
        "800001.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["beta", "alpha"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    candidate_b = _candidate(
        "800001.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["alpha", "beta"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    bars = {
        "800001.SZ": [
            _bar(date(2026, 8, 27), open_price=11.3, high=12.6, low=11.2, close=12.4)
        ]
    }
    review_a = _build_review(
        _report([candidate_a], final_actions=[_final_action(candidate_a, rank=1)]),
        realized_bars=bars,
    )
    review_b = _build_review(
        _report([candidate_b], final_actions=[_final_action(candidate_b, rank=1)]),
        realized_bars=bars,
    )

    row_a = review_a["reviewed_signals"][0]
    row_b = review_b["reviewed_signals"][0]
    assert row_a["signal_reason_codes"] == row_b["signal_reason_codes"]
    assert row_a["signal_reason_codes"] == sorted(row_a["signal_reason_codes"])
    assert row_a["review_reason_codes"] == row_b["review_reason_codes"]
    assert row_a["review_reason_codes"] == sorted(row_a["review_reason_codes"])


def test_review_ignores_signal_day_bar_for_same_day_exclusion():
    candidate = _candidate(
        "500001.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["trend_breakout"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    report = _report([candidate], final_actions=[_final_action(candidate, rank=1)])
    review = _build_review(
        report,
        review_date=REVIEW_DATE,
        horizon=1,
        trading_dates=[date(2026, 8, 26), date(2026, 8, 27)],
        realized_bars={
            "500001.SZ": [
                _bar(
                    date(2026, 8, 26),
                    open_price=11.0,
                    high=20.0,
                    low=1.0,
                    close=19.0,
                    provenance="fund_daily_bars:2026-08-26",
                ),
                _bar(
                    date(2026, 8, 27),
                    open_price=11.1,
                    high=11.4,
                    low=10.9,
                    close=11.0,
                    provenance="fund_daily_bars:2026-08-27",
                ),
            ]
        },
    )

    row = review["reviewed_signals"][0]
    assert row["review_result"] == "false_positive"
    assert row["outcome_date"] == "2026-08-27"
    assert "review_hit_pressure" not in row["review_reason_codes"]


def test_review_reason_codes_ignore_signal_day_and_post_window_bars():
    candidate = _candidate(
        "500002.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["trend_breakout"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    report = _report([candidate], final_actions=[_final_action(candidate, rank=1)])
    review = _build_review(
        report,
        review_date=REVIEW_DATE,
        horizon=2,
        trading_dates=[
            date(2026, 8, 26),
            date(2026, 8, 27),
            date(2026, 8, 29),
            date(2026, 9, 1),
        ],
        realized_bars={
            "500002.SZ": [
                _bar(
                    date(2026, 8, 26),
                    open_price=20.0,
                    high=20.5,
                    low=19.5,
                    close=20.0,
                    provenance="fund_daily_bars:2026-08-26",
                ),
                _bar(
                    date(2026, 8, 27),
                    open_price=11.2,
                    high=11.4,
                    low=10.0,
                    close=10.5,
                    provenance="fund_daily_bars:2026-08-27",
                ),
                _bar(
                    date(2026, 8, 29),
                    open_price=11.1,
                    high=11.2,
                    low=10.9,
                    close=11.0,
                    provenance="fund_daily_bars:2026-08-29",
                ),
                _bar(
                    date(2026, 9, 1),
                    open_price=11.1,
                    high=12.8,
                    low=11.0,
                    close=12.7,
                    provenance="fund_daily_bars:2026-09-01",
                ),
            ]
        },
    )

    row = review["reviewed_signals"][0]
    assert row["review_result"] == "false_positive"
    assert row["outcome_date"] == "2026-08-27"
    assert "review_gap_above_entry" not in row["review_reason_codes"]
    assert "review_closed_above_entry" not in row["review_reason_codes"]
    assert "review_touched_entry" in row["review_reason_codes"]
    assert "review_broke_invalidation" in row["review_reason_codes"]


def _cli_report(
    *,
    trade_date: date = SIGNAL_DATE,
    code: str = "002185.SZ",
    classification: str = "today_actionable",
) -> dict[str, Any]:
    candidate = _candidate(
        code,
        classification=classification,
        signal_stage="right_side_confirmed",
        action_strength="actionable"
        if classification == "today_actionable"
        else "small_watch",
        reason_codes=["range_ma5_pullback"]
        if classification == "today_actionable"
        else ["actionable_cap"],
        entry_band={"low": 11.0, "high": 11.5}
        if classification == "today_actionable"
        else None,
        pressure=12.4,
        invalidation=10.4,
    )
    candidate["source_status"]["daily"]["observations"] = [
        {
            "source": "hithink",
            "status": "available",
            "checked_at": f"{trade_date.isoformat()}T15:00:00+00:00",
            "last_success_at": f"{trade_date.isoformat()}T15:00:00+00:00",
            "provider": "hithink",
            "requested_adjust": "forward",
            "effective_adjust": "forward",
            "error": None,
            "data_date": trade_date.isoformat(),
        }
    ]
    candidate["source_status"]["intraday"]["observations"] = [
        {
            "source": "tencent",
            "status": "available",
            "checked_at": f"{trade_date.isoformat()}T15:00:00+00:00",
            "last_success_at": f"{trade_date.isoformat()}T15:00:00+00:00",
            "provider": "tencent",
            "requested_adjust": None,
            "effective_adjust": None,
            "error": None,
            "data_date": trade_date.isoformat(),
        },
        {
            "source": "akshare",
            "status": "available",
            "checked_at": f"{trade_date.isoformat()}T15:00:00+00:00",
            "last_success_at": f"{trade_date.isoformat()}T15:00:00+00:00",
            "provider": "akshare",
            "requested_adjust": None,
            "effective_adjust": None,
            "error": None,
            "data_date": trade_date.isoformat(),
        },
    ]
    final_actions = (
        [_final_action(candidate, rank=1)]
        if classification == "today_actionable"
        else []
    )
    return _report([candidate], final_actions=final_actions, trade_date=trade_date)


def _write_report_json(
    base: Path,
    report: dict[str, object],
    *,
    trade_date: date = SIGNAL_DATE,
    report_id: str = "2026-08-26-close-20260826T071000123456Z",
) -> Path:
    run_dir = base / trade_date.isoformat() / report_id
    run_dir.mkdir(parents=True, exist_ok=True)
    report_path = run_dir / "report.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return report_path


def _write_test_config(root: Path, *, db_path: Path) -> None:
    config_path = root / "configs" / "data_sources.yaml"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        "\n".join(
            [
                "storage:",
                f"  database: {db_path.name}",
                "  raw_directory: data/raw",
                "  processed_directory: data/processed",
                "  reports_directory: data/reports",
                "",
            ]
        ),
        encoding="utf-8",
    )


def _seed_review_market_data(
    db_path: Path,
    *,
    code: str = "002185.SZ",
    pending: bool = False,
    bar_table: str = "daily_bars",
) -> None:
    with DuckDBStore(db_path) as store:
        benchmark_rows = [
            (
                "000001.SH",
                SIGNAL_DATE,
                100.0,
                101.0,
                99.0,
                100.5,
                1000,
                1_000_000.0,
                "hithink",
                "forward",
                0,
                datetime(2026, 8, 26, 15, 0, tzinfo=UTC).replace(tzinfo=None),
            ),
            (
                "000001.SH",
                date(2026, 8, 27),
                100.5,
                101.2,
                100.2,
                100.8,
                1000,
                1_000_000.0,
                "hithink",
                "forward",
                0,
                datetime(2026, 8, 27, 15, 0, tzinfo=UTC).replace(tzinfo=None),
            ),
            (
                "000001.SH",
                date(2026, 8, 29),
                100.8,
                101.5,
                100.6,
                101.0,
                1000,
                1_000_000.0,
                "hithink",
                "forward",
                0,
                datetime(2026, 8, 29, 15, 0, tzinfo=UTC).replace(tzinfo=None),
            ),
            (
                "000001.SH",
                date(2026, 9, 1),
                101.0,
                101.6,
                100.8,
                101.2,
                1000,
                1_000_000.0,
                "hithink",
                "forward",
                0,
                datetime(2026, 9, 1, 15, 0, tzinfo=UTC).replace(tzinfo=None),
            ),
        ]
        for row in benchmark_rows:
            store.connection.execute(
                "INSERT INTO index_daily_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                row,
            )

        signal_rows = [
            (
                code,
                date(2026, 8, 27),
                11.6,
                12.6,
                11.4,
                12.4,
                1000,
                1_000_000.0,
                "hithink",
                "forward",
                0,
                datetime(2026, 8, 27, 15, 0, tzinfo=UTC).replace(tzinfo=None),
            ),
        ]
        if not pending:
            signal_rows.extend(
                [
                    (
                        code,
                        date(2026, 8, 29),
                        12.4,
                        12.7,
                        12.0,
                        12.5,
                        1000,
                        1_000_000.0,
                        "hithink",
                        "forward",
                        0,
                        datetime(2026, 8, 29, 15, 0, tzinfo=UTC).replace(tzinfo=None),
                    ),
                    (
                        code,
                        date(2026, 9, 1),
                        12.5,
                        12.8,
                        12.2,
                        12.7,
                        1000,
                        1_000_000.0,
                        "hithink",
                        "forward",
                        0,
                        datetime(2026, 9, 1, 15, 0, tzinfo=UTC).replace(tzinfo=None),
                    ),
                ]
            )
        for row in signal_rows:
            store.connection.execute(
                f"INSERT INTO {bar_table} VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                row,
            )


def test_review_artifacts_validate_identifiers_and_write_bundle(tmp_path):
    artifacts = importlib.import_module("panfeng.reports.artifacts")
    report = _cli_report()
    report_path = _write_report_json(tmp_path / "daily", report)
    now = datetime(2026, 8, 27, 8, 30, 0, 654321, tzinfo=UTC)

    review_id = artifacts.make_review_id(report["report_id"], REVIEW_DATE, 3, now)

    assert (
        review_id
        == "2026-08-26-close-20260826T071000123456Z-review-2026-09-02-h3-20260827T083000654321Z"
    )
    assert (
        artifacts.validate_review_id(
            review_id,
            report_id=str(report["report_id"]),
            review_date=REVIEW_DATE,
            evaluation_horizon_trading_days=3,
        )
        == review_id
    )

    invalid_ids = [
        "",
        "../bad",
        review_id + "/",
        review_id.replace("-h3-", "-h0-"),
        review_id.replace("2026-09-02", "2026-09-03"),
        review_id.replace(str(report["report_id"]), "other-report"),
    ]
    for raw in invalid_ids:
        with pytest.raises(ValueError):
            artifacts.validate_review_id(
                raw,
                report_id=str(report["report_id"]),
                review_date=REVIEW_DATE,
                evaluation_horizon_trading_days=3,
            )

    review = _build_review(
        report,
        realized_bars={
            "002185.SZ": [
                _bar(
                    date(2026, 8, 27), open_price=11.6, high=12.6, low=11.4, close=12.4
                )
            ]
        },
    )
    markdown = render_review_markdown(review)
    bundle = artifacts.write_review_bundle(report_path.parent, review, markdown)

    assert bundle["review_dir"] == report_path.parent / "reviews"
    assert (
        bundle["json_path"]
        == report_path.parent / "reviews" / f"{review['review_id']}.json"
    )
    assert (
        bundle["markdown_path"]
        == report_path.parent / "reviews" / f"{review['review_id']}.md"
    )
    assert bundle["json_path"].exists()
    assert bundle["markdown_path"].exists()

    replay = artifacts.write_review_bundle(report_path.parent, review, markdown)
    assert replay["json_digest"] == bundle["json_digest"]

    mutated = dict(review)
    mutated["summary"] = {**review["summary"], "pending_count": 1}
    with pytest.raises(ValueError, match="immutable bundle conflict"):
        artifacts.write_review_bundle(report_path.parent, mutated, markdown)


def test_write_review_bundle_concurrent_conflicting_writers_keep_single_consistent_bundle(
    tmp_path, monkeypatch
):
    artifacts = importlib.import_module("panfeng.reports.artifacts")
    report = _cli_report()
    report_path = _write_report_json(tmp_path / "daily", report)
    review = _build_review(
        report,
        realized_bars={
            "002185.SZ": [
                _bar(
                    date(2026, 8, 27), open_price=11.6, high=12.6, low=11.4, close=12.4
                )
            ]
        },
    )
    markdown = render_review_markdown(review)
    review_alt = dict(review)
    review_alt["summary"] = {**review["summary"], "pending_count": 1}
    markdown_alt = "writer-b\n"

    first_started = threading.Event()
    second_waiting = threading.Event()
    release_first = threading.Event()
    original_atomic = artifacts.atomic_write_immutable

    def blocking_atomic(path: Path, content: bytes) -> None:
        if threading.current_thread().name == "writer-a" and not first_started.is_set():
            first_started.set()
            assert release_first.wait(timeout=1)
        original_atomic(path, content)

    def waiting_lock(path: Path) -> None:
        if threading.current_thread().name == "writer-b":
            second_waiting.set()

    monkeypatch.setattr(artifacts, "atomic_write_immutable", blocking_atomic)
    monkeypatch.setattr(artifacts, "_lock_wait", waiting_lock)
    monkeypatch.setattr(artifacts, "LOCK_TIMEOUT_SECONDS", 0.05)

    results: dict[str, object] = {}

    def writer(
        name: str, review_payload: dict[str, object], markdown_payload: str
    ) -> None:
        try:
            results[name] = artifacts.write_review_bundle(
                report_path.parent, review_payload, markdown_payload
            )
        except Exception as exc:  # pragma: no cover - asserted via result type
            results[name] = exc

    first = threading.Thread(
        target=writer, name="writer-a", args=("writer_a", review, markdown)
    )
    second = threading.Thread(
        target=writer, name="writer-b", args=("writer_b", review_alt, markdown_alt)
    )

    first.start()
    assert first_started.wait(timeout=1)
    second.start()
    assert second_waiting.wait(timeout=1)
    second.join(timeout=1)
    release_first.set()
    first.join(timeout=1)

    review_json = report_path.parent / "reviews" / f"{review['review_id']}.json"
    review_md = report_path.parent / "reviews" / f"{review['review_id']}.md"
    assert isinstance(results["writer_a"], dict)
    assert isinstance(results["writer_b"], Exception)
    assert any(
        token in str(results["writer_b"])
        for token in ("immutable bundle conflict", "bundle lock busy")
    )
    assert json.loads(review_json.read_text(encoding="utf-8")) == review
    assert review_md.read_text(encoding="utf-8") == markdown
    assert not list((report_path.parent / "reviews").glob("*.tmp"))


def test_write_review_bundle_concurrent_identical_writers_are_idempotent(
    tmp_path, monkeypatch
):
    artifacts = importlib.import_module("panfeng.reports.artifacts")
    report = _cli_report()
    report_path = _write_report_json(tmp_path / "daily", report)
    review = _build_review(
        report,
        realized_bars={
            "002185.SZ": [
                _bar(
                    date(2026, 8, 27), open_price=11.6, high=12.6, low=11.4, close=12.4
                )
            ]
        },
    )
    markdown = render_review_markdown(review)

    first_started = threading.Event()
    second_waiting = threading.Event()
    write_calls: list[tuple[str, str]] = []
    original_atomic = artifacts.atomic_write_immutable
    original_wait = artifacts._lock_wait

    def blocking_atomic(path: Path, content: bytes) -> None:
        write_calls.append((threading.current_thread().name, path.name))
        if threading.current_thread().name == "writer-a" and not first_started.is_set():
            first_started.set()
            assert second_waiting.wait(timeout=1)
        original_atomic(path, content)

    def waiting_lock(path: Path) -> None:
        if threading.current_thread().name == "writer-b":
            second_waiting.set()
        original_wait(path)

    monkeypatch.setattr(artifacts, "atomic_write_immutable", blocking_atomic)
    monkeypatch.setattr(artifacts, "_lock_wait", waiting_lock)

    results: dict[str, object] = {}

    def writer(name: str) -> None:
        try:
            results[name] = artifacts.write_review_bundle(
                report_path.parent, review, markdown
            )
        except Exception as exc:  # pragma: no cover - asserted via result type
            results[name] = exc

    first = threading.Thread(target=writer, name="writer-a", args=("writer_a",))
    second = threading.Thread(target=writer, name="writer-b", args=("writer_b",))

    first.start()
    assert first_started.wait(timeout=1)
    second.start()
    first.join(timeout=1)
    second.join(timeout=1)

    review_json = report_path.parent / "reviews" / f"{review['review_id']}.json"
    review_md = report_path.parent / "reviews" / f"{review['review_id']}.md"
    assert isinstance(results["writer_a"], dict)
    assert isinstance(results["writer_b"], dict)
    assert len(write_calls) == 2
    assert json.loads(review_json.read_text(encoding="utf-8")) == review
    assert review_md.read_text(encoding="utf-8") == markdown
    assert not list((report_path.parent / "reviews").glob("*.tmp"))


def test_review_signals_cli_indexes_only_after_bundle_exists_pending_exit_zero(
    tmp_path, monkeypatch, capsys
):
    module = importlib.import_module("tools.review_signals")
    report = _cli_report()
    output_root = tmp_path / "data" / "reports" / "daily"
    report_path = _write_report_json(output_root, report)
    db_path = tmp_path / "panfeng.duckdb"
    db_path.write_bytes(b"")
    _write_test_config(tmp_path, db_path=db_path)
    pending_review = _build_review(
        report,
        review_date=PENDING_REVIEW_DATE,
        realized_bars={
            "002185.SZ": [
                _bar(
                    date(2026, 8, 27), open_price=11.6, high=12.2, low=11.4, close=12.0
                )
            ]
        },
    )

    monkeypatch.setattr(
        module, "_load_trading_dates", lambda *args, **kwargs: TRADING_DATES
    )
    monkeypatch.setattr(
        module,
        "_load_realized_bars",
        lambda *args, **kwargs: {
            "002185.SZ": [
                _bar(
                    date(2026, 8, 27), open_price=11.6, high=12.2, low=11.4, close=12.0
                )
            ]
        },
    )
    monkeypatch.setattr(
        module,
        "load_probe_artifact",
        lambda path, trade_date: _probe("002185.SZ", trade_date=trade_date),
    )
    monkeypatch.setattr(
        module, "build_signal_review", lambda *args, **kwargs: pending_review
    )

    class FakeStore:
        def __init__(self, path: Path):
            self.path = Path(path)
            self.calls: list[dict[str, object]] = []

        def index_daily_review(self, row):
            review_dir = report_path.parent / "reviews"
            assert (review_dir / f"{pending_review['review_id']}.json").exists()
            assert (review_dir / f"{pending_review['review_id']}.md").exists()
            self.calls.append(dict(row))

        def close(self):
            return None

    fake_store = FakeStore(db_path)
    monkeypatch.setattr(module, "DuckDBStore", lambda path: fake_store)
    monkeypatch.setattr(
        module,
        "open_snapshot_store",
        lambda *_args, **_kwargs: _fake_open_snapshot_store(db_path),
    )

    exit_code = module.main(
        [
            "--db",
            str(db_path),
            "--root",
            str(tmp_path),
            "--report-json",
            str(report_path),
            "--evaluation-horizon-trading-days",
            "3",
            "--review-date",
            PENDING_REVIEW_DATE.isoformat(),
        ],
        now=datetime(2026, 8, 27, 8, 30, 0, 654321, tzinfo=UTC),
    )
    stdout = capsys.readouterr().out.strip()

    assert exit_code == 0
    assert len(fake_store.calls) == 1
    row = fake_store.calls[0]
    assert row["review_id"] == pending_review["review_id"]
    assert row["report_id"] == report["report_id"]
    assert row["review_date"] == PENDING_REVIEW_DATE
    assert row["evaluation_horizon_trading_days"] == 3
    assert row["pending_count"] == 1
    assert row["confirmed_count"] == 0
    payload = json.loads(stdout)
    assert payload["review_id"] == pending_review["review_id"]
    assert payload["status"] == "pending"
    assert payload["bundle"]["json"].endswith(f"{pending_review['review_id']}.json")


def test_review_signals_cli_reads_from_read_only_snapshot_and_indexes_with_fresh_writer_store(
    tmp_path, monkeypatch, capsys
):
    module = importlib.import_module("tools.review_signals")
    report = _cli_report()
    output_root = tmp_path / "data" / "reports" / "daily"
    report_path = _write_report_json(output_root, report)
    db_path = tmp_path / "panfeng.duckdb"
    db_path.write_bytes(b"live-db")
    snapshot_db_path = tmp_path / "snapshots" / "review-snapshot.duckdb"
    snapshot_db_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_db_path.write_bytes(b"snapshot-db")
    _write_test_config(tmp_path, db_path=db_path)
    pending_review = _build_review(
        report,
        review_date=PENDING_REVIEW_DATE,
        realized_bars={
            "002185.SZ": [
                _bar(
                    date(2026, 8, 27), open_price=11.6, high=12.2, low=11.4, close=12.0
                )
            ]
        },
    )

    created_stores = []
    trading_store_calls = []
    realized_store_calls = []
    index_calls = []

    class FakeStore:
        def __init__(self, path: Path, *, read_only: bool = False):
            self.path = Path(path)
            self.read_only = read_only
            self.connection = object()
            created_stores.append((self.path, self.read_only))

        def close(self):
            return None

        def index_daily_review(self, row):
            index_calls.append(
                {
                    "path": self.path,
                    "read_only": self.read_only,
                    "row": dict(row),
                }
            )

    def fake_load_trading_dates(store, **kwargs):
        trading_store_calls.append((store.path, store.read_only, kwargs))
        return TRADING_DATES

    def fake_load_realized_bars(store, *args, **kwargs):
        realized_store_calls.append((store.path, store.read_only, kwargs))
        return {
            "002185.SZ": [
                _bar(
                    date(2026, 8, 27), open_price=11.6, high=12.2, low=11.4, close=12.0
                )
            ]
        }

    monkeypatch.setattr(module, "_load_trading_dates", fake_load_trading_dates)
    monkeypatch.setattr(module, "_load_realized_bars", fake_load_realized_bars)
    monkeypatch.setattr(
        module, "build_signal_review", lambda *args, **kwargs: pending_review
    )
    monkeypatch.setattr(module, "DuckDBStore", FakeStore)
    monkeypatch.setattr(
        module,
        "open_snapshot_store",
        lambda *_args, **_kwargs: _fake_open_snapshot_store(snapshot_db_path),
    )

    exit_code = module.main(
        [
            "--db",
            str(db_path),
            "--root",
            str(tmp_path),
            "--report-json",
            str(report_path),
            "--evaluation-horizon-trading-days",
            "3",
            "--review-date",
            PENDING_REVIEW_DATE.isoformat(),
        ],
        now=datetime(2026, 8, 27, 8, 30, 0, 654321, tzinfo=UTC),
    )
    stdout = capsys.readouterr().out.strip()

    assert exit_code == 0
    assert trading_store_calls == [(snapshot_db_path, True, trading_store_calls[0][2])]
    assert realized_store_calls == [
        (snapshot_db_path, True, realized_store_calls[0][2])
    ]
    assert index_calls and index_calls[0]["path"] == db_path
    assert index_calls[0]["read_only"] is False
    assert created_stores == [(db_path, False)]
    assert json.loads(stdout)["indexed"] is True


def test_review_signals_cli_rejects_malformed_report_or_missing_db_without_traceback(
    tmp_path, capsys
):
    module = importlib.import_module("tools.review_signals")
    db_path = tmp_path / "missing.duckdb"
    broken_report = (
        tmp_path
        / "data"
        / "reports"
        / "daily"
        / SIGNAL_DATE.isoformat()
        / "bad-report"
        / "report.json"
    )
    broken_report.parent.mkdir(parents=True, exist_ok=True)
    broken_report.write_text(
        '{"schema_version": 1, "report_type": "daily_decision_report", "report_id": "bad", "trade_date": "2026-08-26", "final_actions": NaN}\n',
        encoding="utf-8",
    )

    exit_code = module.main(
        [
            "--db",
            str(db_path),
            "--report-json",
            str(broken_report),
            "--evaluation-horizon-trading-days",
            "3",
        ]
    )
    stderr = capsys.readouterr().err.strip()

    assert exit_code != 0
    assert stderr.startswith("error:")
    assert "Traceback" not in stderr
    assert not db_path.exists()


def test_review_signals_cli_preserves_bundle_when_index_fails_and_replay_indexes(
    tmp_path, monkeypatch, capsys
):
    module = importlib.import_module("tools.review_signals")
    report = _cli_report()
    output_root = tmp_path / "data" / "reports" / "daily"
    report_path = _write_report_json(output_root, report)
    db_path = tmp_path / "panfeng.duckdb"
    db_path.write_bytes(b"")
    _write_test_config(tmp_path, db_path=db_path)
    review = _build_review(
        report,
        realized_bars={
            "002185.SZ": [
                _bar(
                    date(2026, 8, 27), open_price=11.6, high=12.6, low=11.4, close=12.4
                )
            ]
        },
    )

    monkeypatch.setattr(
        module, "_load_trading_dates", lambda *args, **kwargs: TRADING_DATES
    )
    monkeypatch.setattr(
        module,
        "_load_realized_bars",
        lambda *args, **kwargs: {
            "002185.SZ": [
                _bar(
                    date(2026, 8, 27), open_price=11.6, high=12.6, low=11.4, close=12.4
                )
            ]
        },
    )
    monkeypatch.setattr(module, "build_signal_review", lambda *args, **kwargs: review)
    monkeypatch.setattr(
        module,
        "open_snapshot_store",
        lambda *_args, **_kwargs: _fake_open_snapshot_store(db_path),
    )

    class FailingStore:
        def __init__(self, path: Path):
            self.path = Path(path)

        def index_daily_review(self, row):
            raise RuntimeError("index failed")

        def close(self):
            return None

    monkeypatch.setattr(module, "DuckDBStore", lambda path: FailingStore(path))
    first_exit = module.main(
        [
            "--db",
            str(db_path),
            "--root",
            str(tmp_path),
            "--report-json",
            str(report_path),
            "--evaluation-horizon-trading-days",
            "3",
            "--review-date",
            REVIEW_DATE.isoformat(),
        ],
        now=datetime(2026, 8, 27, 8, 30, 0, 654321, tzinfo=UTC),
    )
    first_stderr = capsys.readouterr().err.strip()
    review_json = report_path.parent / "reviews" / f"{review['review_id']}.json"
    review_md = report_path.parent / "reviews" / f"{review['review_id']}.md"

    assert first_exit != 0
    assert first_stderr.startswith("error:")
    assert review_json.exists()
    assert review_md.exists()

    class SuccessStore:
        def __init__(self, path: Path):
            self.path = Path(path)
            self.calls: list[dict[str, object]] = []

        def index_daily_review(self, row):
            self.calls.append(dict(row))

        def close(self):
            return None

    success_store = SuccessStore(db_path)
    monkeypatch.setattr(module, "DuckDBStore", lambda path: success_store)
    second_exit = module.main(
        [
            "--db",
            str(db_path),
            "--root",
            str(tmp_path),
            "--report-json",
            str(report_path),
            "--evaluation-horizon-trading-days",
            "3",
            "--review-date",
            REVIEW_DATE.isoformat(),
        ],
        now=datetime(2026, 8, 27, 8, 30, 0, 654321, tzinfo=UTC),
    )

    assert second_exit == 0
    assert len(success_store.calls) == 1
    assert (
        json.loads(review_json.read_text(encoding="utf-8"))["review_id"]
        == review["review_id"]
    )


def test_review_signals_cli_does_not_touch_network_or_fetch_layers(
    tmp_path, monkeypatch
):
    module = importlib.import_module("tools.review_signals")
    report = _cli_report()
    output_root = tmp_path / "data" / "reports" / "daily"
    report_path = _write_report_json(output_root, report)
    db_path = tmp_path / "panfeng.duckdb"
    db_path.write_bytes(b"")
    _write_test_config(tmp_path, db_path=db_path)
    pending_review = _build_review(
        report,
        review_date=PENDING_REVIEW_DATE,
        realized_bars={
            "002185.SZ": [
                _bar(
                    date(2026, 8, 27), open_price=11.6, high=12.2, low=11.4, close=12.0
                )
            ]
        },
    )

    monkeypatch.setattr(
        module, "_load_trading_dates", lambda *args, **kwargs: TRADING_DATES
    )
    monkeypatch.setattr(
        module,
        "_load_realized_bars",
        lambda *args, **kwargs: {
            "002185.SZ": [
                _bar(
                    date(2026, 8, 27), open_price=11.6, high=12.2, low=11.4, close=12.0
                )
            ]
        },
    )
    monkeypatch.setattr(
        module, "build_signal_review", lambda *args, **kwargs: pending_review
    )
    monkeypatch.setattr(
        module,
        "open_snapshot_store",
        lambda *_args, **_kwargs: _fake_open_snapshot_store(db_path),
    )

    class FakeStore:
        def __init__(self, path: Path):
            self.path = Path(path)

        def index_daily_review(self, row):
            return None

        def close(self):
            return None

    monkeypatch.setattr(module, "DuckDBStore", lambda path: FakeStore(path))

    import socket
    import urllib.request
    import tools.a_share_intraday_probe as probe_module

    def boom(*_args, **_kwargs):
        raise AssertionError("network/fetch path should not be reached")

    monkeypatch.setattr(socket, "socket", boom)
    monkeypatch.setattr(urllib.request, "urlopen", boom, raising=False)
    monkeypatch.setattr(probe_module, "fetch_tencent", boom)
    monkeypatch.setattr(probe_module, "fetch_eastmoney", boom)

    exit_code = module.main(
        [
            "--db",
            str(db_path),
            "--root",
            str(tmp_path),
            "--report-json",
            str(report_path),
            "--evaluation-horizon-trading-days",
            "3",
            "--review-date",
            PENDING_REVIEW_DATE.isoformat(),
        ],
        now=datetime(2026, 8, 27, 8, 30, 0, 654321, tzinfo=UTC),
    )

    assert exit_code == 0
    assert (
        report_path.parent / "reviews" / f"{pending_review['review_id']}.json"
    ).exists()


def test_review_signals_cli_real_duckdb_smoke_writes_review_and_index(tmp_path, capsys):
    module = importlib.import_module("tools.review_signals")
    report = _cli_report()
    output_root = tmp_path / "data" / "reports" / "daily"
    report_path = _write_report_json(output_root, report)
    db_path = tmp_path / "panfeng.duckdb"
    _write_test_config(tmp_path, db_path=db_path)
    _seed_review_market_data(db_path)

    exit_code = module.main(
        [
            "--db",
            str(db_path),
            "--root",
            str(tmp_path),
            "--report-json",
            str(report_path),
            "--evaluation-horizon-trading-days",
            "3",
            "--review-date",
            REVIEW_DATE.isoformat(),
        ],
        now=datetime(2026, 8, 27, 8, 30, 0, 654321, tzinfo=UTC),
    )
    stdout = capsys.readouterr().out.strip()

    assert exit_code == 0
    payload = json.loads(stdout)
    review_id = payload["review_id"]
    review_json = report_path.parent / "reviews" / f"{review_id}.json"
    review_md = report_path.parent / "reviews" / f"{review_id}.md"
    assert payload["status"] == "complete"
    assert review_json.exists()
    assert review_md.exists()

    review = json.loads(review_json.read_text(encoding="utf-8"))
    assert review["review_id"] == review_id
    assert review["summary"]["confirmed_count"] == 1
    assert review["reviewed_signals"][0]["review_result"] == "confirmed"

    with DuckDBStore(db_path) as store:
        row = store.connection.execute(
            """
            SELECT report_id, review_date, evaluation_horizon_trading_days, confirmed_count, pending_count, json_path, markdown_path
            FROM daily_reviews
            WHERE review_id = ?
            """,
            [review_id],
        ).fetchone()
    assert row == (
        report["report_id"],
        REVIEW_DATE,
        3,
        1,
        0,
        f"data/reports/daily/{SIGNAL_DATE.isoformat()}/{report['report_id']}/reviews/{review_id}.json",
        f"data/reports/daily/{SIGNAL_DATE.isoformat()}/{report['report_id']}/reviews/{review_id}.md",
    )


def test_review_signals_cli_rejects_report_outside_canonical_daily_output_root(
    tmp_path, capsys
):
    module = importlib.import_module("tools.review_signals")
    report = _cli_report()
    report_path = _write_report_json(tmp_path / "daily", report)
    db_path = tmp_path / "panfeng.duckdb"
    db_path.write_bytes(b"")
    _write_test_config(tmp_path, db_path=db_path)

    exit_code = module.main(
        [
            "--db",
            str(db_path),
            "--root",
            str(tmp_path),
            "--report-json",
            str(report_path),
            "--evaluation-horizon-trading-days",
            "3",
            "--review-date",
            REVIEW_DATE.isoformat(),
        ]
    )
    stderr = capsys.readouterr().err.strip()

    assert exit_code == 2
    assert stderr.startswith("error:")
    assert "\n" not in stderr
    assert "Traceback" not in stderr


def test_review_validator_accepts_fund_provenance_only_for_etf_candidates():
    etf_candidate = _candidate(
        "159652.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["range_ma5_pullback"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    stock_candidate = _candidate(
        "002185.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["range_ma5_pullback"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    etf_report = _report(
        [etf_candidate], final_actions=[_final_action(etf_candidate, rank=1)]
    )
    stock_report = _report(
        [stock_candidate], final_actions=[_final_action(stock_candidate, rank=1)]
    )

    accepted_etf = _build_review(
        etf_report,
        realized_bars={
            "159652.SZ": [
                _bar(
                    date(2026, 8, 27),
                    open_price=11.3,
                    high=12.6,
                    low=11.2,
                    close=12.4,
                    provenance="fund_daily_bars:2026-08-27",
                )
            ]
        },
    )
    rejected_etf = _build_review(
        etf_report,
        realized_bars={
            "159652.SZ": [
                _bar(
                    date(2026, 8, 27),
                    open_price=11.3,
                    high=12.6,
                    low=11.2,
                    close=12.4,
                    provenance="daily_bars:2026-08-27",
                )
            ]
        },
    )
    rejected_stock = _build_review(
        stock_report,
        realized_bars={
            "002185.SZ": [
                _bar(
                    date(2026, 8, 27),
                    open_price=11.3,
                    high=12.6,
                    low=11.2,
                    close=12.4,
                    provenance="fund_daily_bars:2026-08-27",
                )
            ]
        },
    )

    assert accepted_etf["reviewed_signals"][0]["review_result"] == "confirmed"
    assert rejected_etf["reviewed_signals"][0]["review_result"] == "pending"
    assert (
        "review_missing_realized_bar"
        in rejected_etf["reviewed_signals"][0]["review_reason_codes"]
    )
    assert rejected_stock["reviewed_signals"][0]["review_result"] == "pending"
    assert (
        "review_missing_realized_bar"
        in rejected_stock["reviewed_signals"][0]["review_reason_codes"]
    )


def test_review_signals_cli_etf_smoke_preserves_fund_daily_bars_provenance(
    tmp_path, capsys
):
    module = importlib.import_module("tools.review_signals")
    report = _cli_report(code="159652.SZ")
    output_root = tmp_path / "data" / "reports" / "daily"
    report_path = _write_report_json(output_root, report)
    db_path = tmp_path / "panfeng.duckdb"
    _write_test_config(tmp_path, db_path=db_path)
    _seed_review_market_data(db_path, code="159652.SZ", bar_table="fund_daily_bars")

    exit_code = module.main(
        [
            "--db",
            str(db_path),
            "--root",
            str(tmp_path),
            "--report-json",
            str(report_path),
            "--evaluation-horizon-trading-days",
            "3",
            "--review-date",
            REVIEW_DATE.isoformat(),
        ],
        now=datetime(2026, 8, 27, 8, 30, 0, 654321, tzinfo=UTC),
    )
    stdout = capsys.readouterr().out.strip()

    assert exit_code == 0
    review_id = json.loads(stdout)["review_id"]
    review_json = report_path.parent / "reviews" / f"{review_id}.json"
    review = json.loads(review_json.read_text(encoding="utf-8"))
    assert review["reviewed_signals"][0]["review_result"] == "confirmed"


def test_review_signals_loads_realized_etf_bars_from_akshare_fallback(tmp_path):
    module = importlib.import_module("tools.review_signals")
    report = _cli_report(code="159652.SZ")
    candidate = report["opportunity_pool"]["candidates"][0]
    candidate["source_status"]["daily"]["observations"] = [
        {
            "source": "akshare",
            "status": "available",
            "checked_at": f"{SIGNAL_DATE.isoformat()}T15:00:00+00:00",
            "last_success_at": f"{SIGNAL_DATE.isoformat()}T15:00:00+00:00",
            "provider": "fund_etf_hist_sina",
            "requested_adjust": "none",
            "effective_adjust": "none",
            "error": None,
            "data_date": SIGNAL_DATE.isoformat(),
        }
    ]
    db_path = tmp_path / "panfeng.duckdb"
    _write_test_config(tmp_path, db_path=db_path)
    _seed_review_market_data(db_path, code="159652.SZ", bar_table="fund_daily_bars")
    with DuckDBStore(db_path) as store:
        store.connection.execute(
            "UPDATE fund_daily_bars SET source = 'akshare', adjust = 'none' WHERE thscode = '159652.SZ'"
        )
        trading_dates = (
            SIGNAL_DATE,
            date(2026, 8, 27),
            date(2026, 8, 29),
            date(2026, 9, 1),
        )
        realized = module._load_realized_bars(
            store,
            report,
            signal_trade_date=SIGNAL_DATE,
            review_date=REVIEW_DATE,
            horizon=3,
            trading_dates=trading_dates,
        )

    assert realized["159652.SZ"]
    assert realized["159652.SZ"][0]["source"] == "akshare"
    assert realized["159652.SZ"][0]["adjust"] == "none"


def test_review_validator_uses_fixed_watchlist_asset_type_for_000603_stock():
    candidate = _candidate(
        "000603.SZ",
        classification="today_actionable",
        signal_stage="right_side_confirmed",
        action_strength="actionable",
        reason_codes=["range_ma5_pullback"],
        entry_band={"low": 11.0, "high": 11.5},
    )
    report = _report(
        [candidate],
        final_actions=[_final_action(candidate, rank=1)],
        fixed_watchlist=[
            {
                "code": "000603.SZ",
                "name": "name-000603.SZ",
                "asset_type": "stock",
                "groups": ["metals"],
                "data_date": SIGNAL_DATE.isoformat(),
                "source": "hithink",
                "close": 11.2,
                "signal_classification": candidate["classification"],
                "watch_status": "watch",
                "reason_codes": ["signal_not_evaluated"],
            }
        ],
    )

    review = _build_review(
        report,
        realized_bars={
            "000603.SZ": [
                _bar(
                    date(2026, 8, 27),
                    open_price=11.3,
                    high=12.6,
                    low=11.2,
                    close=12.4,
                    provenance="daily_bars:2026-08-27",
                )
            ]
        },
    )

    assert review["reviewed_signals"][0]["review_result"] == "confirmed"


def test_review_signals_rejects_missing_fixed_watchlist_asset_type(tmp_path):
    module = importlib.import_module("tools.review_signals")
    report = _cli_report(code="000603.SZ")
    report["fixed_watchlist"] = [
        {
            "code": "000603.SZ",
            "name": "name-000603.SZ",
            "groups": ["metals"],
            "data_date": SIGNAL_DATE.isoformat(),
            "source": "hithink",
            "close": 11.2,
            "signal_classification": "today_actionable",
            "watch_status": "watch",
            "reason_codes": ["signal_not_evaluated"],
        }
    ]
    db_path = tmp_path / "panfeng.duckdb"
    _write_test_config(tmp_path, db_path=db_path)
    _seed_review_market_data(db_path, code="000603.SZ")
    with (
        DuckDBStore(db_path) as store,
        pytest.raises(ValueError, match="fixed_watchlist asset_type"),
    ):
        module._load_realized_bars(
            store,
            report,
            signal_trade_date=SIGNAL_DATE,
            review_date=REVIEW_DATE,
            horizon=3,
            trading_dates=(
                SIGNAL_DATE,
                date(2026, 8, 27),
                date(2026, 8, 29),
                date(2026, 9, 1),
            ),
        )


def test_review_signals_rejects_duplicate_fixed_watchlist_codes(tmp_path):
    module = importlib.import_module("tools.review_signals")
    report = _cli_report(code="000603.SZ")
    report["fixed_watchlist"] = [
        {
            "code": "000603.SZ",
            "name": "name-000603.SZ",
            "asset_type": "stock",
            "groups": ["metals"],
            "data_date": SIGNAL_DATE.isoformat(),
            "source": "hithink",
            "close": 11.2,
            "signal_classification": "today_actionable",
            "watch_status": "watch",
            "reason_codes": ["signal_not_evaluated"],
        },
        {
            "code": "000603.SZ",
            "name": "name-000603.SZ",
            "asset_type": "stock",
            "groups": ["metals"],
            "data_date": SIGNAL_DATE.isoformat(),
            "source": "hithink",
            "close": 11.2,
            "signal_classification": "today_actionable",
            "watch_status": "watch",
            "reason_codes": ["signal_not_evaluated"],
        },
    ]
    db_path = tmp_path / "panfeng.duckdb"
    _write_test_config(tmp_path, db_path=db_path)
    _seed_review_market_data(db_path, code="000603.SZ")
    with (
        DuckDBStore(db_path) as store,
        pytest.raises(ValueError, match="duplicate fixed_watchlist code"),
    ):
        module._load_realized_bars(
            store,
            report,
            signal_trade_date=SIGNAL_DATE,
            review_date=REVIEW_DATE,
            horizon=3,
            trading_dates=(
                SIGNAL_DATE,
                date(2026, 8, 27),
                date(2026, 8, 29),
                date(2026, 9, 1),
            ),
        )


def test_review_signals_rejects_conflicting_fixed_watchlist_asset_types(tmp_path):
    module = importlib.import_module("tools.review_signals")
    report = _cli_report(code="000603.SZ")
    report["fixed_watchlist"] = [
        {
            "code": "000603.SZ",
            "name": "name-000603.SZ",
            "asset_type": "stock",
            "groups": ["metals"],
            "data_date": SIGNAL_DATE.isoformat(),
            "source": "hithink",
            "close": 11.2,
            "signal_classification": "today_actionable",
            "watch_status": "watch",
            "reason_codes": ["signal_not_evaluated"],
        },
        {
            "code": "000603.SZ",
            "name": "name-000603.SZ",
            "asset_type": "index",
            "groups": ["indices"],
            "data_date": SIGNAL_DATE.isoformat(),
            "source": "hithink",
            "close": 11.2,
            "signal_classification": "today_actionable",
            "watch_status": "watch",
            "reason_codes": ["signal_not_evaluated"],
        },
    ]
    db_path = tmp_path / "panfeng.duckdb"
    _write_test_config(tmp_path, db_path=db_path)
    _seed_review_market_data(db_path, code="000603.SZ")
    with (
        DuckDBStore(db_path) as store,
        pytest.raises(ValueError, match="conflicting fixed_watchlist asset_type"),
    ):
        module._load_realized_bars(
            store,
            report,
            signal_trade_date=SIGNAL_DATE,
            review_date=REVIEW_DATE,
            horizon=3,
            trading_dates=(
                SIGNAL_DATE,
                date(2026, 8, 27),
                date(2026, 8, 29),
                date(2026, 9, 1),
            ),
        )
