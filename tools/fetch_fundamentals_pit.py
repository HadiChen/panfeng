#!/usr/bin/env python3
"""Backfill historical fundamentals with conservative legal-date as-of (batch 60).

Honesty contract: hithink returns TODAY's restated figures for a past report
period, not the numbers as first disclosed.  We therefore stamp each row with
the STATUTORY LATEST disclosure date (see pit_calendar) as its visibility date
and mark source='hithink_pit_restated'.  This never claims a value was known
before the legal disclosure window, so it is look-ahead-safe; it is NOT a true
point-in-time snapshot and every downstream report must say so.

Valuation snapshots cannot be historical (only current cross-section) and are
deliberately not backfilled — that stays an explicit data debt.

Resumable: progress jsonl stores the parsed fields for every successful call,
and rows are flushed to DuckDB in bounded batches.  A separate flushed index
records which symbols are already durable, so an interrupted run resumes from
the last flush without re-fetching and without losing parsed data.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.factors.fundamentals import (
    fundamentals_frame,
    parse_financial_indicator_payload,
)
from panfeng.factors.pit_calendar import PIT_SOURCE, disclosure_date
from panfeng.screening.hithink_cli import run_hithink_json
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import WriterLeaseError, writer_lease

_FIELDS = ("roe_weighted", "net_profit_yoy", "revenue_yoy")
# 长回补期间会撞上定时任务（日线摄取等）短暂持有的 DuckDB 写锁；等待而非崩溃，
# 否则十几小时的进度会卡在一个可恢复的瞬时冲突上。
_LOCK_RETRIES = 30
_LOCK_WAIT_SECONDS = 20


def build_pit_rows(
    parsed: Mapping[str, Mapping[str, Any]],
    *,
    report_period: str,
    ingested_at: datetime | None = None,
):
    """Parsed {thscode: fields} -> frame with legal-date as-of + restated source."""
    rows = [
        {
            "thscode": thscode,
            "report_period": report_period,
            **{k: fields.get(k) for k in _FIELDS},
        }
        for thscode, fields in sorted(parsed.items())
    ]
    return fundamentals_frame(
        rows,
        as_of=disclosure_date(report_period),
        source=PIT_SOURCE,
        ingested_at=ingested_at or datetime.now(timezone.utc),
    )


def load_progress(path: Path) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """Return ({code: fields} for successful calls, codes with a failure record).

    Only rows carrying the parsed fields count as done.  Older progress files
    that recorded status only are deliberately treated as not done: the values
    themselves were never persisted, so trusting them would silently drop rows.
    """
    stored: dict[str, dict[str, Any]] = {}
    failed: set[str] = set()
    if not path.is_file():
        return stored, failed
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        code = row.get("thscode")
        if not code:
            continue
        code = str(code)
        if row.get("status") == "ok" and isinstance(row.get("fields"), dict):
            stored[code] = row["fields"]
            failed.discard(code)
        elif row.get("status") == "failed":
            stored.pop(code, None)
            failed.add(code)
    return stored, failed


def load_flushed(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return set()
    return {str(code) for code in payload.get("codes", [])}


def save_flushed(path: Path, codes: set[str]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps({"codes": sorted(codes)}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


def flush_rows(
    parsed: Mapping[str, Mapping[str, Any]],
    *,
    config: Any,
    report: str,
    flushed: set[str],
    flushed_path: Path,
) -> int:
    """Persist one bounded batch, then mark it durable.  Idempotent."""
    if not parsed:
        return 0
    frame = build_pit_rows(parsed, report_period=report)
    if frame.empty:
        return 0
    for attempt in range(_LOCK_RETRIES):
        try:
            with (
                writer_lease(config.storage.database, owner="fetch_fundamentals_pit"),
                DuckDBStore(config.storage.database) as store,
            ):
                written = store.write_dataframe(
                    "fundamentals_snapshots",
                    frame,
                    ["thscode", "report_period", "as_of_date", "source"],
                )
            break
        except (duckdb.IOException, WriterLeaseError) as exc:
            if attempt == _LOCK_RETRIES - 1:
                # 定时任务（全市场日线摄取等）可能持锁 1~2h，远超重试窗口。
                # 崩溃退出会把十几小时的抓取卡在可恢复的瞬时冲突上；改为推迟：
                # 返回 0 且不动 flushed，调用方保留 pending，下一批再写。
                # 进度 jsonl 已逐行持久化 fields，重启也能重建 pending。
                print(
                    f"write locked ({type(exc).__name__}) after {_LOCK_RETRIES} tries; "
                    f"deferring batch of {len(parsed)} (data stays in progress jsonl)",
                    flush=True,
                )
                return 0
            print(
                f"write locked ({type(exc).__name__}), retry {attempt + 1}/{_LOCK_RETRIES}",
                flush=True,
            )
            time.sleep(_LOCK_WAIT_SECONDS)
    flushed.update(parsed)
    save_flushed(flushed_path, flushed)
    return written


def load_universe_codes(
    config: Any, progress_dir: Path, explicit: list[str]
) -> list[str]:
    """Resolve target codes.  Explicit --symbol wins; otherwise read the universe
    from DuckDB with lock retries, falling back to thscode union in progress files.

    A long backfill can start while a scheduled ingest holds the DuckDB write lock.
    Reading the universe is only needed to enumerate symbols, and every progress
    jsonl row already carries a valid thscode, so that union is a safe fallback —
    never synthesize codes that were never observed.
    """
    if explicit:
        return sorted(explicit)
    codes: set[str] = set()
    last_exc: Exception | None = None
    for attempt in range(_LOCK_RETRIES):
        try:
            with DuckDBStore(config.storage.database) as store:
                rows = store.read_latest_stock_universe(date.today())
            return sorted(row["thscode"] for row in rows)
        except (duckdb.IOException, WriterLeaseError) as exc:
            last_exc = exc
            if attempt < _LOCK_RETRIES - 1:
                print(
                    f"universe read locked ({type(exc).__name__}), "
                    f"retry {attempt + 1}/{_LOCK_RETRIES}",
                    flush=True,
                )
                time.sleep(_LOCK_WAIT_SECONDS)
    # 锁持续被占：从进度文件已有代码兜底，能让回补继续推进而不空等定时任务。
    if progress_dir.exists():
        for path in progress_dir.glob("progress-*.jsonl"):
            with path.open(encoding="utf-8") as handle:
                for line in handle:
                    try:
                        row = json.loads(line)
                    except (ValueError, TypeError):
                        continue
                    code = row.get("thscode")
                    if isinstance(code, str) and code:
                        codes.add(code)
    if codes:
        print(
            f"universe read still locked ({type(last_exc).__name__ if last_exc else '?'}); "
            f"using {len(codes)} codes from progress files",
            flush=True,
        )
        return sorted(codes)
    raise RuntimeError(
        "universe unavailable (DuckDB locked and no progress codes)"
    ) from last_exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument(
        "--reports",
        required=True,
        help="comma-separated report periods, e.g. 2022-4,2023-1",
    )
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--symbol", action="append", default=[])
    parser.add_argument("--progress-dir", default=None)
    parser.add_argument(
        "--flush-every",
        type=int,
        default=200,
        help="durable write batch size (default 200)",
    )
    args = parser.parse_args(argv)
    if args.flush_every < 1:
        print(json.dumps({"error": "--flush-every must be >= 1"}))
        return 1

    reports = [r.strip() for r in args.reports.split(",") if r.strip()]
    if not reports:
        print(json.dumps({"error": "empty --reports"}))
        return 1

    config = load_config(args.root)
    config.storage.ensure()
    progress_dir = (
        Path(args.progress_dir)
        if args.progress_dir
        else config.storage.reports_directory / "factors" / "fundamentals_pit"
    )
    progress_dir.mkdir(parents=True, exist_ok=True)

    symbols = load_universe_codes(config, progress_dir, args.symbol)
    if args.limit > 0:
        symbols = symbols[: args.limit]
    if not symbols:
        print(json.dumps({"error": "empty universe"}))
        return 1

    total_ok = 0
    total_failed = 0
    per_report: dict[str, dict[str, Any]] = {}
    for report in reports:
        path = progress_dir / f"progress-{report}.jsonl"
        flushed_path = progress_dir / f"flushed-{report}.json"
        stored, _prior_failed = load_progress(path)
        flushed = load_flushed(flushed_path)
        # 历史失败行不继承到本次统计：它们对应的代码不在 stored 里，主循环会重抓；
        # 若继承会让断点续传永远退 2，无法区分本次真实失败。
        pending = {
            code: fields for code, fields in stored.items() if code not in flushed
        }
        failed = 0
        written = 0
        # flushed 是写库成功后才落盘的索引，可信；跳过它可避免已入库代码被历史
        # failed 行掩盖后又被整个重抓一遍（十几小时的回补里这是主要浪费来源）。
        already_done = flushed | set(stored)

        with path.open("a", encoding="utf-8") as handle:
            for index, code in enumerate(symbols, start=1):
                if code in already_done:
                    continue
                try:
                    payload = run_hithink_json(
                        "financials",
                        "indicators",
                        "--thscode",
                        code,
                        "--report",
                        report,
                    )
                    fields = parse_financial_indicator_payload(payload)
                    handle.write(
                        json.dumps(
                            {
                                "thscode": code,
                                "status": "ok",
                                "fields": fields,
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                    pending[code] = fields
                except Exception as exc:  # recorded, never synthesized
                    failed += 1
                    handle.write(
                        json.dumps(
                            {
                                "thscode": code,
                                "status": "failed",
                                "error": str(exc),
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                handle.flush()
                if len(pending) >= args.flush_every:
                    n = flush_rows(
                        pending,
                        config=config,
                        report=report,
                        flushed=flushed,
                        flushed_path=flushed_path,
                    )
                    # 撞锁推迟（返回 0）时不能清空 pending：否则 fields 只在进度
                    # jsonl 里，flushed 又没标，本轮永远不会再写。保留到下批累积
                    # 后重试；抓数继续推进，不受定时任务持锁拖累。
                    if n > 0:
                        written += n
                        pending = {}
                if index % 200 == 0:
                    print(
                        f"{report} {index}/{len(symbols)} written={written}", flush=True
                    )

        written += flush_rows(
            pending,
            config=config,
            report=report,
            flushed=flushed,
            flushed_path=flushed_path,
        )
        total_ok += written
        total_failed += failed
        per_report[report] = {
            "fetched": len(stored) + sum(1 for c in symbols if c not in stored),
            "written": written,
            "failed": failed,
            "as_of": disclosure_date(report).isoformat(),
        }
        print(json.dumps({"report": report, **per_report[report]}), flush=True)

    summary = {
        "source": PIT_SOURCE,
        "reports": reports,
        "symbols_requested": len(symbols),
        "rows_written": total_ok,
        "failed_calls": total_failed,
        "per_report": per_report,
        "honesty": "restated current-caliber values, legal-disclosure-date as-of; "
        "not true point-in-time; valuation history not backfilled",
    }
    out = progress_dir / "summary.json"
    out.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps({k: summary[k] for k in ("source", "rows_written", "failed_calls")}),
        flush=True,
    )
    return 0 if total_failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
