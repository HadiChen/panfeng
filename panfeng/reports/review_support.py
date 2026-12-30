"""Shared DB/coercion helpers used by the review engine and its orchestrators.

Both the review orchestrator and the current close-report review CLI use these
helpers; they are extracted verbatim so no behavior changes.
"""

from __future__ import annotations

from datetime import date, datetime
import math
from typing import Any

from panfeng.storage.duckdb_store import DuckDBStore


def _load_trading_dates(
    store: DuckDBStore, *, start: date, end: date
) -> tuple[date, ...]:
    rows = store.connection.execute(
        """
        SELECT DISTINCT trade_date
        FROM index_daily_bars
        WHERE thscode = ?
          AND trade_date >= ?
          AND trade_date <= ?
          AND source = ?
        ORDER BY trade_date ASC
        """,
        ["000001.SH", start, end, "hithink"],
    ).fetchall()
    return tuple(_coerce_sql_date(row[0], field="trading_date") for row in rows)


def _coerce_sql_date(value: Any, *, field: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise ValueError(f"{field} must be a date")


def _coerce_sql_datetime(value: Any, *, field: str) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    raise ValueError(f"{field} must be a datetime")


def _string(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _finite_positive_float(value: Any, *, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a positive finite number")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a positive finite number") from exc
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"{field} must be a positive finite number")
    return number
