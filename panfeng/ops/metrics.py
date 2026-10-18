"""Operations metrics collector (P3-2 / TODO:754, 767).

Derives the persisted monitoring series from artifacts that already exist —
never from a live network call.  Every metric row records where its number
came from; a missing source produces a row with ``metric_value=None`` and an
explicit ``source_absent`` detail, never a fabricated zero.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any

METRIC_SOURCE_SUCCESS_RATE = "source_success_rate"
METRIC_SOURCE_DATE_DRIFT = "source_date_drift_days"
METRIC_SOURCE_STATUS_FLAPS = "source_status_flaps"
METRIC_CANDIDATE_COUNT = "candidate_count"
METRIC_EXECUTABLE_COUNT = "executable_count"
METRIC_STRATEGY_SIGNAL_FREQUENCY = "strategy_signal_frequency"
METRIC_MUTUALLY_EXCLUSIVE_CONFLICTS = "mutually_exclusive_action_conflicts"
METRIC_T1_ERRORS = "t1_errors"
METRIC_LAYER_LATENCY = "latency_seconds"

_REVIEW_COUNT_KEYS = {
    "confirmed": "confirmed_count",
    "missed": "missed_count",
    "false_positive": "false_positive_count",
    "pending_review": "pending_count",
    "ambiguous": "ambiguous_count",
    "blocked": "blocked_count",
}


def collect_operations_metrics(
    *,
    trade_date: str,
    session: str,
    run_id: str,
    heartbeat_steps: Sequence[Mapping[str, Any]] | None,
    source_status_rows: Sequence[Mapping[str, Any]],
    source_status_history_rows: Sequence[Mapping[str, Any]],
    signal_rows: Sequence[Mapping[str, Any]],
    strategy_candidates: Sequence[Mapping[str, Any]] | None,
    daily_review: Mapping[str, Any] | None,
    conflict_resolutions: Sequence[Mapping[str, Any]] | None,
    t1_error_count: int | None,
    collected_at: datetime,
) -> list[dict[str, Any]]:
    """Build the metric rows for one (trade_date, session, run_id)."""

    trade_day = _parse_date(trade_date, field="trade_date")
    rows: list[dict[str, Any]] = []

    def _add(
        metric_key: str,
        value: float | None,
        detail: Mapping[str, Any],
    ) -> None:
        rows.append(
            {
                "trade_date": trade_day.isoformat(),
                "session": session,
                "metric_key": metric_key,
                "metric_value": value,
                "detail": dict(detail),
                "run_id": run_id,
                "created_at": collected_at,
            }
        )

    _collect_source_metrics(
        _add, trade_day, source_status_rows, source_status_history_rows
    )
    _collect_latency_metrics(_add, heartbeat_steps)
    _collect_signal_metrics(_add, signal_rows, strategy_candidates)
    _collect_review_metrics(_add, daily_review)
    _collect_conflict_metrics(_add, conflict_resolutions)
    _collect_t1_metrics(_add, t1_error_count)
    return rows


def collect_operations_metrics_from_store(
    store: Any,
    *,
    trade_date: str,
    session: str = "close",
    run_id: str,
    heartbeat_payload: Mapping[str, Any] | None,
    close_report: Mapping[str, Any] | None,
    t1_error_count: int | None,
    collected_at: datetime | None = None,
) -> list[dict[str, Any]]:
    """Assemble collector inputs from a DuckDBStore and frozen artifacts.

    ``close_report`` is the parsed ``report.json`` of the day's close bundle
    (for strategy_candidates / conflict_resolutions).  ``heartbeat_payload``
    is the parsed heartbeat JSON of the automation run.  Everything is read
    from persisted state; no network, no refresh.
    """

    day = _parse_date(trade_date, field="trade_date")
    source_status_rows = _rows_as_dicts(
        store.connection.execute(
            """SELECT thscode, data_kind, source, status, checked_at, last_success_at,
                      data_date
               FROM source_status"""
        ).fetchall(),
        (
            "thscode",
            "data_kind",
            "source",
            "status",
            "checked_at",
            "last_success_at",
            "data_date",
        ),
    )
    history_cutoff = datetime.combine(day + timedelta(days=1), datetime.min.time())
    history_rows = _rows_as_dicts(
        store.connection.execute(
            """SELECT thscode, data_kind, source, status, checked_at
               FROM source_status_history
               WHERE checked_at < ? AND checked_at >= ?
               ORDER BY thscode, data_kind, source, checked_at""",
            [history_cutoff, datetime.combine(day, datetime.min.time())],
        ).fetchall(),
        ("thscode", "data_kind", "source", "status", "checked_at"),
    )
    signal_rows = _rows_as_dicts(
        store.connection.execute(
            """SELECT report_id, code, trade_date, classification, action_strength,
                      signal_stage, executable
               FROM signals
               WHERE trade_date = ?""",
            [day.isoformat()],
        ).fetchall(),
        (
            "report_id",
            "code",
            "trade_date",
            "classification",
            "action_strength",
            "signal_stage",
            "executable",
        ),
    )
    review_rows = _rows_as_dicts(
        store.connection.execute(
            """SELECT review_id, confirmed_count, missed_count, false_positive_count,
                      pending_count, ambiguous_count, blocked_count
               FROM daily_reviews
               WHERE review_date = ?
               ORDER BY review_id""",
            [day.isoformat()],
        ).fetchall(),
        (
            "review_id",
            "confirmed_count",
            "missed_count",
            "false_positive_count",
            "pending_count",
            "ambiguous_count",
            "blocked_count",
        ),
    )
    daily_review = review_rows[-1] if review_rows else None
    steps: list[Mapping[str, Any]] | None = None
    if isinstance(heartbeat_payload, Mapping):
        raw_steps = heartbeat_payload.get("steps")
        if isinstance(raw_steps, list):
            steps = [step for step in raw_steps if isinstance(step, Mapping)]
    strategy_candidates: list[Mapping[str, Any]] | None = None
    conflict_resolutions: list[Mapping[str, Any]] | None = None
    if isinstance(close_report, Mapping):
        candidates = close_report.get("strategy_candidates")
        if isinstance(candidates, list):
            strategy_candidates = [
                item for item in candidates if isinstance(item, Mapping)
            ]
        conflicts = close_report.get("conflict_resolutions")
        if isinstance(conflicts, list):
            conflict_resolutions = [
                item for item in conflicts if isinstance(item, Mapping)
            ]
    return collect_operations_metrics(
        trade_date=day.isoformat(),
        session=session,
        run_id=run_id,
        heartbeat_steps=steps,
        source_status_rows=source_status_rows,
        source_status_history_rows=history_rows,
        signal_rows=signal_rows,
        strategy_candidates=strategy_candidates,
        daily_review=daily_review,
        conflict_resolutions=conflict_resolutions,
        t1_error_count=t1_error_count,
        collected_at=collected_at or datetime.now(timezone.utc),
    )


def _collect_source_metrics(
    add,
    trade_day: date,
    source_status_rows: Sequence[Mapping[str, Any]],
    source_status_history_rows: Sequence[Mapping[str, Any]],
) -> None:
    today_rows = [row for row in source_status_rows if _row_data_date(row) == trade_day]
    if today_rows:
        ok = sum(1 for row in today_rows if str(row.get("status", "")) == "ok")
        add(
            METRIC_SOURCE_SUCCESS_RATE,
            round(ok / len(today_rows), 6),
            {
                "source": "source_status",
                "checked_rows": len(today_rows),
                "ok_rows": ok,
            },
        )
        drifts: dict[str, int] = {}
        max_drift = 0
        for row in today_rows:
            data_date = _row_data_date(row)
            if data_date is None:
                continue
            drift = abs((trade_day - data_date).days)
            key = f"{row.get('thscode')}:{row.get('data_kind')}:{row.get('source')}"
            drifts[key] = drift
            max_drift = max(max_drift, drift)
        add(
            METRIC_SOURCE_DATE_DRIFT,
            float(max_drift),
            {
                "source": "source_status",
                "per_series": dict(sorted(drifts.items())),
            },
        )
    else:
        add(
            METRIC_SOURCE_SUCCESS_RATE,
            None,
            {
                "status": "source_absent",
                "source": "source_status",
                "reason": f"no source_status rows with data_date={trade_day.isoformat()}",
            },
        )
        add(
            METRIC_SOURCE_DATE_DRIFT,
            None,
            {"status": "source_absent", "source": "source_status"},
        )

    if source_status_history_rows:
        series: dict[str, list[str]] = {}
        for row in source_status_history_rows:
            key = f"{row.get('thscode')}:{row.get('data_kind')}:{row.get('source')}"
            series.setdefault(key, []).append(str(row.get("status", "")))
        per_series = {
            key: sum(1 for left, right in zip(states, states[1:]) if left != right)
            for key, states in sorted(series.items())
        }
        add(
            METRIC_SOURCE_STATUS_FLAPS,
            float(sum(per_series.values())),
            {
                "source": "source_status_history",
                "window": trade_day.isoformat(),
                "per_series": per_series,
            },
        )
    else:
        add(
            METRIC_SOURCE_STATUS_FLAPS,
            None,
            {
                "status": "source_absent",
                "source": "source_status_history",
                "window": trade_day.isoformat(),
            },
        )


def _collect_latency_metrics(add, heartbeat_steps) -> None:
    if not heartbeat_steps:
        add(
            f"{METRIC_LAYER_LATENCY}:pipeline",
            None,
            {"status": "source_absent", "source": "heartbeat.steps"},
        )
        return
    total = 0.0
    per_layer: dict[str, float] = {}
    missing: list[str] = []
    for step in heartbeat_steps:
        layer = str(step.get("layer", "")).strip()
        started = _parse_datetime(step.get("started_at"))
        finished = _parse_datetime(step.get("finished_at"))
        if not layer or started is None or finished is None:
            if layer:
                missing.append(layer)
            continue
        seconds = (finished - started).total_seconds()
        if seconds < 0:
            missing.append(layer)
            continue
        per_layer[layer] = round(seconds, 3)
        total += seconds
    for layer, seconds in sorted(per_layer.items()):
        add(
            f"{METRIC_LAYER_LATENCY}:{layer}",
            seconds,
            {"source": "heartbeat.steps"},
        )
    add(
        f"{METRIC_LAYER_LATENCY}:pipeline",
        round(total, 3),
        {
            "source": "heartbeat.steps",
            "layers": sorted(per_layer),
            "unmeasurable_layers": sorted(set(missing)),
        },
    )


def _collect_signal_metrics(add, signal_rows, strategy_candidates) -> None:
    total = len(signal_rows)
    executable = sum(1 for row in signal_rows if row.get("executable") in (True, 1))
    add(
        METRIC_CANDIDATE_COUNT,
        float(total),
        {"source": "signals", "trade_date_scope": True},
    )
    add(
        METRIC_EXECUTABLE_COUNT,
        float(executable),
        {"source": "signals", "trade_date_scope": True},
    )
    if strategy_candidates is None:
        add(
            f"{METRIC_STRATEGY_SIGNAL_FREQUENCY}:*",
            None,
            {
                "status": "source_absent",
                "source": "close_report.strategy_candidates",
            },
        )
        return
    counts: dict[str, int] = {}
    for candidate in strategy_candidates:
        strategy_id = str(candidate.get("strategy_id", "")).strip()
        if not strategy_id:
            strategy_id = "<missing>"
        counts[strategy_id] = counts.get(strategy_id, 0) + 1
    if not counts:
        add(
            f"{METRIC_STRATEGY_SIGNAL_FREQUENCY}:*",
            0.0,
            {
                "source": "close_report.strategy_candidates",
                "note": "empty candidate list on the trade date",
            },
        )
        return
    for strategy_id, count in sorted(counts.items()):
        add(
            f"{METRIC_STRATEGY_SIGNAL_FREQUENCY}:{strategy_id}",
            float(count),
            {"source": "close_report.strategy_candidates"},
        )


def _collect_review_metrics(add, daily_review) -> None:
    if daily_review is None:
        for name in _REVIEW_COUNT_KEYS:
            add(
                name,
                None,
                {"status": "source_absent", "source": "daily_reviews"},
            )
        return
    review_id = str(daily_review.get("review_id", ""))
    for name, field in _REVIEW_COUNT_KEYS.items():
        value = daily_review.get(field)
        add(
            name,
            None if value is None else float(value),
            {"source": "daily_reviews", "review_id": review_id},
        )


def _collect_conflict_metrics(add, conflict_resolutions) -> None:
    if conflict_resolutions is None:
        add(
            METRIC_MUTUALLY_EXCLUSIVE_CONFLICTS,
            None,
            {
                "status": "source_absent",
                "source": "close_report.conflict_resolutions",
            },
        )
        return
    add(
        METRIC_MUTUALLY_EXCLUSIVE_CONFLICTS,
        float(len(conflict_resolutions)),
        {
            "source": "close_report.conflict_resolutions",
            "symbols": [str(item.get("symbol", "")) for item in conflict_resolutions],
        },
    )


def _collect_t1_metrics(add, t1_error_count) -> None:
    if t1_error_count is None:
        add(
            METRIC_T1_ERRORS,
            None,
            {
                "status": "source_absent",
                "source": "paper_round.reconcile.violations",
                "reason": "no paper round artifact for the trade date",
            },
        )
        return
    add(
        METRIC_T1_ERRORS,
        float(t1_error_count),
        {"source": "paper_round.reconcile.violations"},
    )


def _row_data_date(row: Mapping[str, Any]) -> date | None:
    value = row.get("data_date")
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


def _parse_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return None


def _parse_date(value: str, *, field: str) -> date:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be an ISO date string")
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO date string") from exc


def _rows_as_dicts(
    raw_rows: Sequence[Sequence[Any]], columns: tuple[str, ...]
) -> list[dict[str, Any]]:
    return [dict(zip(columns, row)) for row in raw_rows]
