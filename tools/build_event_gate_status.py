#!/usr/bin/env python3
"""Build the daily event-family gate-status observation artifact.

Read-only over DuckDB: never fetches upstream data, never writes to the
database, never infers strategy conclusions.  The artifact carries only
verifiable facts (Task 0 pre-registered decision, forward auction-sample
progress and same-day limit-up observation) so the research UI can show real
攒样 progress instead of a permanent ``unknown`` placeholder.

Missing inputs are fatal: a non-trading day, empty ``auction_snapshot`` on the
requested day, or an empty ``limit_up_pool`` on the requested day all cause a
non-zero exit with no artifact written (fail-closed, no zero-filling).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.data.trading_calendar import NonTradingDayError, assert_trading_day
from panfeng.storage.duckdb_store import DuckDBStore

ARTIFACT_NAME = "gate-status.json"
REQUIRED_TRADING_DAYS = 20
TASK0_DECISION = "forward_sample_accumulation"
TASK0_DECIDED_ON = "2026-10-22"
TASK0_NOTE = (
    "Task 0 预注册硬门判定（2026-10-22）：竞价快照 window=today-only 不可回补、"
    "分钟线双源不可得，降级为前向样本积累；此前无任何历史结论。"
)
AUCTION_NULL_RATE_FIELDS = (
    "auction_price",
    "auction_volume",
    "auction_amount",
    "auction_pct",
)


class GateStatusError(Exception):
    """Fail-closed error that prevents writing an artifact."""


def _ratio(numerator: float, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round(numerator / denominator, 6)


def _auction_progress(con: Any, as_of: date) -> dict[str, Any]:
    try:
        overall = con.execute(
            """
            SELECT COUNT(DISTINCT trade_date), MIN(trade_date), MAX(trade_date), COUNT(*)
            FROM auction_snapshot
            WHERE data_status = 'final'
            """
        ).fetchone()
        latest = con.execute(
            """
            SELECT COUNT(*), COUNT(auction_price), COUNT(auction_volume),
                   COUNT(auction_amount), COUNT(auction_pct)
            FROM auction_snapshot
            WHERE trade_date = ? AND data_status = 'final'
            """,
            [as_of],
        ).fetchone()
        # 与 tools/fetch_auction.py::universe_from_store 同源：竞价抓取覆盖面
        # 是全历史有日线的 A 股代码集合，不能拿当日 daily_bars 做分母（盘后
        # 日线补数完成前当日行数会严重偏小，产出 >100% 的假覆盖率）。
        universe = con.execute(
            "SELECT COUNT(DISTINCT thscode) FROM daily_bars"
        ).fetchone()
    except Exception as exc:  # noqa: BLE001 - surface raw DuckDB error as fail-closed
        raise GateStatusError(f"auction_snapshot query failed: {exc}") from exc

    accumulated_days = int(overall[0]) if overall else 0
    total_rows = int(overall[3]) if overall else 0
    if accumulated_days == 0 or total_rows == 0:
        raise GateStatusError("auction_snapshot has no final rows")
    day_rows = int(latest[0]) if latest else 0
    if day_rows == 0:
        raise GateStatusError(
            f"auction_snapshot has no final rows on {as_of.isoformat()}"
        )

    universe_size = int(universe[0]) if universe and universe[0] else None
    null_rates = {
        field: _ratio(day_rows - int(latest[index]), day_rows)
        for index, field in enumerate(AUCTION_NULL_RATE_FIELDS, start=1)
    }
    first_date = overall[1]
    last_date = overall[2]
    remaining_days = max(0, REQUIRED_TRADING_DAYS - accumulated_days)
    return {
        "accumulated_days": accumulated_days,
        "required_days": REQUIRED_TRADING_DAYS,
        "remaining_days": remaining_days,
        "time_gate_passed": accumulated_days >= REQUIRED_TRADING_DAYS,
        "first_date": first_date.isoformat() if first_date else None,
        "last_date": last_date.isoformat() if last_date else None,
        "total_rows": total_rows,
        "latest_day_rows": day_rows,
        "universe_size": universe_size,
        "coverage_ratio": _ratio(day_rows, universe_size) if universe_size else None,
        "null_rates": null_rates,
        "history_backfill_days": 0,
    }


def _limit_up_observation(con: Any, as_of: date) -> dict[str, Any]:
    try:
        summary = con.execute(
            """
            SELECT COUNT(*), COUNT(seal_money), COUNT(limit_up_time)
            FROM limit_up_pool
            WHERE trade_date = ?
            """,
            [as_of],
        ).fetchone()
        boards = con.execute(
            """
            SELECT continue_day_cnt, COUNT(*)
            FROM limit_up_pool
            WHERE trade_date = ?
            GROUP BY 1
            ORDER BY 1
            """,
            [as_of],
        ).fetchall()
    except Exception as exc:  # noqa: BLE001 - surface raw DuckDB error as fail-closed
        raise GateStatusError(f"limit_up_pool query failed: {exc}") from exc

    count = int(summary[0]) if summary else 0
    if count == 0:
        raise GateStatusError(f"limit_up_pool has no rows on {as_of.isoformat()}")
    distribution: dict[str, int] = {}
    for board, n_rows in boards:
        key = str(int(board)) if board is not None else "unknown"
        distribution[key] = int(n_rows)
    return {
        "trade_date": as_of.isoformat(),
        "limit_up_count": count,
        "consecutive_board_distribution": distribution,
        "seal_money_null_rate": _ratio(count - int(summary[1]), count),
        "limit_up_time_null_rate": _ratio(count - int(summary[2]), count),
    }


def build_payload(con: Any, as_of: date) -> dict[str, Any]:
    """Assemble the full observation payload from an open read-only connection."""
    return {
        "schema_version": 1,
        "as_of_date": as_of.isoformat(),
        "generated_at": datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z"),
        "research_only": True,
        "offline": True,
        "task0": {
            "decision": TASK0_DECISION,
            "decided_on": TASK0_DECIDED_ON,
            "note": TASK0_NOTE,
        },
        "auction_progress": _auction_progress(con, as_of),
        "limit_up_observation": _limit_up_observation(con, as_of),
        "execution_binding": "observation_only",
    }


def write_artifact(root: Path, payload: dict[str, Any]) -> Path:
    """Atomically write ``<root>/<as_of_date>/gate-status.json`` + sha256 sidecar."""
    directory = root / payload["as_of_date"]
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / ARTIFACT_NAME
    raw = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    tmp = directory / f".{ARTIFACT_NAME}.tmp"
    tmp.write_bytes(raw)
    tmp.replace(target)
    sidecar = directory / f"{ARTIFACT_NAME}.sha256"
    sidecar_tmp = directory / f".{ARTIFACT_NAME}.sha256.tmp"
    sidecar_tmp.write_text(f"{digest}\n", encoding="utf-8")
    sidecar_tmp.replace(sidecar)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument("--db", default=None, help="DuckDB path override")
    parser.add_argument("--out-root", default=None, help="event reports root override")
    parser.add_argument("--date", required=True, help="target trading day YYYY-MM-DD")
    args = parser.parse_args(argv)

    config = load_config(args.root)
    database = Path(args.db) if args.db else config.storage.database
    out_root = (
        Path(args.out_root)
        if args.out_root
        else config.storage.reports_directory / "event"
    )
    as_of = date.fromisoformat(args.date)
    try:
        assert_trading_day(as_of, context="event gate status date")
    except NonTradingDayError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        return 2

    try:
        with DuckDBStore(database, read_only=True) as store:
            payload = build_payload(store.connection, as_of)
    except GateStatusError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        return 3

    path = write_artifact(out_root, payload)
    print(
        json.dumps(
            {
                "path": str(path),
                "as_of_date": payload["as_of_date"],
                "accumulated_days": payload["auction_progress"]["accumulated_days"],
                "limit_up_count": payload["limit_up_observation"]["limit_up_count"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
