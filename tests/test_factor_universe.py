"""Factor family Task 1: universe persistence and bar-ingest orchestration."""

from __future__ import annotations

from datetime import date

import pytest

from panfeng.factors.bars_ingest import ingest_universe_daily_bars
from panfeng.factors.universe import (
    persist_universe_snapshot,
    select_bar_ingest_universe,
    universe_snapshot_frame,
)
from panfeng.screening.universe import UniverseSnapshot, UniverseSymbol
from panfeng.storage.duckdb_store import DuckDBStore


def _snapshot() -> UniverseSnapshot:
    symbols = (
        UniverseSymbol(
            thscode="600000.SH",
            name="浦发银行",
            asset_type="a-share",
            list_date=date(1999, 11, 10),
            is_st=False,
            is_recent_listing=False,
        ),
        UniverseSymbol(
            thscode="000001.SZ",
            name="平安银行",
            asset_type="a-share",
            list_date=date(1991, 4, 3),
            is_st=False,
            is_recent_listing=False,
        ),
        UniverseSymbol(
            thscode="600666.SH",
            name="ST测试",
            asset_type="a-share",
            list_date=date(1994, 1, 3),
            is_st=True,
            is_recent_listing=False,
        ),
    )
    return UniverseSnapshot(
        as_of=date(2026, 10, 22),
        symbols=symbols,
        manifest_digest="sha256:test",
        source_status="available",
    )


@pytest.fixture()
def store(tmp_path):
    with DuckDBStore(tmp_path / "test.duckdb") as store:
        store.initialize()
        yield store


def test_universe_frame_columns_and_values(store):
    frame = universe_snapshot_frame(_snapshot())
    assert list(frame.columns) == [
        "thscode",
        "as_of_date",
        "name",
        "asset_type",
        "exchange",
        "list_date",
        "is_st",
        "is_recent_listing",
        "source",
        "ingested_at",
    ]
    written = persist_universe_snapshot(store, _snapshot())
    assert written == 3
    rows = store.read_latest_stock_universe(date(2026, 10, 22))
    assert {row["thscode"] for row in rows} == {"600000.SH", "000001.SZ", "600666.SH"}
    st_row = next(row for row in rows if row["thscode"] == "600666.SH")
    assert st_row["is_st"] is True


def test_universe_snapshot_idempotent_rewrite(store):
    persist_universe_snapshot(store, _snapshot())
    persist_universe_snapshot(store, _snapshot())
    rows = store.read_latest_stock_universe(date(2026, 10, 22))
    assert len(rows) == 3  # delete-then-insert, no duplicates


def test_universe_as_of_visibility(store):
    persist_universe_snapshot(store, _snapshot())
    assert store.read_latest_stock_universe(date(2026, 10, 21)) == []


def test_select_bar_ingest_universe_excludes_st():
    assert select_bar_ingest_universe(_snapshot()) == ["000001.SZ", "600000.SH"]
    assert "600666.SH" in select_bar_ingest_universe(_snapshot(), include_st=True)


class _FakeResponse:
    def __init__(self, payload):
        self.payload = payload


def _history_payload(closes):
    return {
        "data": {
            "item": [
                {
                    "date_ms": 1760889600000 + i * 86400000,
                    "open_price": c,
                    "high_price": c,
                    "low_price": c,
                    "close_price": c,
                    "volume": 1000,
                    "turnover": 1000.0,
                }
                for i, c in enumerate(closes)
            ],
            "adjust": "forward",
        }
    }


class _FakeClient:
    def __init__(self, payloads, failures=()):
        self.payloads = payloads
        self.failures = set(failures)
        self.calls = []

    def run(self, command, request_key):
        self.calls.append((command, request_key))
        thscode = command[command.index("--thscode") + 1]
        if thscode in self.failures:
            raise RuntimeError("upstream down")
        return _FakeResponse(self.payloads[thscode])


def test_ingest_writes_bars_and_reports(store):
    client = _FakeClient(
        {
            "600000.SH": _history_payload([10.0, 10.5, 10.2]),
            "000001.SZ": {"data": {"item": [], "adjust": "forward"}},
            "600666.SH": _history_payload([1.0]),
        },
        failures={"600666.SH"},
    )
    report = ingest_universe_daily_bars(
        client,
        store,
        ["600000.SH", "000001.SZ", "600666.SH"],
        trade_start=date(2025, 10, 20),
        trade_end=date(2025, 10, 22),
        date_ms=lambda day: 1760889600000,
    )
    assert report.total_symbols == 3
    assert report.ok_symbols == 1
    assert report.empty_symbols == ("000001.SZ",)
    assert report.failed[0][0] == "600666.SH"
    assert report.rows_written == 3
    rows = store.connection.execute(
        "SELECT thscode, close FROM daily_bars ORDER BY trade_date"
    ).fetchall()
    assert len(rows) == 3
    assert rows[0][0] == "600000.SH"


def test_ingest_idempotent(store):
    client = _FakeClient({"600000.SH": _history_payload([10.0, 10.5])})
    for _ in range(2):
        ingest_universe_daily_bars(
            client,
            store,
            ["600000.SH"],
            trade_start=date(2025, 10, 20),
            trade_end=date(2025, 10, 21),
            date_ms=lambda day: 1760889600000,
        )
    count = store.connection.execute("SELECT count(*) FROM daily_bars").fetchone()[0]
    assert count == 2
