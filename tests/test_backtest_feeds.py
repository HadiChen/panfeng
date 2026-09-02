from datetime import date, timedelta

import backtrader as bt
import pandas as pd
import pytest

from panfeng.storage.duckdb_store import DuckDBStore

from panfeng.backtesting.feeds import (
    BENCHMARK_ADJUST,
    load_benchmark_frame,
    load_stock_frame,
    require_tradable_feed,
    to_backtrader_feed,
    validate_bar_frame,
)


def make_bar_frame(
    thscode: str,
    *,
    start: date,
    count: int,
    source: str = "hithink",
    adjust: str | None = "forward",
    start_price: float = 10.0,
) -> pd.DataFrame:
    rows = []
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
                "ingested_at": pd.Timestamp("2026-08-26"),
            }
        )
    return pd.DataFrame(rows)


def write_bars(store: DuckDBStore, table: str, frame: pd.DataFrame) -> None:
    store.write_dataframe(table, frame, ["thscode", "trade_date", "source", "adjust"])


@pytest.mark.parametrize("symbol", ["000426.SZ", "000603.SZ", "600183.SH"])
def test_load_stock_frame_returns_valid_frame_for_real_stock_code_shapes(
    tmp_path, symbol
):
    stock_frame = make_bar_frame(symbol, start=date(2026, 1, 1), count=65)
    with DuckDBStore(tmp_path / "feeds.duckdb") as store:
        write_bars(store, "daily_bars", stock_frame)

        frame = load_stock_frame(
            store,
            symbol,
            start=date(2026, 1, 1),
            end=date(2026, 3, 6),
            source="hithink",
            adjust="forward",
            warmup_bars=60,
        )

    assert list(frame.columns) == [
        "thscode",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "source",
        "adjust",
    ]
    assert frame.index.name == "trade_date"
    assert frame.index.is_monotonic_increasing
    assert frame.index.is_unique
    assert len(frame) == 65
    assert frame["thscode"].unique().tolist() == [symbol]
    assert frame["source"].unique().tolist() == ["hithink"]
    assert frame["adjust"].unique().tolist() == ["forward"]


def test_load_stock_frame_filters_to_requested_source_adjust_and_date_window(tmp_path):
    primary = make_bar_frame("600000.SH", start=date(2026, 1, 1), count=65)
    wrong_source = make_bar_frame(
        "600000.SH", start=date(2026, 1, 1), count=65, source="akshare"
    )
    wrong_adjust = make_bar_frame(
        "600000.SH", start=date(2026, 1, 1), count=65, adjust="none"
    )
    with DuckDBStore(tmp_path / "filters.duckdb") as store:
        write_bars(store, "daily_bars", primary)
        write_bars(store, "daily_bars", wrong_source)
        write_bars(store, "daily_bars", wrong_adjust)

        frame = load_stock_frame(
            store,
            "600000.SH",
            start=date(2026, 1, 6),
            end=date(2026, 3, 1),
            source="hithink",
            adjust="forward",
            warmup_bars=50,
        )

    assert len(frame) == 55
    assert frame.index.min() == pd.Timestamp("2026-01-06")
    assert frame.index.max() == pd.Timestamp("2026-03-01")
    assert frame["source"].unique().tolist() == ["hithink"]
    assert frame["adjust"].unique().tolist() == ["forward"]


def test_validate_bar_frame_rejects_duplicate_trade_dates():
    frame = make_bar_frame("600000.SH", start=date(2026, 1, 1), count=61)
    duplicated = pd.concat([frame.iloc[[0]], frame], ignore_index=True)

    with pytest.raises(ValueError, match="duplicate trade_date"):
        validate_bar_frame(
            duplicated,
            symbol="600000.SH",
            source="hithink",
            adjust="forward",
            warmup_bars=60,
        )


@pytest.mark.parametrize(
    ("mutator", "message"),
    [
        (lambda frame: frame.assign(open=0.0), "positive"),
        (lambda frame: frame.assign(high=float("inf")), "finite"),
        (lambda frame: frame.assign(low=frame["close"] + 1.0), "price bounds"),
    ],
)
def test_validate_bar_frame_rejects_invalid_ohlc(mutator, message):
    frame = make_bar_frame("600000.SH", start=date(2026, 1, 1), count=61)

    with pytest.raises(ValueError, match=message):
        validate_bar_frame(
            mutator(frame),
            symbol="600000.SH",
            source="hithink",
            adjust="forward",
            warmup_bars=60,
        )


def test_validate_bar_frame_rejects_insufficient_warmup():
    frame = make_bar_frame("600000.SH", start=date(2026, 1, 1), count=59)

    with pytest.raises(ValueError, match="warmup"):
        validate_bar_frame(
            frame,
            symbol="600000.SH",
            source="hithink",
            adjust="forward",
            warmup_bars=60,
        )


@pytest.mark.parametrize("symbol", ["000001.SH", "399001.SZ", "510300.SH", "880001.TI"])
def test_load_stock_frame_rejects_non_stock_symbols(tmp_path, symbol):
    frame = make_bar_frame(symbol, start=date(2026, 1, 1), count=65)
    with DuckDBStore(tmp_path / "assets.duckdb") as store:
        write_bars(store, "daily_bars", frame)

        with pytest.raises(ValueError, match="stock"):
            load_stock_frame(
                store,
                symbol,
                start=date(2026, 1, 1),
                end=date(2026, 3, 6),
                source="hithink",
                adjust="forward",
                warmup_bars=60,
            )


def test_load_benchmark_frame_reads_index_table_as_read_only(tmp_path):
    stock_frame = make_bar_frame("600000.SH", start=date(2026, 1, 1), count=65)
    benchmark_frame = make_bar_frame(
        "000001.SH",
        start=date(2026, 1, 1),
        count=65,
        adjust=BENCHMARK_ADJUST,
        start_price=3000.0,
    )
    with DuckDBStore(tmp_path / "benchmark.duckdb") as store:
        write_bars(store, "daily_bars", stock_frame)
        write_bars(store, "index_daily_bars", benchmark_frame)

        frame = load_benchmark_frame(
            store,
            start=date(2026, 1, 1),
            end=date(2026, 3, 6),
            source="hithink",
            warmup_bars=60,
        )
        benchmark_feed = to_backtrader_feed(frame, name="000001.SH", tradable=False)
        stock_feed = to_backtrader_feed(
            load_stock_frame(
                store,
                "600000.SH",
                start=date(2026, 1, 1),
                end=date(2026, 3, 6),
                source="hithink",
                adjust="forward",
                warmup_bars=60,
            ),
            name="600000.SH",
        )

    assert isinstance(benchmark_feed, bt.feeds.PandasData)
    assert benchmark_feed.panfeng_tradable is False
    assert benchmark_feed.panfeng_symbol == "000001.SH"
    assert stock_feed.panfeng_tradable is True
    assert stock_feed.panfeng_symbol == "600000.SH"
    assert frame["thscode"].unique().tolist() == ["000001.SH"]
    assert frame["adjust"].unique().tolist() == [BENCHMARK_ADJUST]
    tradable_symbols = [
        feed.panfeng_symbol
        for feed in (stock_feed, benchmark_feed)
        if feed.panfeng_tradable
    ]
    assert tradable_symbols == ["600000.SH"]


def test_require_tradable_feed_returns_stock_feed():
    frame = validate_bar_frame(
        make_bar_frame("600000.SH", start=date(2026, 1, 1), count=61),
        symbol="600000.SH",
        source="hithink",
        adjust="forward",
        warmup_bars=60,
    )
    stock_feed = to_backtrader_feed(frame, name="600000.SH", tradable=True)

    assert require_tradable_feed(stock_feed) is stock_feed


def test_require_tradable_feed_rejects_benchmark_feed():
    frame = validate_bar_frame(
        make_bar_frame(
            "000001.SH",
            start=date(2026, 1, 1),
            count=61,
            adjust=BENCHMARK_ADJUST,
            start_price=3000.0,
        ),
        symbol="000001.SH",
        source="hithink",
        adjust=BENCHMARK_ADJUST,
        warmup_bars=60,
    )
    benchmark_feed = to_backtrader_feed(frame, name="000001.SH", tradable=False)

    with pytest.raises(ValueError, match="not tradable"):
        require_tradable_feed(benchmark_feed)
