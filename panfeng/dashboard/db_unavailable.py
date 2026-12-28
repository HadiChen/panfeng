"""Fail-closed semantics for read-only DuckDB access in the local dashboard.

An absent database file or an unmigrated/missing table is the documented empty
state for the read-only dashboard (``/api/v1/health`` reports
``database_readable=false``).  A database file that *exists* but cannot be
opened or queried — writer lock held by ``fetch_hithink`` / a decision run,
corrupted file, IO error — is an operational failure and must never be
disguised as zero rows.
"""

from __future__ import annotations

from pathlib import Path

import duckdb


class DashboardDatabaseUnavailableError(RuntimeError):
    """Existing database is unreadable or a query failed (503)."""


def connect_read_only(database_path: str | Path) -> duckdb.DuckDBPyConnection | None:
    """Return ``None`` only when the file does not exist; fail closed otherwise."""

    path = Path(database_path)
    if not path.exists():
        return None
    try:
        return duckdb.connect(str(path), read_only=True)
    except duckdb.Error as exc:
        raise DashboardDatabaseUnavailableError(
            f"database is unavailable: {exc}"
        ) from exc


def raise_for_query_error(exc: duckdb.Error) -> None:
    """Fail closed on IO/lock/schema errors; let missing tables stay empty state."""

    if not isinstance(exc, duckdb.CatalogException):
        raise DashboardDatabaseUnavailableError(
            f"database query failed: {exc}"
        ) from exc
