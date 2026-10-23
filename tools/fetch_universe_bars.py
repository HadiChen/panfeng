#!/usr/bin/env python3
"""Backfill/incremental daily bars for the persisted full universe (Task 1).

Resumable: every finished symbol (ok/empty/failed) is appended to a progress
JSONL file. Re-running with the same ``--start``/``--end`` skips symbols already
recorded ok, so a multi-hour backfill survives interruption. Failures are
retried on the next run (never fabricated).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.data.hithink import HithinkClient
from panfeng.data.raw_cache import RawCache
from panfeng.factors.bars_ingest import ingest_universe_daily_bars
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease
from tools.fetch_hithink import date_ms


def _read_progress(path: Path) -> tuple[set[str], dict[str, Any]]:
    done: set[str] = set()
    counts = {"ok": 0, "empty": 0, "failed": 0}
    if not path.is_file():
        return done, counts
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue  # partial last line after a hard kill
        status = row.get("status")
        if status == "ok" and row.get("thscode"):
            done.add(str(row["thscode"]))
        if status in counts:
            counts[status] += 1
    return done, counts


def _existing_symbols(database: Path, start: date, end: date) -> set[str]:
    """Symbols that already have bars covering the whole requested window.

    Used as a second idempotency guard when the progress file was lost.
    """

    with DuckDBStore(database) as store:
        rows = store.connection.execute(
            """
            SELECT thscode
            FROM daily_bars
            WHERE adjust = 'forward' AND source = 'hithink'
              AND trade_date BETWEEN ? AND ?
            GROUP BY thscode
            -- 后期上市股票天然没有更早的 bar，因此不能要求 min<=start；
            -- 只要求历史足够久且已覆盖到请求窗口末端。
            HAVING count(*) >= 20 AND max(trade_date) >= ?
            """,
            [start, end, end - timedelta(days=7)],
        ).fetchall()
    return {str(row[0]) for row in rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument("--date", default=None, help="end date (default today)")
    parser.add_argument("--start", default="2022-01-04")
    parser.add_argument("--limit", type=int, default=0, help="max symbols this run")
    parser.add_argument("--symbol", action="append", default=[])
    parser.add_argument("--include-st", action="store_true")
    parser.add_argument("--reset-progress", action="store_true")
    parser.add_argument("--progress-dir", default=None)
    args = parser.parse_args(argv)

    config = load_config(args.root)
    config.storage.ensure()
    end = date.fromisoformat(args.date) if args.date else date.today()
    start = date.fromisoformat(args.start)
    if start > end:
        parser.error("--start must be <= --date")

    progress_dir = (
        Path(args.progress_dir)
        if args.progress_dir
        else config.storage.reports_directory / "factors" / "bars-ingest"
    )
    progress_dir.mkdir(parents=True, exist_ok=True)
    progress_path = (
        progress_dir / f"progress-{start.isoformat()}-{end.isoformat()}.jsonl"
    )
    if args.reset_progress:
        progress_path.unlink(missing_ok=True)

    with DuckDBStore(config.storage.database) as store:
        universe = store.read_latest_stock_universe(end)
    if args.symbol:
        candidates = sorted(set(args.symbol))
    else:
        candidates = sorted(
            row["thscode"]
            for row in universe
            if str(row.get("asset_type", "")).startswith("a-share")
            and (args.include_st or not row.get("is_st"))
        )
    if not universe and not args.symbol:
        print(
            json.dumps(
                {
                    "error": "no persisted universe snapshot; run tools/fetch_universe.py first"
                },
                ensure_ascii=False,
            )
        )
        return 1

    done, skipped_counts = _read_progress(progress_path)
    already = _existing_symbols(config.storage.database, start, end)
    remaining = [
        code for code in candidates if code not in done and code not in already
    ]
    if args.limit > 0:
        remaining = remaining[: args.limit]

    client = HithinkClient(
        config.hithink_executable,
        RawCache(config.storage.raw_directory),
        config.hithink_timeout_seconds,
        min_interval_seconds=config.hithink_min_interval_seconds,
        max_retries=config.hithink_max_retries,
        backoff_seconds=config.hithink_backoff_seconds,
    )
    started = time.monotonic()

    class _ProgressClient:
        def __init__(self, inner: HithinkClient, handle: Any) -> None:
            self.inner = inner
            self.handle = handle

        def run(self, command: list[str], request_key: str) -> Any:
            thscode = str(command[command.index("--thscode") + 1])
            try:
                response = self.inner.run(command, request_key)
            except Exception as exc:
                self.handle.write(
                    json.dumps(
                        {"thscode": thscode, "status": "failed", "error": str(exc)},
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                self.handle.flush()
                raise
            self.handle.write(
                json.dumps({"thscode": thscode, "status": "ok"}, ensure_ascii=False)
                + "\n"
            )
            self.handle.flush()
            return response

    with (
        writer_lease(config.storage.database, owner="fetch_universe_bars"),
        DuckDBStore(config.storage.database) as store,
        progress_path.open("a", encoding="utf-8") as handle,
    ):
        if not remaining:
            print(
                json.dumps({"status": "up_to_date", "remaining": 0}, ensure_ascii=False)
            )
            return 0
        report = ingest_universe_daily_bars(
            _ProgressClient(client, handle),
            store,
            remaining,
            trade_start=start,
            trade_end=end,
            date_ms=date_ms,
            progress_every=25,
            progress=lambda done_count, total: print(
                f"bars {done_count}/{total} elapsed={time.monotonic() - started:.0f}s",
                flush=True,
            ),
        )

    payload = report.to_dict()
    payload["skipped_previously_done"] = len(done) + len(already)
    payload["remaining_after_run"] = max(
        0, len(candidates) - len(done) - len(already) - report.ok_symbols
    )
    payload["elapsed_wall_seconds"] = round(time.monotonic() - started, 2)
    payload["progress_file"] = str(progress_path)
    out = progress_dir / f"report-{start.isoformat()}-{end.isoformat()}.json"
    out.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                k: payload[k]
                for k in (
                    "total_symbols",
                    "ok_symbols",
                    "rows_written",
                    "coverage_ratio",
                    "elapsed_seconds",
                )
            },
            ensure_ascii=False,
        )
    )
    return 0 if not report.failed else 2


if __name__ == "__main__":
    raise SystemExit(main())
