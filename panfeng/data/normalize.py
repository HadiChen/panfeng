"""Normalize hithink/AKShare records into the local DuckDB schema."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
from typing import Any

import pandas as pd


TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")


def _date_from_ms(value: int | float) -> date:
    # hithink date_ms values represent Asia/Shanghai trading-day midnight.
    return datetime.fromtimestamp(float(value) / 1000, tz=TZ).date()


def _timestamp(value: Any) -> int | None:
    if value is None or value == "":
        return None
    number = float(value)
    return int(number) if math.isfinite(number) else None


def _row(
    record: dict[str, Any],
    thscode: str,
    source: str,
    adjust: str | None,
    trade_date: date,
    timestamp: int | None,
) -> dict[str, Any]:
    return {
        "thscode": thscode,
        "trade_date": trade_date,
        "open": record.get("open_price", record.get("开盘")),
        "high": record.get("high_price", record.get("最高")),
        "low": record.get("low_price", record.get("最低")),
        "close": record.get(
            "close_price", record.get("last_price", record.get("收盘"))
        ),
        "volume": record.get("volume", record.get("成交量")),
        "turnover": record.get("turnover", record.get("成交额")),
        "source": source,
        "adjust": adjust,
        "timestamp": timestamp,
        "ingested_at": datetime.now(timezone.utc),
    }


def normalize_history(
    payload: dict[str, Any],
    thscode: str,
    source: str = "hithink",
    *,
    default_adjust: str | None = None,
) -> pd.DataFrame:
    if not isinstance(payload, dict):
        raise ValueError("history payload must be an object")
    data = payload.get("data") or {}
    if not isinstance(data, dict):
        raise ValueError("history data must be an object")
    records = data.get("item") or []
    adjust = data.get("adjust")
    if adjust is None:
        adjust = default_adjust
    rows = []
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("history item must be an object")
        stamp = _timestamp(record.get("date_ms"))
        if stamp is None:
            raise ValueError("history item missing date_ms")
        rows.append(_row(record, thscode, source, adjust, _date_from_ms(stamp), stamp))
    return pd.DataFrame(rows)


def normalize_snapshot(
    payload: dict[str, Any],
    thscode: str,
    trade_date: date,
    source: str = "hithink",
    adjust: str | None = "none",
) -> pd.DataFrame:
    if not isinstance(payload, dict):
        raise ValueError("snapshot payload must be an object")
    data = payload.get("data") or {}
    if not isinstance(data, dict):
        raise ValueError("snapshot data must be an object")
    records = data.get("item") or []
    timestamp = _timestamp(data.get("timestamp"))
    if any(not isinstance(record, dict) for record in records):
        raise ValueError("snapshot item must be an object")
    rows = [
        _row(record, thscode, source, adjust, trade_date, timestamp)
        for record in records
    ]
    return pd.DataFrame(rows)


def normalize_akshare(
    frame: pd.DataFrame, thscode: str, source: str, adjust: str | None
) -> pd.DataFrame:
    if frame is None:
        return pd.DataFrame()
    if not isinstance(frame, pd.DataFrame):
        raise ValueError("AKShare response must be a DataFrame")
    if frame.empty:
        return pd.DataFrame()
    frame = frame.copy()
    # Tencent's AKShare adapter exposes turnover ratio and amount; amount is
    # the monetary field expected by DuckDB, so discard the ratio before rename.
    if "amount" in frame.columns and "turnover" in frame.columns:
        frame = frame.drop(columns=["turnover"])
    rename = {
        "日期": "trade_date",
        "开盘": "open",
        "最高": "high",
        "最低": "low",
        "收盘": "close",
        "成交量": "volume",
        "成交额": "turnover",
        "date": "trade_date",
        "open": "open",
        "high": "high",
        "low": "low",
        "close": "close",
        "volume": "volume",
        "amount": "turnover",
    }
    result = frame.rename(columns=rename).copy()
    result = result.loc[:, ~result.columns.duplicated()]
    required = ["trade_date", "open", "high", "low", "close", "volume", "turnover"]
    missing = [column for column in required if column not in result.columns]
    if missing:
        raise ValueError(f"AKShare response missing columns: {missing}")
    result["trade_date"] = pd.to_datetime(result["trade_date"]).dt.date
    result["thscode"] = thscode
    result["source"] = source
    result["adjust"] = adjust
    result["timestamp"] = result["trade_date"].map(
        lambda value: int(
            pd.Timestamp(value).tz_localize("Asia/Shanghai").timestamp() * 1000
        )
    )
    result["ingested_at"] = datetime.now(timezone.utc)
    return result[
        [
            "thscode",
            "trade_date",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "turnover",
            "source",
            "adjust",
            "timestamp",
            "ingested_at",
        ]
    ]
