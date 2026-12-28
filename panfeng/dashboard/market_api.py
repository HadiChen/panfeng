"""批次 58：行情组只读端点（daily/index/fund bars、涨跌停池、情绪、板块、指标）。

数据全部来自 duckdb 只读连接；库文件不存在是空态，库存在但不可开/查询失败
则 fail-closed 503；按日快照表（pools/sentiment/sectors）无数据日是 404
no_data，不返回空壳；参数非法永远是 422。
"""

from __future__ import annotations

import json
import math
import re
import threading
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import duckdb

from panfeng.dashboard.db_unavailable import connect_read_only, raise_for_query_error
from panfeng.dashboard.market_schemas import (
    BarRow,
    BarsResponse,
    IndicatorResponse,
    LimitPoolRow,
    LimitPoolsResponse,
    SectorRow,
    SectorsResponse,
    SentimentResponse,
    SymbolDirectoryResponse,
    SymbolNameRow,
)

MAX_PAGE_SIZE = 500
DEFAULT_BARS_LIMIT = 120
_SYMBOL_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,32}$")
# 严格 YYYY-MM-DD：date.fromisoformat 在 3.11+ 会接受带时间的 ISO 串，
# 与 fail-closed 的"非法即 422"口径不符，先正则后解析。
_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")

BAR_TABLES = {
    "daily_bars",
    "index_daily_bars",
    "fund_daily_bars",
}
_SNAPSHOT_BAR_COLUMNS = (
    "trade_date, open, high, low, close, volume, turnover, source, adjust"
)


class MarketFilterError(ValueError):
    """非法查询参数（422）。"""


class MarketNoDataError(LookupError):
    """按日快照无数据（404 no_data）。"""


def _parse_date(value: str | None, *, field: str) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _DATE_PATTERN.match(value):
        raise MarketFilterError(f"{field} must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise MarketFilterError(f"{field} must be YYYY-MM-DD") from exc


def _require_date(value: str | None, *, field: str) -> date:
    parsed = _parse_date(value, field=field)
    if parsed is None:
        raise MarketFilterError(f"{field} is required")
    return parsed


def _require_symbol(value: str) -> str:
    if not isinstance(value, str) or not _SYMBOL_PATTERN.match(value):
        raise MarketFilterError("invalid thscode")
    return value


def _require_limit(value: int, *, default: int) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise MarketFilterError("limit must be an integer")
    if not 1 <= value <= MAX_PAGE_SIZE:
        raise MarketFilterError(f"limit must be between 1 and {MAX_PAGE_SIZE}")
    return value


def _rows_to_bars(rows: list[tuple[Any, ...]]) -> list[BarRow]:
    return [
        BarRow(
            trade_date=row[0],
            open=row[1],
            high=row[2],
            low=row[3],
            close=row[4],
            volume=row[5],
            turnover=row[6],
            source=row[7],
            adjust=row[8],
        )
        for row in rows
    ]


class MarketQueryService:
    """行情组只读查询。库文件不存在即空态；库不可用/查询失败 fail-closed，不重试、不建表。"""

    def __init__(self, database_path: str | Any) -> None:
        # 同 AccountQueryService：共享 DuckDBPyConnection 不能跨线程并发
        # execute/fetchall（/paper 会并发拉多只标的日线），用锁串行化。
        self._lock = threading.RLock()
        self._database_path = database_path
        self._connection: duckdb.DuckDBPyConnection | None = None

    def _ensure_connection(self) -> duckdb.DuckDBPyConnection | None:
        with self._lock:
            if self._connection is None and not Path(self._database_path).exists():
                return None
            if self._connection is None:
                self._connection = connect_read_only(self._database_path)
            return self._connection

    def close(self) -> None:
        with self._lock:
            if self._connection is None:
                return
            self._connection.close()
            self._connection = None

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

    # -- bars ---------------------------------------------------------------

    def daily_bars(
        self,
        *,
        table: str,
        thscode: str,
        limit: int,
        date_from: str | None,
        date_to: str | None,
    ) -> BarsResponse:
        if table not in BAR_TABLES:
            raise MarketFilterError("unknown bar table")
        _require_symbol(thscode)
        bounded = _require_limit(limit, default=DEFAULT_BARS_LIMIT)
        start = _parse_date(date_from, field="date_from")
        end = _parse_date(date_to, field="date_to")
        if start is not None and end is not None and start > end:
            raise MarketFilterError("date_from must be on or before date_to")
        rows = self._execute(
            f"""
            SELECT {_SNAPSHOT_BAR_COLUMNS}
            FROM {table}
            WHERE thscode = ?
              AND (? IS NULL OR trade_date >= ?)
              AND (? IS NULL OR trade_date <= ?)
            ORDER BY trade_date DESC
            LIMIT ?
            """,
            [thscode, start, start, end, end, bounded + 1],
        )
        truncated = len(rows) > bounded
        kept = list(reversed(rows[:bounded]))
        return BarsResponse(
            thscode=thscode,
            table=table,
            row_count=len(kept),
            truncated=truncated,
            bars=_rows_to_bars(kept),
        )

    def benchmark_context(self, *, thscode: str, trade_date: str) -> dict[str, object]:
        """截至交易日的大盘基准数字与三值状态（只读，不猜值）。

        close / MA20 / MA60 从 ``index_daily_bars`` 取截至 ``trade_date``
        的最近 60 根日线现算（MA = 收盘算术平均）；状态判据与
        ``regime/market_regime.py:18-24`` 完全一致。样本不足 60 根或价格
        非法时 ``status=unavailable``、数字为 None——fail-closed，不拿
        个股价格冒充指数，也不把缺数据读成 weak。
        """
        _require_symbol(thscode)
        parsed = _require_date(trade_date, field="trade_date")
        rows = self._execute(
            """
            SELECT close FROM index_daily_bars
            WHERE thscode = ? AND trade_date <= ? AND close IS NOT NULL
            ORDER BY trade_date DESC
            LIMIT 60
            """,
            [thscode, parsed],
        )
        closes = [float(row[0]) for row in rows if row[0] is not None]
        if len(closes) < 60 or not all(math.isfinite(value) for value in closes):
            return {
                "thscode": thscode,
                "trade_date": parsed,
                "close": None,
                "ma20": None,
                "ma60": None,
                "status": "unavailable",
                "bar_count": len(closes),
            }
        close = closes[0]
        ma20 = sum(closes[:20]) / 20
        ma60 = sum(closes[:60]) / 60
        if close > ma20 and ma20 > ma60:
            status = "trend"
        elif close < ma20 and ma20 < ma60:
            status = "weak"
        else:
            status = "range"
        return {
            "thscode": thscode,
            "trade_date": parsed,
            "close": close,
            "ma20": ma20,
            "ma60": ma60,
            "status": status,
            "bar_count": len(closes),
        }

    # -- 按日快照 -----------------------------------------------------------

    def _latest_date(self, table: str, column: str = "trade_date") -> date | None:
        rows = self._execute(f"SELECT MAX({column}) FROM {table}", [])
        if not rows or rows[0][0] is None:
            return None
        value = rows[0][0]
        if isinstance(value, date):
            return value
        if isinstance(value, str) and _DATE_PATTERN.match(value):
            return date.fromisoformat(value)
        return None

    def limit_pools(self, *, date_value: str | None) -> LimitPoolsResponse:
        day = _parse_date(date_value, field="date") or self._latest_date(
            "limit_up_pool"
        )
        if day is None:
            raise MarketNoDataError("limit pools have no data")
        up_rows = self._execute(
            """
            SELECT thscode, name, last_price, continue_day_cnt, seal_money,
                   limit_up_time
            FROM limit_up_pool
            WHERE trade_date = ? AND thscode IS NOT NULL
            ORDER BY continue_day_cnt DESC, thscode
            """,
            [day],
        )
        down_rows = self._execute(
            """
            SELECT thscode, name, last_price, continue_day_cnt, seal_money,
                   limit_down_time
            FROM limit_down_pool
            WHERE trade_date = ? AND thscode IS NOT NULL
            ORDER BY continue_day_cnt DESC, thscode
            """,
            [day],
        )
        if not up_rows and not down_rows:
            raise MarketNoDataError("limit pools have no data")
        skipped_rows = self._execute(
            """
            SELECT COUNT(*) FROM (
                SELECT thscode FROM limit_up_pool WHERE trade_date = ?
                UNION ALL
                SELECT thscode FROM limit_down_pool WHERE trade_date = ?
            ) WHERE thscode IS NULL
            """,
            [day, day],
        )
        return LimitPoolsResponse(
            trade_date=day,
            limit_up=[
                LimitPoolRow(
                    thscode=row[0],
                    name=row[1],
                    last_price=row[2],
                    continue_day_cnt=row[3],
                    seal_money=row[4],
                    limit_time=row[5],
                )
                for row in up_rows
            ],
            limit_down=[
                LimitPoolRow(
                    thscode=row[0],
                    name=row[1],
                    last_price=row[2],
                    continue_day_cnt=row[3],
                    seal_money=row[4],
                    limit_time=row[5],
                )
                for row in down_rows
            ],
            counts={
                "limit_up": len(up_rows),
                "limit_down": len(down_rows),
            },
            null_code_rows_skipped=skipped_rows[0][0] if skipped_rows else 0,
        )

    def sentiment(self, *, date_value: str | None) -> SentimentResponse:
        day = _parse_date(date_value, field="date") or self._latest_date(
            "sentiment_snapshots"
        )
        if day is None:
            raise MarketNoDataError("sentiment snapshot has no data")
        rows = self._execute(
            """
            SELECT trade_date, status, limit_up_count, limit_down_count,
                   limit_break_count, break_rate_pct, max_ladder_days,
                   ladder_ge_2, ladder_ge_3, seal_money_total, errors_json,
                   algorithm, algorithm_version, pools_json
            FROM sentiment_snapshots
            WHERE trade_date = ?
            """,
            [str(day)],
        )
        if not rows:
            raise MarketNoDataError("sentiment snapshot has no data")
        row = rows[0]
        return SentimentResponse(
            trade_date=row[0],
            status=row[1],
            limit_up_count=row[2],
            limit_down_count=row[3],
            limit_break_count=row[4],
            break_rate_pct=row[5],
            max_ladder_days=row[6],
            ladder_ge_2=row[7],
            ladder_ge_3=row[8],
            seal_money_total=row[9],
            errors=_decode_json_column(row[10]),
            algorithm=row[11],
            algorithm_version=row[12],
            pools=_decode_json_column(row[13]),
        )

    def sectors(self, *, date_value: str | None) -> SectorsResponse:
        day = _parse_date(date_value, field="date") or self._latest_date(
            "sector_snapshots"
        )
        if day is None:
            raise MarketNoDataError("sector snapshots have no data")
        rows = self._execute(
            """
            SELECT thscode, name, last_price, price_change_ratio_pct, source
            FROM sector_snapshots
            WHERE trade_date = ?
            ORDER BY thscode
            """,
            [day],
        )
        if not rows:
            raise MarketNoDataError("sector snapshots have no data")
        return SectorsResponse(
            trade_date=day,
            row_count=len(rows),
            rows=[
                SectorRow(
                    thscode=row[0],
                    name=row[1],
                    last_price=row[2],
                    price_change_ratio_pct=row[3],
                    source=row[4],
                )
                for row in rows
            ],
        )

    def indicator(self, *, thscode: str, date_value: str | None) -> IndicatorResponse:
        _require_symbol(thscode)
        day = _parse_date(date_value, field="date")
        if day is None:
            rows = self._execute(
                "SELECT MAX(trade_date) FROM indicator_snapshots WHERE thscode = ?",
                [thscode],
            )
            day = rows[0][0] if rows and rows[0][0] is not None else None
            if day is None:
                return IndicatorResponse(thscode=thscode, row_count=0, snapshot=None)
        with self._lock:
            connection = self._connection
            if connection is None:
                return IndicatorResponse(thscode=thscode, row_count=0, snapshot=None)
            cursor = connection.execute(
                "SELECT * FROM indicator_snapshots WHERE thscode = ? AND trade_date = ?",
                [thscode, day],
            )
            rows = cursor.fetchall()
            if not rows:
                return IndicatorResponse(thscode=thscode, row_count=0, snapshot=None)
            columns = [desc[0] for desc in cursor.description]
        return IndicatorResponse(
            thscode=thscode,
            row_count=1,
            snapshot={
                key: _decode_value(value)
                for key, value in zip(columns, rows[0], strict=True)
            },
        )

    # -- 名称目录 -----------------------------------------------------------

    # 名称解析优先级：全市场快照（新股随抓取自动出现）→ symbols 已填名称
    # → 行业指数成分表里的板块名。先到先得，不做任何拼接或猜测。
    _SYMBOL_NAME_SOURCES = (
        """
        SELECT thscode, arg_max(name, as_of_date) AS name
        FROM stock_universe
        WHERE name IS NOT NULL AND name <> ''
        GROUP BY thscode
        """,
        """
        SELECT thscode, name
        FROM symbols
        WHERE name IS NOT NULL AND name <> ''
        """,
        """
        SELECT sector_code AS thscode, arg_max(sector_name, as_of_date) AS name
        FROM sector_memberships
        WHERE sector_name IS NOT NULL AND sector_name <> ''
        GROUP BY sector_code
        """,
    )

    def symbol_directory(self) -> SymbolDirectoryResponse:
        """``code → 名称`` 只读目录。

        界面只显示代码对使用者不友好：名称集中解析一处，前端一次取回、
        本地缓存。没有来源的代码就不在目录里（fail-closed），界面退回只显示
        代码，不编造名称。库/表缺失是空态，不是错误。
        """

        names: dict[str, str] = {}
        for sql in self._SYMBOL_NAME_SOURCES:
            for thscode, name in self._execute(sql, []):
                if isinstance(thscode, str) and isinstance(name, str):
                    names.setdefault(thscode, name)
        items = [
            SymbolNameRow(thscode=code, name=name)
            for code, name in sorted(names.items())
        ]
        return SymbolDirectoryResponse(count=len(items), items=items)


def _decode_json_column(value: Any) -> Any:
    """JSON 列（VARCHAR/JSON）→ 结构化对象；解析失败原样返回，不猜。"""

    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def _decode_value(value: Any) -> Any:
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    return value
