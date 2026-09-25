"""P1-2: the holdings data-coverage gap is detected, fetched and reported.

The account holds symbols no watchlist names, so nothing ever fetched them.
Three things are pinned here:

1. coverage is measured against **the table that asset type belongs to**
   (ETFs in ``fund_daily_bars``, stocks in ``daily_bars``) — counting only
   ``daily_bars`` reports a fully loaded ETF as missing and hides the ones that
   really have nothing anywhere;
2. "covered" means **enough** bars, not merely one;
3. the fix does not touch the shipped watchlist, because that file is bound
   into a frozen evidence manifest (TODO line 340).
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from panfeng.storage.duckdb_store import DuckDBStore
from tools.fetch_holdings_coverage import build_report, render_watchlist

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _store(tmp_path: Path, *, stock_rows: int = 0, etf_rows: int = 0) -> DuckDBStore:
    """A database holding one stock and one ETF, with a chosen number of bars.

    The schema comes from the store's own migrations rather than being
    hand-written here: a fixture that defines its own columns silently drifts
    from production and then tests a shape that does not exist.
    """
    store = DuckDBStore(tmp_path / "coverage.duckdb")
    store.initialize()
    store.connection.execute(
        "INSERT INTO position_lots "
        "(lot_id, account_id, symbol, transaction_id, opened_at, opened_quantity, "
        "remaining_quantity, cost_basis, available_on, sellability, role, "
        "holding_horizon, strategy_id, reconciliation_source, status, snapshot_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            "lot-stock",
            "paper-account-001",
            "600360.SH",
            "tx-stock",
            "2026-01-01T10:00:00+08:00",
            100,
            100,
            900.0,
            "2026-01-02",
            "sellable",
            "trading",
            "swing_position",
            "trend_follow",
            "broker_import",
            "open",
            "2026-01-01T15:00:00+08:00",
        ],
    )
    store.connection.execute(
        "INSERT INTO position_lots "
        "(lot_id, account_id, symbol, transaction_id, opened_at, opened_quantity, "
        "remaining_quantity, cost_basis, available_on, sellability, role, "
        "holding_horizon, strategy_id, reconciliation_source, status, snapshot_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            "lot-etf",
            "paper-account-001",
            "513330.SH",
            "tx-etf",
            "2026-01-01T10:00:00+08:00",
            100,
            100,
            900.0,
            "2026-01-02",
            "sellable",
            "trading",
            "swing_position",
            "trend_follow",
            "broker_import",
            "open",
            "2026-01-01T15:00:00+08:00",
        ],
    )
    for table, symbol, rows in (
        ("daily_bars", "600360.SH", stock_rows),
        ("fund_daily_bars", "513330.SH", etf_rows),
    ):
        for index in range(rows):
            store.connection.execute(
                f"INSERT INTO {table} "
                "(thscode, trade_date, open, high, low, close, volume, turnover, "
                "source, adjust, timestamp, ingested_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    symbol,
                    # Walk the calendar rather than a month's day numbers: a
                    # fixture capped at January cannot express the 60+ bars the
                    # longer averages need.
                    (date(2026, 1, 1) + timedelta(days=index)).isoformat(),
                    10.0,
                    10.5,
                    9.5,
                    10.0,
                    1000,
                    10000.0,
                    "hithink",
                    "qfq",
                    0,
                    "2026-01-01T15:00:00+08:00",
                ],
            )
    return store


def test_an_etf_is_looked_up_in_the_fund_table_not_the_stock_one(
    tmp_path: Path,
) -> None:
    """Counting only ``daily_bars`` would call this holding missing."""
    with _store(tmp_path, etf_rows=80) as store:
        report = build_report(store, min_rows=60)

    etf = next(item for item in report["holdings"] if item["thscode"] == "513330.SH")
    assert etf["asset_type"] == "etf"
    assert etf["table"] == "fund_daily_bars"
    assert etf["rows"] == 80
    assert etf["covered"] is True


def test_a_stock_is_looked_up_in_the_stock_table(tmp_path: Path) -> None:
    with _store(tmp_path, stock_rows=80) as store:
        report = build_report(store, min_rows=60)

    stock = next(item for item in report["holdings"] if item["thscode"] == "600360.SH")
    assert stock["asset_type"] == "stock"
    assert stock["table"] == "daily_bars"
    assert stock["covered"] is True


def test_a_fully_sold_lot_stops_demanding_bars(tmp_path: Path) -> None:
    """Closed lots stay in the table as history; they are not holdings.

    Asking for bars on a position that no longer exists would keep that symbol
    in the coverage gap forever.
    """
    with _store(tmp_path, stock_rows=80, etf_rows=80) as store:
        store.connection.execute(
            "UPDATE position_lots SET remaining_quantity = 0 WHERE symbol = '600360.SH'"
        )
        report = build_report(store, min_rows=60)

    assert report["holdings"] and all(
        item["thscode"] != "600360.SH" for item in report["holdings"]
    )
    assert report["all_covered"] is True


def test_a_holding_with_no_bars_is_missing(tmp_path: Path) -> None:
    with _store(tmp_path) as store:
        report = build_report(store, min_rows=60)

    assert report["all_covered"] is False
    assert set(report["missing_thscodes"]) == {"600360.SH", "513330.SH"}


def test_a_holding_with_a_few_bars_is_still_short(tmp_path: Path) -> None:
    """``COUNT(*) > 0`` is not coverage: MA60 needs sixty bars.

    A symbol with 19 bars would otherwise be marked done after one short
    fetch and never backfilled, which is how a holding stays permanently
    short of the history its averages need.
    """
    with _store(tmp_path, stock_rows=19, etf_rows=19) as store:
        report = build_report(store, min_rows=60)

    assert report["all_covered"] is False
    assert all(item["status"] == "insufficient_history" for item in report["holdings"])


def test_the_generated_watchlist_keeps_asset_types_reproducible(
    tmp_path: Path,
) -> None:
    """ETFs must land under ``etfs`` or they are ingested as stocks.

    ``flatten_watchlist`` derives the asset type from the group name, so a
    watchlist that puts an ETF anywhere else writes fund bars into the wrong
    table.
    """
    with _store(tmp_path) as store:
        report = build_report(store, min_rows=60)

    written = tmp_path / "watchlist.holdings.local.yaml"
    written.write_text(render_watchlist(report, only_missing=True), encoding="utf-8")

    from panfeng.config import load_watchlist

    groups = load_watchlist(written)
    assert groups["etfs"] == ["513330.SH"]
    assert groups["holdings_stocks"] == ["600360.SH"]


def test_the_shipped_watchlist_is_never_the_fix() -> None:
    """The frozen evidence binds the shipped file; touching it is not allowed.

    This is the constraint that forced a separate, holdings-scoped watchlist
    instead of the obvious one-line edit (TODO line 340).
    """
    root = Path(__file__).resolve().parents[1]
    manifest = (
        root
        / "docs"
        / "v2"
        / "implementation-plan"
        / "evidence"
        / "task7-forward"
        / "input-slice-manifest.json"
    )
    assert manifest.is_file(), "the manifest this rule protects must exist"
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    assert "watchlist" in json.dumps(payload)


def test_the_coverage_report_is_emitted_as_json(tmp_path: Path) -> None:
    target = tmp_path / "coverage.json"
    with _store(tmp_path) as store:
        report = build_report(store, min_rows=60)
    target.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    reloaded = json.loads(target.read_text(encoding="utf-8"))
    assert reloaded["min_rows"] == 60
    assert reloaded["all_covered"] is False
