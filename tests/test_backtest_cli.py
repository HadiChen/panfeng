from __future__ import annotations

from datetime import date, timedelta
import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

from panfeng.storage.duckdb_store import DuckDBStore

from panfeng.backtesting.brokers import DEFAULT_LIMIT_PCT
from panfeng.backtesting.reports import render_backtest_markdown

from panfeng.backtesting.engine import (
    BACKTEST_STRATEGIES,
    BENCHMARK_ADJUST,
    BacktestConfig,
    BacktestError,
    SensitivityVariant,
    WalkForwardSegment,
    parse_symbol_limit_pcts,
    render_run_markdown,
    resolve_backtest_symbols,
    run_backtest,
    sensitivity_variants,
    split_in_sample_out_of_sample,
    walk_forward_segments,
)
from tools import backtest as backtest_cli
import panfeng.backtesting.engine as backtest_engine


def assert_root_contract(
    report: dict[str, object],
    *,
    mode: str,
    strategy: str,
    selection_symbols: list[str],
    watchlist_groups: list[str],
    tradable_symbols: list[str],
    groups_by_symbol: dict[str, str],
) -> None:
    assert report["schema_version"] == 2
    assert report["research_only"] is True
    assert report["mode"] == mode
    assert report["strategy"] == strategy
    assert report["strategy_version"] == "1.0.0"
    assert report["selection"] == {
        "symbols": selection_symbols,
        "watchlist_groups": watchlist_groups,
    }
    assert report["benchmark_symbol"] == "000001.SH"
    assert report["tradable_symbols"] == tradable_symbols
    assert report["groups_by_symbol"] == groups_by_symbol


def make_trading_dates(
    start: date, *, count: int, closed_dates: set[date] | None = None
) -> list[date]:
    closed = closed_dates or set()
    trading_dates: list[date] = []
    current = start
    while len(trading_dates) < count:
        if current.weekday() < 5 and current not in closed:
            trading_dates.append(current)
        current += timedelta(days=1)
    return trading_dates


def make_bar_rows_for_dates(
    thscode: str,
    *,
    trading_dates: list[date],
    source: str = "hithink",
    adjust: str | None = "forward",
    start_price: float = 10.0,
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for offset, trade_date in enumerate(trading_dates):
        open_price = start_price + offset * 0.1
        close_price = open_price + 0.05
        high_price = close_price + 0.05
        low_price = open_price - 0.05
        rows.append(
            {
                "thscode": thscode,
                "trade_date": trade_date,
                "open": open_price,
                "high": high_price,
                "low": low_price,
                "close": close_price,
                "volume": 1000 + offset,
                "turnover": float((1000 + offset) * close_price),
                "source": source,
                "adjust": adjust,
                "timestamp": 1_700_000_000_000 + offset,
                "ingested_at": trade_date,
            }
        )
    return rows


def make_custom_bar_rows(
    thscode: str,
    *,
    trading_dates: list[date],
    closes: list[float],
    low_overrides: dict[int, float] | None = None,
    source: str = "hithink",
    adjust: str | None = "forward",
    base_volume: int = 1000,
) -> list[dict[str, object]]:
    if len(trading_dates) != len(closes):
        raise ValueError("trading_dates and closes must have the same length")
    lows = low_overrides or {}
    rows: list[dict[str, object]] = []
    for offset, (trade_date, close_price) in enumerate(
        zip(trading_dates, closes, strict=True)
    ):
        open_price = close_price - 0.02
        high_price = max(open_price, close_price) + 0.02
        low_price = lows.get(offset, min(open_price, close_price) - 0.02)
        rows.append(
            {
                "thscode": thscode,
                "trade_date": trade_date,
                "open": round(open_price, 4),
                "high": round(high_price, 4),
                "low": round(low_price, 4),
                "close": round(close_price, 4),
                "volume": base_volume + offset,
                "turnover": float((base_volume + offset) * close_price),
                "source": source,
                "adjust": adjust,
                "timestamp": 1_700_000_000_000 + offset,
                "ingested_at": trade_date,
            }
        )
    return rows


def make_bar_frame(
    thscode: str,
    *,
    start: date,
    count: int,
    source: str = "hithink",
    adjust: str | None = "forward",
    start_price: float = 10.0,
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for offset in range(count):
        trade_date = start + timedelta(days=offset)
        open_price = start_price + offset * 0.1
        close_price = open_price + 0.05
        high_price = close_price + 0.05
        low_price = open_price - 0.05
        rows.append(
            {
                "thscode": thscode,
                "trade_date": trade_date,
                "open": open_price,
                "high": high_price,
                "low": low_price,
                "close": close_price,
                "volume": 1000 + offset,
                "turnover": float((1000 + offset) * close_price),
                "source": source,
                "adjust": adjust,
                "timestamp": 1_700_000_000_000 + offset,
                "ingested_at": trade_date,
            }
        )
    return rows


def write_bars(store: DuckDBStore, table: str, rows: list[dict[str, object]]) -> None:
    import pandas as pd

    store.write_dataframe(
        table, pd.DataFrame(rows), ["thscode", "trade_date", "source", "adjust"]
    )


@pytest.fixture()
def watchlist_path(tmp_path: Path) -> Path:
    path = tmp_path / "watchlist.yaml"
    path.write_text(
        "metals:\n"
        "  - 600000.SH\n"
        "  - 600001.SH\n"
        "growth:\n"
        "  - 300001.SZ\n"
        "etfs:\n"
        "  - 510300.SH\n",
        encoding="utf-8",
    )
    return path


@pytest.fixture()
def end_to_end_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "phase5.duckdb"
    with DuckDBStore(db_path) as store:
        benchmark = make_bar_frame(
            "000001.SH",
            start=date(2026, 1, 1),
            count=90,
            adjust=BENCHMARK_ADJUST,
            start_price=3000.0,
        )
        stock = make_bar_frame(
            "600000.SH", start=date(2026, 1, 1), count=90, start_price=10.0
        )
        stock_two = make_bar_frame(
            "600001.SH", start=date(2026, 1, 1), count=90, start_price=20.0
        )
        write_bars(store, "index_daily_bars", benchmark)
        write_bars(store, "daily_bars", stock)
        write_bars(store, "daily_bars", stock_two)
    return db_path


@pytest.fixture()
def gapped_trading_dates() -> list[date]:
    return make_trading_dates(
        date(2026, 1, 5),
        count=90,
        closed_dates={date(2026, 2, 16), date(2026, 2, 17), date(2026, 4, 6)},
    )


@pytest.fixture()
def gapped_end_to_end_db(tmp_path: Path, gapped_trading_dates: list[date]) -> Path:
    db_path = tmp_path / "gapped-phase5.duckdb"
    with DuckDBStore(db_path) as store:
        write_bars(
            store,
            "index_daily_bars",
            make_bar_rows_for_dates(
                "000001.SH",
                trading_dates=gapped_trading_dates,
                adjust=BENCHMARK_ADJUST,
                start_price=3000.0,
            ),
        )
        write_bars(
            store,
            "daily_bars",
            make_bar_rows_for_dates(
                "600000.SH", trading_dates=gapped_trading_dates, start_price=10.0
            ),
        )
    return db_path


@pytest.fixture()
def gapped_insufficient_warmup_db(
    tmp_path: Path, gapped_trading_dates: list[date]
) -> Path:
    db_path = tmp_path / "gapped-insufficient.duckdb"
    with DuckDBStore(db_path) as store:
        write_bars(
            store,
            "index_daily_bars",
            make_bar_rows_for_dates(
                "000001.SH",
                trading_dates=gapped_trading_dates,
                adjust=BENCHMARK_ADJUST,
                start_price=3000.0,
            ),
        )
        write_bars(
            store,
            "daily_bars",
            make_bar_rows_for_dates(
                "600002.SH", trading_dates=gapped_trading_dates[10:], start_price=12.0
            ),
        )
    return db_path


@pytest.fixture()
def sparse_stock_warmup_case(tmp_path: Path):
    benchmark_dates = make_trading_dates(date(2026, 1, 5), count=100)
    trading_start = benchmark_dates[70]
    sparse_holes = set(benchmark_dates[10:17])
    stock_dates = [item for item in benchmark_dates if item not in sparse_holes]

    db_path = tmp_path / "sparse-stock-warmup.duckdb"
    with DuckDBStore(db_path) as store:
        write_bars(
            store,
            "index_daily_bars",
            make_bar_rows_for_dates(
                "000001.SH",
                trading_dates=benchmark_dates,
                adjust=BENCHMARK_ADJUST,
                start_price=3000.0,
            ),
        )
        write_bars(
            store,
            "daily_bars",
            make_bar_rows_for_dates(
                "600003.SH", trading_dates=stock_dates, start_price=18.0
            ),
        )

    return db_path, benchmark_dates, stock_dates, trading_start


@pytest.fixture()
def trend_walk_forward_case(tmp_path: Path):
    trading_dates = make_trading_dates(date(2026, 1, 5), count=78)
    benchmark_rows = make_bar_rows_for_dates(
        "000001.SH",
        trading_dates=trading_dates,
        adjust=BENCHMARK_ADJUST,
        start_price=3000.0,
    )
    base_pattern = [10.00, 10.02, 10.01, 10.03, 10.02]
    closes = [base_pattern[index % len(base_pattern)] for index in range(65)]
    closes.extend(
        [
            10.30,
            10.12,
            10.18,
            9.95,
            9.92,
            9.90,
            9.91,
            9.92,
            9.93,
            9.94,
            9.95,
            9.96,
            9.97,
        ]
    )
    low_overrides = {65: 10.00, 67: 9.90}
    stock_rows = make_custom_bar_rows(
        "600010.SH",
        trading_dates=trading_dates,
        closes=closes,
        low_overrides=low_overrides,
    )

    db_path = tmp_path / "trend-walk-forward.duckdb"
    with DuckDBStore(db_path) as store:
        write_bars(store, "index_daily_bars", benchmark_rows)
        write_bars(store, "daily_bars", stock_rows)
    return db_path, trading_dates


@pytest.fixture()
def trend_walk_forward_weak_prestart_case(tmp_path: Path):
    trading_dates = make_trading_dates(date(2026, 1, 5), count=78)
    benchmark_closes = [300.0] * 60 + [
        296.0,
        292.0,
        288.0,
        284.0,
        280.0,
        300.0,
        301.0,
        302.0,
        303.0,
        304.0,
        305.0,
        306.0,
        307.0,
        308.0,
        309.0,
        310.0,
        311.0,
        312.0,
    ]
    benchmark_rows = make_custom_bar_rows(
        "000001.SH",
        trading_dates=trading_dates,
        closes=benchmark_closes,
        adjust=BENCHMARK_ADJUST,
        base_volume=5000,
    )
    base_pattern = [10.00, 10.02, 10.01, 10.03, 10.02]
    closes = [base_pattern[index % len(base_pattern)] for index in range(64)]
    closes.extend(
        [
            10.30,
            10.12,
            10.18,
            9.95,
            9.92,
            9.90,
            9.91,
            9.92,
            9.93,
            9.94,
            9.95,
            9.96,
            9.97,
            9.98,
        ]
    )
    low_overrides = {64: 10.00, 65: 10.00, 66: 9.90}
    stock_rows = make_custom_bar_rows(
        "600011.SH",
        trading_dates=trading_dates,
        closes=closes,
        low_overrides=low_overrides,
    )

    db_path = tmp_path / "trend-walk-forward-weak-prestart.duckdb"
    with DuckDBStore(db_path) as store:
        write_bars(store, "index_daily_bars", benchmark_rows)
        write_bars(store, "daily_bars", stock_rows)
    return db_path, trading_dates


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"start": date(2026, 2, 1), "end": date(2026, 1, 31)}, "start"),
        ({"cash": 0}, "cash"),
        ({"commission_rate": -0.1}, "commission_rate"),
        ({"stamp_tax_rate": -0.1}, "stamp_tax_rate"),
        ({"slippage_perc": 1.0}, "slippage_perc"),
        ({"limit_pct": 1.0}, "limit_pct"),
        ({"symbol_limit_pcts": {"600000.SH": 1.0}}, "symbol_limit_pcts"),
        ({"position_cash_pct": 0.51, "max_positions": 2}, "position_cash_pct"),
        ({"source": "akshare"}, "source"),
        ({"adjust": "qfq"}, "adjust"),
        ({"split_date": date(2026, 1, 15)}, "split_date"),
        ({"walk_forward_train_days": 0}, "walk_forward_train_days"),
        (
            {"walk_forward_train_days": 60, "walk_forward_test_days": 0},
            "walk_forward_test_days",
        ),
        ({"walk_forward_test_days": 10}, "walk_forward_train_days"),
    ],
)
def test_backtest_config_validation_rejects_invalid_values(kwargs, message):
    base = dict(
        strategy="ma5_pullback_right_side",
        start=date(2026, 1, 1),
        end=date(2026, 3, 31),
        cash=100_000.0,
        source="hithink",
        adjust="forward",
        symbols=("600000.SH",),
    )
    with pytest.raises(ValueError, match=message):
        BacktestConfig(**{**base, **kwargs})


def test_backtest_config_normalizes_and_deduplicates_allowed_market_regimes():
    config = BacktestConfig(
        strategy="ma5_pullback_right_side",
        start=date(2026, 1, 1),
        end=date(2026, 3, 31),
        cash=100_000.0,
        symbols=("600000.SH",),
        allowed_market_regimes=(" range ", "trend", "range"),
    )

    assert config.allowed_market_regimes == ("range", "trend")


@pytest.mark.parametrize(
    "allowed_market_regimes",
    [(), ("trend", "unknown"), ("",), "trend,range"],
)
def test_backtest_config_rejects_invalid_allowed_market_regimes(
    allowed_market_regimes,
):
    with pytest.raises(ValueError, match="allowed_market_regimes"):
        BacktestConfig(
            strategy="ma5_pullback_right_side",
            start=date(2026, 1, 1),
            end=date(2026, 3, 31),
            cash=100_000.0,
            symbols=("600000.SH",),
            allowed_market_regimes=allowed_market_regimes,
        )


def test_strategy_registry_exposes_expected_phase5_rules():
    # 批次 39（TODO 734）：新增 mean_reversion_repair（均值回归修复）。
    assert set(BACKTEST_STRATEGIES) == {
        "ma5_pullback_right_side",
        "trend_breakout_pullback",
        "sector_prelaunch_starter",
        "mean_reversion_repair",
    }


def test_resolve_backtest_symbols_supports_explicit_symbols_and_watchlist_groups(
    watchlist_path: Path,
):
    explicit = resolve_backtest_symbols(
        symbols=("600000.SH", "300001.SZ"),
        watchlist_groups=None,
        watchlist_path=watchlist_path,
    )
    from_group = resolve_backtest_symbols(
        symbols=(), watchlist_groups=("metals",), watchlist_path=watchlist_path
    )

    assert explicit.symbols == ("300001.SZ", "600000.SH")
    assert explicit.groups_by_symbol == {}
    assert from_group.symbols == ("600000.SH", "600001.SH")
    assert from_group.groups_by_symbol == {"600000.SH": "metals", "600001.SH": "metals"}


def test_resolve_backtest_symbols_accepts_real_zero_prefixed_stock_codes(
    watchlist_path: Path,
):
    resolved = resolve_backtest_symbols(
        symbols=("000426.SZ", "000603.SZ", "600183.SH"),
        watchlist_groups=None,
        watchlist_path=watchlist_path,
    )

    assert resolved.symbols == ("000426.SZ", "000603.SZ", "600183.SH")


@pytest.mark.parametrize(
    ("symbols", "watchlist_groups", "message"),
    [
        ((), (), "symbols or watchlist_groups"),
        (("510300.SH",), None, "stock-only"),
        ((), ("etfs",), "stock-only"),
        ((), ("missing",), "watchlist group"),
    ],
)
def test_resolve_backtest_symbols_fails_closed_for_non_stock_or_missing_groups(
    watchlist_path: Path,
    symbols: tuple[str, ...],
    watchlist_groups: tuple[str, ...] | None,
    message: str,
):
    with pytest.raises(BacktestError, match=message):
        resolve_backtest_symbols(
            symbols=symbols,
            watchlist_groups=watchlist_groups,
            watchlist_path=watchlist_path,
        )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("600000.SH=0.2,300001.SZ=0.15", {"600000.SH": 0.2, "300001.SZ": 0.15}),
        (None, {}),
        ("", {}),
    ],
)
def test_parse_symbol_limit_pcts_accepts_valid_mapping(
    raw: str | None, expected: dict[str, float]
):
    assert parse_symbol_limit_pcts(raw) == expected


@pytest.mark.parametrize(
    "raw", ["600000.SH", "510300.SH=0.2", "600000.SH=0", "600000.SH=1.2", "bad=0.1"]
)
def test_parse_symbol_limit_pcts_rejects_malformed_or_non_stock_values(raw: str):
    with pytest.raises(BacktestError, match="limit"):
        parse_symbol_limit_pcts(raw)


def test_split_in_sample_out_of_sample_preserves_warmup_and_trading_starts():
    insample, outsample = split_in_sample_out_of_sample(
        start=date(2026, 1, 1),
        end=date(2026, 4, 30),
        split_date=date(2026, 3, 1),
        warmup_bars=60,
    )

    assert insample.label == "in_sample"
    assert insample.data_start == date(2026, 1, 1)
    assert insample.trading_start == date(2026, 1, 1)
    assert insample.data_end == date(2026, 3, 1)
    assert outsample.label == "out_of_sample"
    assert outsample.trading_start == date(2026, 3, 2)
    assert outsample.data_end == date(2026, 4, 30)
    assert outsample.data_start < outsample.trading_start


def test_split_in_sample_out_of_sample_uses_actual_trading_dates_for_warmup_history():
    trading_dates = make_trading_dates(
        date(2026, 1, 5),
        count=12,
        closed_dates={date(2026, 1, 12)},
    )

    _, outsample = split_in_sample_out_of_sample(
        start=trading_dates[0],
        end=trading_dates[-1],
        split_date=date(2026, 1, 12),
        warmup_bars=3,
        trading_dates=trading_dates,
    )

    assert outsample.trading_start == trading_dates[5]
    assert outsample.data_start == trading_dates[2]
    assert (
        len(
            [
                item
                for item in trading_dates
                if outsample.data_start <= item < outsample.trading_start
            ]
        )
        == 3
    )


def test_walk_forward_segments_use_non_overlapping_test_windows_and_warmup_history():
    segments = walk_forward_segments(
        start=date(2026, 1, 1),
        end=date(2026, 6, 30),
        train_days=60,
        test_days=20,
        warmup_bars=60,
    )

    assert len(segments) >= 2
    assert all(isinstance(segment, WalkForwardSegment) for segment in segments)
    assert [segment.test_start for segment in segments] == sorted(
        segment.test_start for segment in segments
    )
    assert all(
        current.test_start > previous.test_end
        for previous, current in zip(segments, segments[1:])
    )
    assert all(
        segment.data_start < segment.trading_start == segment.test_start
        for segment in segments
    )
    assert all(
        segment.train_start <= segment.train_end < segment.test_start
        for segment in segments
    )


def test_walk_forward_segments_use_actual_trading_bars_instead_of_calendar_days():
    trading_dates = make_trading_dates(
        date(2026, 1, 5),
        count=18,
        closed_dates={date(2026, 1, 19), date(2026, 1, 20)},
    )

    segments = walk_forward_segments(
        start=trading_dates[0],
        end=trading_dates[-1],
        train_days=5,
        test_days=3,
        warmup_bars=5,
        trading_dates=trading_dates,
    )

    assert [segment.test_start for segment in segments] == [
        trading_dates[5],
        trading_dates[8],
        trading_dates[11],
        trading_dates[14],
    ]
    assert [segment.test_end for segment in segments] == [
        trading_dates[7],
        trading_dates[10],
        trading_dates[13],
        trading_dates[16],
    ]
    assert all(segment.data_start == segment.train_start for segment in segments)


@pytest.mark.parametrize(
    "trading_dates",
    [
        [date(2026, 1, 5), date(2026, 1, 5)],
        [date(2026, 1, 6), date(2026, 1, 5)],
        [date(2025, 12, 31), date(2026, 1, 5)],
    ],
)
def test_segment_helpers_reject_invalid_actual_trading_dates(trading_dates: list[date]):
    with pytest.raises(BacktestError, match="trading_dates"):
        split_in_sample_out_of_sample(
            start=date(2026, 1, 5),
            end=date(2026, 1, 31),
            split_date=date(2026, 1, 15),
            warmup_bars=2,
            trading_dates=trading_dates,
        )


def test_sensitivity_variants_are_predeclared_and_keep_baseline_label():
    variants = sensitivity_variants()

    assert [variant.label for variant in variants] == [
        "conservative",
        "baseline",
        "lenient",
    ]
    assert all(isinstance(variant, SensitivityVariant) for variant in variants)
    assert all(
        "best" not in variant.label and "optimal" not in variant.label
        for variant in variants
    )
    assert variants[1].strategy_params == {}


def test_run_backtest_returns_serializable_report_with_json_markdown_parity(
    end_to_end_db: Path,
):
    config = BacktestConfig(
        strategy="ma5_pullback_right_side",
        start=date(2026, 1, 1),
        end=date(2026, 3, 31),
        cash=100_000.0,
        source="hithink",
        adjust="forward",
        symbols=("600000.SH",),
    )

    report = run_backtest(config, db_path=end_to_end_db)
    markdown = render_backtest_markdown(report)

    assert_root_contract(
        report,
        mode="single",
        strategy="ma5_pullback_right_side",
        selection_symbols=["600000.SH"],
        watchlist_groups=[],
        tradable_symbols=["600000.SH"],
        groups_by_symbol={},
    )
    assert report["data"]["source"] == "hithink"
    assert report["data"]["adjust"] == "forward"
    assert report["summary"]["start_cash"] == 100_000.0
    assert report["summary"]["end_value"] >= report["summary"]["end_cash"]
    assert report["orders"]["rejected_count"] >= 0
    assert report["assumptions"]["default_limit_pct"] == pytest.approx(
        DEFAULT_LIMIT_PCT
    )
    assert config.allowed_market_regimes == ("trend", "range")
    assert report["strategy_params"]["allowed_market_regimes"] == [
        "trend",
        "range",
    ]
    assert report["assumptions"]["allowed_market_regimes"] == [
        "trend",
        "range",
    ]
    assert r"Strategy: ma5\_pullback\_right\_side" in markdown
    assert "Source / adjust: hithink / forward" in markdown
    json.dumps(report, allow_nan=False)


def test_run_backtest_supports_watchlist_groups_and_segmented_outputs(
    end_to_end_db: Path, watchlist_path: Path
):
    config = BacktestConfig(
        strategy="ma5_pullback_right_side",
        start=date(2026, 1, 1),
        end=date(2026, 4, 30),
        cash=100_000.0,
        source="hithink",
        adjust="forward",
        watchlist_groups=("metals",),
        watchlist_path=watchlist_path,
        split_date=date(2026, 3, 1),
    )

    report = run_backtest(config, db_path=end_to_end_db)

    assert_root_contract(
        report,
        mode="split",
        strategy="ma5_pullback_right_side",
        selection_symbols=[],
        watchlist_groups=["metals"],
        tradable_symbols=["600000.SH", "600001.SH"],
        groups_by_symbol={"600000.SH": "metals", "600001.SH": "metals"},
    )
    assert [segment["label"] for segment in report["segments"]] == [
        "in_sample",
        "out_of_sample",
    ]
    assert all(
        "by_group" in segment and "by_symbol" in segment and "by_regime" in segment
        for segment in report["segments"]
    )
    assert (
        report["segments"][1]["data"]["start"]
        < report["segments"][1]["segment"]["trading_start"]
    )


def test_run_backtest_uses_real_trading_calendar_for_gapped_out_of_sample_warmup(
    gapped_end_to_end_db: Path,
    gapped_trading_dates: list[date],
):
    config = BacktestConfig(
        strategy="ma5_pullback_right_side",
        start=gapped_trading_dates[0],
        end=gapped_trading_dates[-1],
        cash=100_000.0,
        source="hithink",
        adjust="forward",
        symbols=("600000.SH",),
        split_date=date(2026, 4, 6),
    )

    report = run_backtest(config, db_path=gapped_end_to_end_db)
    outsample = report["segments"][1]
    trading_start = date.fromisoformat(outsample["segment"]["trading_start"])
    outsample_start_index = gapped_trading_dates.index(trading_start)

    assert trading_start == gapped_trading_dates[outsample_start_index]
    assert (
        outsample["data"]["start"]
        == gapped_trading_dates[outsample_start_index - 60].isoformat()
    )
    assert outsample["data"]["start"] == outsample["segment"]["data_start"]


def test_run_backtest_uses_earliest_shared_load_start_for_sparse_stock_warmup(
    sparse_stock_warmup_case,
):
    db_path, benchmark_dates, stock_dates, trading_start = sparse_stock_warmup_case
    config = BacktestConfig(
        strategy="ma5_pullback_right_side",
        start=benchmark_dates[0],
        end=benchmark_dates[-1],
        cash=100_000.0,
        source="hithink",
        adjust="forward",
        symbols=("600003.SH",),
        split_date=benchmark_dates[69],
    )

    report = run_backtest(config, db_path=db_path)
    outsample = report["segments"][1]
    report_start = date.fromisoformat(outsample["data"]["start"])
    segment_start = date.fromisoformat(outsample["segment"]["data_start"])
    expected_start = [item for item in stock_dates if item < trading_start][-60]
    buggy_start = [item for item in benchmark_dates if item < trading_start][-60]

    assert (
        len([item for item in stock_dates if buggy_start <= item < trading_start]) == 53
    )
    assert report_start == expected_start
    assert segment_start == expected_start
    assert (
        len([item for item in stock_dates if report_start <= item < trading_start])
        >= 60
    )
    assert (
        len([item for item in benchmark_dates if report_start <= item < trading_start])
        >= 60
    )


def test_run_backtest_fails_closed_when_segment_lacks_real_warmup_rows(
    gapped_insufficient_warmup_db: Path,
    gapped_trading_dates: list[date],
):
    config = BacktestConfig(
        strategy="ma5_pullback_right_side",
        start=gapped_trading_dates[0],
        end=gapped_trading_dates[-1],
        cash=100_000.0,
        source="hithink",
        adjust="forward",
        symbols=("600002.SH",),
        split_date=gapped_trading_dates[64],
    )

    with pytest.raises(BacktestError, match="warmup"):
        run_backtest(config, db_path=gapped_insufficient_warmup_db)


def test_run_backtest_walk_forward_preserves_breakout_state_across_segment_boundary(
    trend_walk_forward_case, monkeypatch
):
    db_path, trading_dates = trend_walk_forward_case
    captured_closed_trades: list[list[dict[str, object]]] = []
    original_build = backtest_engine.build_backtest_report

    def capture_build_backtest_report(
        *, metadata, closed_trades, equity_curve, rejected_orders=()
    ):
        captured_closed_trades.append(list(closed_trades))
        return original_build(
            metadata=metadata,
            closed_trades=closed_trades,
            equity_curve=equity_curve,
            rejected_orders=rejected_orders,
        )

    monkeypatch.setattr(
        backtest_engine, "build_backtest_report", capture_build_backtest_report
    )
    config = BacktestConfig(
        strategy="trend_breakout_pullback",
        start=trading_dates[0],
        end=trading_dates[-1],
        cash=100_000.0,
        source="hithink",
        adjust="forward",
        symbols=("600010.SH",),
        allowed_market_regimes=("trend",),
        walk_forward_train_days=65,
        walk_forward_test_days=5,
    )

    report = run_backtest(config, db_path=db_path)
    first_segment = report["segments"][0]

    assert report["mode"] == "walk_forward"
    assert first_segment["performance"]["trade_count"] == 1
    assert first_segment["segment"]["trading_start"] == trading_dates[65].isoformat()
    assert captured_closed_trades[0][0]["entry_date"] == trading_dates[66].isoformat()
    assert captured_closed_trades[0][0]["exit_date"] == trading_dates[69].isoformat()
    assert captured_closed_trades[0][0]["entry_regime"] in config.allowed_market_regimes
    assert (
        captured_closed_trades[0][0]["entry_date"]
        > first_segment["segment"]["trading_start"]
    )


def test_run_backtest_walk_forward_drops_weak_regime_prestart_breakout_state(
    trend_walk_forward_weak_prestart_case,
    monkeypatch,
):
    db_path, trading_dates = trend_walk_forward_weak_prestart_case
    captured_closed_trades: list[list[dict[str, object]]] = []
    original_build = backtest_engine.build_backtest_report

    def capture_build_backtest_report(
        *, metadata, closed_trades, equity_curve, rejected_orders=()
    ):
        captured_closed_trades.append(list(closed_trades))
        return original_build(
            metadata=metadata,
            closed_trades=closed_trades,
            equity_curve=equity_curve,
            rejected_orders=rejected_orders,
        )

    monkeypatch.setattr(
        backtest_engine, "build_backtest_report", capture_build_backtest_report
    )
    config = BacktestConfig(
        strategy="trend_breakout_pullback",
        start=trading_dates[0],
        end=trading_dates[-1],
        cash=100_000.0,
        source="hithink",
        adjust="forward",
        symbols=("600011.SH",),
        walk_forward_train_days=65,
        walk_forward_test_days=5,
    )

    report = run_backtest(config, db_path=db_path)
    first_segment = report["segments"][0]

    assert report["mode"] == "walk_forward"
    assert first_segment["segment"]["trading_start"] == trading_dates[65].isoformat()
    assert first_segment["performance"]["trade_count"] == 0
    assert captured_closed_trades[0] == []


def test_run_backtest_walk_forward_returns_complete_segment_shape(end_to_end_db: Path):
    config = BacktestConfig(
        strategy="ma5_pullback_right_side",
        start=date(2026, 1, 1),
        end=date(2026, 4, 30),
        cash=100_000.0,
        source="hithink",
        adjust="forward",
        symbols=("600000.SH",),
        walk_forward_train_days=60,
        walk_forward_test_days=10,
    )

    report = run_backtest(config, db_path=end_to_end_db)

    assert_root_contract(
        report,
        mode="walk_forward",
        strategy="ma5_pullback_right_side",
        selection_symbols=["600000.SH"],
        watchlist_groups=[],
        tradable_symbols=["600000.SH"],
        groups_by_symbol={},
    )
    assert len(report["segments"]) >= 2
    assert [
        segment["segment"]["test_start"] for segment in report["segments"]
    ] == sorted(segment["segment"]["test_start"] for segment in report["segments"])
    assert all(
        current["segment"]["test_start"] > previous["segment"]["test_end"]
        for previous, current in zip(report["segments"], report["segments"][1:])
    )
    assert all(
        "annual" in segment
        and "by_symbol" in segment
        and "by_regime" in segment
        and "performance" in segment
        for segment in report["segments"]
    )
    assert all(
        "worst_period" in segment["performance"] for segment in report["segments"]
    )
    assert set(report["aggregate"]) == {"trade_count", "rejected_count", "segments"}
    assert "lifecycle_scope" not in report
    assert "lifecycle_scope" not in report["aggregate"]


def test_run_backtest_sensitivity_returns_fixed_labels_and_wrapper_markdown(
    end_to_end_db: Path,
):
    config = BacktestConfig(
        strategy="ma5_pullback_right_side",
        start=date(2026, 1, 1),
        end=date(2026, 3, 31),
        cash=100_000.0,
        source="hithink",
        adjust="forward",
        symbols=("600000.SH",),
        sensitivity=True,
    )

    report = run_backtest(config, db_path=end_to_end_db)
    markdown = render_run_markdown(report)

    assert_root_contract(
        report,
        mode="sensitivity",
        strategy="ma5_pullback_right_side",
        selection_symbols=["600000.SH"],
        watchlist_groups=[],
        tradable_symbols=["600000.SH"],
        groups_by_symbol={},
    )
    assert [item["label"] for item in report["variants"]] == [
        "conservative",
        "baseline",
        "lenient",
    ]
    assert [item["label"] for item in report["comparison"]] == [
        "conservative",
        "baseline",
        "lenient",
    ]
    assert all(
        set(item)
        == {
            "label",
            "trade_count",
            "win_rate_pct",
            "total_return_pct",
            "max_drawdown_pct",
        }
        for item in report["comparison"]
    )
    assert "Mode: sensitivity" in markdown
    assert "Variant: conservative" in markdown
    assert "Variant: baseline" in markdown
    assert "Variant: lenient" in markdown
    assert "best" not in markdown.lower()
    assert "optimal" not in markdown.lower()
    json.dumps(report, allow_nan=False)


def test_cli_main_writes_sensitivity_outputs(end_to_end_db: Path, tmp_path: Path):
    output_json = tmp_path / "sensitivity-report.json"
    output_md = tmp_path / "sensitivity-report.md"

    exit_code = backtest_cli.main(
        [
            "--db",
            str(end_to_end_db),
            "--strategy",
            "ma5_pullback_right_side",
            "--start",
            "2026-01-01",
            "--end",
            "2026-03-31",
            "--symbols",
            "600000.SH",
            "--sensitivity",
            "--output-json",
            str(output_json),
            "--output-markdown",
            str(output_md),
        ]
    )

    assert exit_code == 0
    report = json.loads(output_json.read_text(encoding="utf-8"))
    markdown = output_md.read_text(encoding="utf-8")
    assert report["mode"] == "sensitivity"
    assert [item["label"] for item in report["comparison"]] == [
        "conservative",
        "baseline",
        "lenient",
    ]
    assert "Mode: sensitivity" in markdown
    assert "best" not in markdown.lower()


def test_cli_main_writes_same_report_to_json_and_markdown(
    end_to_end_db: Path, tmp_path: Path
):
    output_json = tmp_path / "report.json"
    output_md = tmp_path / "report.md"

    exit_code = backtest_cli.main(
        [
            "--db",
            str(end_to_end_db),
            "--strategy",
            "ma5_pullback_right_side",
            "--start",
            "2026-01-01",
            "--end",
            "2026-03-31",
            "--symbols",
            "600000.SH",
            "--allowed-market-regimes",
            "trend",
            "--output-json",
            str(output_json),
            "--output-markdown",
            str(output_md),
        ]
    )

    assert exit_code == 0
    report = json.loads(output_json.read_text(encoding="utf-8"))
    markdown = output_md.read_text(encoding="utf-8")
    assert report["strategy"] == "ma5_pullback_right_side"
    assert report["strategy_version"] == "1.0.0"
    assert report["strategy_params"]["allowed_market_regimes"] == ["trend"]
    assert report["assumptions"]["allowed_market_regimes"] == ["trend"]
    assert "Backtest Research Report" in markdown
    assert "Strategy: ma5\\_pullback\\_right\\_side" in markdown


def test_cli_expected_errors_return_nonzero_without_traceback(
    end_to_end_db: Path, capsys: pytest.CaptureFixture[str]
):
    exit_code = backtest_cli.main(
        [
            "--db",
            str(end_to_end_db),
            "--strategy",
            "ma5_pullback_right_side",
            "--start",
            "2026-01-01",
            "--end",
            "2026-03-31",
            "--symbols",
            "510300.SH",
        ]
    )

    captured = capsys.readouterr()
    assert exit_code != 0
    assert "Traceback" not in captured.err
    assert "stock-only" in captured.err


def test_database_lock_serializes_independent_processes(tmp_path: Path):
    """Two processes, one lock: the second must wait for the first.

    The wait used to be measured from launching the second process, which also
    measured interpreter startup - and startup alone could outlast the first
    process's fixed hold, so a loaded machine made the wait vanish and the test
    fail for being slow rather than for being wrong.

    So the two processes now shake hands.  Every import happens before the
    "pre" signal is written, so after that signal the second process has
    nothing left to do but ask for the lock: the measured window starts there
    instead of at launch.  And the first process holds until it sees that
    signal, so a slow start can no longer let it release early.  Only the
    holding process sleeps after acquiring; otherwise the second would carry
    its own floor and the assertion could not tell a lock from no lock.
    """
    db_path = tmp_path / "shared.duckdb"
    pre_path = tmp_path / "second.pre"
    hold_seconds = 0.3
    script = "\n".join(
        [
            "import sys, time",
            "from pathlib import Path",
            "from tools.backtest import _database_lock",
            "db, ready, pre, role = sys.argv[1:5]",
            # Imports are done by now, so writing "pre" means "about to lock".
            "if role == 'signal':",
            "    Path(pre).write_text('pre')",
            "with _database_lock(db):",
            "    Path(ready).write_text('ready')",
            "    if role == 'hold':",
            "        deadline = time.monotonic() + 10",
            "        while not Path(pre).exists() and time.monotonic() < deadline:",
            "            time.sleep(0.01)",
            f"        time.sleep({hold_seconds})",
        ]
    )
    ready_path = tmp_path / "first.ready"
    first = subprocess.Popen(
        [
            sys.executable,
            "-c",
            script,
            str(db_path),
            str(ready_path),
            str(pre_path),
            "hold",
        ]
    )
    try:
        deadline = time.monotonic() + 30
        while not ready_path.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert ready_path.exists()
        second = subprocess.Popen(
            [
                sys.executable,
                "-c",
                script,
                str(db_path),
                str(tmp_path / "second.ready"),
                str(pre_path),
                "signal",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        # Measure from the moment the second process is about to ask for the
        # lock, not from launch: interpreter startup would otherwise count as
        # lock waiting.
        deadline = time.monotonic() + 30
        while not pre_path.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert pre_path.exists()
        started = time.monotonic()
        stdout, stderr = second.communicate(timeout=30)
        elapsed = time.monotonic() - started
    finally:
        assert first.wait(timeout=30) == 0

    assert second.returncode == 0, stderr
    assert stdout == ""
    assert elapsed >= hold_seconds - 0.1
    assert (tmp_path / ".shared.duckdb.backtest.lock").is_file()
