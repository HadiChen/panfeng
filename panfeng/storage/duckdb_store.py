"""DuckDB schema and idempotent writes for normalized market data."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any

import duckdb
import pandas as pd

from panfeng.contracts import (
    CandidateClassification,
    DecisionStatus,
    Session,
)
from panfeng.data.facts import DailyBarFact, FrozenRunInputManifest
from panfeng.data.source_status import SourceObservation, evaluate, observation_issue

if TYPE_CHECKING:
    # Imported for the annotation only.  ``panfeng.portfolio`` re-exports
    # ``account``, which imports this module, so importing it at module level
    # here would be circular.
    from panfeng.portfolio.suspension import SuspensionCalendar, SuspensionWindow


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS symbols (
  thscode VARCHAR PRIMARY KEY,
  ticker VARCHAR NOT NULL,
  market VARCHAR NOT NULL,
  asset_type VARCHAR NOT NULL,
  name VARCHAR,
  source VARCHAR NOT NULL,
  updated_at TIMESTAMP NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_bars (
  thscode VARCHAR NOT NULL,
  trade_date DATE NOT NULL,
  open DOUBLE,
  high DOUBLE,
  low DOUBLE,
  close DOUBLE,
  volume BIGINT,
  turnover DOUBLE,
  source VARCHAR NOT NULL,
  adjust VARCHAR,
  timestamp BIGINT,
  ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (thscode, trade_date, source, adjust)
);
CREATE TABLE IF NOT EXISTS minute_bars (
  thscode VARCHAR NOT NULL,
  timestamp TIMESTAMP NOT NULL,
  open DOUBLE,
  high DOUBLE,
  low DOUBLE,
  close DOUBLE,
  volume BIGINT,
  turnover DOUBLE,
  source VARCHAR NOT NULL,
  ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (thscode, timestamp, source)
);
CREATE TABLE IF NOT EXISTS sector_snapshots (
  thscode VARCHAR NOT NULL,
  trade_date DATE NOT NULL,
  name VARCHAR,
  last_price DOUBLE,
  price_change_ratio_pct DOUBLE,
  source VARCHAR NOT NULL,
  timestamp BIGINT,
  ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (thscode, trade_date, source)
);
CREATE TABLE IF NOT EXISTS limit_up_pool (
  trade_date DATE NOT NULL,
  thscode VARCHAR NOT NULL,
  name VARCHAR,
  last_price DOUBLE,
  continue_day_cnt INTEGER,
  seal_money DOUBLE,
  limit_up_time VARCHAR,
  source VARCHAR NOT NULL,
  timestamp BIGINT,
  ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (trade_date, thscode, source)
);
CREATE TABLE IF NOT EXISTS limit_down_pool (
  trade_date DATE NOT NULL,
  thscode VARCHAR NOT NULL,
  name VARCHAR,
  last_price DOUBLE,
  continue_day_cnt INTEGER,
  seal_money DOUBLE,
  limit_down_time VARCHAR,
  source VARCHAR NOT NULL,
  timestamp BIGINT,
  ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (trade_date, thscode, source)
);
CREATE TABLE IF NOT EXISTS raw_ingestions (
  raw_path VARCHAR PRIMARY KEY,
  source VARCHAR NOT NULL,
  command VARCHAR NOT NULL,
  requested_at TIMESTAMP NOT NULL,
  ok BOOLEAN NOT NULL,
  error_message VARCHAR
);
CREATE TABLE IF NOT EXISTS report_runs (
  report_id VARCHAR PRIMARY KEY,
  trade_date DATE NOT NULL,
  session VARCHAR NOT NULL,
  generated_at TIMESTAMP NOT NULL,
  decision_status VARCHAR NOT NULL,
  schema_version INTEGER NOT NULL,
  input_digest VARCHAR NOT NULL,
  snapshot_path VARCHAR NOT NULL,
  json_path VARCHAR NOT NULL,
  markdown_path VARCHAR NOT NULL
);
CREATE TABLE IF NOT EXISTS signals (
  report_id VARCHAR NOT NULL,
  code VARCHAR NOT NULL,
  trade_date DATE NOT NULL,
  classification VARCHAR NOT NULL,
  action_strength VARCHAR NOT NULL,
  signal_stage VARCHAR NOT NULL,
  executable BOOLEAN NOT NULL,
  artifact_path VARCHAR NOT NULL,
  PRIMARY KEY (report_id, code)
);
CREATE TABLE IF NOT EXISTS daily_reviews (
  review_id VARCHAR PRIMARY KEY,
  report_id VARCHAR NOT NULL,
  review_date DATE NOT NULL,
  evaluation_horizon_trading_days INTEGER NOT NULL,
  confirmed_count INTEGER NOT NULL,
  missed_count INTEGER NOT NULL,
  false_positive_count INTEGER NOT NULL,
  pending_count INTEGER NOT NULL,
  ambiguous_count INTEGER NOT NULL,
  blocked_count INTEGER NOT NULL,
  json_path VARCHAR NOT NULL,
  markdown_path VARCHAR NOT NULL
);
CREATE TABLE IF NOT EXISTS source_status (
  thscode VARCHAR NOT NULL,
  data_kind VARCHAR NOT NULL,
  source VARCHAR NOT NULL,
  status VARCHAR NOT NULL,
  checked_at TIMESTAMP NOT NULL,
  last_success_at TIMESTAMP,
  provider VARCHAR,
  requested_adjust VARCHAR,
  effective_adjust VARCHAR,
  error_message VARCHAR,
  data_date DATE,
  content_hash VARCHAR,
  PRIMARY KEY (thscode, data_kind, source)
);
"""

DAILY_BAR_COPY_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS {table} (
  thscode VARCHAR NOT NULL,
  trade_date DATE NOT NULL,
  open DOUBLE,
  high DOUBLE,
  low DOUBLE,
  close DOUBLE,
  volume BIGINT,
  turnover DOUBLE,
  source VARCHAR NOT NULL,
  adjust VARCHAR NOT NULL,
  timestamp BIGINT,
  ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (thscode, trade_date, source, adjust)
)
"""

DATA_TABLES = {
    "daily_bars",
    "index_daily_bars",
    "fund_daily_bars",
    "minute_bars",
    "sector_snapshots",
    "limit_up_pool",
    "limit_down_pool",
    "auction_snapshot",
    "stock_universe",
    "valuation_snapshots",
    "fundamentals_snapshots",
    "industry_index_meta",
    "etf_meta",
    "industry_etf_map",
}
ALL_TABLES = DATA_TABLES | {
    "symbols",
    "raw_ingestions",
    "report_runs",
    "signals",
    "daily_reviews",
    "source_status",
    "fact_provenance",
    "ml_shadow_ledger",
}
IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SYMBOL_PATTERN = re.compile(r"^[0-9]{6}\.(?:SH|SZ)$")
UTC = timezone.utc
# P0-2: these three were literal re-declarations of contracts vocabularies;
# they now derive from the single source.  ACTION_STRENGTHS / SIGNAL_STAGES
# are prescan vocabularies kept verbatim for byte-compatible persistence
# validation (no contracts counterpart).
REPORT_SESSIONS = {session.value for session in Session}
DECISION_STATUSES = {status.value for status in DecisionStatus}
CLASSIFICATIONS = {status.value for status in CandidateClassification}
ACTION_STRENGTHS = {"actionable", "small_watch", "hold_manage", "delete", "no_chase"}
SIGNAL_STAGES = {
    "right_side_confirmed",
    "pre_launch",
    "repair_watch",
    "acceleration_climax",
    "retreat",
    "unclassified",
    "unavailable",
}


def _naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError("source timestamps must be timezone-aware")
    return value.astimezone(UTC).replace(tzinfo=None)


def _validate_identifier(value: Any, label: str) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError(f"invalid SQL identifier for {label}: {value!r}")
    return value


def _text_identifier(value: Any, label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a non-empty string")
    stripped = value.strip()
    if (
        not stripped
        or any(ch.isspace() for ch in stripped)
        or "/" in stripped
        or "\\" in stripped
    ):
        raise ValueError(f"{label} must be a non-empty string")
    return stripped


def _enum(value: Any, allowed: set[str], *, field: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(f"invalid {field}: {value!r}")
    return value


def _non_negative_int(value: Any, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} must be a non-negative integer")
    if value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _positive_int(value: Any, *, field: str) -> int:
    result = _non_negative_int(value, field=field)
    if result <= 0:
        raise ValueError(f"{field} must be a positive integer")
    return result


def _bool(value: Any, *, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field} must be a boolean")
    return value


def _non_empty_text(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value.strip()


def _optional_text(value: Any, *, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string or null")
    stripped = value.strip()
    return stripped or None


def _optional_finite_float(value: Any, *, field: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a finite number or null")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{field} must be a finite number or null")
    return number


def _finite_float(value: Any, *, field: str) -> float:
    number = _optional_finite_float(value, field=field)
    if number is None:
        raise ValueError(f"{field} must be a finite number")
    return number


def _iso_date(value: Any, *, field: str) -> date:
    if isinstance(value, datetime):
        raise ValueError(f"{field} must be an ISO date")
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO date") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{field} must be an ISO date")
    return parsed


def _aware_timestamp(value: Any, *, field: str) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{field} must be timezone-aware")
        return value
    if not isinstance(value, str):
        raise ValueError(f"{field} must be timezone-aware")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be timezone-aware") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return parsed


def _relative_path(value: Any, *, field: str) -> str:
    if not isinstance(value, (str, Path)):
        raise ValueError(f"{field} must be a relative path")
    text = value if isinstance(value, str) else str(value)
    stripped = text.strip()
    if not stripped or stripped != text:
        raise ValueError(f"{field} must be a relative path")
    candidate = Path(stripped)
    if (
        candidate.is_absolute()
        or candidate.anchor
        or stripped.startswith("~")
        or stripped == "."
        or stripped.startswith("./")
        or stripped.startswith(".\\")
        or "\\" in stripped
        or ":" in stripped
        or any(part in {"..", "."} for part in candidate.parts)
    ):
        raise ValueError(f"{field} must be a relative path")
    return stripped


def _symbol(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or SYMBOL_PATTERN.fullmatch(value) is None:
        raise ValueError(f"{field} must be a valid symbol")
    return value


def _report_run_row(row: Mapping[str, Any]) -> dict[str, Any]:
    generated_at = _aware_timestamp(
        row.get("generated_at"), field="generated_at"
    ).astimezone(UTC)
    return {
        "report_id": _text_identifier(row.get("report_id"), "report_id"),
        "trade_date": _iso_date(row.get("trade_date"), field="trade_date"),
        "session": _enum(row.get("session"), REPORT_SESSIONS, field="session"),
        "generated_at": generated_at,
        "decision_status": _enum(
            row.get("decision_status"), DECISION_STATUSES, field="decision_status"
        ),
        "schema_version": _positive_int(
            row.get("schema_version"), field="schema_version"
        ),
        "input_digest": _text_identifier(row.get("input_digest"), "input_digest"),
        "snapshot_path": _relative_path(
            row.get("snapshot_path"), field="snapshot_path"
        ),
        "json_path": _relative_path(row.get("json_path"), field="json_path"),
        "markdown_path": _relative_path(
            row.get("markdown_path"), field="markdown_path"
        ),
    }


def _signal_row(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "report_id": _text_identifier(row.get("report_id"), "report_id"),
        "code": _symbol(row.get("code"), field="code"),
        "trade_date": _iso_date(row.get("trade_date"), field="trade_date"),
        "classification": _enum(
            row.get("classification"), CLASSIFICATIONS, field="classification"
        ),
        "action_strength": _enum(
            row.get("action_strength"), ACTION_STRENGTHS, field="action_strength"
        ),
        "signal_stage": _enum(
            row.get("signal_stage"), SIGNAL_STAGES, field="signal_stage"
        ),
        "executable": _bool(row.get("executable"), field="executable"),
        "artifact_path": _relative_path(
            row.get("artifact_path"), field="artifact_path"
        ),
    }


def _daily_review_row(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "review_id": _text_identifier(row.get("review_id"), "review_id"),
        "report_id": _text_identifier(row.get("report_id"), "report_id"),
        "review_date": _iso_date(row.get("review_date"), field="review_date"),
        "evaluation_horizon_trading_days": _positive_int(
            row.get("evaluation_horizon_trading_days"),
            field="evaluation_horizon_trading_days",
        ),
        "confirmed_count": _non_negative_int(
            row.get("confirmed_count"), field="confirmed_count"
        ),
        "missed_count": _non_negative_int(
            row.get("missed_count"), field="missed_count"
        ),
        "false_positive_count": _non_negative_int(
            row.get("false_positive_count"), field="false_positive_count"
        ),
        "pending_count": _non_negative_int(
            row.get("pending_count"), field="pending_count"
        ),
        "ambiguous_count": _non_negative_int(
            row.get("ambiguous_count"), field="ambiguous_count"
        ),
        "blocked_count": _non_negative_int(
            row.get("blocked_count"), field="blocked_count"
        ),
        "json_path": _relative_path(row.get("json_path"), field="json_path"),
        "markdown_path": _relative_path(
            row.get("markdown_path"), field="markdown_path"
        ),
    }


def _stored_report_run_row(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "report_id": row[0],
        "trade_date": row[1],
        "session": row[2],
        "generated_at": row[3].replace(tzinfo=UTC) if row[3] is not None else None,
        "decision_status": row[4],
        "schema_version": row[5],
        "input_digest": row[6],
        "snapshot_path": row[7],
        "json_path": row[8],
        "markdown_path": row[9],
    }


def _stored_signal_row(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "report_id": row[0],
        "code": row[1],
        "trade_date": row[2],
        "classification": row[3],
        "action_strength": row[4],
        "signal_stage": row[5],
        "executable": row[6],
        "artifact_path": row[7],
    }


def _stored_daily_review_row(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "review_id": row[0],
        "report_id": row[1],
        "review_date": row[2],
        "evaluation_horizon_trading_days": row[3],
        "confirmed_count": row[4],
        "missed_count": row[5],
        "false_positive_count": row[6],
        "pending_count": row[7],
        "ambiguous_count": row[8],
        "blocked_count": row[9],
        "json_path": row[10],
        "markdown_path": row[11],
    }


def _migration_name(path: Path) -> str:
    return path.name


def _load_sql(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _fact_provenance_row(
    manifest: FrozenRunInputManifest,
    fact: DailyBarFact,
) -> dict[str, Any]:
    return {
        "run_id": manifest.run_id,
        "manifest_digest": manifest.digest,
        "fact_key": fact.fact_key,
        "thscode": fact.thscode,
        "asset_type": fact.asset_type,
        "data_kind": fact.data_kind,
        "source": fact.source,
        "requested_at": fact.requested_at,
        "checked_at": fact.checked_at,
        "as_of": fact.as_of,
        "data_date": _iso_date(fact.data_date, field="data_date")
        if fact.data_date is not None
        else None,
        "timezone": fact.timezone,
        "requested_adjust": fact.requested_adjust,
        "effective_adjust": fact.effective_adjust,
        "raw_path": fact.raw_path,
        "raw_content_hash": fact.raw_content_hash,
        "reason_codes_json": json.dumps(list(fact.reason_codes), ensure_ascii=False),
        "open": fact.open,
        "high": fact.high,
        "low": fact.low,
        "close": fact.close,
        "volume": fact.volume,
        "turnover": fact.turnover,
        "timestamp_ms": fact.timestamp_ms,
    }


def _stored_fact_provenance_row(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "run_id": row[0],
        "manifest_digest": row[1],
        "fact_key": row[2],
        "thscode": row[3],
        "asset_type": row[4],
        "data_kind": row[5],
        "source": row[6],
        "requested_at": row[7].replace(tzinfo=UTC) if row[7] is not None else None,
        "checked_at": row[8].replace(tzinfo=UTC) if row[8] is not None else None,
        "as_of": row[9].replace(tzinfo=UTC) if row[9] is not None else None,
        "data_date": row[10],
        "timezone": row[11],
        "requested_adjust": row[12],
        "effective_adjust": row[13],
        "raw_path": row[14],
        "raw_content_hash": row[15],
        "reason_codes_json": row[16],
        "open": row[17],
        "high": row[18],
        "low": row[19],
        "close": row[20],
        "volume": row[21],
        "turnover": row[22],
        "timestamp_ms": row[23],
    }


def _daily_bar_fact_from_stored(stored: Mapping[str, Any]) -> DailyBarFact:
    return DailyBarFact(
        fact_key=stored["fact_key"],
        thscode=stored["thscode"],
        asset_type=stored["asset_type"],
        data_kind=stored["data_kind"],
        source=stored["source"],
        requested_at=stored["requested_at"],
        checked_at=stored["checked_at"],
        as_of=stored["as_of"],
        data_date=(
            stored["data_date"].isoformat() if stored["data_date"] is not None else None
        ),
        timezone=stored["timezone"],
        requested_adjust=stored["requested_adjust"],
        effective_adjust=stored["effective_adjust"],
        raw_path=stored["raw_path"],
        raw_content_hash=stored["raw_content_hash"],
        reason_codes=tuple(json.loads(stored["reason_codes_json"])),
        open=stored["open"],
        high=stored["high"],
        low=stored["low"],
        close=stored["close"],
        volume=stored["volume"],
        turnover=stored["turnover"],
        timestamp_ms=stored["timestamp_ms"],
    )


def _ensure_matching_row(
    existing: Mapping[str, Any], incoming: Mapping[str, Any], *, conflict_label: str
) -> None:
    if existing != incoming:
        raise ValueError(f"immutable {conflict_label} conflict")


def _execute_transaction(connection: duckdb.DuckDBPyConnection, body) -> None:
    connection.execute("BEGIN TRANSACTION")
    try:
        body()
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise


def _daily_bar_copy_table_info(
    connection: duckdb.DuckDBPyConnection, table: str
) -> list[tuple[Any, ...]]:
    return connection.execute(f"PRAGMA table_info('{table}')").fetchall()


def _daily_bar_copy_schema_matches(
    connection: duckdb.DuckDBPyConnection, table: str
) -> bool:
    result = connection.execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = ?",
        [table],
    ).fetchone()
    if result is None:
        raise AssertionError("duckdb fetchone returned no row")
    exists = result[0]
    if not exists:
        return False
    rows = _daily_bar_copy_table_info(connection, table)
    expected = {
        "thscode": (1, 1),
        "trade_date": (1, 2),
        "open": (0, 3),
        "high": (0, 4),
        "low": (0, 5),
        "close": (0, 6),
        "volume": (0, 7),
        "turnover": (0, 8),
        "source": (1, 9),
        "adjust": (1, 4),
        "timestamp": (0, 11),
        "ingested_at": (1, 12),
    }
    if len(rows) != len(expected):
        return False
    for row in rows:
        name = row[1]
        if name not in expected:
            return False
        notnull, pk = expected[name]
        if row[3] != notnull or row[5] != pk:
            return False
    return True


def _migrate_daily_bar_copy_table(
    connection: duckdb.DuckDBPyConnection, table: str
) -> None:
    _validate_identifier(table, "table")
    legacy = f"{table}__legacy"
    result = connection.execute(
        f"""SELECT CASE
                WHEN EXISTS (
                    SELECT 1 FROM {table}
                    WHERE thscode IS NULL OR trade_date IS NULL OR source IS NULL OR adjust IS NULL
                    LIMIT 1
                ) THEN 'null key'
                WHEN EXISTS (
                    SELECT 1
                    FROM {table}
                    GROUP BY thscode, trade_date, source, adjust
                    HAVING COUNT(*) > 1
                    LIMIT 1
                ) THEN 'duplicate key'
                ELSE NULL
            END"""
    ).fetchone()
    if result is None:
        raise AssertionError("duckdb fetchone returned no row")
    issue = result[0]
    if issue is not None:
        raise ValueError(f"legacy {table} {issue}")
    connection.execute("BEGIN TRANSACTION")
    try:
        connection.execute(f"ALTER TABLE {table} RENAME TO {legacy}")
        connection.execute(DAILY_BAR_COPY_TABLE_SQL.format(table=table))
        connection.execute(
            f"""INSERT INTO {table}
                SELECT thscode, trade_date, open, high, low, close, volume, turnover, source, adjust, timestamp, ingested_at
                FROM {legacy}"""
        )
        connection.execute(f"DROP TABLE {legacy}")
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise


_GAP_ISLAND_SQL = """
WITH bounds AS (
    SELECT thscode, min(trade_date) AS lo, max(trade_date) AS hi
    FROM daily_bars
    GROUP BY thscode
),
market AS (
    SELECT trade_date, row_number() OVER (ORDER BY trade_date) AS seq
    FROM (SELECT DISTINCT trade_date FROM daily_bars)
),
missing AS (
    SELECT b.thscode, m.trade_date, m.seq
    FROM bounds b
    JOIN market m ON m.trade_date BETWEEN b.lo AND b.hi
    WHERE NOT EXISTS (
        SELECT 1 FROM daily_bars d
        WHERE d.thscode = b.thscode AND d.trade_date = m.trade_date
    )
),
islanded AS (
    SELECT thscode, trade_date,
           seq - row_number() OVER (PARTITION BY thscode ORDER BY seq) AS island
    FROM missing
)
SELECT thscode, min(trade_date), max(trade_date), count(*)
FROM islanded
GROUP BY thscode, island
ORDER BY thscode, min(trade_date)
"""


def infer_suspension_windows(
    connection: duckdb.DuckDBPyConnection,
) -> tuple[SuspensionWindow, ...]:
    """Windows guessed from a symbol having no bar while the market traded.

    Only inside the span the symbol is actually tracked for.  Without that
    bound a symbol that was simply never fetched for three years reads as
    suspended for three years.

    Consecutive missing sessions collapse into one window (gap-and-islands over
    a numbered market calendar, so weekends and holidays do not split a run).
    """
    from panfeng.portfolio.suspension import SOURCE_INFERRED, SuspensionWindow

    rows = connection.execute(_GAP_ISLAND_SQL).fetchall()
    return tuple(
        SuspensionWindow(
            symbol=str(symbol),
            start_date=start,
            end_date=end,
            duration_kind="inferred_no_bar",
            reason=f"no bar on {days} session(s) while the market traded",
            source_kind=SOURCE_INFERRED,
        )
        for symbol, start, end, days in rows
    )


def load_suspension_calendar(
    connection: duckdb.DuckDBPyConnection,
    *,
    infer_from_bars: bool = True,
) -> SuspensionCalendar:
    """Every suspension window known to ``connection``, in two kinds.

    * ``reported`` - what the data source literally said, from
      suspension_events.
    * ``inferred`` - sessions where the market traded and this symbol had no
      bar, inside the span it is tracked for.  A failed fetch looks identical,
      so an inferred window is caution rather than evidence.

    The two are kept distinguishable on each window instead of being blended,
    so a reader can separate hard evidence from caution and a better data
    source can replace the inferred half without disturbing the rest.

    Inferring is on by default because being wrong here costs in one direction
    only: without it, a suspended lot reads as sellable.

    Takes a bare connection rather than a store so the portfolio layer can load
    it from the same handle it replays the account with - no second connection,
    and no chance of reading a different database.
    """
    from panfeng.portfolio.suspension import SuspensionCalendar, SuspensionWindow

    rows = connection.execute(
        """
        SELECT symbol, start_date, end_date, expected_resume_date,
               duration_kind, reason
        FROM suspension_events
        """
    ).fetchall()
    windows = [
        SuspensionWindow(
            symbol=str(row[0]),
            start_date=row[1],
            end_date=row[2],
            expected_resume_date=row[3],
            duration_kind=str(row[4] or ""),
            reason=str(row[5] or ""),
        )
        for row in rows
    ]
    if not infer_from_bars:
        return SuspensionCalendar(windows=tuple(windows))
    # A reported window wins over an inferred one starting the same day: what
    # the source said beats what we guessed.
    reported = {(item.symbol, item.start_date) for item in windows}
    for window in infer_suspension_windows(connection):
        if (window.symbol, window.start_date) not in reported:
            windows.append(window)
    return SuspensionCalendar(windows=tuple(windows))


def _sha256_file(raw_path: str) -> str | None:
    """The digest the fact layer cites, or ``None`` if the file is gone.

    Same spelling as the fact layer's own hash — ``sha256:<hex>`` — so the two
    can be compared without a translation step that could disagree.
    """
    path = Path(raw_path)
    try:
        content = path.read_bytes()
    except (OSError, ValueError):
        return None
    return "sha256:" + hashlib.sha256(content).hexdigest()


class DuckDBStore:
    def __init__(self, path: str | Path, *, read_only: bool = False):
        self.path = Path(path)
        self.read_only = read_only
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = duckdb.connect(str(self.path), read_only=read_only)

    def initialize(self) -> None:
        if self.read_only:
            return
        self.connection.execute(SCHEMA_SQL)
        for table in ("index_daily_bars", "fund_daily_bars"):
            if _daily_bar_copy_schema_matches(self.connection, table):
                continue
            result = self.connection.execute(
                "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = ?",
                [table],
            ).fetchone()
            if result is None:
                raise AssertionError("duckdb fetchone returned no row")
            if result[0]:
                _migrate_daily_bar_copy_table(self.connection, table)
            else:
                self.connection.execute(DAILY_BAR_COPY_TABLE_SQL.format(table=table))
        self.connection.execute(
            "ALTER TABLE source_status ADD COLUMN IF NOT EXISTS data_date DATE"
        )
        self.connection.execute(
            "ALTER TABLE source_status ADD COLUMN IF NOT EXISTS content_hash VARCHAR"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent / "migrations" / "001_fact_provenance.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent / "migrations" / "002_portfolio.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent
            / "migrations"
            / "003_point_in_time_inputs.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent / "migrations" / "004_portfolio_fee.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent / "migrations" / "005_suspension.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent
            / "migrations"
            / "006_portfolio_annotations.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent / "migrations" / "007_position_states.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent
            / "migrations"
            / "008_raw_ingestion_digest.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent
            / "migrations"
            / "009_indicator_snapshots.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent
            / "migrations"
            / "010_extended_indicators.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent / "migrations" / "011_chip_indicators.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent / "migrations" / "012_p2_4_indicators.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent
            / "migrations"
            / "013_chip_source_observations.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent / "migrations" / "014_p2_5_research.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent
            / "migrations"
            / "015_sentiment_snapshots.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent / "migrations" / "016_position_profiles.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent
            / "migrations"
            / "017_operations_metrics.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent
            / "migrations"
            / "018_sector_memberships.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent
            / "migrations"
            / "019_stop_state_history.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent / "migrations" / "020_factor_family.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent / "migrations" / "021_rotation_family.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent / "migrations" / "022_risk_policy.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent / "migrations" / "023_delisted_universe.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent / "migrations" / "024_auction_snapshot.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent
            / "migrations"
            / "025_stop_policy_adjustments.sql"
        )
        self._apply_sql_migration(
            Path(__file__).resolve().parent / "migrations" / "026_ml_shadow_ledger.sql"
        )

    def _apply_sql_migration(self, migration_path: Path) -> None:
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (name VARCHAR PRIMARY KEY, applied_at TIMESTAMP NOT NULL)"
        )
        name = _migration_name(migration_path)
        existing = self.connection.execute(
            "SELECT 1 FROM schema_migrations WHERE name = ?",
            [name],
        ).fetchone()
        if existing is None:
            self.connection.execute(_load_sql(migration_path))
            self.connection.execute(
                "INSERT INTO schema_migrations VALUES (?, ?)",
                [name, datetime.now(timezone.utc)],
            )
            return
        # Already applied: do nothing.  The fall-through that used to be here
        # re-executed the SQL on every open, which only went unnoticed because
        # every earlier migration happened to be idempotent.  A migration that
        # is not (an ALTER TABLE, say) failed on the second open of any store,
        # and a migration whose application had crashed halfway would have been
        # re-run anyway — which is the case this branch exists to handle, and
        # the unrecorded one is handled by the branch above.

    def read_latest_stock_universe(
        self, as_of: date, *, source: str = "hithink"
    ) -> list[dict[str, Any]]:
        """Latest universe snapshot rows visible on ``as_of`` (fail-closed empty)."""

        result = self.connection.execute(
            """
            SELECT u.*
            FROM stock_universe u
            JOIN (
                SELECT max(as_of_date) AS latest FROM stock_universe
                WHERE source = ? AND as_of_date <= ?
            ) latest ON u.as_of_date = latest.latest
            WHERE u.source = ?
            """,
            [source, as_of, source],
        )
        columns = [desc[0] for desc in result.description]
        return [dict(zip(columns, row)) for row in result.fetchall()]

    def read_latest_valuations(
        self, as_of: date, *, source: str = "hithink"
    ) -> dict[str, dict[str, Any]]:
        """Per-symbol latest valuation snapshot with ``as_of_date <= as_of``."""

        result = self.connection.execute(
            """
            SELECT v.*
            FROM valuation_snapshots v
            JOIN (
                SELECT thscode, max(as_of_date) AS latest
                FROM valuation_snapshots
                WHERE source = ? AND as_of_date <= ?
                GROUP BY thscode
            ) latest
              ON v.thscode = latest.thscode AND v.as_of_date = latest.latest
            WHERE v.source = ?
            """,
            [source, as_of, source],
        )
        columns = [desc[0] for desc in result.description]
        return {row[0]: dict(zip(columns, row)) for row in result.fetchall()}

    def read_latest_fundamentals(
        self, as_of: date, *, source: str = "hithink"
    ) -> dict[str, dict[str, Any]]:
        """Per-symbol latest fundamentals report visible on ``as_of``.

        Visibility is first-fetch as-of only (see migration 020 header): a row
        is returned only when its ``as_of_date <= as_of``; no report-period
        back-dating is ever applied.
        """

        result = self.connection.execute(
            """
            SELECT * EXCLUDE (rn)
            FROM (
                -- 先限可见（as_of_date <= 查询日），再在可见集内取最新报告期：
                -- 否则未来日期的报告期会赢得 max(report_period)，再被外层
                -- as_of 过滤清空，反而看不到更早就可见的旧报告（可见性回归）。
                -- ROW_NUMBER 保证同一报告期多 as_of 行时确定性取最新一版。
                SELECT *,
                       ROW_NUMBER() OVER (
                           PARTITION BY thscode
                           ORDER BY report_period DESC, as_of_date DESC
                       ) AS rn
                FROM fundamentals_snapshots
                WHERE source = ? AND as_of_date <= ?
            ) f
            WHERE f.rn = 1
            """,
            [source, as_of],
        )
        columns = [desc[0] for desc in result.description]
        return {row[0]: dict(zip(columns, row)) for row in result.fetchall()}

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> "DuckDBStore":
        if not self.read_only:
            self.initialize()
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def upsert_symbols(self, symbols: Iterable[Any], source: str = "config") -> None:
        rows = [
            (
                s.thscode,
                s.ticker,
                s.market,
                s.asset_type,
                None,
                source,
                datetime.now(timezone.utc),
            )
            for s in symbols
        ]
        if rows:
            self.connection.executemany(
                """INSERT OR REPLACE INTO symbols
                (thscode,ticker,market,asset_type,name,source,updated_at)
                VALUES (?,?,?,?,?,?,?)""",
                rows,
            )

    def write_dataframe(
        self, table: str, frame: pd.DataFrame, key_columns: list[str]
    ) -> int:
        if table not in DATA_TABLES:
            raise ValueError(f"unsupported table: {table}")
        if frame.empty:
            return 0
        _validate_identifier(table, "table")
        if not key_columns:
            raise ValueError("key_columns must not be empty")
        for column in frame.columns:
            _validate_identifier(column, "column")
        for key in key_columns:
            _validate_identifier(key, "key column")
        columns = list(frame.columns)
        temp_name = f"_incoming_{table}"
        self.connection.register(temp_name, frame)
        try:
            self.connection.execute("BEGIN TRANSACTION")
            try:
                self.connection.execute(
                    f"DELETE FROM {table} USING {temp_name} incoming WHERE "
                    + " AND ".join(
                        f"{table}.{key} IS NOT DISTINCT FROM incoming.{key}"
                        for key in key_columns
                    )
                )
                self.connection.execute(
                    f"INSERT INTO {table} ({', '.join(columns)}) SELECT {', '.join(columns)} FROM {temp_name}"
                )
                self.connection.execute("COMMIT")
            except Exception:
                self.connection.execute("ROLLBACK")
                raise
            return len(frame)
        finally:
            self.connection.unregister(temp_name)

    def delete_where(self, table: str, predicates: Mapping[str, Any]) -> int:
        """Delete rows matching exact column-equality predicates (fail-closed).

        Only data tables are addressable and empty predicates are refused —
        a blanket DELETE must never be reachable through this helper.  Used by
        snapshot-style ingests that must fully replace one source's rows.
        """
        if table not in DATA_TABLES:
            raise ValueError(f"unsupported table: {table}")
        if not predicates:
            raise ValueError("refusing to delete without predicates")
        _validate_identifier(table, "table")
        clauses: list[str] = []
        params: list[Any] = []
        for column, value in predicates.items():
            _validate_identifier(column, "column")
            clauses.append(f"{column} IS NOT DISTINCT FROM ?")
            params.append(value)
        statement = f"DELETE FROM {table} WHERE " + " AND ".join(clauses)
        deleted = self.connection.execute(statement, params).fetchone()
        return int(deleted[0]) if deleted else 0

    def record_raw_ingestion(
        self,
        raw_path: str,
        source: str,
        command: str,
        ok: bool,
        error_message: str | None = None,
        content_hash: str | None = None,
    ) -> None:
        """Record an ingestion, and how to recognise it again.

        ``content_hash`` is the digest the fact layer cites as
        ``raw:<digest>``.  Storing it here is what turns that citation into a
        trace: without it, going from a report's raw reference back to the file
        means re-hashing every artifact on disk.
        """
        self.connection.execute(
            "INSERT OR REPLACE INTO raw_ingestions VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                raw_path,
                source,
                command,
                datetime.now(timezone.utc),
                ok,
                error_message,
                content_hash,
            ],
        )

    def backfill_raw_ingestion_digests(self) -> int:
        """Compute the digest for ingestions recorded before the column existed.

        Older rows keep their provenance value but cannot be looked up by hash
        until they are filled in.  A file that has since vanished is left NULL
        rather than being guessed at.
        """
        rows = self.connection.execute(
            "SELECT raw_path FROM raw_ingestions WHERE content_hash IS NULL"
        ).fetchall()
        filled = 0
        for (raw_path,) in rows:
            digest = _sha256_file(raw_path)
            if digest is None:
                continue
            self.connection.execute(
                "UPDATE raw_ingestions SET content_hash = ? WHERE raw_path = ?",
                [digest, raw_path],
            )
            filled += 1
        return filled

    def resolve_raw_path(self, content_hash: str) -> str | None:
        """The file backing a ``raw:<digest>`` evidence reference."""
        row = self.connection.execute(
            "SELECT raw_path FROM raw_ingestions WHERE content_hash = ? LIMIT 1",
            [content_hash],
        ).fetchone()
        return None if row is None else str(row[0])

    _INDICATOR_SNAPSHOT_COLUMNS = (
        "thscode",
        "trade_date",
        "algorithm_version",
        "session",
        "close",
        "ma5",
        "ma10",
        "ma20",
        "ma60",
        "ma5_slope_pct_5d",
        "ma20_slope_pct_5d",
        "ma60_slope_pct_5d",
        "ma5_slope_state",
        "ma20_slope_state",
        "ma60_slope_state",
        "ma5_ma20_cross",
        "ma20_ma60_cross",
        "ma_convergence_score",
        "distance_ma5_pct",
        "distance_ma20_pct",
        "distance_ma60_pct",
        "structure_stage",
        "structure_transition",
        "structure_rule",
        "acceleration_risk",
        "macd_dif",
        "macd_dea",
        "macd_histogram",
        "macd_cross",
        "macd_above_zero_axis",
        "macd_histogram_state",
        "rsi6",
        "rsi14",
        "rsi_state",
        "relative_strength",
        "macd_divergence_kind",
        "rsi_divergence_kind",
        "relative_strength_divergence_kind",
        "extended_indicators_json",
        # --- P2-3 筹码分布（与 009/010 同表同纪律持久化）---
        "chip_status",
        "chip_source",
        "chip_adjustment_mode",
        "chip_algorithm_version",
        "chip_input_digest",
        "chip_price_low",
        "chip_price_high",
        "chip_dense_zone_low",
        "chip_dense_zone_high",
        "chip_dense_zone_share",
        "chip_dense_zone_shift",
        "chip_price_vs_dense_zone",
        "chip_context_json",
        # --- P2-4 布林/VWAP/顶部结构/ATR/量价/VCP/锚定 VWAP ---
        "bollinger_upper",
        "bollinger_lower",
        "bollinger_percent_b",
        "bollinger_middle",
        "bollinger_bandwidth",
        "bollinger_bandwidth_state",
        "bollinger_ride_upper_days",
        "bollinger_outside_band",
        "vwap_20",
        "vwap_distance_pct",
        "top_structure",
        "top_structure_position",
        "top_structure_volume_ratio",
        "high_volume_stalling",
        "atr",
        "atr_pct",
        "volume_price_state",
        "vcp_clues_met",
        "vcp_ma_convergence",
        "vcp_bollinger_squeeze",
        "vcp_range_contraction",
        "vcp_volume_contraction",
        "vcp_breakout_moderate_volume",
        "anchored_vwap",
        "anchored_vwap_kind",
        "anchored_vwap_date",
        "anchored_vwap_distance_pct",
        "computed_at",
    )

    def record_indicator_snapshots(
        self, rows: Iterable[Mapping[str, Any]], *, computed_at: datetime | None = None
    ) -> int:
        """Persist derived indicator snapshots; the first write for a date wins.

        These are derived, recomputable features, but a later refresh of the
        same trade date must not rewrite the stage a previous run recorded -
        downstream reads "the previous trade date's classification" against
        this table, so silent rewrites would move that anchor.  An anti-join
        keeps the write append-only.
        """

        stamp = computed_at or datetime.now(timezone.utc)
        columns = self._INDICATOR_SNAPSHOT_COLUMNS
        placeholders = ", ".join(["?"] * (len(columns) - 1))
        written = 0
        for row in rows:
            values = [row.get(column) for column in columns[:-1]]
            values.append(stamp)
            self.connection.execute(
                f"""
                INSERT INTO indicator_snapshots ({", ".join(columns)})
                SELECT {placeholders}, ?
                WHERE NOT EXISTS (
                    SELECT 1 FROM indicator_snapshots
                    WHERE thscode = ?
                      AND trade_date = ?
                      AND algorithm_version = ?
                )
                """,
                [
                    *values,
                    row.get("thscode"),
                    row.get("trade_date"),
                    row.get("algorithm_version"),
                ],
            )
            written += 1
        return written

    def read_previous_indicator_snapshot(
        self, *, thscode: str, before_date: str
    ) -> Mapping[str, Any] | None:
        """The latest snapshot for a symbol strictly before ``before_date``."""

        cursor = self.connection.execute(
            """
            SELECT * FROM indicator_snapshots
            WHERE thscode = ? AND trade_date < CAST(? AS DATE)
            ORDER BY trade_date DESC
            LIMIT 1
            """,
            [thscode, before_date],
        )
        rows = cursor.fetchall()
        if not rows:
            return None
        names = [item[0] for item in cursor.description]
        return dict(zip(names, rows[0]))

    def read_minute_bars(
        self, *, thscode: str, trade_date: str
    ) -> tuple[str | None, "pd.DataFrame | None"]:
        """One session's minute bars from the single provider that carries ``low``.

        Returns ``(source, frame)``.  ``minute_bars`` can hold several providers
        for the same minute and their coverage is not equal — ``tencent`` rows
        carry no ``high``/``low`` at all — so this picks the provider with the
        most low-carrying bars and returns only that provider's rows.  Mixing two
        providers would both double-count every minute and hide the coverage gap,
        which the intraday VWAP producer deliberately rejects.

        Fail-closed for an auxiliary reading: an unreadable table yields
        ``(None, None)`` rather than raising, because nothing that consumes these
        readings is allowed to move a decision.
        """

        try:
            counts = self.connection.execute(
                """
                SELECT source, COUNT(*) AS bars FROM minute_bars
                WHERE thscode = ? AND CAST(timestamp AS DATE) = CAST(? AS DATE)
                  AND low IS NOT NULL
                GROUP BY source
                ORDER BY bars DESC, source ASC
                """,
                [thscode, trade_date],
            ).fetchall()
            if not counts:
                return None, None
            source = counts[0][0]
            cursor = self.connection.execute(
                """
                SELECT timestamp, high, low, close, volume, turnover, source
                FROM minute_bars
                WHERE thscode = ? AND CAST(timestamp AS DATE) = CAST(? AS DATE)
                  AND source = ? AND low IS NOT NULL
                ORDER BY timestamp
                """,
                [thscode, trade_date, source],
            )
            rows = cursor.fetchall()
        except duckdb.Error:
            return None, None
        if not rows:
            return None, None
        names = [item[0] for item in cursor.description]
        frame = pd.DataFrame(rows, columns=names)
        return source, frame

    _CHIP_SOURCE_COLUMNS = (
        "thscode",
        "source",
        "algorithm_or_endpoint",
        "algorithm_version",
        "adjustment_mode",
        "data_date",
        "status",
        "profit_ratio",
        "avg_cost",
        "cost_90_low",
        "cost_90_high",
        "concentration_90",
        "raw_path",
        "content_hash",
        "fetched_at",
        "error",
    )

    def record_chip_source_observations(
        self, rows: Iterable[Mapping[str, Any]], *, computed_at: datetime | None = None
    ) -> int:
        """Append one row per upstream chip observation; never overwrite.

        Each row is a point-in-time observation of an external chip source with
        its own caliber identity and raw reference.  Appending (instead of
        upserting) is what keeps the observation history replayable: a later
        fetch must not erase what the earlier fetch saw, including failures.
        """

        stamp = computed_at or datetime.now(timezone.utc)
        columns = (*self._CHIP_SOURCE_COLUMNS, "computed_at")
        fetched_index = self._CHIP_SOURCE_COLUMNS.index("fetched_at")
        placeholders = ", ".join(["?"] * len(columns))
        written = 0
        for row in rows:
            values = [row.get(column) for column in columns[:-1]]
            # fetched_at 来自 record.to_dict() 的 ISO 字符串：先归一为 aware
            # datetime，不让隐式 VARCHAR 转换悄悄丢掉偏移。
            raw_fetched_at = values[fetched_index]
            values[fetched_index] = (
                None
                if raw_fetched_at is None
                else _aware_timestamp(raw_fetched_at, field="fetched_at")
            )
            values.append(stamp)
            self.connection.execute(
                f"INSERT INTO chip_source_observations ({', '.join(columns)}) "
                f"VALUES ({placeholders})",
                values,
            )
            written += 1
        return written

    def read_latest_chip_source_observation(
        self,
        *,
        thscode: str,
        source: str,
        endpoint: str,
        adjustment_mode: str,
        before: datetime | None = None,
    ) -> Mapping[str, Any] | None:
        """The newest observation for an exact caliber identity, optional as-of."""

        query = """
            SELECT * FROM chip_source_observations
            WHERE thscode = ? AND source = ?
              AND algorithm_or_endpoint = ? AND adjustment_mode = ?
        """
        parameters: list[Any] = [thscode, source, endpoint, adjustment_mode]
        if before is not None:
            query += " AND fetched_at < ?"
            parameters.append(before)
        query += " ORDER BY fetched_at DESC, computed_at DESC LIMIT 1"
        cursor = self.connection.execute(query, parameters)
        rows = cursor.fetchall()
        if not rows:
            return None
        names = [item[0] for item in cursor.description]
        return dict(zip(names, rows[0]))

    # ------------------------------------------------------------------
    # Sentiment snapshots (P2-5): append-only, one row per observation run.
    # ------------------------------------------------------------------

    def record_sentiment_snapshot(
        self, payload: Mapping[str, Any], *, computed_at: datetime | None = None
    ) -> int:
        stamp = _aware_timestamp(
            computed_at or datetime.now(timezone.utc), field="computed_at"
        )
        try:
            self.connection.execute(
                """
                INSERT INTO sentiment_snapshots (
                    trade_date, status, limit_up_count, limit_down_count,
                    limit_break_count, break_rate_pct, max_ladder_days,
                    ladder_ge_2, ladder_ge_3, seal_money_total, errors_json,
                    algorithm, algorithm_version, pools_json, computed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    payload["trade_date"],
                    payload["status"],
                    payload.get("limit_up_count"),
                    payload.get("limit_down_count"),
                    payload.get("limit_break_count"),
                    payload.get("break_rate_pct"),
                    payload.get("max_ladder_days"),
                    payload.get("ladder_ge_2"),
                    payload.get("ladder_ge_3"),
                    payload.get("seal_money_total"),
                    json.dumps(list(payload.get("errors", ()))),
                    payload["algorithm"],
                    payload["algorithm_version"],
                    json.dumps(payload["pools"]),
                    stamp,
                ],
            )
        except duckdb.ConstraintException as exc:
            raise ValueError(
                "sentiment snapshot rewrite conflict: "
                f"{payload.get('trade_date')} at {stamp.isoformat()} already exists"
            ) from exc
        return 1

    def read_latest_sentiment_snapshot(
        self, *, trade_date: str
    ) -> Mapping[str, Any] | None:
        cursor = self.connection.execute(
            """
            SELECT * FROM sentiment_snapshots
            WHERE trade_date = ? ORDER BY computed_at DESC LIMIT 1
            """,
            [trade_date],
        )
        row = cursor.fetchone()
        if row is None:
            return None
        names = [item[0] for item in cursor.description]
        record = dict(zip(names, row))
        return {
            "trade_date": record["trade_date"],
            "status": record["status"],
            "limit_up_count": record["limit_up_count"],
            "limit_down_count": record["limit_down_count"],
            "limit_break_count": record["limit_break_count"],
            "break_rate_pct": record["break_rate_pct"],
            "max_ladder_days": record["max_ladder_days"],
            "ladder_ge_2": record["ladder_ge_2"],
            "ladder_ge_3": record["ladder_ge_3"],
            "seal_money_total": record["seal_money_total"],
            "errors": json.loads(record["errors_json"]),
            "algorithm": record["algorithm"],
            "algorithm_version": record["algorithm_version"],
            "pools": json.loads(record["pools_json"]),
            "computed_at": record["computed_at"].astimezone(timezone.utc).isoformat(),
        }

    # ------------------------------------------------------------------
    # Research-layer persistence (P2-5): theses and sector views.  Append /
    # identity-checked: the same (thesis_id, version) with different content
    # must fail rather than silently rewrite a frozen research artifact.
    # ------------------------------------------------------------------

    def record_research_thesis(
        self, payload: Mapping[str, Any], *, computed_at: datetime | None = None
    ) -> int:
        stamp = computed_at or datetime.now(timezone.utc)
        try:
            self.connection.execute(
                """
                INSERT INTO research_theses (
                    thesis_id, version, title, scope, horizon,
                    assumptions_json, invalidation_conditions_json, status,
                    created_at, evidence_refs_json, research_only, computed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    payload["thesis_id"],
                    payload["version"],
                    payload["title"],
                    payload["scope"],
                    payload["horizon"],
                    json.dumps(list(payload["assumptions"])),
                    json.dumps(list(payload["invalidation_conditions"])),
                    payload["status"],
                    _aware_timestamp(payload["created_at"], field="created_at"),
                    json.dumps(list(payload["evidence_refs"])),
                    bool(payload.get("research_only", True)),
                    stamp,
                ],
            )
        except duckdb.ConstraintException as exc:
            # 冻结研究工件的同版本重写必须显式语义化：任何上游宽泛的
            # except Exception 都不能把它当普通失败吞掉。
            raise ValueError(
                "research artifact rewrite conflict: "
                f"{payload.get('thesis_id')} version {payload.get('version')} already exists"
            ) from exc
        return 1

    def read_research_thesis(
        self, *, thesis_id: str, version: int | None = None
    ) -> Mapping[str, Any] | None:
        if version is None:
            cursor = self.connection.execute(
                """
                SELECT * FROM research_theses
                WHERE thesis_id = ? ORDER BY version DESC LIMIT 1
                """,
                [thesis_id],
            )
        else:
            cursor = self.connection.execute(
                """
                SELECT * FROM research_theses
                WHERE thesis_id = ? AND version = ?
                """,
                [thesis_id, version],
            )
        row = cursor.fetchone()
        if row is None:
            return None
        names = [item[0] for item in cursor.description]
        record = dict(zip(names, row))
        return {
            "object_type": "research_thesis",
            "thesis_id": record["thesis_id"],
            "version": record["version"],
            "title": record["title"],
            "scope": record["scope"],
            "horizon": record["horizon"],
            "assumptions": json.loads(record["assumptions_json"]),
            "invalidation_conditions": json.loads(
                record["invalidation_conditions_json"]
            ),
            "status": record["status"],
            "created_at": record["created_at"].isoformat(),
            "evidence_refs": json.loads(record["evidence_refs_json"]),
            "research_only": record["research_only"],
        }

    def record_sector_view(
        self, payload: Mapping[str, Any], *, computed_at: datetime | None = None
    ) -> int:
        stamp = computed_at or datetime.now(timezone.utc)
        try:
            self.connection.execute(
                """
                INSERT INTO sector_views (
                    view_id, thesis_id, sector_id, version, trade_date,
                    market_regime, sector_stage, relative_strength,
                    breadth_evidence_json, core_symbols_json, source_gate_json,
                    evidence_refs_json, status, as_of, generated_at,
                    research_only, computed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    payload["view_id"],
                    payload["thesis_id"],
                    payload["sector_id"],
                    payload["version"],
                    payload["trade_date"],
                    payload["market_regime"],
                    payload["sector_stage"],
                    payload.get("relative_strength"),
                    json.dumps(list(payload["breadth_evidence"])),
                    json.dumps(list(payload["core_symbols"])),
                    json.dumps(payload["source_gate"]),
                    json.dumps(list(payload["evidence_refs"])),
                    payload["status"],
                    _aware_timestamp(payload["as_of"], field="as_of"),
                    _aware_timestamp(payload["generated_at"], field="generated_at"),
                    bool(payload.get("research_only", True)),
                    stamp,
                ],
            )
        except duckdb.ConstraintException as exc:
            raise ValueError(
                "research artifact rewrite conflict: "
                f"sector view {payload.get('view_id')} already exists"
            ) from exc
        return 1

    def read_sector_view(self, *, view_id: str) -> Mapping[str, Any] | None:
        cursor = self.connection.execute(
            "SELECT * FROM sector_views WHERE view_id = ?",
            [view_id],
        )
        row = cursor.fetchone()
        if row is None:
            return None
        names = [item[0] for item in cursor.description]
        record = dict(zip(names, row))
        return {
            "object_type": "sector_view",
            "view_id": record["view_id"],
            "thesis_id": record["thesis_id"],
            "sector_id": record["sector_id"],
            "version": record["version"],
            "trade_date": record["trade_date"],
            "market_regime": record["market_regime"],
            "sector_stage": record["sector_stage"],
            "relative_strength": record["relative_strength"],
            "breadth_evidence": json.loads(record["breadth_evidence_json"]),
            "core_symbols": json.loads(record["core_symbols_json"]),
            "source_gate": json.loads(record["source_gate_json"]),
            "evidence_refs": json.loads(record["evidence_refs_json"]),
            "status": record["status"],
            "as_of": record["as_of"].isoformat(),
            "generated_at": record["generated_at"].isoformat(),
            "research_only": record["research_only"],
        }

    def upsert_suspension_events(self, events: Iterable[Mapping[str, Any]]) -> int:
        """Record suspension windows, closing open ones as evidence arrives.

        A window may be *closed* by a later observation (``end_date`` goes from
        NULL to a date) but is never reopened: resuming is one-way, and a row
        that flipped back to open would silently re-lock lots that had already
        unlocked.  That is why an existing ``end_date`` wins over a new one.
        """
        rows = [self._suspension_row(event) for event in events]
        if not rows:
            return 0
        self.connection.executemany(
            """
            INSERT INTO suspension_events (
                symbol, start_date, end_date, expected_resume_date,
                duration_kind, reason, source, observed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (symbol, start_date) DO UPDATE SET
                end_date = COALESCE(suspension_events.end_date, excluded.end_date),
                expected_resume_date = COALESCE(
                    excluded.expected_resume_date,
                    suspension_events.expected_resume_date
                ),
                duration_kind = excluded.duration_kind,
                reason = excluded.reason,
                source = excluded.source,
                observed_at = excluded.observed_at
            """,
            rows,
        )
        return len(rows)

    def load_suspension_calendar(self) -> SuspensionCalendar:
        """Every persisted suspension window, as a per-symbol calendar."""
        return load_suspension_calendar(self.connection)

    @staticmethod
    def _suspension_row(event: Mapping[str, Any]) -> tuple[Any, ...]:
        if not isinstance(event, Mapping):
            raise ValueError("suspension event must be an object")
        start = _iso_date(event.get("start_date"), field="start_date")
        raw_end = event.get("end_date")
        end = None if raw_end is None else _iso_date(raw_end, field="end_date")
        if end is not None and end < start:
            raise ValueError("suspension event ends before it starts")
        raw_resume = event.get("expected_resume_date")
        resume = (
            None
            if raw_resume is None
            else _iso_date(raw_resume, field="expected_resume_date")
        )
        return (
            _symbol(event.get("symbol"), field="symbol"),
            start,
            end,
            resume,
            str(event.get("duration_kind") or ""),
            str(event.get("reason") or ""),
            str(event.get("source") or ""),
            _aware_timestamp(event.get("observed_at"), field="observed_at"),
        )

    def write_source_status(
        self, thscode: str, data_kind: str, observation: Any
    ) -> None:
        """Persist the latest source observation for downstream gates/reports."""

        if not isinstance(observation, SourceObservation):
            raise ValueError("observation must be a SourceObservation")
        if observation.status not in {
            "available",
            "stale",
            "unavailable",
            "conflict",
            "single_source",
            "diverged",
        }:
            raise ValueError(f"unsupported source status: {observation.status}")
        issue = observation_issue(observation)
        if issue is not None:
            raise ValueError(issue)

        source = observation.source.strip().lower()
        last_success_at = observation.last_success_at
        if last_success_at is None:
            previous = self.connection.execute(
                "SELECT last_success_at FROM source_status WHERE thscode = ? AND data_kind = ? AND source = ?",
                [thscode, data_kind, source],
            ).fetchone()
            if previous and previous[0] is not None:
                last_success_at = previous[0].replace(tzinfo=UTC)
        if last_success_at is not None and last_success_at > observation.checked_at:
            raise ValueError("last_success_at cannot be after checked_at")

        values = [
            thscode,
            data_kind,
            source,
            observation.status,
            _naive_utc(observation.checked_at),
            _naive_utc(last_success_at),
            observation.provider,
            observation.requested_adjust,
            observation.effective_adjust,
            observation.error_message,
            observation.data_date,
            observation.content_hash,
        ]
        observation_bytes = json.dumps(
            [
                value.isoformat() if isinstance(value, datetime) else value
                for value in values
            ],
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        observation_id = "sha256:" + hashlib.sha256(observation_bytes).hexdigest()

        def _body() -> None:
            same_time = self.connection.execute(
                """SELECT observation_id FROM source_status_history
                   WHERE thscode = ? AND data_kind = ? AND source = ? AND checked_at = ?""",
                [thscode, data_kind, source, _naive_utc(observation.checked_at)],
            ).fetchone()
            if same_time is not None and same_time[0] != observation_id:
                raise ValueError("immutable source status history conflict")
            history = self.connection.execute(
                "SELECT thscode, data_kind, source, status, checked_at, last_success_at, provider, requested_adjust, effective_adjust, error_message, data_date, content_hash FROM source_status_history WHERE observation_id = ?",
                [observation_id],
            ).fetchone()
            if same_time is None and history is None:
                self.connection.execute(
                    """INSERT INTO source_status_history
                    (observation_id, thscode, data_kind, source, status, checked_at,
                     last_success_at, provider, requested_adjust, effective_adjust,
                     error_message, data_date, content_hash, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    [observation_id, *values, datetime.now(timezone.utc)],
                )
            self.connection.execute(
                """INSERT OR REPLACE INTO source_status
                (thscode, data_kind, source, status, checked_at, last_success_at,
                 provider, requested_adjust, effective_adjust, error_message, data_date,
                 content_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                values,
            )

        _execute_transaction(self.connection, _body)

    def write_source_status_history(
        self,
        thscode: str,
        data_kind: str,
        observation: SourceObservation,
    ) -> None:
        """Append an immutable historical observation without changing current state."""

        if not isinstance(observation, SourceObservation):
            raise ValueError("observation must be a SourceObservation")
        issue = observation_issue(observation)
        if issue is not None:
            raise ValueError(issue)
        source = observation.source.strip().lower()
        values = [
            thscode,
            data_kind,
            source,
            observation.status,
            _naive_utc(observation.checked_at),
            _naive_utc(observation.last_success_at),
            observation.provider,
            observation.requested_adjust,
            observation.effective_adjust,
            observation.error_message,
            observation.data_date,
            observation.content_hash,
        ]
        observation_bytes = json.dumps(
            [
                value.isoformat() if isinstance(value, datetime) else value
                for value in values
            ],
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        observation_id = "sha256:" + hashlib.sha256(observation_bytes).hexdigest()

        def _body() -> None:
            same_time = self.connection.execute(
                """SELECT observation_id FROM source_status_history
                   WHERE thscode = ? AND data_kind = ? AND source = ? AND checked_at = ?""",
                [thscode, data_kind, source, _naive_utc(observation.checked_at)],
            ).fetchone()
            if same_time is not None and same_time[0] != observation_id:
                raise ValueError("immutable source status history conflict")
            if same_time is not None:
                return
            self.connection.execute(
                """INSERT INTO source_status_history
                (observation_id, thscode, data_kind, source, status, checked_at,
                 last_success_at, provider, requested_adjust, effective_adjust,
                 error_message, data_date, content_hash, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [observation_id, *values, datetime.now(timezone.utc)],
            )

        _execute_transaction(self.connection, _body)

    def write_operations_metrics(
        self, rows: Sequence[Mapping[str, Any]]
    ) -> list[dict[str, Any]]:
        """Persist operations metric rows (P3-2 / TODO:754).

        Identity is ``(trade_date, session, metric_key, run_id)``.  Replaying
        the same key with the same value and detail is an idempotent no-op;
        the same key with different content raises (history is never
        overwritten).  Returns the rows that were actually inserted.
        """

        prepared: list[tuple[Any, ...]] = []
        for row in rows:
            if not isinstance(row, Mapping):
                raise ValueError("operations metric rows must be mappings")
            trade_date = str(row.get("trade_date", "")).strip()
            session = str(row.get("session", "")).strip()
            metric_key = str(row.get("metric_key", "")).strip()
            run_id = str(row.get("run_id", "")).strip()
            if not trade_date or not session or not metric_key or not run_id:
                raise ValueError(
                    "operations metrics require trade_date, session, metric_key, run_id"
                )
            metric_value = row.get("metric_value")
            if metric_value is not None:
                if isinstance(metric_value, bool):
                    raise ValueError("operations metric values must be numeric or null")
                metric_value = float(metric_value)
                if metric_value != metric_value or metric_value in {
                    float("inf"),
                    float("-inf"),
                }:
                    raise ValueError("operations metric values must be finite")
            detail = row.get("detail", {})
            if not isinstance(detail, Mapping):
                raise ValueError("operations metric detail must be an object")
            detail_json = json.dumps(
                detail, ensure_ascii=False, sort_keys=True, allow_nan=False
            )
            created_at = row.get("created_at")
            if created_at is None:
                created_at = datetime.now(timezone.utc)
            if not isinstance(created_at, datetime):
                raise ValueError("operations metrics created_at must be a datetime")
            if created_at.tzinfo is None or created_at.utcoffset() is None:
                raise ValueError("operations metrics created_at must be timezone-aware")
            prepared.append(
                (
                    trade_date,
                    session,
                    metric_key,
                    metric_value,
                    detail_json,
                    run_id,
                    _naive_utc(created_at),
                )
            )

        inserted: list[dict[str, Any]] = []

        def _body() -> None:
            for values in prepared:
                existing = self.connection.execute(
                    """SELECT metric_value, detail_json FROM operations_metrics
                       WHERE trade_date = ? AND session = ? AND metric_key = ? AND run_id = ?""",
                    [values[0], values[1], values[2], values[5]],
                ).fetchone()
                if existing is not None:
                    existing_value = existing[0]
                    existing_detail = str(existing[1])
                    same_value = (existing_value is None and values[3] is None) or (
                        existing_value is not None
                        and values[3] is not None
                        and float(existing_value) == values[3]
                    )
                    if not same_value or existing_detail != values[4]:
                        raise ValueError(
                            "immutable operations metrics conflict: "
                            f"{values[0]}/{values[1]}/{values[2]}/{values[5]}"
                        )
                    continue
                self.connection.execute(
                    """INSERT INTO operations_metrics
                       (trade_date, session, metric_key, metric_value, detail_json,
                        run_id, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    list(values),
                )
                inserted.append(
                    {
                        "trade_date": values[0],
                        "session": values[1],
                        "metric_key": values[2],
                        "metric_value": values[3],
                        "detail": json.loads(values[4]),
                        "run_id": values[5],
                    }
                )

        _execute_transaction(self.connection, _body)
        return inserted

    def load_operations_metrics(
        self,
        *,
        trade_date: str | None = None,
        session: str | None = None,
        metric_key: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if trade_date is not None:
            clauses.append("trade_date = ?")
            params.append(trade_date)
        if session is not None:
            clauses.append("session = ?")
            params.append(session)
        if metric_key is not None:
            clauses.append("metric_key = ?")
            params.append(metric_key)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.connection.execute(
            f"""SELECT trade_date, session, metric_key, metric_value, detail_json,
                       run_id, created_at
                FROM operations_metrics {where}
                ORDER BY trade_date, session, metric_key, run_id""",
            params,
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            try:
                detail = json.loads(str(row[4]))
            except json.JSONDecodeError:
                detail = {"_raw": str(row[4])}
            created_at = row[6]
            result.append(
                {
                    "trade_date": row[0],
                    "session": row[1],
                    "metric_key": row[2],
                    "metric_value": row[3],
                    "detail": detail,
                    "run_id": row[5],
                    "created_at": created_at.isoformat()
                    if isinstance(created_at, datetime)
                    else str(created_at),
                }
            )
        return result

    def write_sector_memberships(self, rows: Sequence[Mapping[str, Any]]) -> int:
        """Persist sector memberships (batch 36); idempotent per (as_of, code, sector)."""

        from panfeng.screening.sector_map import SectorMapBlockedError

        written = 0

        def _body() -> None:
            nonlocal written
            for row in rows:
                if not isinstance(row, Mapping):
                    raise SectorMapBlockedError(
                        "sector membership rows must be objects"
                    )
                as_of = row.get("as_of_date")
                thscode = str(row.get("thscode", "")).strip()
                sector_type = str(row.get("sector_type", "")).strip()
                sector_code = str(row.get("sector_code", "")).strip()
                sector_name = row.get("sector_name")
                source = str(row.get("source", "")).strip() or "hithink"
                if not as_of or not thscode or not sector_type or not sector_code:
                    raise SectorMapBlockedError(
                        "sector membership requires as_of_date/thscode/sector_type/sector_code"
                    )
                existing = self.connection.execute(
                    """SELECT sector_name, source FROM sector_memberships
                       WHERE as_of_date = ? AND thscode = ? AND sector_type = ? AND sector_code = ?""",
                    [as_of, thscode, sector_type, sector_code],
                ).fetchone()
                if existing is not None:
                    if (existing[0] or None) != (sector_name or None) or existing[
                        1
                    ] != source:
                        raise SectorMapBlockedError(
                            f"immutable sector membership conflict: {as_of}/{thscode}/{sector_code}"
                        )
                    continue
                self.connection.execute(
                    """INSERT INTO sector_memberships
                       (as_of_date, thscode, sector_type, sector_code, sector_name,
                        source, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    [
                        as_of,
                        thscode,
                        sector_type,
                        sector_code,
                        sector_name,
                        source,
                        datetime.now(timezone.utc),
                    ],
                )
                written += 1

        _execute_transaction(self.connection, _body)
        return written

    def load_sector_memberships(
        self, *, thscode: str, as_of_date: str
    ) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            """SELECT sector_type, sector_code, sector_name, source
               FROM sector_memberships
               WHERE thscode = ? AND as_of_date = ?
               ORDER BY sector_type, sector_code""",
            [thscode, as_of_date],
        ).fetchall()
        return [
            {
                "sector_type": row[0],
                "sector_code": row[1],
                "sector_name": row[2],
                "source": row[3],
            }
            for row in rows
        ]

    def index_daily_report(
        self, run: Mapping[str, Any], signals: Iterable[Mapping[str, Any]]
    ) -> None:
        run_row = _report_run_row(run)
        signal_rows = [_signal_row(item) for item in signals]
        if len({row["code"] for row in signal_rows}) != len(signal_rows):
            raise ValueError("duplicate signal code")
        for row in signal_rows:
            if row["report_id"] != run_row["report_id"]:
                raise ValueError("signal report_id must match report_id")
            if row["trade_date"] != run_row["trade_date"]:
                raise ValueError("signal trade_date must match report_id")
        existing_run = self.connection.execute(
            """SELECT report_id, trade_date, session, generated_at, decision_status, schema_version,
                      input_digest, snapshot_path, json_path, markdown_path
               FROM report_runs
               WHERE report_id = ?""",
            [run_row["report_id"]],
        ).fetchone()
        existing_signals = self.connection.execute(
            """SELECT report_id, code, trade_date, classification, action_strength, signal_stage, executable, artifact_path
               FROM signals
               WHERE report_id = ?
               ORDER BY code""",
            [run_row["report_id"]],
        ).fetchall()
        existing_signal_rows = {
            _stored_signal_row(row)["code"]: _stored_signal_row(row)
            for row in existing_signals
        }

        def _body() -> None:
            if existing_run is not None:
                _ensure_matching_row(
                    _stored_report_run_row(existing_run),
                    run_row,
                    conflict_label="report_id",
                )
                if len(existing_signal_rows) != len(signal_rows):
                    raise ValueError("immutable signal conflict")
                incoming_by_code = {row["code"]: row for row in signal_rows}
                if set(existing_signal_rows) != set(incoming_by_code):
                    raise ValueError("immutable signal conflict")
                for code, existing_row in existing_signal_rows.items():
                    _ensure_matching_row(
                        existing_row, incoming_by_code[code], conflict_label="signal"
                    )
                return

            self.connection.execute(
                """INSERT INTO report_runs
                (report_id, trade_date, session, generated_at, decision_status, schema_version,
                 input_digest, snapshot_path, json_path, markdown_path)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    run_row["report_id"],
                    run_row["trade_date"],
                    run_row["session"],
                    _naive_utc(run_row["generated_at"]),
                    run_row["decision_status"],
                    run_row["schema_version"],
                    run_row["input_digest"],
                    run_row["snapshot_path"],
                    run_row["json_path"],
                    run_row["markdown_path"],
                ],
            )
            for row in signal_rows:
                self.connection.execute(
                    """INSERT INTO signals
                    (report_id, code, trade_date, classification, action_strength, signal_stage, executable, artifact_path)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    [
                        row["report_id"],
                        row["code"],
                        row["trade_date"],
                        row["classification"],
                        row["action_strength"],
                        row["signal_stage"],
                        row["executable"],
                        row["artifact_path"],
                    ],
                )

        _execute_transaction(self.connection, _body)

    def index_daily_review(self, row: Mapping[str, Any]) -> None:
        review_row = _daily_review_row(row)
        existing = self.connection.execute(
            """SELECT review_id, report_id, review_date, evaluation_horizon_trading_days, confirmed_count,
                      missed_count, false_positive_count, pending_count, ambiguous_count, blocked_count,
                      json_path, markdown_path
               FROM daily_reviews
               WHERE review_id = ?""",
            [review_row["review_id"]],
        ).fetchone()

        def _body() -> None:
            if existing is not None:
                _ensure_matching_row(
                    _stored_daily_review_row(existing),
                    review_row,
                    conflict_label="review_id",
                )
                return
            self.connection.execute(
                """INSERT INTO daily_reviews
                (review_id, report_id, review_date, evaluation_horizon_trading_days, confirmed_count,
                 missed_count, false_positive_count, pending_count, ambiguous_count, blocked_count,
                 json_path, markdown_path)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    review_row["review_id"],
                    review_row["report_id"],
                    review_row["review_date"],
                    review_row["evaluation_horizon_trading_days"],
                    review_row["confirmed_count"],
                    review_row["missed_count"],
                    review_row["false_positive_count"],
                    review_row["pending_count"],
                    review_row["ambiguous_count"],
                    review_row["blocked_count"],
                    review_row["json_path"],
                    review_row["markdown_path"],
                ],
            )

        _execute_transaction(self.connection, _body)

    def latest_review_index(self, *, before_or_on: date) -> tuple[Any, ...] | None:
        if isinstance(before_or_on, datetime):
            raise ValueError("before_or_on must be a date")
        if not isinstance(before_or_on, date):
            raise ValueError("before_or_on must be a date")
        return self.connection.execute(
            """SELECT review_id, report_id, review_date, evaluation_horizon_trading_days, confirmed_count,
                      missed_count, false_positive_count, pending_count, ambiguous_count, blocked_count,
                      json_path, markdown_path
               FROM daily_reviews
               WHERE review_date <= ?
               ORDER BY review_date DESC, review_id DESC
               LIMIT 1""",
            [before_or_on],
        ).fetchone()

    def _source_observation_from_storage_row(
        self, row: tuple[Any, ...]
    ) -> SourceObservation:
        return SourceObservation(
            source=row[0],
            status=row[1],
            checked_at=row[2].replace(tzinfo=timezone.utc),
            last_success_at=row[3].replace(tzinfo=timezone.utc) if row[3] else None,
            provider=row[4],
            requested_adjust=row[5],
            effective_adjust=row[6],
            error_message=row[7],
            data_date=row[8].isoformat() if row[8] else None,
            content_hash=row[9],
        )

    def read_source_status(self, thscode: str, data_kind: str) -> list[tuple[Any, ...]]:
        return self.connection.execute(
            """SELECT source, status, checked_at, last_success_at, provider,
                      requested_adjust, effective_adjust, error_message, data_date
               FROM source_status
               WHERE thscode = ? AND data_kind = ?
               ORDER BY source""",
            [thscode, data_kind],
        ).fetchall()

    def read_source_status_as_of(
        self,
        thscode: str,
        data_kind: str,
        *,
        checked_at: datetime,
    ) -> list[SourceObservation]:
        if checked_at.tzinfo is None or checked_at.utcoffset() is None:
            raise ValueError("checked_at must be timezone-aware")
        rows = self.connection.execute(
            """SELECT source, status, checked_at, last_success_at, provider,
                      requested_adjust, effective_adjust, error_message, data_date,
                      content_hash
               FROM (
                   SELECT *, ROW_NUMBER() OVER (
                       PARTITION BY source ORDER BY checked_at DESC, observation_id DESC
                   ) AS point_in_time_rank
                   FROM source_status_history
                   WHERE thscode = ? AND data_kind = ? AND checked_at <= ?
               )
               WHERE point_in_time_rank = 1
               ORDER BY source""",
            [thscode, data_kind, _naive_utc(checked_at)],
        ).fetchall()
        return [self._source_observation_from_storage_row(row) for row in rows]

    def write_universe_snapshot(self, manifest: FrozenRunInputManifest) -> None:
        if not isinstance(manifest, FrozenRunInputManifest):
            raise ValueError("universe snapshot must be a FrozenRunInputManifest")
        payload = manifest.payload
        if payload.get("artifact_type") != "point_in_time_universe":
            raise ValueError("universe snapshot artifact type is invalid")
        as_of_value = payload.get("as_of")
        if not isinstance(as_of_value, str):
            raise ValueError("universe snapshot as_of is invalid")
        as_of_date = date.fromisoformat(as_of_value)
        manifest_json = json.dumps(
            manifest.to_dict(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        existing = self.connection.execute(
            "SELECT manifest_digest, manifest_json FROM universe_snapshots WHERE as_of_date = ?",
            [as_of_date],
        ).fetchone()
        if existing is not None:
            if existing != (manifest.digest, manifest_json):
                raise ValueError("immutable point-in-time universe conflict")
            return
        self.connection.execute(
            "INSERT INTO universe_snapshots VALUES (?, ?, ?, ?)",
            [as_of_date, manifest.digest, manifest_json, datetime.now(timezone.utc)],
        )

    def read_universe_snapshot(self, as_of_date: date) -> FrozenRunInputManifest | None:
        row = self.connection.execute(
            "SELECT manifest_json FROM universe_snapshots WHERE as_of_date = ?",
            [as_of_date],
        ).fetchone()
        if row is None:
            return None
        value = json.loads(row[0])
        if not isinstance(value, Mapping):
            raise ValueError("persisted universe snapshot is invalid")
        return FrozenRunInputManifest.from_dict(value)

    def _read_source_observation_rows(
        self, thscode: str, data_kind: str
    ) -> list[tuple[Any, ...]]:
        return self.connection.execute(
            """SELECT source, status, checked_at, last_success_at, provider,
                      requested_adjust, effective_adjust, error_message, data_date,
                      content_hash
               FROM source_status
               WHERE thscode = ? AND data_kind = ?
               ORDER BY source""",
            [thscode, data_kind],
        ).fetchall()

    def read_all_source_status(self) -> list[tuple[str, str, SourceObservation]]:
        rows = self.connection.execute(
            """SELECT thscode, data_kind, source, status, checked_at, last_success_at, provider,
                      requested_adjust, effective_adjust, error_message, data_date,
                      content_hash
               FROM source_status
               ORDER BY thscode, data_kind, source"""
        ).fetchall()
        return [
            (row[0], row[1], self._source_observation_from_storage_row(row[2:]))
            for row in rows
        ]

    def source_gate(
        self,
        thscode: str,
        data_kind: str,
        *,
        require_dual: bool = False,
        conflict: bool = False,
    ):
        rows = self._read_source_observation_rows(thscode, data_kind)
        observations = [self._source_observation_from_storage_row(row) for row in rows]
        return evaluate(observations, require_dual=require_dual, conflict=conflict)

    def write_fact_provenance(
        self,
        manifest: FrozenRunInputManifest,
        facts: Iterable[DailyBarFact],
    ) -> None:
        rows = [_fact_provenance_row(manifest, fact) for fact in facts]
        if len({row["fact_key"] for row in rows}) != len(rows):
            raise ValueError("duplicate fact_key")

        def _body() -> None:
            for row in rows:
                existing = self.connection.execute(
                    """SELECT run_id, manifest_digest, fact_key, thscode, asset_type, data_kind, source,
                              requested_at, checked_at, as_of, data_date, timezone, requested_adjust,
                              effective_adjust, raw_path, raw_content_hash, reason_codes_json, open,
                              high, low, close, volume, turnover, timestamp_ms
                       FROM fact_provenance
                       WHERE run_id = ? AND fact_key = ?""",
                    [row["run_id"], row["fact_key"]],
                ).fetchone()
                if existing is not None:
                    _ensure_matching_row(
                        _stored_fact_provenance_row(existing),
                        row,
                        conflict_label="fact provenance",
                    )
                    continue
                conflicting = self.connection.execute(
                    """SELECT 1 FROM fact_provenance
                       WHERE fact_key = ? AND checked_at = ?
                         AND (close IS DISTINCT FROM ? OR raw_content_hash IS DISTINCT FROM ?)
                       LIMIT 1""",
                    [
                        row["fact_key"],
                        _naive_utc(row["checked_at"]),
                        row["close"],
                        row["raw_content_hash"],
                    ],
                ).fetchone()
                if conflicting is not None:
                    raise ValueError("immutable fact provenance history conflict")
                self.connection.execute(
                    """INSERT INTO fact_provenance
                    (run_id, manifest_digest, fact_key, thscode, asset_type, data_kind, source,
                     requested_at, checked_at, as_of, data_date, timezone, requested_adjust,
                     effective_adjust, raw_path, raw_content_hash, reason_codes_json, open,
                     high, low, close, volume, turnover, timestamp_ms, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    [
                        row["run_id"],
                        row["manifest_digest"],
                        row["fact_key"],
                        row["thscode"],
                        row["asset_type"],
                        row["data_kind"],
                        row["source"],
                        _naive_utc(row["requested_at"]),
                        _naive_utc(row["checked_at"]),
                        _naive_utc(row["as_of"]),
                        row["data_date"],
                        row["timezone"],
                        row["requested_adjust"],
                        row["effective_adjust"],
                        row["raw_path"],
                        row["raw_content_hash"],
                        row["reason_codes_json"],
                        row["open"],
                        row["high"],
                        row["low"],
                        row["close"],
                        row["volume"],
                        row["turnover"],
                        row["timestamp_ms"],
                        datetime.now(timezone.utc),
                    ],
                )

        _execute_transaction(self.connection, _body)

    def read_fact_provenance(self, run_id: str) -> list[DailyBarFact]:
        rows = self.connection.execute(
            """SELECT run_id, manifest_digest, fact_key, thscode, asset_type, data_kind, source,
                      requested_at, checked_at, as_of, data_date, timezone, requested_adjust,
                      effective_adjust, raw_path, raw_content_hash, reason_codes_json, open,
                      high, low, close, volume, turnover, timestamp_ms
               FROM fact_provenance
               WHERE run_id = ?
               ORDER BY fact_key""",
            [run_id],
        ).fetchall()
        return [
            _daily_bar_fact_from_stored(_stored_fact_provenance_row(row))
            for row in rows
        ]

    def read_fact_provenance_as_of(
        self,
        *,
        thscodes: tuple[str, ...],
        data_date: date,
        checked_at: datetime,
    ) -> list[DailyBarFact]:
        if not thscodes:
            return []
        if checked_at.tzinfo is None or checked_at.utcoffset() is None:
            raise ValueError("checked_at must be timezone-aware")
        normalized = tuple(sorted({str(value).strip().upper() for value in thscodes}))
        if any(not value for value in normalized):
            raise ValueError("thscodes must contain non-empty strings")
        placeholders = ",".join("?" for _ in normalized)
        rows = self.connection.execute(
            f"""SELECT run_id, manifest_digest, fact_key, thscode, asset_type, data_kind, source,
                       requested_at, checked_at, as_of, data_date, timezone, requested_adjust,
                       effective_adjust, raw_path, raw_content_hash, reason_codes_json, open,
                       high, low, close, volume, turnover, timestamp_ms
                FROM (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY fact_key ORDER BY checked_at DESC, run_id DESC
                    ) AS point_in_time_rank
                    FROM fact_provenance
                    WHERE thscode IN ({placeholders})
                      AND data_date = ?
                      AND checked_at <= ?
                )
                WHERE point_in_time_rank = 1
                ORDER BY fact_key""",
            [*normalized, data_date, _naive_utc(checked_at)],
        ).fetchall()
        return [
            _daily_bar_fact_from_stored(_stored_fact_provenance_row(row))
            for row in rows
        ]

    def read_fact_history_as_of(
        self,
        *,
        thscode: str,
        end_date: date,
        checked_at: datetime,
        source: str,
        adjust: str,
    ) -> list[DailyBarFact]:
        if checked_at.tzinfo is None or checked_at.utcoffset() is None:
            raise ValueError("checked_at must be timezone-aware")
        rows = self.connection.execute(
            """SELECT run_id, manifest_digest, fact_key, thscode, asset_type, data_kind, source,
                      requested_at, checked_at, as_of, data_date, timezone, requested_adjust,
                      effective_adjust, raw_path, raw_content_hash, reason_codes_json, open,
                      high, low, close, volume, turnover, timestamp_ms
               FROM (
                   SELECT *, ROW_NUMBER() OVER (
                       PARTITION BY fact_key ORDER BY checked_at DESC, run_id DESC
                   ) AS point_in_time_rank
                   FROM fact_provenance
                   WHERE thscode = ?
                     AND data_kind = 'daily_history'
                    AND data_date <= ?
                    AND checked_at <= ?
                    AND requested_at <= ?
                    AND as_of <= ?
                     AND source = ?
                     AND effective_adjust = ?
               )
               WHERE point_in_time_rank = 1
               ORDER BY data_date, fact_key""",
            [
                thscode,
                end_date,
                _naive_utc(checked_at),
                _naive_utc(checked_at),
                _naive_utc(checked_at),
                source.lower(),
                adjust,
            ],
        ).fetchall()
        return [
            _daily_bar_fact_from_stored(_stored_fact_provenance_row(row))
            for row in rows
        ]

    def count(self, table: str) -> int:
        if table not in ALL_TABLES:
            raise ValueError(f"unsupported table: {table}")
        _validate_identifier(table, "table")
        result = self.connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
        if result is None:
            raise AssertionError("duckdb count returned no row")
        return int(result[0])

    # ------------------------------------------------------------------
    # ML shadow ledger (research probe / risk-filter observation mode).
    # Forward-only sample book: candidate metadata + frozen-model score +
    # realised T+N forward returns.  The decision chain never reads it.
    # ------------------------------------------------------------------

    def record_ml_shadow_rows(self, rows: Sequence[Mapping[str, Any]]) -> int:
        """Upsert today's candidate observations by (trade_date, candidate_id).

        A rerun of the same close day converges on the same rows; already
        filled forward-return columns are never cleared (COALESCE keeps them).
        """
        if not rows:
            return 0
        records = [self._ml_shadow_row(row) for row in rows]
        self.connection.executemany(
            """
            INSERT INTO ml_shadow_ledger (
                trade_date, candidate_id, symbol, strategy_id, setup_type,
                classification, action_type, executable, blocked_reason_codes,
                market_regime, model_version, model_probability, model_rank,
                model_percentile, model_risk, forward_return_1d,
                forward_return_3d, forward_return_5d, forward_return_10d,
                outcome_updated_at, created_at
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?
            )
            ON CONFLICT (trade_date, candidate_id) DO UPDATE SET
                symbol = excluded.symbol,
                strategy_id = excluded.strategy_id,
                setup_type = excluded.setup_type,
                classification = excluded.classification,
                action_type = excluded.action_type,
                executable = excluded.executable,
                blocked_reason_codes = excluded.blocked_reason_codes,
                market_regime = excluded.market_regime,
                model_version = excluded.model_version,
                model_probability = excluded.model_probability,
                model_rank = excluded.model_rank,
                model_percentile = excluded.model_percentile,
                model_risk = excluded.model_risk,
                forward_return_1d = COALESCE(
                    ml_shadow_ledger.forward_return_1d, excluded.forward_return_1d
                ),
                forward_return_3d = COALESCE(
                    ml_shadow_ledger.forward_return_3d, excluded.forward_return_3d
                ),
                forward_return_5d = COALESCE(
                    ml_shadow_ledger.forward_return_5d, excluded.forward_return_5d
                ),
                forward_return_10d = COALESCE(
                    ml_shadow_ledger.forward_return_10d, excluded.forward_return_10d
                ),
                outcome_updated_at = COALESCE(
                    excluded.outcome_updated_at,
                    ml_shadow_ledger.outcome_updated_at
                )
            """,
            records,
        )
        return len(records)

    def read_pending_ml_shadow_rows(self) -> list[dict[str, Any]]:
        """Ledger rows whose forward-return outcomes are not fully realised yet."""
        cursor = self.connection.execute(
            """
            SELECT trade_date, candidate_id, symbol, forward_return_1d,
                   forward_return_3d, forward_return_5d, forward_return_10d
            FROM ml_shadow_ledger
            WHERE forward_return_10d IS NULL
            ORDER BY trade_date, candidate_id
            """
        )
        return [
            {
                "trade_date": row[0],
                "candidate_id": row[1],
                "symbol": row[2],
                "forward_return_1d": row[3],
                "forward_return_3d": row[4],
                "forward_return_5d": row[5],
                "forward_return_10d": row[6],
            }
            for row in cursor.fetchall()
        ]

    def update_ml_shadow_outcomes(self, updates: Sequence[Mapping[str, Any]]) -> int:
        """Fill forward returns without ever overwriting an already-realised one."""
        if not updates:
            return 0
        records: list[tuple[Any, ...]] = []
        for update in updates:
            outcomes = [
                None
                if update.get(name) is None
                else _finite_float(update.get(name), field=name)
                for name in (
                    "forward_return_1d",
                    "forward_return_3d",
                    "forward_return_5d",
                    "forward_return_10d",
                )
            ]
            records.append(
                (
                    *outcomes,
                    _naive_utc(
                        _aware_timestamp(
                            update.get("outcome_updated_at"),
                            field="outcome_updated_at",
                        )
                    ),
                    _iso_date(update.get("trade_date"), field="trade_date"),
                    _non_empty_text(update.get("candidate_id"), field="candidate_id"),
                )
            )
        self.connection.executemany(
            """
            UPDATE ml_shadow_ledger
            SET forward_return_1d = COALESCE(forward_return_1d, ?),
                forward_return_3d = COALESCE(forward_return_3d, ?),
                forward_return_5d = COALESCE(forward_return_5d, ?),
                forward_return_10d = COALESCE(forward_return_10d, ?),
                outcome_updated_at = ?
            WHERE trade_date = ? AND candidate_id = ?
            """,
            records,
        )
        return len(records)

    def read_ml_shadow_rows(
        self, *, trade_date: date | str | None = None
    ) -> list[dict[str, Any]]:
        """Read ledger rows (optionally for one trade date) in stable order."""
        cursor = self.connection.execute(
            """
            SELECT * FROM ml_shadow_ledger
            WHERE (? IS NULL OR trade_date = ?)
            ORDER BY trade_date, symbol, candidate_id
            """,
            [
                None
                if trade_date is None
                else _iso_date(trade_date, field="trade_date"),
                None
                if trade_date is None
                else _iso_date(trade_date, field="trade_date"),
            ],
        )
        names = [item[0] for item in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]

    @staticmethod
    def _ml_shadow_row(row: Mapping[str, Any]) -> tuple[Any, ...]:
        if not isinstance(row, Mapping):
            raise ValueError("ml shadow ledger row must be an object")
        blocked = row.get("blocked_reason_codes") or []
        if not isinstance(blocked, Sequence) or isinstance(blocked, (str, bytes)):
            raise ValueError("blocked_reason_codes must be an array")
        executable = row.get("executable")
        if executable is not None and not isinstance(executable, bool):
            raise ValueError("executable must be a boolean or null")
        probability = _optional_finite_float(
            row.get("model_probability"), field="model_probability"
        )
        risk = _optional_finite_float(row.get("model_risk"), field="model_risk")
        percentile = _optional_finite_float(
            row.get("model_percentile"), field="model_percentile"
        )
        rank = row.get("model_rank")
        if rank is not None and (
            isinstance(rank, bool) or not isinstance(rank, int) or rank < 1
        ):
            raise ValueError("model_rank must be a positive integer or null")
        outcome_updated_at = row.get("outcome_updated_at")
        if outcome_updated_at is not None:
            outcome_updated_at = _naive_utc(
                _aware_timestamp(outcome_updated_at, field="outcome_updated_at")
            )
        return (
            _iso_date(row.get("trade_date"), field="trade_date"),
            _non_empty_text(row.get("candidate_id"), field="candidate_id"),
            _symbol(row.get("symbol"), field="symbol"),
            _optional_text(row.get("strategy_id"), field="strategy_id"),
            _optional_text(row.get("setup_type"), field="setup_type"),
            _optional_text(row.get("classification"), field="classification"),
            _optional_text(row.get("action_type"), field="action_type"),
            executable,
            json.dumps([str(item) for item in blocked], ensure_ascii=False),
            _optional_text(row.get("market_regime"), field="market_regime"),
            _non_empty_text(row.get("model_version"), field="model_version"),
            probability,
            rank,
            percentile,
            risk,
            _optional_finite_float(
                row.get("forward_return_1d"), field="forward_return_1d"
            ),
            _optional_finite_float(
                row.get("forward_return_3d"), field="forward_return_3d"
            ),
            _optional_finite_float(
                row.get("forward_return_5d"), field="forward_return_5d"
            ),
            _optional_finite_float(
                row.get("forward_return_10d"), field="forward_return_10d"
            ),
            outcome_updated_at,
            _naive_utc(_aware_timestamp(row.get("created_at"), field="created_at")),
        )
