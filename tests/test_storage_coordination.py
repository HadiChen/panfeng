from __future__ import annotations

from datetime import datetime, timezone
import importlib
import inspect
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest

from panfeng.data.facts import DailyBarFact, FrozenRunInputManifest
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import (
    WriterLeaseError,
    open_snapshot_store,
    open_read_connection,
    snapshot_database,
    writer_lease,
)


UTC = timezone.utc


def _fact(*, raw_hash: str = "sha256:" + "1" * 64) -> DailyBarFact:
    return DailyBarFact(
        fact_key="002185.SZ:hithink:2026-09-03",
        thscode="002185.SZ",
        asset_type="stock",
        data_kind="daily_history",
        source="hithink",
        requested_at=datetime(2026, 9, 3, 6, 55, tzinfo=UTC),
        checked_at=datetime(2026, 9, 3, 7, 0, tzinfo=UTC),
        as_of=datetime(2026, 9, 3, 7, 0, tzinfo=UTC),
        data_date="2026-09-03",
        timezone="Asia/Shanghai",
        requested_adjust="qfq",
        effective_adjust="qfq",
        raw_path="data/raw/hithink/history/example.json",
        raw_content_hash=raw_hash,
        reason_codes=(),
        open=1.0,
        high=1.1,
        low=0.9,
        close=1.05,
        volume=1,
        turnover=100.0,
        timestamp_ms=1788393600000,
    )


def _manifest() -> FrozenRunInputManifest:
    return FrozenRunInputManifest.freeze(
        run_id="2026-09-03-close-run-1",
        payload={
            "trade_date": "2026-09-03",
            "session": "close",
            "watchlist": {"technology_holdings": ["002185.SZ"]},
        },
    )


def test_single_writer_lease_and_diagnostics(tmp_path: Path):
    database = tmp_path / "lease.duckdb"

    with writer_lease(database, owner="task-1", timeout_seconds=0.1) as lease:
        assert lease.owner == "task-1"
        assert lease.database == database.resolve()
        assert lease.started_at.tzinfo is not None
        assert lease.lock_path.exists()


def test_second_writer_gets_bounded_controlled_error(tmp_path: Path):
    database = tmp_path / "lease.duckdb"

    with writer_lease(database, owner="task-1", timeout_seconds=0.1):
        with pytest.raises(WriterLeaseError, match="writer lease is already held"):
            with writer_lease(
                database,
                owner="task-2",
                timeout_seconds=0.05,
                poll_interval_seconds=0.01,
            ):
                raise AssertionError("second writer should not acquire lease")


def test_writer_lease_releases_on_exception(tmp_path: Path):
    database = tmp_path / "lease.duckdb"

    with pytest.raises(RuntimeError, match="boom"):
        with writer_lease(database, owner="task-1", timeout_seconds=0.1):
            raise RuntimeError("boom")

    with writer_lease(database, owner="task-2", timeout_seconds=0.1) as lease:
        assert lease.owner == "task-2"


def test_research_reads_use_read_only_or_snapshot_copy(tmp_path: Path):
    database = tmp_path / "research.duckdb"
    with DuckDBStore(database) as store:
        store.connection.execute("CREATE TABLE IF NOT EXISTS numbers(value INTEGER)")
        store.connection.execute("INSERT INTO numbers VALUES (1)")

    with open_read_connection(database) as connection:
        assert connection.execute("SELECT value FROM numbers").fetchone() == (1,)
        with pytest.raises(Exception):
            connection.execute("INSERT INTO numbers VALUES (2)")

    snapshot_path = snapshot_database(database, target_directory=tmp_path / "snapshots")
    assert snapshot_path != database
    with duckdb.connect(str(snapshot_path), read_only=True) as connection:
        assert connection.execute("SELECT value FROM numbers").fetchone() == (1,)


def test_snapshot_database_freezes_a_consistent_view_before_later_writes(
    tmp_path: Path,
):
    database = tmp_path / "snapshot-source.duckdb"
    with DuckDBStore(database) as store:
        store.connection.execute("CREATE TABLE IF NOT EXISTS numbers(value INTEGER)")
        store.connection.execute("INSERT INTO numbers VALUES (1)")
        snapshot_path = snapshot_database(
            database,
            connection=store.connection,
            target_directory=tmp_path / "snapshots",
        )
        store.connection.execute("INSERT INTO numbers VALUES (2)")

    with duckdb.connect(str(snapshot_path), read_only=True) as connection:
        assert connection.execute(
            "SELECT value FROM numbers ORDER BY value"
        ).fetchall() == [
            (1,),
        ]
    with duckdb.connect(str(database), read_only=True) as connection:
        assert connection.execute(
            "SELECT value FROM numbers ORDER BY value"
        ).fetchall() == [
            (1,),
            (2,),
        ]


def test_open_snapshot_store_keeps_snapshot_available_during_read_and_cleans_up_after(
    tmp_path: Path,
):
    database = tmp_path / "snapshot-context.duckdb"
    with DuckDBStore(database) as store:
        store.connection.execute("CREATE TABLE IF NOT EXISTS numbers(value INTEGER)")
        store.connection.execute("INSERT INTO numbers VALUES (1)")

    with open_snapshot_store(database, owner="snapshot-reader") as store:
        snapshot_path = store.path
        assert snapshot_path.exists()
        assert store.read_only is True
        assert store.connection.execute("SELECT value FROM numbers").fetchone() == (1,)

    assert not snapshot_path.exists()


def test_open_read_connection_cleans_up_implicit_snapshot_directory(tmp_path: Path):
    database = tmp_path / "snapshot-read.duckdb"
    with DuckDBStore(database) as store:
        store.connection.execute("CREATE TABLE IF NOT EXISTS numbers(value INTEGER)")
        store.connection.execute("INSERT INTO numbers VALUES (1)")

    with open_read_connection(database, snapshot=True) as connection:
        snapshot_path = Path(connection.execute("PRAGMA database_list").fetchone()[2])
        snapshot_directory = snapshot_path.parent
        assert snapshot_path.exists()
        assert connection.execute("SELECT value FROM numbers").fetchone() == (1,)

    assert not snapshot_directory.exists()


def test_fact_provenance_is_immutable_for_same_run_id(tmp_path: Path):
    database = tmp_path / "facts.duckdb"
    manifest = _manifest()

    with DuckDBStore(database) as store:
        store.write_fact_provenance(manifest, [_fact()])
        store.write_fact_provenance(manifest, [_fact()])
        with pytest.raises(ValueError, match="immutable fact provenance conflict"):
            store.write_fact_provenance(
                manifest, [_fact(raw_hash="sha256:" + "2" * 64)]
            )

        rows = store.read_fact_provenance(manifest.run_id)

    assert len(rows) == 1
    assert rows[0].raw_content_hash == "sha256:" + "1" * 64


@pytest.mark.parametrize(
    "module_name",
    [
        "tools.init_db",
        "tools.fetch_hithink",
        "tools.fetch_akshare",
        "tools.daily_report",
        "tools.review_signals",
    ],
)
def test_production_write_entrypoints_use_the_writer_lease(module_name: str):
    module = importlib.import_module(module_name)

    assert "writer_lease(" in inspect.getsource(module.main)


def test_init_db_fails_cleanly_while_another_writer_holds_the_lease(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    module = importlib.import_module("tools.init_db")
    database = tmp_path / "panfeng.duckdb"
    storage = SimpleNamespace(database=database, ensure=lambda: None)
    config = SimpleNamespace(root=tmp_path, storage=storage)
    monkeypatch.setattr(module, "load_config", lambda _root: config)
    monkeypatch.setattr(module, "load_watchlist", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(module, "flatten_watchlist", lambda _watchlist: [])
    monkeypatch.setattr("sys.argv", ["init_db.py", "--root", str(tmp_path)])

    with writer_lease(database, owner="existing", timeout_seconds=0.01):
        with pytest.raises(WriterLeaseError, match="existing"):
            module.main()

    assert not database.exists()
