#!/usr/bin/env python3
"""Rotation family Task 4/7: daily industry ranking + index-level rotation backtest.

Builds the ranking from the real ``index_daily_bars`` (THS industry indices,
adjust='none' — indices are never adjusted) and writes one byte-idempotent
JSON artifact per date under ``data/reports/rotation/<date>/``.  The backtest
replays the top-N basket over the same real closes (research anchor: indices
are not tradable; the ETF layer awaits a curated industry_etf_map).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.strategies.rotation import (
    IndustryRotationReplayer,
    RotationReplayConfig,
    build_industry_ranking,
)

DEFAULT_BENCHMARK = "000001.SH"
DEFAULT_LOOKBACK = 130  # covers the 60d window plus warm-up


def _load_index_series(
    store: DuckDBStore, as_of: date, lookback: int
) -> tuple[dict[str, list[float]], dict[str, str]]:
    rows = store.connection.execute(
        """
        SELECT thscode, trade_date, close
        FROM index_daily_bars
        WHERE adjust = 'none' AND trade_date <= ?
        ORDER BY thscode, trade_date
        """,
        [as_of],
    ).fetchall()
    by_code: dict[str, list[tuple[date, float]]] = {}
    for thscode, trade_date, close in rows:
        if close is None:
            continue
        by_code.setdefault(str(thscode), []).append((trade_date, float(close)))
    closes = {
        code: [value for _, value in series[-lookback:]]
        for code, series in by_code.items()
        if series
    }
    return closes, {}


def _render(payload: dict[str, Any]) -> bytes:
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
    return (text + "\n").encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/panfeng.duckdb")
    parser.add_argument("--date", required=True, help="as-of trade date, YYYY-MM-DD")
    parser.add_argument("--out-root", default="data/reports/rotation")
    parser.add_argument("--benchmark", default=DEFAULT_BENCHMARK)
    parser.add_argument("--lookback", type=int, default=DEFAULT_LOOKBACK)
    parser.add_argument("--generated-at", default=None)
    args = parser.parse_args(argv)

    as_of = date.fromisoformat(args.date)
    with DuckDBStore(Path(args.db), read_only=True) as store:
        closes, names = _load_index_series(store, as_of, args.lookback)
        ranking = build_industry_ranking(
            index_closes=closes,
            as_of=as_of,
            run_id=f"industry-rotation-{as_of.isoformat()}",
            names=names,
            benchmark=args.benchmark,
            generated_at=None,
        )
        payload = ranking.to_dict()

        # index-level rotation replay over the same real closes, with the
        # ranking recomputed at every rebalance day over the trailing window
        # (point-in-time: only closes <= that day are visible)
        replayer = IndustryRotationReplayer(RotationReplayConfig())
        # trade days = union of index dates (sorted), taken from the store
        day_rows = store.connection.execute(
            """
            SELECT DISTINCT trade_date FROM index_daily_bars
            WHERE adjust = 'none' AND trade_date <= ?
            ORDER BY trade_date
            """,
            [as_of],
        ).fetchall()
        trade_days = [row[0] for row in day_rows]
        day_closes: dict[str, dict[date, float]] = {}
        for code in closes:
            dates = store.connection.execute(
                """
                SELECT trade_date, close FROM index_daily_bars
                WHERE adjust = 'none' AND thscode = ? AND trade_date <= ?
                ORDER BY trade_date
                """,
                [code, as_of],
            ).fetchall()
            day_closes[code] = {
                row[0]: float(row[1]) for row in dates if row[1] is not None
            }
        schedule: dict[date, list[str]] = {}
        every = replayer.config.rebalance_every
        for day_index, day in enumerate(trade_days):
            if day_index % every != 0:
                continue
            trailing = {
                code: [value for d, value in sorted(series.items()) if d <= day][
                    -args.lookback :
                ]
                for code, series in day_closes.items()
            }
            trailing = {code: series for code, series in trailing.items() if series}
            rolling = build_industry_ranking(
                index_closes=trailing,
                as_of=day,
                run_id=f"industry-rotation-{day.isoformat()}",
                names=names,
                benchmark=args.benchmark,
            )
            lead = [row["thscode"] for row in rolling.rows if row["tier"] == "lead"]
            if lead:
                schedule[day] = lead
        replay = replayer.replay(
            trade_days=trade_days,
            closes=day_closes,
            ranking_schedule=schedule,
        )
        payload["rotation_replay"] = replay.to_dict()
        payload["rotation_replay"]["rebalance_count"] = len(schedule)

    directory = Path(args.out_root) / as_of.isoformat()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "industry-ranking.json"
    body = _render(payload)
    path.write_bytes(body)
    digest = hashlib.sha256(body).hexdigest()
    sidecar = directory / "industry-ranking.sha256"
    sidecar.write_text(f"{digest}  industry-ranking.json\n", encoding="utf-8")
    print(f"ranking={path}")
    print(f"rows={len(payload['rows'])} status={payload['status']}")
    print(f"sha256={digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
