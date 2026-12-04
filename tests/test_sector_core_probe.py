"""同板块 core probe 代表股必须从真实成分表派生，且 point-in-time 安全。

11-05 换血后每个板块只配了 1 只核心票，而它正是 watchlist 里被评估的那只票；
``signal_input`` 的 ``if core_code != code`` 把它排除后 core_probes 恒空，
``BREAKOUT_FOLLOW`` 的 required ``sector_sync`` 因此永远 unknown。

修法不是拍脑袋往配置里硬塞代码，而是从 ``sector_memberships`` 里按截至当日的
真实成交额挑非 watchlist 代表股。本文件钉住派生规则；判据阈值一律不动。
"""

from datetime import date
from pathlib import Path

from panfeng.automation.sector_core_probe import select_sector_core_probes
from panfeng.storage.duckdb_store import DuckDBStore

SECTOR = "881273.TI"
AS_OF = date(2026, 12, 3)


def _seed(db_path: Path) -> None:
    with DuckDBStore(db_path) as store:
        rows = [
            (date(2026, 10, 19), "000568.SZ", SECTOR),
            (date(2026, 10, 19), "000858.SZ", SECTOR),
            (date(2026, 10, 19), "600809.SH", SECTOR),
            (date(2026, 10, 19), "600197.SH", SECTOR),
            (date(2026, 10, 19), "603198.SH", "881133.TI"),
            (date(2026, 12, 20), "999999.SZ", SECTOR),  # 未来快照，不可用
        ]
        for day, code, sector in rows:
            store.connection.execute(
                "INSERT INTO sector_memberships VALUES (?, ?, 'industry', ?, 'x', "
                "'hithink', CURRENT_TIMESTAMP)",
                [day, code, sector],
            )
        bars = [
            ("000568.SZ", date(2026, 12, 2), 100.0),
            ("000858.SZ", date(2026, 12, 2), 200.0),
            ("600809.SH", date(2026, 12, 2), 900.0),
            ("600197.SH", date(2026, 12, 2), 0.0),  # 停牌/无成交，不能当探针
            ("000568.SZ", date(2026, 12, 9), 999.0),  # 未来 bar，不可知
            ("603198.SH", date(2026, 12, 2), 300.0),
        ]
        for code, day, turnover in bars:
            store.connection.execute(
                "INSERT INTO daily_bars "
                "(thscode, trade_date, close, volume, turnover, source, adjust, ingested_at) "
                "VALUES (?, ?, 1.0, 1, ?, 'hithink', 'qfq', CURRENT_TIMESTAMP)",
                [code, day, turnover],
            )


def test_derived_core_probes_are_real_members_ranked_by_turnover(tmp_path: Path):
    db_path = tmp_path / "p.duckdb"
    _seed(db_path)
    with DuckDBStore(db_path) as store:
        result = select_sector_core_probes(
            store,
            sector_codes=(SECTOR,),
            excluded_codes={"600809.SH"},
            as_of=AS_OF,
            limit=2,
        )

    assert result == {SECTOR: ("000858.SZ", "000568.SZ")}


def test_derived_core_probes_skip_sectors_without_usable_members(tmp_path: Path):
    db_path = tmp_path / "p.duckdb"
    _seed(db_path)
    with DuckDBStore(db_path) as store:
        result = select_sector_core_probes(
            store,
            sector_codes=("881141.TI",),
            excluded_codes=set(),
            as_of=AS_OF,
        )
    assert result == {}


def test_derived_core_probes_fail_closed_when_tables_missing(tmp_path: Path):
    db_path = tmp_path / "no-memberships.duckdb"
    with DuckDBStore(db_path) as store:
        store.connection.execute("DROP TABLE sector_memberships")
        result = select_sector_core_probes(
            store, sector_codes=(SECTOR,), excluded_codes=set(), as_of=AS_OF
        )
    assert result == {}


def test_derived_core_probes_honor_zero_limit(tmp_path: Path):
    db_path = tmp_path / "p.duckdb"
    _seed(db_path)
    with DuckDBStore(db_path) as store:
        result = select_sector_core_probes(
            store,
            sector_codes=(SECTOR,),
            excluded_codes=set(),
            as_of=AS_OF,
            limit=0,
        )
    assert result == {}
