"""Freeze the real minute-bar VWAP sample for TODO 552.

TODO 552 asks for the intraday VWAP readings bound to real minute data, the
window, the trade date and the source status.  This freezes one real session
(002185.SZ, 2026-10-16) out of the production ``minute_bars`` table.

The frozen minute bars come from a **single source**, and the choice is not
cosmetic — the two providers do not cover the same fields:

- ``akshare`` — complete OHLCV (``high``/``low`` present on every row).
- ``tencent`` — ``high`` and ``low`` are NULL on **every** row in the table
  (14,520/14,520); it only carries close / volume / turnover.

``left_low`` needs the session low, so it can only rest on ``akshare``. Mixing
the two would also double-count every minute and hide that coverage gap, which is
why the producer is fail-closed on a multi-source slice; the artifact records the
diverged attempt as evidence of the guard.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import duckdb
import pandas as pd

from panfeng.indicators.intraday_vwap import (
    INTRADAY_VWAP_ALGORITHM_VERSION,
    intraday_vwap,
)

EVIDENCE_DIR = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "v2"
    / "implementation-plan"
    / "end-to-end"
    / "evidence"
    / "p2-4-intraday-vwap"
)
SYMBOL = "002185.SZ"
TRADE_DATE = "2026-10-16"
SOURCE = "akshare"
WINDOW = 30


def _frame(con: duckdb.DuckDBPyConnection, source: str | None) -> pd.DataFrame:
    sql = """
        SELECT timestamp, high, low, close, volume, turnover, source
        FROM minute_bars
        WHERE thscode = ? AND CAST(timestamp AS DATE) = ?
    """
    params: list = [SYMBOL, TRADE_DATE]
    if source is not None:
        sql += " AND source = ?"
        params.append(source)
    sql += " ORDER BY timestamp"
    rows = con.execute(sql, params).fetchall()
    frame = pd.DataFrame(
        rows,
        columns=["timestamp", "high", "low", "close", "volume", "turnover", "source"],
    )
    frame["timestamp"] = (
        frame["timestamp"].astype(str).str.replace(" ", "T", regex=False)
    )
    return frame


def main() -> None:
    con = duckdb.connect("data/panfeng.duckdb", read_only=True)
    frame = _frame(con, SOURCE)
    mixed = _frame(con, None)
    con.close()
    assert not frame.empty, "the frozen session must have real minute bars"

    result = intraday_vwap(
        timestamp=frame["timestamp"],
        high=frame["high"],
        low=frame["low"],
        close=frame["close"],
        volume=frame["volume"],
        turnover=frame["turnover"],
        source=frame["source"],
        window=WINDOW,
        data_date=TRADE_DATE,
        adjustment_mode="forward",
    )
    # The guard: the same session with both sources mixed must fail closed.
    divergent = intraday_vwap(
        timestamp=mixed["timestamp"],
        high=mixed["high"],
        low=mixed["low"],
        close=mixed["close"],
        volume=mixed["volume"],
        turnover=mixed["turnover"],
        source=mixed["source"],
        window=WINDOW,
        data_date=TRADE_DATE,
        adjustment_mode="forward",
    )

    payload = {
        "sample": "p2_4_intraday_vwap",
        "symbol": SYMBOL,
        "trade_date": TRADE_DATE,
        "source": SOURCE,
        "window": WINDOW,
        "adjustment_mode": "forward",
        "algorithm": result.algorithm,
        "intraday_vwap_algorithm_version": INTRADAY_VWAP_ALGORITHM_VERSION,
        "input_slice": [
            {
                "timestamp": row.timestamp,
                "high": row.high,
                "low": row.low,
                "close": row.close,
                "volume": row.volume,
                "turnover": row.turnover,
                "source": row.source,
            }
            for row in frame.itertuples()
        ],
        "intraday_vwap": result.to_dict(),
        "divergent_guard": {
            "sources": sorted(set(mixed["source"].tolist())),
            "status": str(divergent.status),
            "error": divergent.error,
        },
    }

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    name = f"p2_4_intraday_vwap_{SYMBOL}_{TRADE_DATE}.json"
    (EVIDENCE_DIR / name).write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    sums_path = EVIDENCE_DIR / "SHA256SUMS"
    sums_path.write_text(
        "\n".join(
            f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}"
            for p in sorted(EVIDENCE_DIR.glob("p2_4_*.json"))
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"frozen {name}: {len(frame)} bars from {SOURCE}")
    print(f"  values={ {k: v for k, v in result.values.items() if k != 'sources'} }")
    print(f"  guard: {payload['divergent_guard']}")


if __name__ == "__main__":
    main()
