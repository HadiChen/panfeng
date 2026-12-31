"""Event gate-status artifact builder: real DuckDB rows -> verified artifact."""

from __future__ import annotations

import hashlib
import json
from datetime import date

import pytest

from panfeng.storage.duckdb_store import DuckDBStore

TRADING_DAYS = frozenset({date(2026, 12, 30), date(2026, 12, 31)})
DAY_1 = date(2026, 12, 30)
DAY_2 = date(2026, 12, 31)


@pytest.fixture()
def seeded_db(tmp_path):
    database = tmp_path / "test.duckdb"
    with DuckDBStore(database) as store:
        con = store.connection
        for day in (DAY_1, DAY_2):
            for index in range(3):
                con.execute(
                    """
                    INSERT INTO auction_snapshot (
                        thscode, trade_date, auction_price, auction_pct,
                        auction_volume, auction_amount, data_status,
                        source, ingested_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'final', 'hithink', '2026-12-31T00:00:00Z')
                    """,
                    [
                        f"60000{index}.SH",
                        day,
                        None if index == 2 else 10.0 + index,
                        0.01 * index,
                        100.0,
                        1000.0,
                    ],
                )
        for index, board in enumerate((1, 1, 2)):
            con.execute(
                """
                INSERT INTO limit_up_pool (
                    trade_date, thscode, continue_day_cnt, seal_money,
                    limit_up_time, source, ingested_at
                ) VALUES (?, ?, ?, ?, '09:31:00', 'hithink', '2026-12-31T00:00:00Z')
                """,
                [DAY_2, f"60001{index}.SH", board, None if index == 2 else 50000.0],
            )
        # 当日日线只落了 1 只，但竞价 universe 取自全历史 distinct thscode（4 只）。
        for day, indices in ((DAY_1, range(4)), (DAY_2, range(1))):
            for index in indices:
                con.execute(
                    """
                    INSERT INTO daily_bars (
                        thscode, trade_date, open, high, low, close, volume,
                        turnover, source, adjust, ingested_at
                    ) VALUES (?, ?, 10.0, 10.0, 10.0, 10.0, 100.0, 1000.0,
                              'hithink', 'forward', '2026-12-31T00:00:00Z')
                    """,
                    [f"60000{index}.SH", day],
                )
    return database


def test_builds_gate_status_with_verified_digest(seeded_db, tmp_path, monkeypatch):
    import tools.build_event_gate_status as builder
    import panfeng.data.trading_calendar as calendar

    monkeypatch.setattr(calendar, "trading_days", lambda **_: frozenset(TRADING_DAYS))
    out_root = tmp_path / "event"

    code = builder.main(
        [
            "--db",
            str(seeded_db),
            "--out-root",
            str(out_root),
            "--date",
            "2026-12-31",
        ]
    )
    assert code == 0
    path = out_root / "2026-12-31" / "gate-status.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    sidecar = path.with_name("gate-status.json.sha256")
    assert (
        sidecar.read_text(encoding="utf-8").strip()
        == hashlib.sha256(path.read_bytes()).hexdigest()
    )

    assert payload["as_of_date"] == "2026-12-31"
    assert payload["research_only"] is True
    assert payload["offline"] is True
    assert payload["execution_binding"] == "observation_only"
    assert payload["task0"]["decision"] == "forward_sample_accumulation"
    auction = payload["auction_progress"]
    assert auction["accumulated_days"] == 2
    assert auction["required_days"] == 20
    assert auction["remaining_days"] == 18
    assert auction["time_gate_passed"] is False
    assert auction["first_date"] == "2026-12-30"
    assert auction["last_date"] == "2026-12-31"
    assert auction["total_rows"] == 6
    assert auction["latest_day_rows"] == 3
    assert auction["universe_size"] == 4
    assert auction["coverage_ratio"] == 0.75
    assert auction["null_rates"]["auction_price"] == round(1 / 3, 6)
    assert auction["history_backfill_days"] == 0
    limit_up = payload["limit_up_observation"]
    assert limit_up["limit_up_count"] == 3
    assert limit_up["consecutive_board_distribution"] == {"1": 2, "2": 1}
    assert limit_up["seal_money_null_rate"] == round(1 / 3, 6)


def test_refuses_non_trading_day(seeded_db, tmp_path, monkeypatch):
    import tools.build_event_gate_status as builder
    import panfeng.data.trading_calendar as calendar

    monkeypatch.setattr(calendar, "trading_days", lambda **_: frozenset(TRADING_DAYS))
    out_root = tmp_path / "event"

    code = builder.main(
        [
            "--db",
            str(seeded_db),
            "--out-root",
            str(out_root),
            "--date",
            "2026-12-26",
        ]
    )
    assert code == 2
    assert not out_root.exists()


def test_fails_closed_when_daily_auction_rows_are_missing(
    seeded_db, tmp_path, monkeypatch
):
    import tools.build_event_gate_status as builder
    import panfeng.data.trading_calendar as calendar

    monkeypatch.setattr(calendar, "trading_days", lambda **_: frozenset(TRADING_DAYS))
    out_root = tmp_path / "event"

    code = builder.main(
        [
            "--db",
            str(seeded_db),
            "--out-root",
            str(out_root),
            "--date",
            "2026-12-30",
        ]
    )
    assert code == 3
    assert not out_root.exists()


def test_fails_closed_when_daily_limit_up_rows_are_missing(
    seeded_db, tmp_path, monkeypatch
):
    import tools.build_event_gate_status as builder
    import panfeng.data.trading_calendar as calendar

    with DuckDBStore(seeded_db) as store:
        store.connection.execute("DELETE FROM limit_up_pool")
    monkeypatch.setattr(calendar, "trading_days", lambda **_: frozenset(TRADING_DAYS))
    out_root = tmp_path / "event"

    code = builder.main(
        [
            "--db",
            str(seeded_db),
            "--out-root",
            str(out_root),
            "--date",
            "2026-12-31",
        ]
    )
    assert code == 3
    assert not out_root.exists()
