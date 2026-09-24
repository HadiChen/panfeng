#!/usr/bin/env python3
"""Replay ATR from persisted real bytes and write the evidence artifacts.

Reads ``daily_bars`` straight out of the local DuckDB in read-only mode, runs
the ATR producer over the real high/low/close triples, and writes one JSON per
symbol plus a summary.  No network, no synthetic fixtures: the point of this
directory is that the numbers came from bytes already on disk.

The summary also answers the question the sizing task actually asks - *how much
does volatility differ across this watchlist?* - because that spread is the
reason a fixed notional is the wrong way to size.

Usage:
    python replay_atr.py --db ../../../../../../data/panfeng.duckdb --out .
"""

from __future__ import annotations

import argparse
import hashlib
import json
from decimal import Decimal
from pathlib import Path
import sys

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[6]
sys.path.insert(0, str(ROOT))

from panfeng.indicators.volatility import atr, risk_units  # noqa: E402

SOURCE = "hithink"
ADJUST = "forward"
WINDOW = 14
# One illustrative budget for the sizing comparison in the summary.
RISK_BUDGET = Decimal("2000")
# An illustrative stop distance, used only to show how the same percent stop
# maps to different share counts as volatility changes.
STOP_FRACTION = Decimal("0.03")


def load_bars(connection: duckdb.DuckDBPyConnection, symbol: str) -> pd.DataFrame:
    frame = connection.execute(
        """
        SELECT trade_date, high, low, close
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
        SELECT thscode, COUNT(*) AS n
        FROM daily_bars
        WHERE source = ? AND adjust = ?
        GROUP BY thscode
        HAVING COUNT(*) >= 20
        ORDER BY thscode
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
            frame = load_bars(connection, symbol)
            latest_date = frame["trade_date"].iloc[-1].isoformat()
            result = atr(
                frame["high"],
                frame["low"],
                frame["close"],
                window=WINDOW,
                data_date=latest_date,
                adjustment_mode=ADJUST,
            )
            payload = result.to_dict()
            (out / f"atr_{symbol}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
                encoding="utf-8",
            )
            if result.status.value != "ok":
                summary.append(
                    {
                        "symbol": symbol,
                        "status": result.status.value,
                        "error": result.error,
                    }
                )
                continue

            close = Decimal(str(result.values["latest_close"]))
            atr_value = Decimal(str(result.values["atr"]))
            stop_price = close * (Decimal("1") - STOP_FRACTION)
            units = risk_units(
                entry=close,
                invalidation=stop_price,
                pressure=close * Decimal("1.06"),
                risk_budget=RISK_BUDGET,
                atr_value=atr_value,
            )
            summary.append(
                {
                    "symbol": symbol,
                    "status": "ok",
                    "trade_date": latest_date,
                    "bars": len(frame),
                    "close": str(close),
                    "atr": str(round(atr_value, 6)),
                    "atr_pct": str(
                        round(Decimal(str(result.values["atr_pct"])) * 100, 4)
                    ),
                    "atr_r_at_3pct_stop": str(round(units.atr_r, 4))
                    if units.atr_r is not None
                    else None,
                    "sized_quantity": units.sized_quantity,
                    "input_digest": result.input_digest,
                }
            )
    finally:
        connection.close()

    (out / "summary.json").write_text(
        json.dumps(
            {
                "source": SOURCE,
                "adjust": ADJUST,
                "window": WINDOW,
                "risk_budget": str(RISK_BUDGET),
                "stop_fraction": str(STOP_FRACTION),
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
