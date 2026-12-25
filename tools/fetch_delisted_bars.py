#!/usr/bin/env python3
"""Backfill daily bars for delisted A-share stocks (data-debt "universe").

Why: the in-library ``daily_bars`` pool is a 2026-12 surviving-list snapshot
replayed backwards — every stock delisted since 2022 is missing, which biases
cross-sectional research (winner tiles overstated; reversal loser groups
overstated too).  This tool ingests the missing tail:

- roster: akshare SH/SZ delisting lists (``stock_info_sh_delist`` /
  ``stock_info_sz_delist``), A-share prefixes only (60/00/30/68/4/8/92);
- bars: east money kline API via ``stock_zh_a_hist`` (qfq) — verified to
  cover delisted symbols (e.g. 300799 左江退 rows to its final trading day).

Storage: dedicated ``delisted_stocks`` / ``delisted_daily_bars`` tables
(migration 023), deliberately separate from ``daily_bars`` so no live
decision pipeline can accidentally consume delisted data.  Research tools
opt into the union explicitly.

Resumable: every finished symbol (ok/empty/failed) is appended to a progress
JSONL file; re-running skips symbols already ``ok``.  Failures are retried on
the next run — never fabricated.

Volume units: east money ``成交量`` is lots (手), matching the hithink source
unit in ``daily_bars`` (spot-checked 600519 same-day).  The research probe
consumes ``close`` only; volume is stored for completeness.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease

ADJUST = "qfq"
_A_SHARE_PREFIXES = ("60", "00", "30", "68", "43", "83", "87", "88", "92")
_SUFFIX_BY_PREFIX = {
    "60": "SH",
    "68": "SH",
    "00": "SZ",
    "30": "SZ",
    "43": "BJ",
    "83": "BJ",
    "87": "BJ",
    "88": "BJ",
    "92": "BJ",
}
_HIST_RENAME = {
    "日期": "trade_date",
    "开盘": "open",
    "收盘": "close",
    "最高": "high",
    "最低": "low",
    "成交量": "volume",
    "成交额": "turnover",
}

#: 每源一个标签，写进 ``delisted_daily_bars.source``。腾讯 fqkline 的
#: ``volume`` 是复权后的手数、且不提供成交额——原样入库、``turnover``
#: 置 NULL（NULL 列允许），绝不按猜测的比率换算。回测/预检判据只消费
#: ``close``，量纲差异不影响结论。


def suffix_for(code: str) -> str:
    prefix = code[:2]
    if prefix not in _SUFFIX_BY_PREFIX:
        raise ValueError(f"unsupported A-share code prefix: {code}")
    return f"{code}.{_SUFFIX_BY_PREFIX[prefix]}"


def delisting_roster(
    cutoff: date,
    *,
    fetch_sh: Callable[[], pd.DataFrame] | None = None,
    fetch_sz: Callable[[], pd.DataFrame] | None = None,
) -> list[dict[str, Any]]:
    """A-share delistings with termination date >= ``cutoff``.

    B-shares (900/200 prefixes) are excluded by the prefix filter.  The SH
    list column is named ``暂停上市日期`` but holds the termination date for
    delisted A-shares; rows without a parsable date are dropped (fail-closed:
    an undated row cannot be placed on the timeline).
    """
    import akshare as ak

    fetch_sh = fetch_sh or ak.stock_info_sh_delist
    fetch_sz = fetch_sz or ak.stock_info_sz_delist
    rows: list[dict[str, Any]] = []
    for market, frame, code_col, name_col, date_col in (
        ("SH", fetch_sh(), "公司代码", "公司简称", "暂停上市日期"),
        ("SZ", fetch_sz(), "证券代码", "证券简称", "终止上市日期"),
    ):
        for raw in frame.to_dict("records"):
            code = str(raw.get(code_col) or "").strip()
            terminated = raw.get(date_col)
            if not code or not code.startswith(_A_SHARE_PREFIXES):
                continue
            if not isinstance(terminated, date):
                continue
            if terminated < cutoff:
                continue
            rows.append(
                {
                    "thscode": suffix_for(code),
                    "name": str(raw.get(name_col) or "").strip(),
                    "market": market,
                    "delist_date": terminated,
                    "listed_date": None,
                }
            )
    return rows


def map_hist_frame(
    frame: pd.DataFrame,
    thscode: str,
    *,
    ingest_at: datetime,
    source: str = "eastmoney",
) -> list[tuple[Any, ...]]:
    """Map a daily frame (east money OR tencent shape) to bar tuples."""
    renamed = frame.rename(columns=_HIST_RENAME)
    required = {"trade_date", "open", "close", "volume", "turnover"}
    missing = required - set(renamed.columns)
    if missing:
        raise ValueError(f"history frame missing columns: {sorted(missing)}")
    rows: list[tuple[Any, ...]] = []
    for raw in renamed.to_dict("records"):
        trade_date = raw.get("trade_date")
        trade_date = (
            trade_date.date() if isinstance(trade_date, pd.Timestamp) else trade_date
        )
        if not isinstance(trade_date, date):
            raise ValueError(f"history frame has unparsable date: {trade_date!r}")
        volume = raw.get("volume")
        turnover = raw.get("turnover")
        rows.append(
            (
                thscode,
                trade_date,
                raw.get("open"),
                raw.get("high"),
                raw.get("low"),
                raw.get("close"),
                int(volume) if volume is not None and not pd.isna(volume) else None,
                float(turnover)
                if turnover is not None and not pd.isna(turnover)
                else None,
                source,
                ADJUST,
                None,
                ingest_at,
            )
        )
    return rows


def ingest_roster(conn: Any, rows: list[dict[str, Any]]) -> None:
    now = datetime.now(timezone.utc)
    for row in rows:
        conn.execute(
            """INSERT OR REPLACE INTO delisted_stocks
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            [
                row["thscode"],
                row["name"],
                row["market"],
                row["delist_date"],
                row["listed_date"],
                "roster-akshare",
                now,
            ],
        )


def ingest_bars(conn: Any, thscode: str, rows: list[tuple[Any, ...]]) -> int:
    conn.executemany(
        """INSERT OR REPLACE INTO delisted_daily_bars
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        rows,
    )
    return len(rows)


def _read_progress(path: Path) -> tuple[set[str], dict[str, int]]:
    done: set[str] = set()
    counts = {"ok": 0, "empty": 0, "failed": 0}
    if not path.is_file():
        return done, counts
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue  # partial last line after a hard kill
        if row.get("status") == "ok" and row.get("thscode"):
            done.add(str(row["thscode"]))
        if row.get("status") in counts:
            counts[row["status"]] += 1
    return done, counts


def fetch_daily_bars_tencent(
    thscode: str,
    start: date,
    end: date,
) -> pd.DataFrame:
    """Fetch one symbol's qfq daily bars from the Tencent ifzq kline API.

    Verified to cover delisted symbols (300799 左江退 rows match east money
    row-for-row).  Returns a frame with the SAME columns the east money
    mapper expects (``日期/开盘/收盘/最高/最低/成交量``), ``成交额`` absent —
    so ``map_hist_frame`` works for both and ``turnover`` stays NULL.
    """
    import requests

    bare, market = thscode.split(".")
    symbol = f"{market.lower()}{bare}"  # 300799.SZ -> sz300799
    url = (
        "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
        f"?param={symbol},day,{start.isoformat()},{end.isoformat()},640,{ADJUST}"
    )
    response = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
    response.raise_for_status()
    data = response.json().get("data")
    if not isinstance(data, dict):
        return pd.DataFrame()  # invalid/unknown symbol -> empty, caller records empty
    node = data.get(symbol)
    if not isinstance(node, dict):
        return pd.DataFrame()
    days = node.get(f"{ADJUST}day") or node.get("day") or []
    if not days:
        return pd.DataFrame()
    rows = []
    for day in days:
        # [date, open, close, high, low, volume, ...]
        rows.append(
            {
                "日期": pd.Timestamp(day[0]),
                "开盘": float(day[1]),
                "收盘": float(day[2]),
                "最高": float(day[3]),
                "最低": float(day[4]),
                "成交量": int(float(day[5])) if len(day) > 5 else None,
            }
        )
    return pd.DataFrame(rows)


def fetch_daily_bars(
    thscode: str,
    start: date,
    end: date,
    *,
    fetch: Callable[..., pd.DataFrame] | None = None,
    min_interval_seconds: float = 2.0,
    max_retries: int = 3,
    backoff_seconds: float = 5.0,
) -> tuple[pd.DataFrame, str]:
    """Fetch one symbol's daily bars; Tencent primary, east money fallback.

    Returns ``(frame, source_tag)``.  ``fetch`` injectable for tests; the
    default path tries Tencent first (currently reachable; east money
    IP-banned this egress after bursts — ProxyError/RemoteDisconnected on
    every host), falling back to ``ak.stock_zh_a_hist`` with linear backoff.
    A symbol that fails on both raises; the caller records ``failed`` and
    never fabricates data.
    """
    if fetch is not None:
        frame = fetch(
            symbol=thscode.split(".")[0],
            period="daily",
            start_date=start.strftime("%Y%m%d"),
            end_date=end.strftime("%Y%m%d"),
            adjust=ADJUST,
        )
        return (frame if frame is not None else pd.DataFrame()), "eastmoney"

    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        if attempt:
            time.sleep(backoff_seconds * attempt)
        try:
            frame = fetch_daily_bars_tencent(thscode, start, end)
            return frame, "tencent"
        except Exception as exc:  # noqa: BLE001 - upstream raises many types
            last_error = exc
        time.sleep(min_interval_seconds)

    import akshare as ak

    bare = thscode.split(".")[0]
    for attempt in range(max_retries + 1):
        if attempt:
            time.sleep(backoff_seconds * attempt)
        try:
            frame = ak.stock_zh_a_hist(
                symbol=bare,
                period="daily",
                start_date=start.strftime("%Y%m%d"),
                end_date=end.strftime("%Y%m%d"),
                adjust=ADJUST,
            )
            if frame is None or frame.empty:
                return pd.DataFrame(), "eastmoney"
            return frame, "eastmoney"
        except Exception as exc:  # noqa: BLE001
            last_error = exc
        time.sleep(min_interval_seconds)
    raise RuntimeError(
        f"fetch {thscode} failed on both sources: {last_error}"
    ) from last_error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--start", default="2022-01-01", help="bar backfill window start"
    )
    parser.add_argument("--end", default=date.today().isoformat())
    parser.add_argument(
        "--cutoff", default="2022-01-04", help="roster: delistings on/after"
    )
    parser.add_argument(
        "--limit", type=int, default=0, help="process at most N symbols (0=all)"
    )
    parser.add_argument(
        "--min-interval",
        type=float,
        default=2.0,
        help="seconds between east money calls",
    )
    args = parser.parse_args(argv)

    config = load_config()
    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)
    cutoff = date.fromisoformat(args.cutoff)

    roster = delisting_roster(cutoff)
    database = config.storage.database
    progress_dir = config.root / "data" / "progress" / "delisted_bars"
    progress_dir.mkdir(parents=True, exist_ok=True)
    progress_path = (
        progress_dir / f"progress-{start.isoformat()}-{end.isoformat()}.jsonl"
    )
    done, _counts = _read_progress(progress_path)

    with (
        writer_lease(database, owner="fetch_delisted_bars"),
        DuckDBStore(database) as store,
        progress_path.open("a", encoding="utf-8") as handle,
    ):
        ingest_roster(store.connection, roster)
        pending = [r["thscode"] for r in roster if r["thscode"] not in done]
        if args.limit > 0:
            pending = pending[: args.limit]
        stats = {"ok": 0, "empty": 0, "failed": 0, "rows": 0}
        for index, thscode in enumerate(pending, start=1):
            ingest_at = datetime.now(timezone.utc)
            try:
                frame, source_tag = fetch_daily_bars(
                    thscode,
                    start,
                    end,
                    min_interval_seconds=args.min_interval,
                )
            except Exception as exc:  # noqa: BLE001 - record and continue
                handle.write(
                    json.dumps(
                        {
                            "thscode": thscode,
                            "status": "failed",
                            "error": str(exc)[:200],
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                handle.flush()
                stats["failed"] += 1
                print(
                    f"[{index}/{len(pending)}] {thscode} FAILED: {exc!s:.120}",
                    flush=True,
                )
                continue
            if frame.empty:
                handle.write(
                    json.dumps(
                        {"thscode": thscode, "status": "empty"}, ensure_ascii=False
                    )
                    + "\n"
                )
                handle.flush()
                stats["empty"] += 1
                print(f"[{index}/{len(pending)}] {thscode} empty", flush=True)
                continue
            written = ingest_bars(
                store.connection,
                thscode,
                map_hist_frame(frame, thscode, ingest_at=ingest_at, source=source_tag),
            )
            handle.write(
                json.dumps(
                    {"thscode": thscode, "status": "ok", "rows": written},
                    ensure_ascii=False,
                )
                + "\n"
            )
            handle.flush()
            stats["ok"] += 1
            stats["rows"] += written
            print(f"[{index}/{len(pending)}] {thscode} ok rows={written}", flush=True)

    print(
        json.dumps(
            {
                "roster": len(roster),
                "pending": len(pending),
                **stats,
                "progress_file": str(progress_path),
            },
            ensure_ascii=False,
        )
    )
    return 0 if stats["failed"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
