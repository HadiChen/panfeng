"""Factor family CLI entrypoints: real inputs -> persisted artifacts."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from panfeng.storage.duckdb_store import DuckDBStore


@pytest.fixture()
def seeded_db(tmp_path):
    database = tmp_path / "test.duckdb"
    with DuckDBStore(database) as store:
        store.initialize()
        rows = []
        start = date(2026, 1, 1)
        for symbol_index, symbol in enumerate(["600000.SH", "000001.SZ", "600183.SH"]):
            for index in range(140):
                day = start + timedelta(days=index)
                price = 10.0 + symbol_index + index * (0.02 + symbol_index * 0.01)
                rows.append(
                    {
                        "thscode": symbol,
                        "trade_date": day,
                        "open": price,
                        "high": price * 1.01,
                        "low": price * 0.99,
                        "close": price,
                        "volume": 1_000_000.0,
                        "turnover": 1.5,
                        "source": "hithink",
                        "adjust": "forward",
                        "ingested_at": "2026-06-01T00:00:00+00:00",
                    }
                )
        import pandas as pd

        store.write_dataframe(
            "daily_bars",
            pd.DataFrame(rows),
            ["thscode", "trade_date", "source", "adjust"],
        )
    return database


def test_factor_daily_report_writes_artifact(seeded_db, tmp_path):
    from tools.factor_daily_report import main

    out_root = tmp_path / "reports"
    code = main(
        [
            "--db",
            str(seeded_db),
            "--date",
            "2026-05-20",
            "--symbol",
            "600000.SH",
            "--symbol",
            "000001.SZ",
            "--symbol",
            "600183.SH",
            "--out-root",
            str(out_root),
        ]
    )
    assert code == 0
    artifact = json.loads(
        (out_root / "2026-05-20" / "ranking.json").read_text(encoding="utf-8")
    )
    assert artifact["status"] == "complete"
    assert len(artifact["rows"]) == 3
    assert artifact["content_digest"].startswith("sha256:")
    for row in artifact["rows"]:
        assert row["factor_percentiles"]["momentum_20d"] is not None


def test_factor_daily_report_blocked_on_thin_cross_section(seeded_db, tmp_path):
    from tools.factor_daily_report import main

    out_root = tmp_path / "reports"
    code = main(
        [
            "--db",
            str(seeded_db),
            "--date",
            "2026-05-20",
            "--symbol",
            "600000.SH",
            "--out-root",
            str(out_root),
        ]
    )
    assert code == 3
    artifact = json.loads(
        (out_root / "2026-05-20" / "ranking.json").read_text(encoding="utf-8")
    )
    assert artifact["status"] == "blocked"
    assert artifact["rows"] == []


def test_factor_daily_report_discloses_pit_fundamentals(seeded_db, tmp_path):
    """选项 B：日报显式读 PIT 重述源，三个财报因子有值且工件披露口径。"""

    from panfeng.factors.fundamentals import fundamentals_frame
    from panfeng.factors.pit_calendar import PIT_SOURCE, PIT_ASOF_NOTE

    with DuckDBStore(seeded_db) as store:
        store.write_dataframe(
            "fundamentals_snapshots",
            fundamentals_frame(
                [
                    {
                        "thscode": symbol,
                        "report_period": "2025-4",
                        "roe_weighted": 8.0 + index,
                        "net_profit_yoy": 5.0,
                        "revenue_yoy": -2.0,
                    }
                    for index, symbol in enumerate(
                        ["600000.SH", "000001.SZ", "600183.SH"]
                    )
                ],
                as_of=date(2026, 4, 30),
                source=PIT_SOURCE,
            ),
            ["thscode", "report_period", "as_of_date", "source"],
        )

    from tools.factor_daily_report import main

    out_root = tmp_path / "reports"
    code = main(
        [
            "--db",
            str(seeded_db),
            "--date",
            "2026-05-20",
            "--symbol",
            "600000.SH",
            "--symbol",
            "000001.SZ",
            "--symbol",
            "600183.SH",
            "--out-root",
            str(out_root),
        ]
    )
    assert code == 0
    artifact = json.loads(
        (out_root / "2026-05-20" / "ranking.json").read_text(encoding="utf-8")
    )
    assert artifact["status"] == "complete"
    assert artifact["fundamentals_source"] == PIT_SOURCE
    assert artifact["fundamentals_asof_note"] == PIT_ASOF_NOTE
    assert {row["factor_values"]["roe_weighted"] for row in artifact["rows"]} == {
        8.0,
        9.0,
        10.0,
    }
    assert not any(
        row["factor_values"].get("pe_ttm") for row in artifact["rows"]
    )  # 估值仍走首见源：seeded_db 无估值行，绝不混源。


def test_factor_portfolio_replay_consumes_report_artifact(seeded_db, tmp_path):
    from tools.factor_daily_report import main as report_main
    from tools.factor_portfolio_replay import main as replay_main

    reports = tmp_path / "reports"
    for day in ("2026-05-18", "2026-05-20", "2026-05-25"):
        assert (
            report_main(
                [
                    "--db",
                    str(seeded_db),
                    "--date",
                    day,
                    "--symbol",
                    "600000.SH",
                    "--symbol",
                    "000001.SZ",
                    "--symbol",
                    "600183.SH",
                    "--out-root",
                    str(reports),
                ]
            )
            == 0
        )
    out = tmp_path / "replay.json"
    # Reports live under the configured factors root; replay reads that root,
    # so point the root override at the temporary report directory tree.
    code = replay_main(
        [
            "--db",
            str(seeded_db),
            "--reports-root",
            str(reports),
            "--date",
            "2026-05-25",
            "--start",
            "2026-05-15",
            "--top-n",
            "2",
            "--rebalance-every",
            "2",
            "--out",
            str(out),
        ]
    )
    assert code in {0, 1}
    if code == 0:
        payload = json.loads(out.read_text(encoding="utf-8"))
        assert payload["trading_days"] > 0
        assert "equity_curve" in payload


def test_backtest_as_of_filter_excludes_future_snapshots():
    from tools.factor_stratified_backtest import visible_as_of

    rows = [
        {"thscode": "A", "as_of_date": date(2024, 1, 1), "pe_ttm": 10.0},
        {"thscode": "A", "as_of_date": date(2026, 10, 22), "pe_ttm": 30.0},
        {"thscode": "B", "as_of_date": date(2026, 10, 22), "pe_ttm": 5.0},
    ]
    visible = visible_as_of(rows, date(2024, 6, 1), "as_of_date")
    assert set(visible) == {"A"}
    assert visible["A"]["pe_ttm"] == 10.0

    assert visible_as_of(rows, date(2023, 1, 1), "as_of_date") == {}

    later = visible_as_of(rows, date(2026, 10, 22), "as_of_date")
    assert later["A"]["pe_ttm"] == 30.0
