"""批次 58：账户/运维组响应 DTO。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel


class AccountSummaryRow(BaseModel):
    account_id: str
    starting_cash: float | None
    cash_available: float | None
    cash_reserved: float | None
    total_equity: float | None
    risk_budget: float | None
    total_risk_budget: float | None = None
    used_risk_budget: float | None
    peak_equity: float | None = None
    snapshot_at: datetime | None
    version: int | None
    reconciliation_status: str | None


class AccountSummaryResponse(BaseModel):
    row_count: int
    accounts: list[AccountSummaryRow]


class TransactionRow(BaseModel):
    transaction_id: str
    symbol: str
    side: str
    quantity: int | None
    price: float | None
    executed_at: datetime | None
    role: str | None
    strategy_id: str | None
    reconciliation_source: str | None
    account_id: str | None
    holding_horizon: str | None
    source_action_id: str | None
    fee: float | None


class TransactionsResponse(BaseModel):
    row_count: int
    truncated: bool
    transactions: list[TransactionRow]


class LotRow(BaseModel):
    lot_id: str
    account_id: str | None
    symbol: str
    transaction_id: str | None
    opened_at: datetime | None
    opened_quantity: int | None
    remaining_quantity: int | None
    cost_basis: float | None
    available_on: date | None
    sellability: str | None
    role: str | None
    holding_horizon: str | None
    strategy_id: str | None
    status: str | None


class LotsResponse(BaseModel):
    row_count: int
    truncated: bool
    lots: list[LotRow]


class PaperRoundResponse(BaseModel):
    date: str
    available_dates: list[str]
    artifact: dict[str, Any]


class StopAdjustmentRow(BaseModel):
    adjustment_id: str
    account_id: str
    symbol: str
    position_role: str
    stop_policy_id: str
    field: str
    previous_value: float | None
    new_value: float | None
    reason: str
    adjusted_at: datetime | None


class StopAdjustmentsResponse(BaseModel):
    row_count: int
    truncated: bool
    adjustments: list[StopAdjustmentRow]


class SourceStatusRow(BaseModel):
    thscode: str | None
    data_kind: str | None
    source: str | None
    status: str | None
    checked_at: datetime | None
    last_success_at: datetime | None
    error_message: str | None
    data_date: date | None


class SourceStatusHistoryRow(BaseModel):
    date: str
    by_status: list[dict[str, Any]]


class SourceStatusResponse(BaseModel):
    window_days: int
    current_row_count: int
    current: list[SourceStatusRow]
    history_daily: list[SourceStatusHistoryRow]


class OperationMetricRow(BaseModel):
    trade_date: str
    session: str | None
    metric_key: str
    metric_value: float | None
    detail: Any = None
    run_id: str | None


class OperationMetricsResponse(BaseModel):
    trade_date: str
    row_count: int
    metrics: list[OperationMetricRow]


class ReportRunRow(BaseModel):
    report_id: str
    trade_date: date
    session: str
    generated_at: datetime
    decision_status: str
    schema_version: int


class ReportRunsResponse(BaseModel):
    row_count: int
    truncated: bool
    runs: list[ReportRunRow]
