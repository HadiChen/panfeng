"""Measure cross-source agreement for the minute-bar VWAP readings (TODO 552).

The open question on TODO 552 is whether single-source minute readings may
participate in decisions. The answer depends on one number: **how often the two
providers actually agree**. This tool measures it so the decision can be made on
evidence instead of judgement, and it is meant to be re-run as minute_bars
accumulates.

What it compares, per (symbol, trade_date) where both providers have bars:

- ``day_vwap`` and ``window_vwap`` — relative difference against tolerance.
- ``last_above_vwap`` and ``tail_repaired`` — exact boolean agreement.

``left_low`` is deliberately **excluded**: it needs ``low``, which only akshare
carries (tencent's ``low`` is NULL on every row), so it can never be
cross-validated with the current providers. That is a structural fact, not a
sample-size problem, and it is why left_low stays display-only.

Readiness: the TODO defers the promotion decision until there are enough
sessions to judge agreement. ``MIN_SESSIONS`` encodes that threshold; below it
the tool still reports what it has but says the sample is not conclusive.

Caveat recorded in the output: the two providers do not return the same number of
bars for a session (akshare 238 vs tencent 242 on 2026-10-16, different start
minute), so the trailing window can cover slightly different minutes. Part of any
observed divergence is alignment, not provider error. The probe gate solves this
with an explicit window-identity check; if agreement turns out to be poor, this
alignment gap is the first thing to look at.
"""

from __future__ import annotations

import json
from pathlib import Path
import statistics
import sys
from typing import Any

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.indicators.intraday_vwap import intraday_vwap

REPO_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_DIR = (
    REPO_ROOT
    / "docs"
    / "v2"
    / "implementation-plan"
    / "end-to-end"
    / "evidence"
    / "p2-4-intraday-vwap"
)
WINDOW = 30
# Relative tolerance for calling two VWAP readings the same number.
TOLERANCE = 0.002
# Sessions needed before the agreement rate can be called conclusive.
MIN_SESSIONS = 20


def _readings(con: duckdb.DuckDBPyConnection, thscode: str, day: str, source: str):
    rows = con.execute(
        """
        SELECT timestamp, high, low, close, volume, turnover, source
        FROM minute_bars
        WHERE thscode = ? AND CAST(timestamp AS DATE) = CAST(? AS DATE)
          AND source = ?
        ORDER BY timestamp
        """,
        [thscode, day, source],
    ).fetchall()
    if not rows:
        return None
    frame = pd.DataFrame(
        rows,
        columns=["timestamp", "high", "low", "close", "volume", "turnover", "source"],
    )
    stamps = frame["timestamp"].astype(str).str.replace(" ", "T", regex=False)
    result = intraday_vwap(
        timestamp=stamps,
        high=frame["high"],
        low=frame["low"],
        close=frame["close"],
        volume=frame["volume"],
        turnover=frame["turnover"],
        source=frame["source"],
        window=WINDOW,
        data_date=day,
        adjustment_mode="forward",
    )
    if str(result.status) != "ok":
        return None
    return {
        "day_vwap": result.values["day_vwap"],
        "window_vwap": result.values["window_vwap"],
        "last_above_vwap": result.values["last_above_vwap"],
        "tail_repaired": result.values["tail_repaired"],
        "bars": result.values["bar_count"],
    }


def _relative(a: float, b: float) -> float:
    midpoint = (a + b) / 2
    return abs(a - b) / midpoint if midpoint else float("inf")


def main() -> None:
    con = duckdb.connect(str(REPO_ROOT / "data" / "panfeng.duckdb"), read_only=True)
    pairs = con.execute(
        """
        SELECT thscode, CAST(timestamp AS DATE) AS day, COUNT(DISTINCT source) AS sources
        FROM minute_bars
        GROUP BY thscode, CAST(timestamp AS DATE)
        HAVING COUNT(DISTINCT source) >= 2
        ORDER BY day, thscode
        """
    ).fetchall()
    sources = [
        row[0]
        for row in con.execute(
            "SELECT DISTINCT source FROM minute_bars ORDER BY source"
        ).fetchall()
    ]

    comparisons: list[dict[str, Any]] = []
    for thscode, day, _ in pairs:
        day_str = day.isoformat()
        per_source = {
            source: _readings(con, thscode, day_str, source) for source in sources
        }
        available = {k: v for k, v in per_source.items() if v is not None}
        if len(available) < 2:
            continue
        (name_a, first), (name_b, second) = sorted(available.items())[:2]
        day_diff = _relative(first["day_vwap"], second["day_vwap"])
        window_diff = _relative(first["window_vwap"], second["window_vwap"])
        comparisons.append(
            {
                "thscode": thscode,
                "trade_date": day_str,
                "sources": [name_a, name_b],
                "bars": {name_a: first["bars"], name_b: second["bars"]},
                "day_vwap": {name_a: first["day_vwap"], name_b: second["day_vwap"]},
                "day_vwap_rel_diff": day_diff,
                "window_vwap_rel_diff": window_diff,
                "day_vwap_agree": day_diff <= TOLERANCE,
                "window_vwap_agree": window_diff <= TOLERANCE,
                "last_above_vwap_agree": first["last_above_vwap"]
                == second["last_above_vwap"],
                "tail_repaired_agree": first["tail_repaired"]
                == second["tail_repaired"],
            }
        )
    con.close()

    sessions = sorted({item["trade_date"] for item in comparisons})
    report: dict[str, Any] = {
        "window": WINDOW,
        "tolerance": TOLERANCE,
        "min_sessions": MIN_SESSIONS,
        "sources": sources,
        "sessions_available": len(sessions),
        "comparisons": len(comparisons),
        "conclusive": len(sessions) >= MIN_SESSIONS,
        "rows": comparisons,
    }
    if comparisons:
        for key in (
            "day_vwap_agree",
            "window_vwap_agree",
            "last_above_vwap_agree",
            "tail_repaired_agree",
        ):
            report[f"{key}_rate"] = sum(1 for item in comparisons if item[key]) / len(
                comparisons
            )
        day_diffs = [item["day_vwap_rel_diff"] for item in comparisons]
        report["day_vwap_rel_diff"] = {
            "median": statistics.median(day_diffs),
            "max": max(day_diffs),
        }

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    name = f"agreement-{sessions[-1] if sessions else 'empty'}.json"
    (EVIDENCE_DIR / name).write_text(
        json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True, default=str)
        + "\n",
        encoding="utf-8",
    )

    print(
        f"sessions with both providers: {len(sessions)} "
        f"(need {MIN_SESSIONS} to be conclusive)"
    )
    print(f"comparisons: {len(comparisons)}")
    if comparisons:
        for key in (
            "day_vwap_agree",
            "window_vwap_agree",
            "last_above_vwap_agree",
            "tail_repaired_agree",
        ):
            print(f"  {key}_rate = {report[f'{key}_rate']:.3f}")
        print(
            f"  day_vwap relative diff: median="
            f"{report['day_vwap_rel_diff']['median']:.6f} "
            f"max={report['day_vwap_rel_diff']['max']:.6f}"
        )
    print(f"written: {name}")
    if not report["conclusive"]:
        print("verdict: sample too thin - keep the readings display-only for now")


if __name__ == "__main__":
    main()
