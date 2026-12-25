"""横截面动量预检工具的合成数据单测。"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pytest

from tools.cross_section_probe import (
    HOLDING_DAYS,
    ROUND_TRIP_COST,
    probe,
)

START = date(2022, 1, 3)
TOTAL_DAYS = 60
WINDOW = 20
MIGRATIONS = (Path("panfeng/storage/migrations/023_delisted_universe.sql"),)


def _days(n: int) -> list[date]:
    return [START + timedelta(days=i) for i in range(n)]


def _synthetic_rows() -> list[tuple[str, date, float, str, str]]:
    rows: list[tuple[str, date, float, str, str]] = []
    days = _days(TOTAL_DAYS)
    # 5 只票，动量排序稳定：涨 > 缓涨 > 横 > 缓跌 > 跌，每天恰好填满 5 档
    for i, day in enumerate(days):
        rows.append(("600000.SH", day, 100.0 + i * 1.0, "forward", "hithink"))  # 单调涨
        rows.append(("600001.SH", day, 100.0 + i * 0.3, "forward", "hithink"))  # 缓涨
        rows.append(
            ("300001.SZ", day, 100.0 + (i % 3) * 0.1, "forward", "hithink")
        )  # 横盘
        rows.append(("000002.SZ", day, 100.0 - i * 0.2, "forward", "hithink"))  # 缓跌
        rows.append(("000001.SZ", day, 100.0 - i * 0.5, "forward", "hithink"))  # 单调跌
    # 停牌断档票：前 25 天有价，断 60 天，恢复 20 天——全部信号要么缺
    # 20 日回看（恢复段 lag 跨断档），要么缺 T+20（断档前段的 T+20 落在
    # 断档中），应被 GAP 过滤贡献 0 行。
    gap_days = days[:25] + [days[24] + timedelta(days=60 + k) for k in range(1, 21)]
    for i, day in enumerate(gap_days):
        rows.append(("600599.SH", day, 50.0, "forward", "hithink"))
    return rows


@pytest.fixture()
def memory_db() -> Iterator[duckdb.DuckDBPyConnection]:
    conn = duckdb.connect(":memory:")
    conn.execute(
        """CREATE TABLE daily_bars (
               thscode VARCHAR, trade_date DATE, close DOUBLE,
               adjust VARCHAR, source VARCHAR, volume DOUBLE
           )"""
    )
    conn.executemany(
        "INSERT INTO daily_bars VALUES (?, ?, ?, ?, ?, 1000.0)",
        _synthetic_rows(),
    )
    yield conn
    conn.close()


def test_probe_ranks_momentum_and_computes_forward_returns(
    memory_db: duckdb.DuckDBPyConnection,
) -> None:
    result = probe(
        memory_db, START, START + timedelta(days=TOTAL_DAYS - 1), windows=(WINDOW,)
    )
    data = result["windows"][str(WINDOW)]
    tiles = data["all_period"]

    assert sum(tiles[t]["count"] for t in tiles) > 0
    # 强者档毛收益高于弱者档：合成数据构造单调涨/跌票，分层必须区分开
    assert tiles["5"]["gross_mean"] > tiles["1"]["gross_mean"]
    # 扣费口径与 evaluator 一致
    for tile in tiles.values():
        if tile["count"]:
            assert tile["net_mean"] == pytest.approx(
                tile["gross_mean"] - ROUND_TRIP_COST
            )
    # 裁决结构完整
    verdict = data["verdict"]
    for key in (
        "q5_q1_gross_spread",
        "tile_monotonic_correlation",
        "q5_net_mean",
        "yearly_spreads",
        "passed",
    ):
        assert key in verdict


def test_probe_excludes_gap_blocked_signals(
    memory_db: duckdb.DuckDBPyConnection,
) -> None:
    """断档票的全部信号应被日期差过滤，不污染任何分档。"""
    solo = probe(
        memory_db, START, START + timedelta(days=TOTAL_DAYS - 1), windows=(WINDOW,)
    )
    data = solo["windows"][str(WINDOW)]["all_period"]
    # 五只正常票（填满 5 档）：信号日 T+20 可用的天数 = TOTAL - WINDOW - HOLDING，
    # 每天 5 票各 1 行且档间均衡；断档票 0 贡献。
    total = sum(t["count"] for t in data.values())
    assert total == (TOTAL_DAYS - WINDOW - HOLDING_DAYS) * 5
    counts = {t["count"] for t in data.values()}
    assert counts == {(TOTAL_DAYS - WINDOW - HOLDING_DAYS)}


def test_probe_metadata_states_survivorship_bias(
    memory_db: duckdb.DuckDBPyConnection,
) -> None:
    result = probe(memory_db, START, START + timedelta(days=30), windows=(WINDOW,))
    assert "幸存者" in result["metadata"]["bias_note"]
    assert result["metadata"]["round_trip_cost"] == ROUND_TRIP_COST


@pytest.fixture()
def pit_db() -> Iterator[duckdb.DuckDBPyConnection]:
    """现存表一只票 + 退市表一只票，两表形状一致，验证并集语义。"""
    conn = duckdb.connect(":memory:")
    for path in MIGRATIONS:
        conn.execute(path.read_text(encoding="utf-8"))
    conn.execute(
        """CREATE TABLE daily_bars (
               thscode VARCHAR, trade_date DATE, close DOUBLE,
               adjust VARCHAR, source VARCHAR, volume DOUBLE
           )"""
    )
    days = _days(TOTAL_DAYS)
    for i, day in enumerate(days):
        conn.execute(
            "INSERT INTO daily_bars VALUES ('600000.SH', ?, ?, 'forward', 'hithink', 1000.0)",
            [day, 100.0 + i * 1.0],  # 单调涨
        )
        price = 100.0 - i * 0.5  # 单调跌（输家）
        conn.execute(
            "INSERT INTO delisted_daily_bars VALUES ('300799.SZ', ?, ?, ?, ?, ?, NULL, NULL, 'tencent', 'qfq', NULL, NOW())",
            [day, price, price, price, price],
        )
    yield conn
    conn.close()


def test_pit_universe_includes_delisted_snapshot_excludes(
    pit_db: duckdb.DuckDBPyConnection,
) -> None:
    snap = probe(
        pit_db, START, START + timedelta(days=TOTAL_DAYS - 1), windows=(WINDOW,)
    )
    assert snap["metadata"]["pool"] == "universe_snapshot"
    # snapshot 只看到现存表：每天仅 1 行信号，NTILE 全部落 Q1
    snap_tiles = snap["windows"][str(WINDOW)]["all_period"]
    assert snap_tiles["1"]["count"] > 0
    assert snap_tiles["2"]["count"] == 0  # 没有第二个标的参与分档

    pit = probe(
        pit_db,
        START,
        START + timedelta(days=TOTAL_DAYS - 1),
        windows=(WINDOW,),
        universe="pit",
    )
    assert pit["metadata"]["pool"] == "pit_snapshot_plus_delisted"
    assert pit["metadata"]["delisted_symbols"] == 1
    pit_tiles = pit["windows"][str(WINDOW)]["all_period"]
    # 两票分档：每天 2 行，按动量升序落 Q1（退市跌票）与 Q2（现存涨票）
    assert pit_tiles["1"]["count"] > 0
    assert pit_tiles["2"]["count"] > 0
    assert pit_tiles["2"]["gross_mean"] > pit_tiles["1"]["gross_mean"]
