from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import date, datetime, timezone
from types import SimpleNamespace
from typing import Any

import duckdb
import pandas as pd

from panfeng.factors.fundamentals import fundamentals_frame
from panfeng.factors.pit_calendar import PIT_SOURCE
from panfeng.storage.write_coordinator import WriterLeaseError
import tools.fetch_fundamentals_pit as fetch_mod
from tools.fetch_fundamentals_pit import (
    build_pit_rows,
    load_flushed,
    load_progress,
    save_flushed,
)
from tools.factor_pit_backtest import (
    pit_sufficiency,
    pit_visible_latest,
    tier_forward_returns,
)


def test_build_pit_rows_sets_legal_disclosure_asof_and_restated_source():
    """回补核心：报告期 -> 法定披露日 as_of + restated 源，不冒充首见。"""
    period = "2023-4"
    parsed: dict[str, dict[str, Any]] = {
        "600519.SH": {
            "roe_weighted": 30.0,
            "net_profit_yoy": 15.0,
            "revenue_yoy": 12.0,
        },
        "000858.SZ": {
            "roe_weighted": 20.0,
            "net_profit_yoy": 10.0,
            "revenue_yoy": None,
        },
    }
    frame = build_pit_rows(
        parsed,
        report_period=period,
        ingested_at=datetime(2026, 12, 16, tzinfo=timezone.utc),
    )
    assert len(frame) == 2
    assert set(frame["source"]) == {PIT_SOURCE}
    assert set(frame["as_of_date"]) == {date(2024, 4, 30)}
    assert set(frame["report_period"]) == {period}


def test_pit_and_first_fetch_sources_are_distinct_in_store_key():
    """两种源的主键含 source，同票同期可共存互不覆盖。"""
    period = "2023-4"
    rows = [
        {
            "thscode": "600519.SH",
            "report_period": period,
            "roe_weighted": 30.0,
            "net_profit_yoy": 15.0,
            "revenue_yoy": 12.0,
        }
    ]
    a = fundamentals_frame(rows, as_of=date(2026, 10, 22), source="hithink")
    b = build_pit_rows(
        {
            "600519.SH": {
                k: rows[0][k] for k in ("roe_weighted", "net_profit_yoy", "revenue_yoy")
            }
        },
        report_period=period,
    )
    combined = pd.concat([a, b], ignore_index=True)
    keys = list(
        zip(
            combined["thscode"],
            combined["report_period"],
            combined["as_of_date"],
            combined["source"],
        )
    )
    assert len(set(keys)) == 2


def test_restated_row_invisible_before_legal_date():
    """对抗：法定披露日前一行都不能可见（无前视）。"""
    period = "2025-2"  # 法定 2025-08-31
    frame = build_pit_rows(
        {
            "000858.SZ": {
                "roe_weighted": 20.0,
                "net_profit_yoy": 10.0,
                "revenue_yoy": 8.0,
            }
        },
        report_period=period,
    )
    visible = frame[frame["as_of_date"] <= date(2025, 8, 30)]
    assert visible.empty
    assert not frame[frame["as_of_date"] <= date(2025, 8, 31)].empty


def test_pit_visible_latest_picks_newest_visible_report_only():
    """point-in-time 可见性：只看 as_of 之前最新报告期，未来报告不可见。"""
    rows = pd.DataFrame(
        [
            {
                "thscode": "X",
                "report_period": "2023-4",
                "as_of_date": date(2024, 4, 30),
                "roe_weighted": 10.0,
            },
            {
                "thscode": "X",
                "report_period": "2024-2",
                "as_of_date": date(2024, 8, 31),
                "roe_weighted": 20.0,
            },
            {
                "thscode": "X",
                "report_period": "2024-4",
                "as_of_date": date(2025, 4, 30),
                "roe_weighted": 30.0,
            },
        ]
    )
    assert pit_visible_latest(rows, date(2024, 6, 1)) == 10.0
    assert pit_visible_latest(rows, date(2024, 9, 1)) == 20.0
    assert pit_visible_latest(rows, date(2025, 1, 1)) == 20.0  # 年报未披露
    assert pit_visible_latest(rows, date(2025, 5, 1)) == 30.0


def test_pit_visible_latest_fail_closed_when_nothing_visible():
    rows = pd.DataFrame(
        [
            {
                "thscode": "X",
                "report_period": "2024-4",
                "as_of_date": date(2025, 4, 30),
                "roe_weighted": 30.0,
            },
        ]
    )
    assert pit_visible_latest(rows, date(2024, 1, 1)) is None


def test_tier_forward_returns_reports_as_is_no_monotonicity_fix():
    """分层收益如实报告：top<bottom 也要原样返回，不修参。"""
    panel = pd.DataFrame(
        {
            "thscode": ["A", "B", "C", "D"],
            "factor": [1.0, 2.0, 3.0, 4.0],
            "fwd": [0.05, 0.03, 0.01, -0.01],  # 单调递减：top tier 更差
        }
    )
    result = tier_forward_returns(panel, n_tiers=2)
    assert result["monotone_top_gt_bottom"] is False
    assert result["top"]["mean"] < result["bottom"]["mean"]


def test_load_progress_keeps_only_rows_with_parsed_fields(tmp_path):
    """只有 status 没字段的旧进度不算完成：值没落盘就不能跳过。"""
    path = tmp_path / "progress-2022-1.jsonl"
    path.write_text(
        "\n".join(
            [
                json.dumps({"thscode": "A", "status": "ok"}),  # 旧格式，必须重抓
                json.dumps(
                    {"thscode": "B", "status": "ok", "fields": {"roe_weighted": 12.0}}
                ),
                "not json",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    stored, failed = load_progress(path)
    assert set(stored) == {"B"}
    assert stored["B"]["roe_weighted"] == 12.0
    assert failed == set()


def test_load_progress_last_record_wins_and_failure_invalidates(tmp_path):
    """重抓失败必须撤销之前的 ok，避免把陈旧解析值当成已完成。"""
    path = tmp_path / "progress-2022-1.jsonl"
    path.write_text(
        "\n".join(
            [
                json.dumps(
                    {"thscode": "A", "status": "ok", "fields": {"roe_weighted": 1.0}}
                ),
                json.dumps({"thscode": "A", "status": "failed", "error": "boom"}),
                json.dumps(
                    {"thscode": "A", "status": "ok", "fields": {"roe_weighted": 2.0}}
                ),
                json.dumps({"thscode": "B", "status": "failed", "error": "boom"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    stored, failed = load_progress(path)
    assert stored == {"A": {"roe_weighted": 2.0}}
    assert failed == {"B"}


def test_sufficiency_rejects_stale_test_segment_even_with_many_rows():
    """总量过关但 test 段全是陈旧报告 -> 必须判不充分，不许冒充 edge 证据。"""
    import pandas as pd

    n = 1500
    rows = pd.DataFrame(
        {
            "thscode": [f"{i:06d}.SZ" for i in range(n)] * 2,
            "as_of_date": [date(2022, 4, 30)] * n + [date(2023, 4, 30)] * n,
        }
    )
    result = pit_sufficiency(rows)
    assert result["pit_rows"] == 3000
    assert result["pit_codes"] == n >= 1000
    assert result["test_rows"] == 0
    assert result["sufficient"] is False
    assert any("test-segment" in r for r in result["reasons"])


def test_sufficiency_passes_when_test_segment_has_fresh_reports():
    import pandas as pd

    n = 1500
    # test 段自身需 >=3000 行 / >=1000 票，故用 3 份快照 × n 票构造。
    rows = pd.DataFrame(
        {
            "thscode": [f"{i:06d}.SZ" for i in range(n)] * 3,
            "as_of_date": (
                [date(2023, 4, 30)] * n
                + [date(2025, 4, 30)] * n
                + [date(2025, 8, 31)] * n
            ),
        }
    )
    result = pit_sufficiency(rows)
    assert result["test_rows"] == 2 * n
    assert result["test_codes"] == n
    assert result["sufficient"] is True
    assert result["reasons"] == []


def test_flushed_index_roundtrip_and_missing_file(tmp_path):
    path = tmp_path / "flushed-2022-1.json"
    assert load_flushed(path) == set()
    save_flushed(path, {"B", "A"})
    assert load_flushed(path) == {"A", "B"}
    assert not (tmp_path / "flushed-2022-1.json.tmp").exists()


def test_flush_rows_defers_on_persistent_write_lock(monkeypatch, tmp_path):
    """撞锁耗尽重试后不崩溃：返回 0、不标 durable，待写数据留在进度文件待重建。

    长回补会撞上定时任务（全市场日线摄取）持锁 1~2h；10 分钟内重试完就抛异常
    会让十几小时的抓取卡在一个可恢复的瞬时冲突上崩溃退出。
    """

    @contextmanager
    def always_locked(*args, **kwargs):
        raise WriterLeaseError("held by fetch_universe_bars")
        yield  # pragma: no cover

    monkeypatch.setattr(fetch_mod, "writer_lease", always_locked)
    monkeypatch.setattr(fetch_mod, "_LOCK_RETRIES", 2)
    monkeypatch.setattr(fetch_mod, "_LOCK_WAIT_SECONDS", 0)

    flushed: set[str] = set()
    flushed_path = tmp_path / "flushed-2022-4.json"
    parsed = {
        "600519.SH": {
            "roe_weighted": 30.0,
            "net_profit_yoy": 15.0,
            "revenue_yoy": 12.0,
        }
    }
    config = SimpleNamespace(storage=SimpleNamespace(database=tmp_path / "x.duckdb"))

    written = fetch_mod.flush_rows(
        parsed,
        config=config,
        report="2022-4",
        flushed=flushed,
        flushed_path=flushed_path,
    )

    assert written == 0
    assert flushed == set()
    assert not flushed_path.exists()


def test_flush_rows_marks_durable_only_after_success(monkeypatch, tmp_path):
    """写库成功后才标 flushed；返回写入行数。"""

    class FakeStore:
        def __init__(self, db):
            self.db = db

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def write_dataframe(self, table, frame, keys):
            return len(frame)

    @contextmanager
    def free_lease(*args, **kwargs):
        yield SimpleNamespace()

    monkeypatch.setattr(fetch_mod, "writer_lease", free_lease)
    monkeypatch.setattr(fetch_mod, "DuckDBStore", FakeStore)

    flushed: set[str] = set()
    flushed_path = tmp_path / "flushed-2022-4.json"
    parsed = {
        "600519.SH": {
            "roe_weighted": 30.0,
            "net_profit_yoy": 15.0,
            "revenue_yoy": 12.0,
        }
    }
    config = SimpleNamespace(storage=SimpleNamespace(database=tmp_path / "x.duckdb"))

    written = fetch_mod.flush_rows(
        parsed,
        config=config,
        report="2022-4",
        flushed=flushed,
        flushed_path=flushed_path,
    )

    assert written == 1
    assert flushed == {"600519.SH"}
    assert load_flushed(flushed_path) == {"600519.SH"}


def test_load_universe_codes_falls_back_to_progress_on_lock(monkeypatch, tmp_path):
    """启动读股票池撞锁时，从进度文件已有 thscode 兜底，不因瞬时写锁挂掉。"""

    class LockedStore:
        def __init__(self, db, **kwargs):
            raise duckdb.IOException("Could not set lock")

    monkeypatch.setattr(fetch_mod, "DuckDBStore", LockedStore)
    monkeypatch.setattr(fetch_mod, "_LOCK_RETRIES", 2)
    monkeypatch.setattr(fetch_mod, "_LOCK_WAIT_SECONDS", 0)

    progress_dir = tmp_path / "progress"
    progress_dir.mkdir()
    (progress_dir / "progress-2022-1.jsonl").write_text(
        "\n".join(
            json.dumps({"thscode": c, "status": "ok", "fields": {}})
            for c in ("600519.SH", "000858.SZ")
        )
        + "\n"
    )
    (progress_dir / "progress-2022-2.jsonl").write_text(
        json.dumps({"thscode": "601398.SH", "status": "ok", "fields": {}}) + "\n"
    )
    config = SimpleNamespace(storage=SimpleNamespace(database=tmp_path / "x.duckdb"))

    codes = fetch_mod.load_universe_codes(config, progress_dir, [])

    assert codes == ["000858.SZ", "600519.SH", "601398.SH"]


def test_load_universe_codes_explicit_symbols_skip_db(monkeypatch, tmp_path):
    """显式 --symbol 时零数据库访问。"""

    def explode(*args, **kwargs):
        raise AssertionError("must not open DuckDB for explicit symbols")

    monkeypatch.setattr(fetch_mod, "DuckDBStore", explode)
    config = SimpleNamespace(storage=SimpleNamespace(database=tmp_path / "x.duckdb"))
    codes = fetch_mod.load_universe_codes(config, tmp_path / "p", ["000001.SZ"])
    assert codes == ["000001.SZ"]
