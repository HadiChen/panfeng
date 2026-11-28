"""批次 58：行情组响应 DTO（daily/index/fund bars、涨跌停池、情绪、板块、指标）。"""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, Field


class BarRow(BaseModel):
    trade_date: date
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    volume: int | None
    turnover: float | None
    source: str | None
    adjust: str | None


class BarsResponse(BaseModel):
    thscode: str
    table: str
    row_count: int
    truncated: bool
    bars: list[BarRow]


class LimitPoolRow(BaseModel):
    thscode: str
    name: str | None
    last_price: float | None
    continue_day_cnt: int | None
    seal_money: float | None
    limit_time: str | None


class LimitPoolsResponse(BaseModel):
    trade_date: date
    limit_up: list[LimitPoolRow]
    limit_down: list[LimitPoolRow]
    counts: dict[str, int] = Field(default_factory=dict)
    null_code_rows_skipped: int


class SentimentResponse(BaseModel):
    trade_date: str
    status: str | None
    limit_up_count: int | None
    limit_down_count: int | None
    limit_break_count: int | None
    break_rate_pct: float | None
    max_ladder_days: int | None
    ladder_ge_2: int | None
    ladder_ge_3: int | None
    seal_money_total: float | None
    errors: Any = None
    algorithm: str | None = None
    algorithm_version: str | None = None
    pools: Any = None


class SectorRow(BaseModel):
    thscode: str
    name: str | None
    last_price: float | None
    price_change_ratio_pct: float | None
    source: str | None


class SectorsResponse(BaseModel):
    trade_date: date
    row_count: int
    rows: list[SectorRow]


class IndicatorResponse(BaseModel):
    thscode: str
    row_count: int
    snapshot: dict[str, Any] | None


class SymbolNameRow(BaseModel):
    thscode: str
    name: str


class SymbolDirectoryResponse(BaseModel):
    """``code → 名称`` 目录；界面用它给代码配上中文名。"""

    count: int
    items: list[SymbolNameRow]
