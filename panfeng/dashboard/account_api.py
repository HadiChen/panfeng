"""批次 58：账户/运维组只读端点。

summary/transactions/lots/source-status/metrics 读 duckdb（只读连接，库文件
不存在即空态；库存在但不可开/查询失败则 fail-closed 503）；paper-round 走
``FlaggedArtifactStore``（root 约束 + sidecar + 标志校验）；ops/runs 复用
``ReadOnlyReportRepository.list_reports`` 的分页与游标。
"""

from __future__ import annotations

import json
import threading
from datetime import date, timedelta
from typing import Any

import duckdb

from panfeng.dashboard.account_schemas import (
    AccountSummaryResponse,
    AccountSummaryRow,
    LotsResponse,
    LotRow,
    OperationMetricRow,
    OperationMetricsResponse,
    PaperRoundResponse,
    ReportRunRow,
    ReportRunsResponse,
    SourceStatusHistoryRow,
    SourceStatusResponse,
    SourceStatusRow,
    StopAdjustmentRow,
    StopAdjustmentsResponse,
    TransactionRow,
    TransactionsResponse,
)
from panfeng.dashboard.artifact_files import (
    DATE_PREFIX_DIR_PATTERN,
    FlaggedArtifactStore,
)
from panfeng.dashboard.db_unavailable import (
    DashboardDatabaseUnavailableError,
    connect_read_only,
    raise_for_query_error,
)
from panfeng.dashboard.repository import ReadOnlyReportRepository
from panfeng.dashboard.research_api import (
    ResearchArtifactMissingError,
)

MAX_PAGE_SIZE = 500
DEFAULT_ROWS_LIMIT = 100
DEFAULT_SOURCE_WINDOW_DAYS = 7
MAX_SOURCE_WINDOW_DAYS = 90
DATE_PATTERN_ERROR = "date must be YYYY-MM-DD"


class AccountFilterError(ValueError):
    """非法查询参数（422）。"""


class AccountNoDataError(LookupError):
    """按日快照无数据（404 no_data）。"""


def _parse_date_str(value: str | None, *, field: str) -> str | None:
    """严格 ``YYYY-MM-DD``（返回原字符串，供 VARCHAR 列与工件路径使用）。"""

    if value is None:
        return None
    if not isinstance(value, str) or len(value) != 10:
        raise AccountFilterError(DATE_PATTERN_ERROR)
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise AccountFilterError(DATE_PATTERN_ERROR) from exc
    return value


def _require_limit(value: int, *, default: int) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise AccountFilterError("limit must be an integer")
    if not 1 <= value <= MAX_PAGE_SIZE:
        raise AccountFilterError(f"limit must be between 1 and {MAX_PAGE_SIZE}")
    return value


def _require_window_days(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise AccountFilterError("window_days must be an integer")
    if not 1 <= value <= MAX_SOURCE_WINDOW_DAYS:
        raise AccountFilterError(
            f"window_days must be between 1 and {MAX_SOURCE_WINDOW_DAYS}"
        )
    return value


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _decode_json_column(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


class AccountQueryService:
    """账户/运维组只读查询。库文件不存在即空态；库不可用/查询失败 fail-closed。"""

    def __init__(
        self,
        database_path: str | Any,
        *,
        v2_reports_root: Any,
    ) -> None:
        # DuckDBPyConnection 的 execute/fetchall 共用同一结果句柄，多个
        # FastAPI 线程并发请求会互相串行抢占结果（实测：/paper 并发拉
        # summary+lots+transactions 时返回空行或错位行）。连接只读且查询
        # 为本地小结果集，用锁把「execute+fetchall」串行化即可。
        # 惰性连接：paper-round 等纯工件端点不该因库锁被连带打成 503。
        self._lock = threading.RLock()
        self._database_path = database_path
        self._connection: duckdb.DuckDBPyConnection | None = None
        self._paper_store = FlaggedArtifactStore(root=v2_reports_root)
        # list_reports 复用现有分页与游标逻辑；库文件不存在时 runs 返回空态。
        self._runs_repository: ReadOnlyReportRepository | None = None

    def _ensure_connection(self) -> duckdb.DuckDBPyConnection | None:
        with self._lock:
            if self._connection is None and self._runs_repository is None:
                self._connection = connect_read_only(self._database_path)
                if self._connection is not None:
                    try:
                        self._runs_repository = ReadOnlyReportRepository(
                            self._database_path
                        )
                    except duckdb.Error as exc:
                        raise DashboardDatabaseUnavailableError(
                            f"database is unavailable: {exc}"
                        ) from exc
            return self._connection

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None
        if self._runs_repository is not None:
            self._runs_repository.close()
            self._runs_repository = None

    def _execute(self, sql: str, params: list[Any]) -> list[tuple[Any, ...]]:
        with self._lock:
            connection = self._ensure_connection()
            if connection is None:
                return []
            try:
                return connection.execute(sql, params).fetchall()
            except duckdb.Error as exc:
                raise_for_query_error(exc)
                return []

    # -- 账户 ---------------------------------------------------------------

    def summary(self) -> AccountSummaryResponse:
        rows = self._execute(
            """
            SELECT account_id, starting_cash, cash_available, cash_reserved,
                   total_equity, risk_budget, used_risk_budget, snapshot_at,
                   version, reconciliation_status,
                   COALESCE(peak_equity, total_equity),
                   COALESCE(total_risk_budget, risk_budget)
            FROM holding_accounts
            ORDER BY account_id
            """,
            [],
        )
        return AccountSummaryResponse(
            row_count=len(rows),
            accounts=[
                AccountSummaryRow(
                    account_id=row[0],
                    starting_cash=_to_float(row[1]),
                    cash_available=_to_float(row[2]),
                    cash_reserved=_to_float(row[3]),
                    total_equity=_to_float(row[4]),
                    risk_budget=_to_float(row[5]),
                    used_risk_budget=_to_float(row[6]),
                    snapshot_at=row[7],
                    version=row[8],
                    reconciliation_status=row[9],
                    peak_equity=_to_float(row[10]),
                    total_risk_budget=_to_float(row[11]),
                )
                for row in rows
            ],
        )

    def transactions(self, *, limit: int) -> TransactionsResponse:
        bounded = _require_limit(limit, default=DEFAULT_ROWS_LIMIT)
        rows = self._execute(
            """
            SELECT transaction_id, symbol, side, quantity, price, executed_at,
                   role, strategy_id, reconciliation_source, account_id,
                   holding_horizon, source_action_id, fee
            FROM portfolio_transactions
            ORDER BY executed_at DESC, transaction_id DESC
            LIMIT ?
            """,
            [bounded + 1],
        )
        truncated = len(rows) > bounded
        return TransactionsResponse(
            row_count=len(rows[:bounded]),
            truncated=truncated,
            transactions=[
                TransactionRow(
                    transaction_id=row[0],
                    symbol=row[1],
                    side=row[2],
                    quantity=row[3],
                    price=_to_float(row[4]),
                    executed_at=row[5],
                    role=row[6],
                    strategy_id=row[7],
                    reconciliation_source=row[8],
                    account_id=row[9],
                    holding_horizon=row[10],
                    source_action_id=row[11],
                    fee=_to_float(row[12]),
                )
                for row in rows[:bounded]
            ],
        )

    def lots(self, *, limit: int) -> LotsResponse:
        bounded = _require_limit(limit, default=DEFAULT_ROWS_LIMIT)
        rows = self._execute(
            """
            SELECT lot_id, account_id, symbol, transaction_id, opened_at,
                   opened_quantity, remaining_quantity, cost_basis, available_on,
                   sellability, role, holding_horizon, strategy_id, status
            FROM position_lots
            ORDER BY opened_at DESC, lot_id DESC
            LIMIT ?
            """,
            [bounded + 1],
        )
        truncated = len(rows) > bounded
        return LotsResponse(
            row_count=len(rows[:bounded]),
            truncated=truncated,
            lots=[
                LotRow(
                    lot_id=row[0],
                    account_id=row[1],
                    symbol=row[2],
                    transaction_id=row[3],
                    opened_at=row[4],
                    opened_quantity=row[5],
                    remaining_quantity=row[6],
                    cost_basis=_to_float(row[7]),
                    available_on=row[8],
                    sellability=row[9],
                    role=row[10],
                    holding_horizon=row[11],
                    strategy_id=row[12],
                    status=row[13],
                )
                for row in rows[:bounded]
            ],
        )

    def paper_round(self, *, date_value: str | None) -> PaperRoundResponse:
        day = _parse_date_str(date_value, field="date")
        dates = list(self._paper_store.paper_dates())
        if day is None:
            if not dates:
                raise ResearchArtifactMissingError("paper round artifact not found")
            day = dates[-1]
        elif not DATE_PREFIX_DIR_PATTERN.match(f"{day}-paper"):
            raise AccountFilterError(DATE_PATTERN_ERROR)
        _, payload = self._paper_store.load(f"{day}-paper/paper_round.json")
        return PaperRoundResponse(
            date=day,
            available_dates=dates,
            artifact=payload,
        )

    def stop_adjustments(
        self,
        *,
        account_id: str | None = None,
        symbol: str | None = None,
        limit: int = DEFAULT_ROWS_LIMIT,
    ) -> StopAdjustmentsResponse:
        bounded = _require_limit(limit, default=DEFAULT_ROWS_LIMIT)
        table_rows = self._execute(
            """SELECT COUNT(*) FROM information_schema.tables
               WHERE table_name = 'stop_policy_adjustments'""",
            [],
        )
        if not (table_rows and table_rows[0][0] == 1):
            return StopAdjustmentsResponse(row_count=0, truncated=False, adjustments=[])
        clauses: list[str] = []
        params: list[Any] = []
        if account_id:
            clauses.append("account_id = ?")
            params.append(account_id)
        if symbol:
            clauses.append("symbol = ?")
            params.append(symbol)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(bounded + 1)
        rows = self._execute(
            f"""
            SELECT adjustment_id, account_id, symbol, position_role,
                   stop_policy_id, field, previous_value, new_value,
                   reason, adjusted_at
            FROM stop_policy_adjustments
            {where}
            ORDER BY adjusted_at DESC, adjustment_id DESC
            LIMIT ?
            """,
            params,
        )
        truncated = len(rows) > bounded
        visible = rows[:bounded]
        return StopAdjustmentsResponse(
            row_count=len(visible),
            truncated=truncated,
            adjustments=[
                StopAdjustmentRow(
                    adjustment_id=row[0],
                    account_id=row[1],
                    symbol=row[2],
                    position_role=row[3],
                    stop_policy_id=row[4],
                    field=row[5],
                    previous_value=_to_float(row[6]),
                    new_value=_to_float(row[7]),
                    reason=row[8],
                    adjusted_at=row[9],
                )
                for row in visible
            ],
        )

    # -- 运维 ---------------------------------------------------------------

    def source_status(self, *, window_days: int) -> SourceStatusResponse:
        bounded = _require_window_days(window_days)
        current_rows = self._execute(
            """
            SELECT thscode, data_kind, source, status, checked_at,
                   last_success_at, error_message, data_date
            FROM source_status
            ORDER BY thscode, data_kind, source
            """,
            [],
        )
        # 窗口锚点 = 库内最新观察日（数据是冻结的，不用系统时钟），
        # 再往前回看 window_days 天；无历史 → 空 history。
        latest_rows = self._execute(
            "SELECT MAX(CAST(checked_at AS DATE)) FROM source_status_history", []
        )
        history_daily: list[SourceStatusHistoryRow] = []
        anchor = (
            latest_rows[0][0]
            if latest_rows and isinstance(latest_rows[0][0], date)
            else None
        )
        if anchor is not None:
            since = anchor - timedelta(days=bounded - 1)
            history_rows = self._execute(
                """
                SELECT CAST(checked_at AS DATE) AS day, status, COUNT(*)
                FROM source_status_history
                WHERE checked_at IS NOT NULL
                  AND CAST(checked_at AS DATE) >= ?
                GROUP BY day, status
                ORDER BY day, status
                """,
                [since],
            )
            grouped: dict[str, list[dict[str, Any]]] = {}
            for row in history_rows:
                day = row[0]
                key = day.isoformat() if isinstance(day, date) else str(day)
                grouped.setdefault(key, []).append({"status": row[1], "count": row[2]})
            history_daily = [
                SourceStatusHistoryRow(date=key, by_status=value)
                for key, value in sorted(grouped.items())
            ]
        return SourceStatusResponse(
            window_days=bounded,
            current_row_count=len(current_rows),
            current=[
                SourceStatusRow(
                    thscode=row[0],
                    data_kind=row[1],
                    source=row[2],
                    status=row[3],
                    checked_at=row[4],
                    last_success_at=row[5],
                    error_message=row[6],
                    data_date=row[7],
                )
                for row in current_rows
            ],
            history_daily=history_daily,
        )

    def metrics(self, *, date_value: str | None) -> OperationMetricsResponse:
        day = _parse_date_str(date_value, field="date")
        if day is None:
            rows = self._execute("SELECT MAX(trade_date) FROM operations_metrics", [])
            day = rows[0][0] if rows and rows[0][0] is not None else None
        if day is None:
            raise AccountNoDataError("operations metrics have no data")
        metric_rows = self._execute(
            """
            SELECT trade_date, session, metric_key, metric_value, detail_json,
                   run_id
            FROM operations_metrics
            WHERE trade_date = ?
            ORDER BY session, metric_key
            """,
            [day],
        )
        if not metric_rows:
            raise AccountNoDataError("operations metrics have no data")
        return OperationMetricsResponse(
            trade_date=str(day),
            row_count=len(metric_rows),
            metrics=[
                OperationMetricRow(
                    trade_date=row[0],
                    session=row[1],
                    metric_key=row[2],
                    metric_value=_to_float(row[3]),
                    detail=_decode_json_column(row[4]),
                    run_id=row[5],
                )
                for row in metric_rows
            ],
        )

    def runs(self, *, limit: int) -> ReportRunsResponse:
        bounded = _require_limit(limit, default=DEFAULT_ROWS_LIMIT)
        self._ensure_connection()
        if self._runs_repository is None:
            return ReportRunsResponse(row_count=0, truncated=False, runs=[])
        page = self._runs_repository.list_reports(limit=bounded)
        return ReportRunsResponse(
            row_count=len(page.records),
            truncated=page.next_cursor is not None,
            runs=[
                ReportRunRow(
                    report_id=record.report_id,
                    trade_date=record.trade_date,
                    session=record.session,
                    generated_at=record.generated_at,
                    decision_status=record.decision_status,
                    schema_version=record.schema_version,
                )
                for record in page.records
            ],
        )
