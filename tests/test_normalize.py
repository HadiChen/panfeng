import pandas as pd
import pytest
from typing import Any, cast

from panfeng.data.normalize import (
    normalize_akshare,
    normalize_history,
    normalize_snapshot,
)


def test_normalize_akshare_columns_and_provenance():
    frame = pd.DataFrame(
        [
            {
                "日期": "2026-08-24",
                "开盘": 1,
                "最高": 2,
                "最低": 0.5,
                "收盘": 1.5,
                "成交量": 100,
                "成交额": 150,
            }
        ]
    )
    result = normalize_akshare(frame, "159652.SZ", "akshare", "qfq")
    assert list(result["thscode"]) == ["159652.SZ"]
    assert list(result["adjust"]) == ["qfq"]
    assert list(result["close"]) == [1.5]
    assert list(result["timestamp"]) == [1787500800000]


def test_normalize_akshare_handles_tencent_turnover_ratio_and_amount():
    frame = pd.DataFrame(
        [
            {
                "date": "2026-08-24",
                "open": 1,
                "high": 2,
                "low": 0.5,
                "close": 1.5,
                "volume": 100,
                "turnover": 0.12,
                "amount": 150,
            }
        ]
    )
    result = normalize_akshare(frame, "002185.SZ", "akshare", "qfq")
    assert list(result["turnover"]) == [150]


def test_normalize_akshare_preserves_effective_fallback_adjustment():
    frame = pd.DataFrame(
        [
            {
                "date": "2026-08-24",
                "open": 1,
                "high": 2,
                "low": 0.5,
                "close": 1.5,
                "volume": 100,
                "amount": 150,
            }
        ]
    )
    frame.attrs["effective_adjust"] = "none"
    result = normalize_akshare(
        frame, "159652.SZ", "akshare", frame.attrs["effective_adjust"]
    )
    assert list(result["adjust"]) == ["none"]


def test_normalize_history_interprets_hithink_date_ms_in_shanghai_time():
    frame = normalize_history(
        {
            "data": {
                "adjust": "forward",
                "item": [{"date_ms": 1787587200000, "close_price": 1}],
            }
        },
        "002185.SZ",
    )
    assert list(frame["trade_date"]) == [pd.Timestamp("2026-08-25").date()]


def test_normalize_history_uses_explicit_default_for_unadjusted_index_data():
    frame = normalize_history(
        {
            "data": {
                "adjust": None,
                "item": [{"date_ms": 1787587200000, "close_price": 1}],
            }
        },
        "000001.SH",
        default_adjust="none",
    )

    assert list(frame["adjust"]) == ["none"]


def test_normalize_snapshot_maps_last_price_to_close():
    frame = normalize_snapshot(
        {
            "data": {
                "timestamp": 1787884375000,
                "item": [
                    {
                        "open_price": 1.0,
                        "high_price": 1.2,
                        "low_price": 0.9,
                        "last_price": 1.1,
                    }
                ],
            }
        },
        "000001.SH",
        pd.Timestamp("2026-08-28").date(),
    )

    assert list(frame["close"]) == [1.1]


def test_normalize_history_rejects_malformed_records():
    with pytest.raises(ValueError, match="history item"):
        normalize_history({"data": {"item": [None]}}, "002185.SZ")
    with pytest.raises(ValueError, match="date_ms"):
        normalize_history({"data": {"item": [{"close_price": 1}]}}, "002185.SZ")
    with pytest.raises(ValueError, match="date_ms"):
        normalize_history(
            {"data": {"item": [{"date_ms": float("nan"), "close_price": 1}]}},
            "002185.SZ",
        )


def test_normalizers_reject_non_object_payloads():
    non_object: dict[str, Any] = cast("dict[str, Any]", [])
    with pytest.raises(ValueError, match="history payload"):
        normalize_history(non_object, "002185.SZ")
    with pytest.raises(ValueError, match="snapshot payload"):
        normalize_snapshot(non_object, "002185.SZ", pd.Timestamp("2026-08-25").date())
    with pytest.raises(ValueError, match="DataFrame"):
        normalize_akshare([], "002185.SZ", "akshare", "qfq")
