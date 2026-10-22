"""Scan real frozen bars for the TODO 492 divergence scenarios.

TODO 492 needs four real frozen samples proving a single soft divergence never
generates an action: only-RSI (already closed by the 490 sample),
only-relative-strength, only-MACD and the combination.  This scanner classifies
every (symbol, trade_date) into one of those scenarios using the real producers,
so the freeze step can pick a genuine occurrence rather than a synthetic one.

Provenance matches the frozen samples: 120 forward/hithink daily closes per
slice, benchmarked against 000001.SH (none/hithink index closes).
"""

from __future__ import annotations

import duckdb
import pandas as pd

from panfeng.indicators.divergence import (
    relative_strength_divergence,
    rsi_divergence,
)
from panfeng.indicators.features import relative_strength
from panfeng.indicators.momentum import macd_divergence
from panfeng.indicators.rsi import rsi

WINDOW = 120
RS_WINDOW = 20
BENCHMARK = "000001.SH"


def _classify(kinds: dict[str, str]) -> str | None:
    bearish = {name for name, kind in kinds.items() if kind == "bearish"}
    comparable = [kind for kind in kinds.values() if kind != "unknown"]
    # Require every family to have been actually compared: a scenario resting on
    # an "unknown" would only prove we had no data, not that the other families
    # were clean.
    if len(comparable) != 3:
        return None
    if len(bearish) >= 2:
        return "combination"
    if bearish == {"relative_strength"}:
        return "only_relative_strength"
    if bearish == {"macd"}:
        return "only_macd"
    if bearish == {"rsi"}:
        return "only_rsi"
    return None


def main() -> None:
    con = duckdb.connect("data/panfeng.duckdb", read_only=True)
    symbols = [
        row[0]
        for row in con.execute(
            """
            SELECT DISTINCT thscode FROM daily_bars
            WHERE adjust = 'forward' AND source = 'hithink'
            ORDER BY thscode
            """
        ).fetchall()
    ]
    bench_rows = con.execute(
        """
        SELECT trade_date, close FROM index_daily_bars
        WHERE thscode = ? AND adjust = 'none' AND source = 'hithink'
        ORDER BY trade_date
        """,
        [BENCHMARK],
    ).fetchall()
    bench_map = {row[0]: float(row[1]) for row in bench_rows}
    print(f"scanning {len(symbols)} symbols")

    hits: dict[str, list[tuple]] = {}
    for thscode in symbols:
        rows = con.execute(
            """
            SELECT trade_date, close FROM daily_bars
            WHERE thscode = ? AND adjust = 'forward' AND source = 'hithink'
            ORDER BY trade_date
            """,
            [thscode],
        ).fetchall()
        if len(rows) < WINDOW:
            continue
        dates = [row[0] for row in rows]
        closes = [float(row[1]) for row in rows]
        for end in range(WINDOW - 1, len(closes)):
            window_dates = dates[end - WINDOW + 1 : end + 1]
            if any(d not in bench_map for d in window_dates):
                continue
            slice_close = pd.Series(closes[end - WINDOW + 1 : end + 1])
            slice_bench = pd.Series([bench_map[d] for d in window_dates], dtype=float)
            rsi_series = rsi(slice_close, period=14)
            rs_series = relative_strength(slice_close, slice_bench, window=RS_WINDOW)
            day = window_dates[-1].isoformat()
            kinds = {
                "macd": macd_divergence(
                    slice_close, data_date=day, adjustment_mode="forward"
                ).values["divergence"],
                "rsi": rsi_divergence(
                    slice_close,
                    rsi_series,
                    data_date=day,
                    adjustment_mode="forward",
                ).values["divergence"],
                "relative_strength": relative_strength_divergence(
                    slice_close,
                    rs_series,
                    data_date=day,
                    adjustment_mode="forward",
                ).values["divergence"],
            }
            scenario = _classify(kinds)
            if scenario is None:
                continue
            hits.setdefault(scenario, []).append((thscode, day, kinds))
    con.close()

    for scenario in sorted(hits):
        found = sorted(hits[scenario], key=lambda item: item[1], reverse=True)
        print(f"\n=== {scenario}: {len(found)} occurrences (most recent 6) ===")
        for thscode, day, kinds in found[:6]:
            print(f"  {thscode} {day} {kinds}")


if __name__ == "__main__":
    main()
