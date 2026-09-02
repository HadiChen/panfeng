"""Strict DuckDB-backed Backtrader feed loading."""

from __future__ import annotations

from datetime import date
import math
from typing import Any, cast

import backtrader as bt
import pandas as pd

from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.symbols import normalize_thscode


DEFAULT_WARMUP_BARS = 60
BENCHMARK_SYMBOL = "000001.SH"
BENCHMARK_ADJUST = "none"
BAR_COLUMNS = [
    "thscode",
    "trade_date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "source",
    "adjust",
]


def load_stock_frame(
    store: DuckDBStore,
    symbol: str,
    start: date,
    end: date,
    source: str,
    adjust: str,
    warmup_bars: int = DEFAULT_WARMUP_BARS,
) -> pd.DataFrame:
    """Load a validated A-share stock frame from daily_bars."""

    inferred = normalize_thscode(symbol)
    if inferred.asset_type != "stock" and not (
        inferred.asset_type == "index"
        and inferred.market == "SZ"
        and inferred.ticker.startswith("000")
    ):
        raise ValueError(
            f"stock feeds require a stock symbol, got {inferred.thscode} ({inferred.asset_type})"
        )
    canonical = normalize_thscode(symbol, asset_type="stock")
    if canonical.asset_type != "stock":
        raise ValueError(
            f"stock feeds require a stock symbol, got {canonical.thscode} ({canonical.asset_type})"
        )
    return _load_frame(
        store=store,
        table="daily_bars",
        symbol=canonical.thscode,
        start=start,
        end=end,
        source=source,
        adjust=adjust,
        warmup_bars=warmup_bars,
    )


def load_benchmark_frame(
    store: DuckDBStore,
    start: date,
    end: date,
    source: str,
    warmup_bars: int = DEFAULT_WARMUP_BARS,
) -> pd.DataFrame:
    """Load the read-only Shanghai Composite benchmark from index_daily_bars."""

    canonical = normalize_thscode(BENCHMARK_SYMBOL, asset_type="index")
    return _load_frame(
        store=store,
        table="index_daily_bars",
        symbol=canonical.thscode,
        start=start,
        end=end,
        source=source,
        adjust=BENCHMARK_ADJUST,
        warmup_bars=warmup_bars,
    )


def load_benchmark_feed(
    store: DuckDBStore,
    start: date,
    end: date,
    source: str = "hithink",
    warmup_bars: int = DEFAULT_WARMUP_BARS,
) -> bt.feeds.PandasData:
    """Load the non-tradable benchmark feed used for market state context."""

    return to_backtrader_feed(
        load_benchmark_frame(
            store, start=start, end=end, source=source, warmup_bars=warmup_bars
        ),
        name=BENCHMARK_SYMBOL,
        tradable=False,
    )


def validate_bar_frame(
    frame: pd.DataFrame,
    *,
    symbol: str,
    source: str,
    adjust: str | None,
    warmup_bars: int = DEFAULT_WARMUP_BARS,
) -> pd.DataFrame:
    """Fail closed unless a bar frame is consistent and safe for backtesting."""

    if warmup_bars < 1:
        raise ValueError("warmup_bars must be at least 1")
    if frame.empty:
        raise ValueError(f"no bars found for {symbol}")

    missing = [column for column in BAR_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"missing required columns: {', '.join(missing)}")

    validated = frame.loc[:, BAR_COLUMNS].copy()
    validated["trade_date"] = pd.to_datetime(validated["trade_date"], errors="raise")
    if validated["trade_date"].duplicated().any():
        raise ValueError(f"duplicate trade_date for {symbol}")
    if not validated["trade_date"].is_monotonic_increasing:
        raise ValueError(f"trade_date must be sorted ascending for {symbol}")

    if not validated["thscode"].eq(symbol).all():
        raise ValueError(f"mixed symbols are not allowed in one feed for {symbol}")
    if not validated["source"].eq(source).all():
        raise ValueError(
            f"mixed source values are not allowed in one feed for {symbol}"
        )
    if adjust is None:
        if not validated["adjust"].isna().all():
            raise ValueError(
                f"mixed adjust values are not allowed in one feed for {symbol}"
            )
    elif not validated["adjust"].eq(adjust).all():
        raise ValueError(
            f"mixed adjust values are not allowed in one feed for {symbol}"
        )

    for column in ("open", "high", "low", "close"):
        validated[column] = pd.to_numeric(validated[column], errors="coerce")
        if (
            validated[column].isna().any()
            or not validated[column].map(math.isfinite).all()
        ):
            raise ValueError(f"OHLC values must be finite for {symbol}")
        if (validated[column] <= 0).any():
            raise ValueError(f"OHLC values must be positive for {symbol}")

    validated["volume"] = pd.to_numeric(validated["volume"], errors="coerce")
    if (
        validated["volume"].isna().any()
        or not validated["volume"].map(math.isfinite).all()
    ):
        raise ValueError(f"volume must be finite for {symbol}")
    if (validated["volume"] < 0).any():
        raise ValueError(f"volume must be nonnegative for {symbol}")

    price_bounds = (
        (validated["low"] <= validated["open"])
        & (validated["open"] <= validated["high"])
        & (validated["low"] <= validated["close"])
        & (validated["close"] <= validated["high"])
    )
    if not price_bounds.all():
        raise ValueError(f"OHLC price bounds are invalid for {symbol}")

    if len(validated) < warmup_bars:
        raise ValueError(f"warmup requires at least {warmup_bars} bars for {symbol}")

    return validated.set_index("trade_date")


def to_backtrader_feed(
    frame: pd.DataFrame,
    name: str,
    *,
    tradable: bool = True,
) -> bt.feeds.PandasData:
    """Convert a validated frame into a Backtrader PandasData feed."""

    if not isinstance(frame.index, pd.DatetimeIndex):
        raise ValueError("frame index must be a DatetimeIndex")

    feed_frame = frame.loc[:, ["open", "high", "low", "close", "volume"]].copy()
    feed_factory = cast(Any, bt.feeds.PandasData)
    feed = feed_factory(dataname=feed_frame)
    feed._name = name
    feed.panfeng_symbol = name
    feed.panfeng_tradable = tradable
    feed.panfeng_source = _single_value(frame["source"])
    feed.panfeng_adjust = _single_value(frame["adjust"])
    return feed


def require_tradable_feed(feed: bt.feeds.PandasData) -> bt.feeds.PandasData:
    """Fail closed when a non-tradable benchmark feed is passed to order logic."""

    if getattr(feed, "panfeng_tradable", True):
        return feed
    symbol = getattr(feed, "panfeng_symbol", getattr(feed, "_name", "unknown"))
    raise ValueError(f"feed {symbol} is not tradable")


def _load_frame(
    *,
    store: DuckDBStore,
    table: str,
    symbol: str,
    start: date,
    end: date,
    source: str,
    adjust: str | None,
    warmup_bars: int,
) -> pd.DataFrame:
    if start > end:
        raise ValueError("start must be on or before end")
    if table not in {"daily_bars", "index_daily_bars"}:
        raise ValueError(f"unsupported bars table: {table}")

    frame = store.connection.execute(
        f"""
        SELECT thscode, trade_date, open, high, low, close, volume, source, adjust
        FROM {table}
        WHERE thscode = ?
          AND trade_date >= ?
          AND trade_date <= ?
          AND source = ?
          AND adjust IS NOT DISTINCT FROM ?
        ORDER BY trade_date ASC
        """,
        [symbol, start, end, source, adjust],
    ).df()
    return validate_bar_frame(
        frame,
        symbol=symbol,
        source=source,
        adjust=adjust,
        warmup_bars=warmup_bars,
    )


def _single_value(series: pd.Series) -> str | None:
    if series.isna().all():
        return None
    unique_values = series.drop_duplicates().tolist()
    if len(unique_values) != 1:
        raise ValueError("feed metadata must have a single unique value")
    return unique_values[0]
