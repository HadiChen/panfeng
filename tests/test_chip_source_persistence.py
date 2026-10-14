"""Chip source observation persistence (P2-3 toolchain integration).

Pins the append-only observation contract: every fetch leaves a row (including
failures), later fetches never erase earlier ones, and the caliber identity +
raw reference travel with each row so the observation is replayable from
``raw_ingestions``.
"""

from __future__ import annotations

from datetime import datetime

import pandas as pd

from panfeng.data.chip_source_akshare import (
    CHIP_ENDPOINT,
    CHIP_SOURCE,
    fetch_chip_source,
    to_observation_row,
)
from panfeng.data.raw_cache import RawCache
from panfeng.storage.duckdb_store import DuckDBStore


def _payload() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "日期": ["2026-10-12", "2026-10-13"],
            "获利比例": [0.51, 0.55],
            "平均成本": [11.1, 11.05],
            "90成本-低": [9.9, 10.0],
            "90成本-高": [12.5, 12.4],
            "90集中度": [0.11, 0.10],
        }
    )


def _fetch_record(tmp_path):
    return fetch_chip_source(
        "000426.SZ",
        adjust="qfq",
        raw_cache=RawCache(tmp_path / "raw"),
        fetch=lambda symbol: _payload(),
    )


def test_observation_row_flattens_values_and_hashes(tmp_path):
    record = _fetch_record(tmp_path)
    row = to_observation_row(record)
    # values 摊平成列，raw_sha256 归位 content_hash
    assert row["avg_cost"] == 11.05
    assert row["profit_ratio"] == 0.55
    assert row["content_hash"] == record.raw_sha256
    assert "values" not in row
    assert "raw_sha256" not in row


def test_observations_append_and_read_latest(tmp_path):
    first = to_observation_row(_fetch_record(tmp_path))
    second = to_observation_row(_fetch_record(tmp_path))
    with DuckDBStore(tmp_path / "panfeng.duckdb") as store:
        written = store.record_chip_source_observations(
            [first], computed_at=datetime(2026, 10, 13, 15, 0)
        )
        assert written == 1
        store.record_chip_source_observations(
            [second], computed_at=datetime(2026, 10, 13, 16, 0)
        )
        latest = store.read_latest_chip_source_observation(
            thscode="000426.SZ",
            source=CHIP_SOURCE,
            endpoint=CHIP_ENDPOINT,
            adjustment_mode="qfq",
        )
        assert latest is not None
        assert latest["status"] == "ok"
        assert latest["data_date"] == "2026-10-13"
        assert latest["content_hash"] == second["content_hash"]
        # 追加式：两条观测都在，历史没有被覆盖
        count = store.connection.execute(
            "SELECT COUNT(*) FROM chip_source_observations"
        ).fetchone()
        assert count is not None
        assert count[0] == 2


def test_error_observations_are_recorded_too(tmp_path):
    def failing(_symbol: str) -> pd.DataFrame:
        raise RuntimeError("upstream down")

    record = fetch_chip_source(
        "000426.SZ",
        adjust="qfq",
        raw_cache=RawCache(tmp_path / "raw"),
        fetch=failing,
    )
    with DuckDBStore(tmp_path / "panfeng.duckdb") as store:
        store.record_chip_source_observations([to_observation_row(record)])
        latest = store.read_latest_chip_source_observation(
            thscode="000426.SZ",
            source=CHIP_SOURCE,
            endpoint=CHIP_ENDPOINT,
            adjustment_mode="qfq",
        )
    assert latest is not None
    assert latest["status"] == "error"
    assert "upstream down" in (latest["error"] or "")


def test_caliber_identity_separates_observations(tmp_path):
    row = to_observation_row(_fetch_record(tmp_path))
    with DuckDBStore(tmp_path / "panfeng.duckdb") as store:
        store.record_chip_source_observations([row])
        # 不同复权口径是不同身份：查不到，也不该查到
        assert (
            store.read_latest_chip_source_observation(
                thscode="000426.SZ",
                source=CHIP_SOURCE,
                endpoint=CHIP_ENDPOINT,
                adjustment_mode="none",
            )
            is None
        )
        # as-of 早于观测时间：查不到
        assert (
            store.read_latest_chip_source_observation(
                thscode="000426.SZ",
                source=CHIP_SOURCE,
                endpoint=CHIP_ENDPOINT,
                adjustment_mode="qfq",
                before=datetime(2026, 1, 1),
            )
            is None
        )
