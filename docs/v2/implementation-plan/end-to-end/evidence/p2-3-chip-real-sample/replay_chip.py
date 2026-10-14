#!/usr/bin/env python3
"""Replay the chip producers (P2-3) from persisted real bytes.

Reads ``daily_bars`` straight out of the local DuckDB in read-only mode, runs
``build_chip_distribution`` + ``build_chip_context`` over the real
high/low/close/volume rows, and writes one JSON per symbol **embedding the input
slice** so the frozen sample is fully replayable offline (the test suite reads
these files; it never touches the production database and never uses the
network).  ``build_chip_context`` compares the latest session against the
previous one -- same source, same adjust, same algorithm version, same bins, so
the comparison is chip movement rather than caliber difference.

No number in these artifacts is a "main cost" (主力成本): every dense zone is an
algorithmic estimate labelled ``algorithmic_estimate``.

Usage:
    python replay_chip.py --db ../../../../../../data/panfeng.duckdb --out .
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[6]
sys.path.insert(0, str(ROOT))

from panfeng.data.chip_distribution import build_chip_distribution  # noqa: E402
from panfeng.indicators.chip_context import build_chip_context  # noqa: E402

SOURCE = "hithink"
ADJUST = "forward"
#: Embedded input slice: enough sessions for the 120-day lookback + warm-up.
SLICE_SESSIONS = 130


def load_bars(connection: duckdb.DuckDBPyConnection, symbol: str) -> pd.DataFrame:
    frame = connection.execute(
        """
        SELECT trade_date, open, high, low, close, volume
        FROM daily_bars
        WHERE thscode = ? AND source = ? AND adjust = ?
        ORDER BY trade_date
        """,
        [symbol, SOURCE, ADJUST],
    ).fetch_df()
    if frame.empty:
        raise SystemExit(f"no persisted bars for {symbol}")
    return frame


def symbols(connection: duckdb.DuckDBPyConnection) -> list[str]:
    rows = connection.execute(
        """
        SELECT thscode
        FROM daily_bars
        WHERE source = ? AND adjust = ?
        GROUP BY thscode
        HAVING COUNT(*) >= 130
        ORDER BY thscode
        LIMIT 3
        """,
        [SOURCE, ADJUST],
    ).fetchall()
    return [row[0] for row in rows]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--out", default=".")
    args = parser.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    connection = duckdb.connect(args.db, read_only=True)
    summary: list[dict[str, object]] = []
    try:
        for symbol in symbols(connection):
            frame = load_bars(connection, symbol).tail(SLICE_SESSIONS)
            frame = frame.reset_index(drop=True)
            slice_records = [
                {
                    "trade_date": row.trade_date.isoformat(),
                    "open": float(row.open),
                    "high": float(row.high),
                    "low": float(row.low),
                    "close": float(row.close),
                    "volume": float(row.volume),
                }
                for row in frame.itertuples(index=False)
            ]
            data_date = slice_records[-1]["trade_date"]
            current = build_chip_distribution(
                frame,
                symbol=symbol,
                source=SOURCE,
                adjustment_mode=ADJUST,
                data_date=data_date,
            )
            payload: dict[str, Any] = {
                "symbol": symbol,
                "source": SOURCE,
                "adjustment_mode": ADJUST,
                "data_date": data_date,
                "slice_sessions": len(slice_records),
                "input_slice": slice_records,
                "chip_distribution": current.to_dict(),
                "chip_context": None,
                "previous_distribution": None,
            }
            if current.status.value == "ok" and len(frame) >= 2:
                previous = build_chip_distribution(
                    frame.iloc[:-1],
                    symbol=symbol,
                    source=SOURCE,
                    adjustment_mode=ADJUST,
                    data_date=slice_records[-2]["trade_date"],
                )
                payload["previous_distribution"] = previous.to_dict()
                if previous.status.value == "ok":
                    context = build_chip_context(
                        current,
                        previous,
                        latest_close=float(frame["close"].iloc[-1]),
                    )
                    payload["chip_context"] = context.to_dict()

            (out / f"chip_{symbol}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
                encoding="utf-8",
            )
            summary.append(
                {
                    "symbol": symbol,
                    "status": current.status.value,
                    "data_date": data_date,
                    "bars": len(slice_records),
                    "input_digest": current.input_digest,
                    "dense_zones": len(current.dense_zones),
                    "dense_zone_low": current.dense_zones[0].price_low
                    if current.dense_zones
                    else None,
                    "dense_zone_high": current.dense_zones[0].price_high
                    if current.dense_zones
                    else None,
                    "dense_zone_share": current.dense_zones[0].share
                    if current.dense_zones
                    else None,
                    "dense_zone_shift": (
                        payload["chip_context"]["dense_zone_shift"]
                        if payload["chip_context"]
                        else "unknown"
                    ),
                }
            )
    finally:
        connection.close()

    (out / "summary.json").write_text(
        json.dumps(
            {
                "source": SOURCE,
                "adjust": ADJUST,
                "algorithm_note": (
                    "triangular chip distribution over real daily OHLCV; dense "
                    "zones are algorithmic estimates, never holder costs"
                ),
                "rows": summary,
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )

    lines = []
    for path in sorted(out.glob("*.json")):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.name}")
    (out / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
