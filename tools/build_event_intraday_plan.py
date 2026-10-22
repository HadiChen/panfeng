"""Build the frozen event/intraday plan + independent minute validation.

Batch 40 (P3-1d, TODO:736-737).  Reads real ``limit_up_pool`` rows and
``minute_bars`` from the local DuckDB, emits two research-only artifacts:

- ``event-intraday-plan-YYYYMMDD.json``: T+1 execution windows, intraday
  conditions and fill plans for each limit-up event (decision-time
  discipline enforced: rows ingested after ``--generated-at`` are rejected).
- ``intraday-validation-YYYYMMDD.json``: independent minute-level validation
  (completeness / cross-source / fill assumption / slippage band), holdout
  split on the last trading day.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
from pathlib import Path
import sys

import duckdb
import pandas as pd

from panfeng.screening.event_intraday import (
    build_event_intraday_plan,
    event_plan_artifact_name,
    render_event_plan_artifact,
)
from panfeng.screening.intraday_validation import (
    intraday_validation_artifact_name,
    render_intraday_validation_artifact,
    validate_intraday_assumptions,
)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/panfeng.duckdb")
    parser.add_argument("--date", required=True, help="trade date, YYYY-MM-DD")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument(
        "--generated-at",
        default=None,
        help="ISO timestamp for the decision-time gate; default = now",
    )
    parser.add_argument("--validation-days", type=int, default=5)
    return parser.parse_args(argv)


def _load_events(
    connection: duckdb.DuckDBPyConnection, trade_date: str
) -> list[dict[str, object]]:
    rows = connection.execute(
        """
        SELECT thscode, name, last_price, continue_day_cnt, seal_money,
               limit_up_time, ingested_at
        FROM limit_up_pool
        WHERE trade_date = CAST(? AS DATE)
        ORDER BY thscode
        """,
        [trade_date],
    ).fetchall()
    return [
        {
            "thscode": row[0],
            "name": row[1],
            "last_price": row[2],
            "continue_day_cnt": row[3],
            "seal_money": row[4],
            "limit_up_time": row[5],
            "ingested_at": row[6],
        }
        for row in rows
    ]


def _load_minute_frame(
    connection: duckdb.DuckDBPyConnection, since: str
) -> pd.DataFrame:
    rows = connection.execute(
        """
        SELECT thscode, timestamp, open, high, low, close, volume, turnover, source
        FROM minute_bars
        WHERE CAST(timestamp AS DATE) >= CAST(? AS DATE) - INTERVAL 14 DAY
        ORDER BY thscode, timestamp, source
        """,
        [since],
    ).fetchall()
    if not rows:
        return pd.DataFrame(
            columns=[
                "thscode",
                "timestamp",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "turnover",
                "source",
            ]
        )
    return pd.DataFrame(
        rows,
        columns=[
            "thscode",
            "timestamp",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "turnover",
            "source",
        ],
    )


def _closes_from_daily(
    connection: duckdb.DuckDBPyConnection, trade_date: str
) -> dict[str, float]:
    rows = connection.execute(
        """
        SELECT thscode, close
        FROM daily_bars
        WHERE trade_date = CAST(? AS DATE) AND adjust = 'none' AND close > 0
        """,
        [trade_date],
    ).fetchall()
    return {row[0]: float(row[1]) for row in rows}


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    trade_date = args.date
    generated_at = (
        datetime.fromisoformat(args.generated_at)
        if args.generated_at
        else datetime.now(timezone.utc)
    )
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    connection = duckdb.connect(args.db, read_only=True)
    try:
        events = _load_events(connection, trade_date)
        minute_frame = _load_minute_frame(connection, trade_date)
        closes = _closes_from_daily(connection, trade_date)
    finally:
        connection.close()

    plan = build_event_intraday_plan(
        trade_date=date.fromisoformat(trade_date),
        events=events,
        generated_at=generated_at,
        run_id=f"event-plan-{trade_date.replace('-', '')}",
        close_by_symbol=closes,
        minute_bars=minute_frame if not minute_frame.empty else None,
    )
    plan_path = out_dir / event_plan_artifact_name(date.fromisoformat(trade_date))
    plan_path.write_bytes(render_event_plan_artifact(plan))
    print(
        f"event plan: {plan_path} rows={len(plan['rows'])} "
        f"rejected={plan['rejected_counts']}"
    )

    if minute_frame.empty:
        print("intraday validation skipped: no minute bars in DB")
        return 0

    validation_days = sorted({stamp.date() for stamp in minute_frame["timestamp"]})
    validation_frame = minute_frame[
        minute_frame["timestamp"].dt.date.isin(validation_days[-args.validation_days :])
    ]
    validation = validate_intraday_assumptions(
        validation_frame,
        as_of=date.fromisoformat(trade_date),
        run_id=f"intraday-validation-{trade_date.replace('-', '')}",
        generated_at=generated_at,
    )
    validation_path = out_dir / intraday_validation_artifact_name(
        date.fromisoformat(trade_date)
    )
    validation_path.write_bytes(render_intraday_validation_artifact(validation))
    print(
        f"intraday validation: {validation_path} "
        f"symbols={validation['symbols']} days={validation['days_total']} "
        f"train={validation['train_days']} holdout={validation['holdout_days']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
