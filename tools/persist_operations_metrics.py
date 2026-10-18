#!/usr/bin/env python3
"""Persist operations monitoring metrics for one trade date (P3-2 / TODO:754).

Reads only persisted state (DuckDB + frozen artifacts), derives the metric
series and appends them to the ``operations_metrics`` table under the writer
lease.  Replaying the same date/run is idempotent; conflicting content is
rejected.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.ops.metrics import collect_operations_metrics_from_store
from panfeng.reports.artifacts import atomic_write_immutable
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/panfeng.duckdb", help="DuckDB path")
    parser.add_argument("--date", required=True, type=_iso_date, help="ISO trade date")
    parser.add_argument("--session", default="close")
    parser.add_argument(
        "--heartbeat",
        type=Path,
        default=None,
        help="heartbeat.json path of the automation run",
    )
    parser.add_argument(
        "--report-root",
        type=Path,
        default=Path("data/reports/v2"),
        help="v2 report root (close report is auto-discovered for the date)",
    )
    parser.add_argument(
        "--run-id", default=None, help="metric run id (default oos-free)"
    )
    parser.add_argument(
        "--summary-out",
        type=Path,
        default=None,
        help="optional path to write the collected metric summary JSON",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        heartbeat_payload = None
        if args.heartbeat is not None:
            heartbeat_payload = json.loads(args.heartbeat.read_text(encoding="utf-8"))
        close_report = _load_close_report(args.report_root, args.date)
        t1_errors = _t1_error_count(args.report_root, args.date)

        with writer_lease(
            args.db,
            owner="persist_operations_metrics",
            target_task=f"operations-metrics:{args.date.isoformat()}",
        ) as lease:
            store = DuckDBStore(args.db)
            try:
                store.initialize()
                rows = collect_operations_metrics_from_store(
                    store,
                    trade_date=args.date.isoformat(),
                    session=args.session,
                    run_id=args.run_id or f"ops-metrics:{lease.token[:12]}",
                    heartbeat_payload=heartbeat_payload,
                    close_report=close_report,
                    t1_error_count=t1_errors,
                )
                inserted = store.write_operations_metrics(rows)
            finally:
                store.close()
        summary = {
            "trade_date": args.date.isoformat(),
            "session": args.session,
            "collected": len(rows),
            "inserted": len(inserted),
            "metric_keys": [row["metric_key"] for row in rows],
        }
        if args.summary_out is not None:
            atomic_write_immutable(
                args.summary_out,
                (
                    json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True)
                    + "\n"
                ).encode("utf-8"),
            )
        print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
        return 0
    except (OSError, ValueError) as exc:
        print(f"operations metrics blocked: {exc}", file=sys.stderr)
        return 1


def _load_close_report(report_root: Path, trade_date: date) -> dict | None:
    day_root = report_root / trade_date.isoformat()
    if not day_root.is_dir():
        return None
    candidates = sorted(
        item
        for item in day_root.iterdir()
        if item.is_dir() and item.name.startswith(f"{trade_date.isoformat()}-close-")
    )
    if not candidates:
        return None
    report_path = candidates[-1] / "report.json"
    if not report_path.is_file():
        return None
    return json.loads(report_path.read_text(encoding="utf-8"))


def _t1_error_count(report_root: Path, trade_date: date) -> int | None:
    """Count T+1 violations from the day's paper round artifact, if any."""

    paper_dir = report_root / f"{trade_date.isoformat()}-paper"
    if not paper_dir.is_dir():
        return None
    for name in ("paper_round.json", "paper.json"):
        candidate = paper_dir / name
        if not candidate.is_file():
            continue
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        reconcile = payload.get("reconcile")
        if isinstance(reconcile, dict):
            violations = reconcile.get("violations")
            if isinstance(violations, list):
                return len(violations)
        return 0
    return None


def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid ISO date: {value}") from exc


if __name__ == "__main__":
    raise SystemExit(main())
