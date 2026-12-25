"""退市股摄取工具的合成数据单测（不联网）。"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date, datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from tools.fetch_delisted_bars import (
    _read_progress,
    delisting_roster,
    ingest_bars,
    ingest_roster,
    map_hist_frame,
    suffix_for,
)

MIGRATION = Path("panfeng/storage/migrations/023_delisted_universe.sql")


def test_suffix_for_maps_market_suffixes() -> None:
    assert suffix_for("300799") == "300799.SZ"
    assert suffix_for("600077") == "600077.SH"
    assert suffix_for("688001") == "688001.SH"
    assert suffix_for("000023") == "000023.SZ"
    with pytest.raises(ValueError):
        suffix_for("999999")


def test_delisting_roster_filters_b_shares_and_cutoff() -> None:
    sh = pd.DataFrame(
        [
            {
                "公司代码": "900951",
                "公司简称": "退市大化",
                "上市日期": "1997-10-21",
                "暂停上市日期": date(2020, 8, 28),
            },
            {
                "公司代码": "600077",
                "公司简称": "*ST宋都",
                "上市日期": "1997-05-20",
                "暂停上市日期": date(2023, 7, 25),
            },
            {
                "公司代码": "688555",
                "公司简称": "退市泽达",
                "上市日期": "2020-06-23",
                "暂停上市日期": date(2023, 7, 7),
            },
            {
                "公司代码": "600001",
                "公司简称": "无日期",
                "上市日期": "1990-01-01",
                "暂停上市日期": None,
            },
            {
                "公司代码": "600002",
                "公司简称": "太老",
                "上市日期": "1990-01-01",
                "暂停上市日期": date(2020, 1, 1),
            },
        ]
    )
    sz = pd.DataFrame(
        [
            {
                "证券代码": "300799",
                "证券简称": "左江退",
                "上市日期": "2019-10-29",
                "终止上市日期": date(2024, 7, 29),
            },
        ]
    )
    roster = delisting_roster(
        date(2022, 1, 4), fetch_sh=lambda: sh, fetch_sz=lambda: sz
    )
    codes = {r["thscode"] for r in roster}
    assert codes == {"600077.SH", "688555.SH", "300799.SZ"}
    by_code = {r["thscode"]: r for r in roster}
    assert by_code["300799.SZ"]["delist_date"] == date(2024, 7, 29)
    assert by_code["300799.SZ"]["market"] == "SZ"


def test_map_hist_frame_maps_east_money_columns() -> None:
    frame = pd.DataFrame(
        [
            {
                "日期": pd.Timestamp("2024-07-26"),
                "开盘": 1.10,
                "收盘": 1.08,
                "最高": 1.12,
                "最低": 1.05,
                "成交量": 12345,
                "成交额": 67890.0,
            }
        ]
    )
    rows = map_hist_frame(
        frame, "300799.SZ", ingest_at=datetime(2026, 12, 25, tzinfo=timezone.utc)
    )
    assert len(rows) == 1
    row = rows[0]
    assert row[0] == "300799.SZ"
    assert row[1] == date(2024, 7, 26)
    assert (row[2], row[3], row[4], row[5]) == (1.10, 1.12, 1.05, 1.08)
    assert row[6] == 12345 and row[7] == 67890.0
    assert row[8] == "eastmoney" and row[9] == "qfq"


def test_map_hist_frame_rejects_missing_columns() -> None:
    frame = pd.DataFrame([{"日期": pd.Timestamp("2024-07-26"), "收盘": 1.08}])
    with pytest.raises(ValueError):
        map_hist_frame(frame, "300799.SZ", ingest_at=datetime.now(timezone.utc))


@pytest.fixture()
def memory_store() -> Iterator[duckdb.DuckDBPyConnection]:
    conn = duckdb.connect(":memory:")
    conn.execute(MIGRATION.read_text(encoding="utf-8"))
    yield conn
    conn.close()


def test_ingest_roster_and_bars_round_trip(
    memory_store: duckdb.DuckDBPyConnection,
) -> None:
    ingest_roster(
        memory_store,
        [
            {
                "thscode": "300799.SZ",
                "name": "左江退",
                "market": "SZ",
                "delist_date": date(2024, 7, 29),
                "listed_date": None,
            }
        ],
    )
    rows = map_hist_frame(
        pd.DataFrame(
            [
                {
                    "日期": pd.Timestamp("2024-07-26"),
                    "开盘": 1.10,
                    "收盘": 1.08,
                    "最高": 1.12,
                    "最低": 1.05,
                    "成交量": 12345,
                    "成交额": 67890.0,
                }
            ]
        ),
        "300799.SZ",
        ingest_at=datetime(2026, 12, 25, tzinfo=timezone.utc),
    )
    written = ingest_bars(memory_store, "300799.SZ", rows)
    assert written == 1
    roster_row = memory_store.execute(
        "SELECT thscode, name, market, delist_date, source FROM delisted_stocks"
    ).fetchone()
    assert roster_row == (
        "300799.SZ",
        "左江退",
        "SZ",
        date(2024, 7, 29),
        "roster-akshare",
    )
    bar_row = memory_store.execute(
        "SELECT thscode, trade_date, close, volume, source, adjust FROM delisted_daily_bars"
    ).fetchone()
    assert bar_row == ("300799.SZ", date(2024, 7, 26), 1.08, 12345, "eastmoney", "qfq")
    # 幂等：同键重插不炸、不重复
    ingest_bars(memory_store, "300799.SZ", rows)
    count = memory_store.execute("SELECT COUNT(*) FROM delisted_daily_bars").fetchone()
    assert count == (1,)


def test_read_progress_skips_done_and_tolerates_partial_line(tmp_path: Path) -> None:
    path = tmp_path / "progress.jsonl"
    path.write_text(
        "\n".join(
            [
                json.dumps({"thscode": "300799.SZ", "status": "ok", "rows": 5}),
                json.dumps(
                    {"thscode": "600077.SH", "status": "failed", "error": "boom"}
                ),
                json.dumps({"thscode": "000001.SZ", "status": "empty"}),
                '{"thscode": "half',  # hard-kill partial line
            ]
        )
        + "\n"
    )
    done, counts = _read_progress(path)
    assert done == {"300799.SZ"}
    assert counts == {"ok": 1, "empty": 1, "failed": 1}
