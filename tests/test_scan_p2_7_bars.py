"""P2-7 验收（TODO：MFE/MAE bars 输入接入）：scan_p2_7 的 realized bars 加载器。

统计层（``panfeng/reports/review_stats.py``）早已定义 realized_bars 契约，
但扫描工具一直传 ``{}``——MFE/MAE 与次日缺口全量 pending，输入侧从未接入。
本文件钉住 ``tools/scan_p2_7.py::_load_realized_inputs``：

1. 从本地库（只读）按候选 code 与信号日期范围加载已实现日线；
2. 同一 (code, trade_date) 多行取 ingested_at 最新（review_stats 拒绝重复日）；
3. 同一 code 的 adjust 混杂 → 该 code 整体不用（fail-closed，混口径不算数）；
4. 坏点（非正价）丢弃；
5. 交易日历取库内 DISTINCT trade_date（报告日期只是"有报告的交易日"，
   拿它当 1/3/5 日窗口步进会按报告密度漂移）；
6. 缺库/缺表/无候选 → ({}, []) 如实降级。
"""

from __future__ import annotations

from datetime import timezone
from pathlib import Path
from typing import Any

import pytest

from panfeng.storage.duckdb_store import DuckDBStore
from tools.scan_p2_7 import _load_realized_inputs

TZ = timezone.utc


def _report(trade_date: str, codes: tuple[str, ...]) -> dict[str, Any]:
    return {
        "research_only": True,
        "trade_date": trade_date,
        "source_dates": {"signal": trade_date},
        "strategy_candidates": [
            {
                "object_type": "signal_candidate",
                "code": code,
                "trade_date": trade_date,
                "setup_type": "prelaunch_turn",
                "structure_stage": "prelaunch_turn",
                "classification": "watch_only",
                "current_price": 10.0,
                "reason_codes": [],
                "evidence": [],
            }
            for code in codes
        ],
    }


def _insert_bar(
    connection: Any,
    *,
    table: str,
    thscode: str,
    trade_date: str,
    open_price: float,
    high: float,
    low: float,
    close: float,
    source: str = "hithink",
    adjust: str | None = "qfq",
    ingested_at: str = "2026-09-20T00:00:00+00:00",
) -> None:
    connection.execute(
        f"""INSERT INTO {table}
        (thscode, trade_date, open, high, low, close, volume, turnover,
         source, adjust, timestamp, ingested_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            thscode,
            trade_date,
            open_price,
            high,
            low,
            close,
            1000,
            10000.0,
            source,
            adjust,
            0,
            ingested_at,
        ],
    )


def _seed_store(path: Path) -> None:
    with DuckDBStore(path) as store:
        _insert_bar(
            store.connection,
            table="daily_bars",
            thscode="000603.SZ",
            trade_date="2026-09-18",
            open_price=10.0,
            high=10.5,
            low=9.8,
            close=10.2,
        )
        _insert_bar(
            store.connection,
            table="daily_bars",
            thscode="000603.SZ",
            trade_date="2026-09-21",
            open_price=10.2,
            high=10.8,
            low=10.0,
            close=10.6,
        )
        # ETF 走 fund_daily_bars。
        _insert_bar(
            store.connection,
            table="fund_daily_bars",
            thscode="159511.SZ",
            trade_date="2026-09-21",
            open_price=1.0,
            high=1.05,
            low=0.98,
            close=1.02,
        )


def test_bars_loaded_with_calendar(tmp_path) -> None:
    db = tmp_path / "panfeng.duckdb"
    _seed_store(db)
    reports = [_report("2026-09-18", ("000603.SZ",))]
    bars, calendar = _load_realized_inputs(reports, db)
    assert set(bars) == {"000603.SZ"}
    rows = bars["000603.SZ"]
    assert [row["trade_date"] for row in rows] == ["2026-09-18", "2026-09-21"]
    assert rows[0]["open"] == 10.0
    assert rows[1]["high"] == 10.8
    # 日历含库内交易日与报告日本身。
    assert calendar == ["2026-09-18", "2026-09-21"]


def test_etf_bars_come_from_fund_table(tmp_path) -> None:
    db = tmp_path / "panfeng.duckdb"
    _seed_store(db)
    reports = [_report("2026-09-18", ("159511.SZ",))]
    bars, _ = _load_realized_inputs(reports, db)
    assert [row["trade_date"] for row in bars["159511.SZ"]] == ["2026-09-21"]
    assert bars["159511.SZ"][0]["close"] == 1.02


def test_latest_ingest_wins_per_code_and_date(tmp_path) -> None:
    db = tmp_path / "panfeng.duckdb"
    _seed_store(db)
    with DuckDBStore(db) as store:
        # 同日另一 source 的更晚覆盖写（ingested_at 更晚者胜）。
        _insert_bar(
            store.connection,
            table="daily_bars",
            thscode="000603.SZ",
            trade_date="2026-09-21",
            open_price=10.4,
            high=10.9,
            low=10.1,
            close=10.7,
            source="akshare",
            ingested_at="2026-09-21T01:00:00+00:00",
        )
    reports = [_report("2026-09-18", ("000603.SZ",))]
    bars, _ = _load_realized_inputs(reports, db)
    rows = {row["trade_date"]: row for row in bars["000603.SZ"]}
    assert rows["2026-09-21"]["close"] == 10.7
    assert len(bars["000603.SZ"]) == 2  # 无重复交易日


def test_mixed_adjust_codes_are_dropped(tmp_path) -> None:
    db = tmp_path / "panfeng.duckdb"
    _seed_store(db)
    with DuckDBStore(db) as store:
        # 同日两 source 不同 adjust 口径 → 同 code 内 adjust 混杂。
        _insert_bar(
            store.connection,
            table="daily_bars",
            thscode="000603.SZ",
            trade_date="2026-09-21",
            open_price=10.2,
            high=10.8,
            low=10.0,
            close=10.6,
            source="akshare",
            adjust="bfq",
            ingested_at="2026-09-21T02:00:00+00:00",
        )
    reports = [_report("2026-09-18", ("000603.SZ",))]
    bars, _ = _load_realized_inputs(reports, db)
    # fail-closed：混口径的 code 整体不用，而不是挑一个口径混下去。
    assert bars == {}


def test_bad_price_rows_are_dropped(tmp_path) -> None:
    db = tmp_path / "panfeng.duckdb"
    _seed_store(db)
    with DuckDBStore(db) as store:
        _insert_bar(
            store.connection,
            table="daily_bars",
            thscode="000603.SZ",
            trade_date="2026-09-22",
            open_price=0.0,  # 坏点：非正价
            high=10.8,
            low=10.0,
            close=10.6,
        )
    reports = [_report("2026-09-18", ("000603.SZ",))]
    bars, calendar = _load_realized_inputs(reports, db)
    assert "2026-09-22" not in {row["trade_date"] for row in bars["000603.SZ"]}
    assert "2026-09-22" not in calendar


def test_missing_database_degrades(tmp_path) -> None:
    reports = [_report("2026-09-18", ("000603.SZ",))]
    bars, calendar = _load_realized_inputs(reports, tmp_path / "absent.duckdb")
    assert bars == {}
    assert calendar == []


def test_missing_table_degrades(tmp_path) -> None:
    db = tmp_path / "old.duckdb"
    with DuckDBStore(db) as store:
        store.connection.execute("CREATE TABLE other (x INTEGER)")
    reports = [_report("2026-09-18", ("000603.SZ",))]
    bars, calendar = _load_realized_inputs(reports, db)
    # 无 bars 可加载，但报告日本身是真实交易日——日历保留它，
    # 否则 signal_date 无法在窗口步进里 index。
    assert bars == {}
    assert calendar == ["2026-09-18"]


def test_no_candidates_degrades(tmp_path) -> None:
    db = tmp_path / "panfeng.duckdb"
    _seed_store(db)
    bars, calendar = _load_realized_inputs([], db)
    assert bars == {}
    assert calendar == []


def test_window_covers_max_signal_plus_margin(tmp_path) -> None:
    db = tmp_path / "panfeng.duckdb"
    _seed_store(db)
    # 末信号日 09-18 之后 +14 自然日内的 bars 都该被加载（09-21 在内）。
    reports = [
        _report("2026-09-15", ("000603.SZ",)),
        _report("2026-09-18", ("000603.SZ",)),
    ]
    bars, calendar = _load_realized_inputs(reports, db)
    assert {row["trade_date"] for row in bars["000603.SZ"]} == {
        "2026-09-18",
        "2026-09-21",
    }
    assert calendar == ["2026-09-15", "2026-09-18", "2026-09-21"]


def test_bars_feed_review_statistics_mfe(tmp_path) -> None:
    """端到端半链：加载的 bars 让 MFE/MAE 从 pending 变为可计算。

    期望值由测试内独立参考实现复算：基线 = 次日 open，1 日窗口 MFE =
    (high - baseline) / baseline。
    """
    from panfeng.reports.review_stats import build_review_statistics

    db = tmp_path / "panfeng.duckdb"
    with DuckDBStore(db) as store:
        # 信号日 09-18；次日起三天 bars 供 1/3/5 窗口。
        for day, (open_price, high, low, close) in enumerate(
            [
                (10.2, 10.5, 10.0, 10.3),
                (10.3, 10.8, 10.2, 10.6),
                (10.6, 10.9, 10.4, 10.8),
            ],
            start=1,
        ):
            _insert_bar(
                store.connection,
                table="daily_bars",
                thscode="000603.SZ",
                trade_date=f"2026-09-{18 + day:02d}",
                open_price=open_price,
                high=high,
                low=low,
                close=close,
            )
    reports = [_report("2026-09-18", ("000603.SZ",))]
    bars, calendar = _load_realized_inputs(reports, db)
    result = build_review_statistics(
        reports, realized_bars=bars, trading_dates=calendar, min_samples=1
    )
    group = result["signal_groups"]["by_setup"]["prelaunch_turn"]
    mfe = group["mfe_mae"]["1"]
    # 唯一样本：信号 09-18，次日 09-19 open=10.2 为基线，1 日窗口即 09-19，
    # MFE = (10.5 - 10.2) / 10.2。
    assert mfe["status"] == "ok"
    assert mfe["n_complete"] == 1
    assert mfe["mfe_mean"] == pytest.approx((10.5 - 10.2) / 10.2)
    # 无 bars 时同一样本只能 pending——接入前后可区分。
    without = build_review_statistics(
        reports, realized_bars={}, trading_dates=calendar, min_samples=1
    )
    assert (
        without["signal_groups"]["by_setup"]["prelaunch_turn"]["mfe_mae"]["1"]["status"]
        == "insufficient_sample"
    )
