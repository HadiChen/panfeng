"""Scan real frozen daily_bars for a genuine bearish RSI divergence (TODO 490/492).

Mirrors the 473 frozen-sample provenance: 120 forward/hithink closes, RSI-14
computed on the slice, rsi_divergence producer run per end-date.
"""

from __future__ import annotations

import duckdb
import pandas as pd

from panfeng.indicators.divergence import rsi_divergence
from panfeng.indicators.rsi import rsi

WINDOW = 120
PERIOD = 14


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
    print(f"scanning {len(symbols)} forward/hithink symbols")
    hits: list[tuple] = []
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
            slice_closes = pd.Series(closes[end - WINDOW + 1 : end + 1])
            rsi_series = rsi(slice_closes, period=PERIOD)
            result = rsi_divergence(
                slice_closes,
                rsi_series,
                data_date=dates[end].isoformat(),
                adjustment_mode="forward",
            )
            values = result.values
            if values["divergence"] == "bearish":
                hits.append(
                    (
                        thscode,
                        dates[end].isoformat(),
                        round(float(rsi_series.iloc[-1]), 2),
                        values["price_pivot_new"],
                        values["price_pivot_previous"],
                        values["indicator_pivot_new"],
                        values["indicator_pivot_previous"],
                    )
                )
    con.close()
    print(f"bearish hits: {len(hits)}")
    for hit in hits[:40]:
        print(hit)


if __name__ == "__main__":
    main()
