from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Self

import duckdb

from panfeng.dashboard.db_unavailable import (
    DashboardDatabaseUnavailableError,
    raise_for_query_error,
)


REPORT_SESSIONS = ("preopen", "intraday", "close", "offline", "review")
DECISION_STATUSES = ("ready", "partial", "blocked")
MAX_PAGE_SIZE = 500


def _require_optional_filter_date(value: date | None, *, field: str) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValueError(f"{field} must be a date")
    return value


def _require_bounded_limit(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("limit must be a positive integer")
    if value <= 0:
        raise ValueError("limit must be a positive integer")
    if value > MAX_PAGE_SIZE:
        raise ValueError(f"limit must be <= {MAX_PAGE_SIZE}")
    return value


def _require_allowed_values(
    values: tuple[str, ...] | None, *, allowed: tuple[str, ...], field: str
) -> tuple[str, ...]:
    if values is None:
        return ()
    if not isinstance(values, tuple):
        raise ValueError(f"{field} must be a tuple of strings")
    for item in values:
        if not isinstance(item, str) or item not in allowed:
            raise ValueError(f"invalid {field}: {item!r}")
    return values


def _require_relative_path(value: Any, *, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a relative path")
    candidate = Path(value)
    if (
        not value
        or value != value.strip()
        or candidate.is_absolute()
        or candidate.anchor
        or value.startswith("~")
        or value.startswith("./")
        or value.startswith(".\\")
        or value == "."
        or "\\" in value
        or ":" in value
        or any(part in {"..", "."} for part in candidate.parts)
    ):
        raise ValueError(f"{field} must be a relative path")
    return value


def _require_text(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a string")
    return value


def _require_row_date(value: Any, *, field: str) -> date:
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValueError(f"{field} must be a date")
    return value


def _require_naive_datetime(value: Any, *, field: str) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is not None or value.utcoffset() is not None:
            raise ValueError(f"{field} must be a naive datetime")
        return value
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a naive datetime")
    if "T" not in value:
        raise ValueError(f"{field} must be a naive datetime")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be a naive datetime") from exc
    if parsed.tzinfo is not None or parsed.utcoffset() is not None:
        raise ValueError(f"{field} must be a naive datetime")
    return parsed


@dataclass(frozen=True)
class ReportCursor:
    generated_at: datetime
    report_id: str

    def __post_init__(self) -> None:
        if (
            not isinstance(self.generated_at, datetime)
            or self.generated_at.tzinfo is not None
            or self.generated_at.utcoffset() is not None
        ):
            raise ValueError("generated_at must be a naive datetime")
        _require_text(self.report_id, field="report_id")

    @property
    def encoded(self) -> str:
        payload = {
            "generated_at": self.generated_at.isoformat(timespec="microseconds"),
            "report_id": self.report_id,
        }
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii")

    @classmethod
    def decode(cls, value: str) -> Self:
        if not isinstance(value, str) or not value:
            raise ValueError("cursor must be a non-empty string")
        try:
            payload = json.loads(base64.urlsafe_b64decode(value.encode("ascii")))
        except Exception as exc:
            raise ValueError("cursor must be a valid encoded value") from exc
        if not isinstance(payload, dict):
            raise ValueError("cursor payload must be an object")
        generated_at = payload.get("generated_at")
        report_id = payload.get("report_id")
        if not isinstance(generated_at, str):
            raise ValueError("cursor must include generated_at")
        return cls(
            generated_at=_require_naive_datetime(generated_at, field="generated_at"),
            report_id=_require_text(report_id, field="report_id"),
        )


@dataclass(frozen=True)
class ReportFilters:
    trade_date: date | None = None
    trade_date_from: date | None = None
    trade_date_to: date | None = None
    sessions: tuple[str, ...] = ()
    decision_statuses: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "trade_date",
            _require_optional_filter_date(self.trade_date, field="trade_date"),
        )
        for field in ("trade_date_from", "trade_date_to"):
            object.__setattr__(
                self,
                field,
                _require_optional_filter_date(getattr(self, field), field=field),
            )
        if (
            self.trade_date_from is not None
            and self.trade_date_to is not None
            and self.trade_date_from > self.trade_date_to
        ):
            raise ValueError("trade_date_from must be on or before trade_date_to")
        object.__setattr__(
            self,
            "sessions",
            _require_allowed_values(
                self.sessions, allowed=REPORT_SESSIONS, field="sessions"
            ),
        )
        object.__setattr__(
            self,
            "decision_statuses",
            _require_allowed_values(
                self.decision_statuses,
                allowed=DECISION_STATUSES,
                field="decision_statuses",
            ),
        )


@dataclass(frozen=True)
class ReportIndexRecord:
    report_id: str
    trade_date: date
    session: str
    generated_at: datetime
    decision_status: str
    schema_version: int
    input_digest: str
    snapshot_path: str
    json_path: str
    markdown_path: str


@dataclass(frozen=True)
class SignalIndexRecord:
    report_id: str
    code: str
    trade_date: date
    classification: str
    action_strength: str
    signal_stage: str
    executable: bool
    artifact_path: str


@dataclass(frozen=True)
class ReviewIndexRecord:
    review_id: str
    report_id: str
    review_date: date
    evaluation_horizon_trading_days: int
    confirmed_count: int
    missed_count: int
    false_positive_count: int
    pending_count: int
    ambiguous_count: int
    blocked_count: int
    json_path: str
    markdown_path: str


@dataclass(frozen=True)
class ReportPage:
    records: tuple[ReportIndexRecord, ...]
    next_cursor: ReportCursor | None


def _report_record(row: tuple[Any, ...]) -> ReportIndexRecord:
    return ReportIndexRecord(
        report_id=_require_text(row[0], field="report_id"),
        trade_date=_require_row_date(row[1], field="trade_date"),
        session=_require_allowed_values(
            (row[2],), allowed=REPORT_SESSIONS, field="session"
        )[0],
        generated_at=_require_naive_datetime(row[3], field="generated_at"),
        decision_status=_require_allowed_values(
            (row[4],), allowed=DECISION_STATUSES, field="decision_status"
        )[0],
        schema_version=row[5],
        input_digest=_require_text(row[6], field="input_digest"),
        snapshot_path=_require_relative_path(row[7], field="snapshot_path"),
        json_path=_require_relative_path(row[8], field="json_path"),
        markdown_path=_require_relative_path(row[9], field="markdown_path"),
    )


def _signal_record(row: tuple[Any, ...]) -> SignalIndexRecord:
    return SignalIndexRecord(
        report_id=_require_text(row[0], field="report_id"),
        code=_require_text(row[1], field="code"),
        trade_date=_require_row_date(row[2], field="trade_date"),
        classification=_require_text(row[3], field="classification"),
        action_strength=_require_text(row[4], field="action_strength"),
        signal_stage=_require_text(row[5], field="signal_stage"),
        executable=bool(row[6]),
        artifact_path=_require_relative_path(row[7], field="artifact_path"),
    )


def _review_record(row: tuple[Any, ...]) -> ReviewIndexRecord:
    return ReviewIndexRecord(
        review_id=_require_text(row[0], field="review_id"),
        report_id=_require_text(row[1], field="report_id"),
        review_date=_require_row_date(row[2], field="review_date"),
        evaluation_horizon_trading_days=row[3],
        confirmed_count=row[4],
        missed_count=row[5],
        false_positive_count=row[6],
        pending_count=row[7],
        ambiguous_count=row[8],
        blocked_count=row[9],
        json_path=_require_relative_path(row[10], field="json_path"),
        markdown_path=_require_relative_path(row[11], field="markdown_path"),
    )


class ReadOnlyReportRepository:
    def __init__(self, database_path: str | Path) -> None:
        self._database_path = Path(database_path)
        try:
            self._connection: duckdb.DuckDBPyConnection | None = duckdb.connect(
                str(self._database_path), read_only=True
            )
        except duckdb.Error as exc:
            raise DashboardDatabaseUnavailableError(
                f"database is unavailable: {exc}"
            ) from exc

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def close(self) -> None:
        if self._connection is None:
            return
        self._connection.close()
        self._connection = None

    def _ensure_open(self) -> duckdb.DuckDBPyConnection:
        if self._connection is None:
            raise RuntimeError("repository is closed")
        return self._connection

    def read_minute_bars(
        self, *, thscode: str, trade_date: date
    ) -> list[dict[str, Any]]:
        """``minute_bars`` 证据行（TODO 189 数据基建的只读出口）。

        多个 provider 会给同一分钟各写一行，覆盖度并不相同——``tencent`` 行
        不带 ``high``/``low``。这里只取**一个** provider，与
        ``DuckDBStore.read_minute_bars`` 同口径：混源会把每一分钟双计，还会
        把没有 OHLC 的行喂给 K 线。优先取带 ``low`` 行数最多的源；一个都没有
        时退化为行数最多的源（只有收盘价，K 线由前端降级为收盘线）。

        表缺失或无行返回空表——证据缺失是空，不是错误。
        """

        connection = self._ensure_open()
        select_columns = (
            "SELECT timestamp, open, high, low, close, volume, turnover, source"
        )
        try:
            # 优先带 low 的源；没有则按总行数取最大，保证仍然只有一个源。
            counts = connection.execute(
                """
                SELECT source, COUNT(*) FILTER (WHERE low IS NOT NULL) AS ohlc_bars,
                       COUNT(*) AS bars
                FROM minute_bars
                WHERE thscode = ? AND CAST(timestamp AS DATE) = ?
                GROUP BY source
                ORDER BY ohlc_bars DESC, bars DESC, source ASC
                """,
                [thscode, trade_date],
            ).fetchall()
            if not counts:
                return []
            source = counts[0][0]
            rows = connection.execute(
                f"""
                {select_columns}
                FROM minute_bars
                WHERE thscode = ? AND CAST(timestamp AS DATE) = ? AND source = ?
                ORDER BY timestamp
                """,
                [thscode, trade_date, source],
            ).fetchall()
        except duckdb.Error as exc:
            raise_for_query_error(exc)
            return []
        return [
            {
                "timestamp": row[0].isoformat() if row[0] is not None else None,
                "open": row[1],
                "high": row[2],
                "low": row[3],
                "close": row[4],
                "volume": row[5],
                "turnover": row[6],
                "source": row[7],
            }
            for row in rows
        ]

    def read_prior_close(self, *, thscode: str, trade_date: date) -> float | None:
        """Last ``close`` strictly before ``trade_date`` for ``thscode``.

        Read-only; used to express the overnight gap at the open. Missing prior
        data is ``None`` (gap unknown), never an error.
        """

        connection = self._ensure_open()
        try:
            rows = connection.execute(
                """
                SELECT close FROM minute_bars
                WHERE thscode = ? AND CAST(timestamp AS DATE) < ?
                ORDER BY timestamp DESC LIMIT 1
                """,
                [thscode, trade_date],
            ).fetchall()
        except duckdb.Error as exc:
            raise_for_query_error(exc)
            return None
        if not rows or rows[0][0] is None:
            return None
        try:
            return float(rows[0][0])
        except (TypeError, ValueError):
            return None

    def list_reports(
        self,
        *,
        filters: ReportFilters | None = None,
        limit: int = 50,
        cursor: ReportCursor | str | None = None,
    ) -> ReportPage:
        page_size = _require_bounded_limit(limit)
        if filters is None:
            active_filters = ReportFilters()
        elif isinstance(filters, ReportFilters):
            active_filters = filters
        else:
            raise ValueError("filters must be a ReportFilters instance")
        active_cursor = cursor
        if isinstance(cursor, str):
            active_cursor = ReportCursor.decode(cursor)
        if active_cursor is not None and not isinstance(active_cursor, ReportCursor):
            raise ValueError("cursor must be a ReportCursor or encoded string")

        session_values = active_filters.sessions + ("",) * (
            len(REPORT_SESSIONS) - len(active_filters.sessions)
        )
        status_values = active_filters.decision_statuses + ("",) * (
            len(DECISION_STATUSES) - len(active_filters.decision_statuses)
        )
        cursor_generated_at = (
            active_cursor.generated_at if active_cursor is not None else None
        )
        cursor_report_id = (
            active_cursor.report_id if active_cursor is not None else None
        )
        rows = (
            self._ensure_open()
            .execute(
                """
            SELECT
              report_id,
              trade_date,
              session,
              generated_at,
              decision_status,
              schema_version,
              input_digest,
              snapshot_path,
              json_path,
              markdown_path
            FROM report_runs
            WHERE
              (? IS NULL OR trade_date = ?)
              AND (? IS NULL OR trade_date >= ?)
              AND (? IS NULL OR trade_date <= ?)
              AND (? = FALSE OR session = ? OR session = ? OR session = ?)
              AND (? = FALSE OR decision_status = ? OR decision_status = ? OR decision_status = ?)
              AND (
                ? IS NULL
                OR generated_at < ?
                OR (generated_at = ? AND report_id < ?)
              )
            ORDER BY generated_at DESC, report_id DESC
            LIMIT ?
            """,
                [
                    active_filters.trade_date,
                    active_filters.trade_date,
                    active_filters.trade_date_from,
                    active_filters.trade_date_from,
                    active_filters.trade_date_to,
                    active_filters.trade_date_to,
                    bool(active_filters.sessions),
                    session_values[0],
                    session_values[1],
                    session_values[2],
                    bool(active_filters.decision_statuses),
                    status_values[0],
                    status_values[1],
                    status_values[2],
                    cursor_generated_at,
                    cursor_generated_at,
                    cursor_generated_at,
                    cursor_report_id,
                    page_size + 1,
                ],
            )
            .fetchall()
        )
        page_rows = rows[:page_size]
        records = tuple(_report_record(row) for row in page_rows)
        next_cursor = None
        if len(rows) > page_size and page_rows:
            tail = page_rows[-1]
            next_cursor = ReportCursor(generated_at=tail[3], report_id=tail[0])
        return ReportPage(records=records, next_cursor=next_cursor)

    def get_report(self, report_id: str) -> ReportIndexRecord | None:
        row = (
            self._ensure_open()
            .execute(
                """
            SELECT
              report_id,
              trade_date,
              session,
              generated_at,
              decision_status,
              schema_version,
              input_digest,
              snapshot_path,
              json_path,
              markdown_path
            FROM report_runs
            WHERE report_id = ?
            """,
                [_require_text(report_id, field="report_id")],
            )
            .fetchone()
        )
        return None if row is None else _report_record(row)

    def list_signals(self, report_id: str) -> tuple[SignalIndexRecord, ...]:
        rows = (
            self._ensure_open()
            .execute(
                """
            SELECT
              report_id,
              code,
              trade_date,
              classification,
              action_strength,
              signal_stage,
              executable,
              artifact_path
            FROM signals
            WHERE report_id = ?
            ORDER BY code ASC
            """,
                [_require_text(report_id, field="report_id")],
            )
            .fetchall()
        )
        return tuple(_signal_record(row) for row in rows)

    def list_reviews(self, report_id: str) -> tuple[ReviewIndexRecord, ...]:
        rows = (
            self._ensure_open()
            .execute(
                """
            SELECT
              review_id,
              report_id,
              review_date,
              evaluation_horizon_trading_days,
              confirmed_count,
              missed_count,
              false_positive_count,
              pending_count,
              ambiguous_count,
              blocked_count,
              json_path,
              markdown_path
            FROM daily_reviews
            WHERE report_id = ?
            ORDER BY review_date DESC, review_id DESC
            """,
                [_require_text(report_id, field="report_id")],
            )
            .fetchall()
        )
        return tuple(_review_record(row) for row in rows)

    def get_review(self, review_id: str) -> ReviewIndexRecord | None:
        row = (
            self._ensure_open()
            .execute(
                """
            SELECT
              review_id,
              report_id,
              review_date,
              evaluation_horizon_trading_days,
              confirmed_count,
              missed_count,
              false_positive_count,
              pending_count,
              ambiguous_count,
              blocked_count,
              json_path,
              markdown_path
            FROM daily_reviews
            WHERE review_id = ?
            """,
                [_require_text(review_id, field="review_id")],
            )
            .fetchone()
        )
        return None if row is None else _review_record(row)
