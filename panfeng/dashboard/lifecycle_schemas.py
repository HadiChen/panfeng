"""Read-only schemas for pool lifecycle, P&L calendar and today's runs."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class PoolEntry(BaseModel):
    symbol: str
    group: str
    sector: str | None = None
    added_on: str | None = None
    reason: str | None = None
    rule_snapshot: str | None = None


class PoolVersion(BaseModel):
    version: int
    as_of: str | None = None
    rule_snapshot: str | None = None
    entries_in: list[str] = Field(default_factory=list)
    entries_out: list[str] = Field(default_factory=list)
    entries_held_locked: list[str] = Field(default_factory=list)


class PoolCurrentResponse(BaseModel):
    version: int | None = None
    groups: dict[str, list[str]] = Field(default_factory=dict)
    entries: list[PoolEntry] = Field(default_factory=list)
    sector_by_symbol: dict[str, str] = Field(default_factory=dict)
    unlabelled_symbols: list[str] = Field(default_factory=list)
    config_inconsistent: bool = False


class PoolDiffResponse(BaseModel):
    status: str
    reason: str | None = None
    source: str | None = None
    as_of: str | None = None
    rules: dict[str, Any] = Field(default_factory=dict)
    entries_in: list[dict[str, Any]] = Field(default_factory=list)
    entries_out: list[dict[str, Any]] = Field(default_factory=list)
    entries_kept: list[dict[str, Any]] = Field(default_factory=list)
    entries_held_locked: list[dict[str, Any]] = Field(default_factory=list)
    new_industry_unlabelled: list[str] = Field(default_factory=list)
    applied: bool = False
    applied_version: int | None = None
    apply_command: str | None = None


class PoolVersionsResponse(BaseModel):
    versions: list[PoolVersion] = Field(default_factory=list)


class PnlCalendarFill(BaseModel):
    symbol: str
    side: str
    quantity: int
    price: float | None = None
    fee: float | None = None
    fill_basis: str | None = None
    executed_at: str | None = None


class PnlCalendarDay(BaseModel):
    date: str
    trading_day: bool | None = None
    equity: float | None = None
    pnl: float | None = None
    gap: bool = False
    has_snapshot: bool = True
    fills: int = 0
    realized_pnl: float | None = None
    daily_realized_pnl: float | None = None
    daily_unrealized_pnl: float | None = None
    fees: float | None = None
    fill_items: list[PnlCalendarFill] = Field(default_factory=list)
    violations: list[Any] = Field(default_factory=list)
    artifact: str | None = None
    markdown_artifact: str | None = None


class PnlCalendarResponse(BaseModel):
    month: str
    account_id: str | None = None
    calendar_available: bool = True
    days: list[PnlCalendarDay] = Field(default_factory=list)
    non_trading_days: list[str] = Field(default_factory=list)
    month_total: float | None = None
    max_drawdown: float | None = None
    gap_days: int = 0


class TodayRun(BaseModel):
    run_id: str
    kind: str
    status: str
    final_actions: int | None = None
    fills: int | None = None
    artifact: str | None = None


class TodayRunsResponse(BaseModel):
    date: str
    runs: list[TodayRun] = Field(default_factory=list)
