"""Rotation family migration: industry index + ETF metadata tables."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from panfeng.storage.duckdb_store import DuckDBStore


@pytest.fixture()
def store(tmp_path):
    s = DuckDBStore(tmp_path / "test.duckdb")
    s.initialize()
    yield s
    s.close()


def test_migration_creates_three_metadata_tables(store):
    tables = {
        r[0]
        for r in store.connection.execute(
            "SELECT table_name FROM information_schema.tables"
        ).fetchall()
    }
    assert {
        "industry_index_meta",
        "etf_meta",
        "industry_etf_map",
    } <= tables


def test_industry_index_meta_roundtrip(store):
    store.connection.execute(
        """
        INSERT INTO industry_index_meta
        (thscode, name, level, tag, source, ingested_at)
        VALUES ('881101.TI', '种植业与林业', 'l1', 'industry', 'hithink', ?)
        """,
        [datetime.now(timezone.utc)],
    )
    row = store.connection.execute(
        "SELECT thscode, level FROM industry_index_meta"
    ).fetchone()
    assert row == ("881101.TI", "l1")


def test_industry_index_meta_pk_blocks_duplicate_source(store):
    now = datetime.now(timezone.utc)
    store.connection.execute(
        "INSERT INTO industry_index_meta VALUES ('881101.TI', '种植业与林业', 'l1', 'industry', 'hithink', ?)",
        [now],
    )
    with pytest.raises(Exception):
        store.connection.execute(
            "INSERT INTO industry_index_meta VALUES ('881101.TI', '种植业与林业', 'l1', 'industry', 'hithink', ?)",
            [now],
        )


def test_etf_meta_roundtrip(store):
    store.connection.execute(
        """
        INSERT INTO etf_meta
        (thscode, name, fund_type, tracking_index, fund_company, list_date, is_t0, source, ingested_at)
        VALUES ('512880.SH', '证券ETF', 'industry', '399975.SZ', '国泰基金', ?, FALSE, 'hithink', ?)
        """,
        [date(2016, 8, 4), datetime.now(timezone.utc)],
    )
    row = store.connection.execute(
        "SELECT thscode, fund_type, is_t0 FROM etf_meta"
    ).fetchone()
    assert row == ("512880.SH", "industry", False)


def test_industry_etf_map_requires_verified_flag_default(store):
    now = datetime.now(timezone.utc)
    store.connection.execute(
        """
        INSERT INTO industry_etf_map
        (industry_thscode, etf_thscode, confidence, source, ingested_at)
        VALUES ('881157.TI', '512880.SH', 'high', 'hithink', ?)
        """,
        [now],
    )
    row = store.connection.execute(
        "SELECT manually_verified FROM industry_etf_map"
    ).fetchone()
    assert row == (False,)


def test_migration_idempotent_on_reopen(tmp_path):
    path = tmp_path / "reopen.duckdb"
    s1 = DuckDBStore(path)
    s1.initialize()
    s1.connection.execute(
        "INSERT INTO industry_index_meta VALUES ('881101.TI', '种植业与林业', 'l1', 'industry', 'hithink', ?)",
        [datetime.now(timezone.utc)],
    )
    s1.close()
    s2 = DuckDBStore(path)
    s2.initialize()
    row = s2.connection.execute("SELECT COUNT(*) FROM industry_index_meta").fetchone()
    s2.close()
    assert row == (1,)


def test_delete_where_snapshot_replacement(store):
    now = datetime.now(timezone.utc)
    for code in ("881101.TI", "881102.TI", "885001.TI"):
        store.connection.execute(
            "INSERT INTO industry_index_meta VALUES (?, 'x', 'l1', 'industry', 'hithink', ?)",
            [code, now],
        )
    deleted = store.delete_where("industry_index_meta", {"source": "hithink"})
    assert deleted == 3
    assert store.connection.execute(
        "SELECT COUNT(*) FROM industry_index_meta"
    ).fetchone() == (0,)


def test_delete_where_is_fail_closed(store):
    now = datetime.now(timezone.utc)
    store.connection.execute(
        "INSERT INTO industry_index_meta VALUES ('881101.TI', 'x', 'l1', 'industry', 'hithink', ?)",
        [now],
    )
    with pytest.raises(ValueError):
        store.delete_where("industry_index_meta", {})  # 拒绝无条件删除
    with pytest.raises(ValueError):
        store.delete_where("not_a_table", {"source": "hithink"})
