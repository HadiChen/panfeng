#!/usr/bin/env python3
"""Replay the P2-4 producers from persisted real bytes.

Reads ``daily_bars`` straight out of the local DuckDB in read-only mode and
runs, per symbol: ``bollinger`` (band states), ``vcp_context`` (five clues),
``anchored_vwap`` (event anchors) and ``atr``.  Each artifact embeds its input
OHLCV slice so the frozen sample is fully replayable offline -- the test suite
reads these files and never touches the production database or the network.

Every producer here is a fact reporter: bollinger states carry no verdict, VCP
clues are auxiliary-only, anchored VWAP degrades to ``unknown`` without a real
anchor day.

Usage:
    python replay_p2_4.py --db ../../../../../../data/panfeng.duckdb --out .
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[6]
sys.path.insert(0, str(ROOT))

from panfeng.indicators.anchored_vwap import anchored_vwap  # noqa: E402
from panfeng.indicators.volatility import atr, bollinger  # noqa: E402
from panfeng.indicators.vcp import vcp_context  # noqa: E402

SOURCE = "hithink"
ADJUST = "forward"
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


def _clean(result) -> dict:
    payload = result.to_dict()
    return payload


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
            closes = frame["close"]
            bollinger_result = bollinger(
                closes, data_date=data_date, adjustment_mode=ADJUST
            )
            vcp_result = vcp_context(frame, data_date=data_date, adjustment_mode=ADJUST)
            anchored_result = anchored_vwap(
                frame, data_date=data_date, adjustment_mode=ADJUST
            )
            atr_result = atr(
                high=frame["high"],
                low=frame["low"],
                close=closes,
                data_date=data_date,
                adjustment_mode=ADJUST,
            )
            payload = {
                "symbol": symbol,
                "source": SOURCE,
                "adjustment_mode": ADJUST,
                "data_date": data_date,
                "slice_sessions": len(slice_records),
                "input_slice": slice_records,
                "bollinger": _clean(bollinger_result),
                "vcp_context": _clean(vcp_result),
                "anchored_vwap": _clean(anchored_result),
                "atr": _clean(atr_result),
            }
            (out / f"p2_4_{symbol}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
                encoding="utf-8",
            )
            summary.append(
                {
                    "symbol": symbol,
                    "data_date": data_date,
                    "bars": len(slice_records),
                    "bollinger_bandwidth_state": bollinger_result.values.get(
                        "bandwidth_state"
                    ),
                    "bollinger_ride_upper_days": bollinger_result.values.get(
                        "ride_upper_days"
                    ),
                    "vcp_status": vcp_result.status.value,
                    "vcp_clues_met": vcp_result.values.get("clues_met"),
                    "anchored_vwap_status": anchored_result.status.value,
                    "anchored_vwap_kind": (
                        anchored_result.values.get("anchor_kind")
                        if anchored_result.status.value == "ok"
                        else None
                    ),
                    "atr_pct": atr_result.values.get("atr_pct"),
                }
            )
    finally:
        connection.close()

    (out / "summary.json").write_text(
        json.dumps(
            {
                "source": SOURCE,
                "adjust": ADJUST,
                "note": (
                    "bollinger states are facts (no verdict); vcp clues are "
                    "auxiliary-only; anchored vwap is unknown without a real "
                    "anchor day"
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
