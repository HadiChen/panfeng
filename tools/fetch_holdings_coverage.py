"""Close the holdings data-coverage gap without touching the shipped watchlist.

The account holds symbols that no watchlist names, so nothing has ever fetched
them and the holdings side has no bars to price against.  The obvious fix is to
add them to ``configs/watchlist.yaml`` — and that is exactly what must not
happen: the shipped watchlist is bound into a frozen evidence manifest
(``docs/v2/implementation-plan/evidence/task7-forward/input-slice-manifest.json``),
so editing it makes the lifecycle CLI refuse to reproduce
(``watchlist hash mismatch``).  TODO line 340 records that.

So this tool writes a **separate, holdings-scoped watchlist** and hands it to
the existing fetcher via its ``--watchlist`` option.  The shipped file is never
modified and the frozen evidence stays valid.

It also reports the gap rather than only acting on it, because the two tables
are not interchangeable: ETFs land in ``fund_daily_bars`` and stocks in
``daily_bars``.  Counting only ``daily_bars`` — which is what the TODO's own
wording did — reports an ETF as missing when its bars are sitting in the fund
table, and hides the symbols that really have nothing anywhere.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config  # noqa: E402
from panfeng.symbols import normalize_thscode  # noqa: E402
from panfeng.storage.duckdb_store import DuckDBStore  # noqa: E402


# Which table holds the bars for a given asset type.  Getting this wrong is what
# turns a coverage report into a false alarm.
_TABLE_FOR_ASSET = {
    "stock": "daily_bars",
    "etf": "fund_daily_bars",
    "index": "index_daily_bars",
    "sector_index": "index_daily_bars",
}

# ``flatten_watchlist`` derives the asset type from the group name, so a
# generated watchlist has to use group names that map back correctly: ETFs must
# sit under ``etfs`` or they are ingested as stocks into the wrong table.
_GROUP_FOR_ASSET = {
    "stock": "holdings_stocks",
    "etf": "etfs",
    "index": "indices",
    "sector_index": "sector_indices",
}


def _holdings(store: DuckDBStore) -> list[str]:
    """Every symbol the account *still* holds.

    Lots that have been fully sold stay in the table as history.  Asking for
    bars on a position that no longer exists would keep that symbol in the
    gap forever, so the lot's remaining quantity — not merely its presence —
    is what makes a symbol a holding.
    """
    rows = store.connection.execute(
        "SELECT DISTINCT symbol FROM position_lots "
        "WHERE remaining_quantity > 0 ORDER BY symbol"
    ).fetchall()
    return [str(row[0]) for row in rows]


def _count(store: DuckDBStore, table: str, thscode: str) -> int:
    result = store.connection.execute(
        f"SELECT COUNT(*) FROM {table} WHERE thscode = ?", [thscode]
    ).fetchone()
    return int(result[0]) if result else 0


def build_report(store: DuckDBStore, *, min_rows: int = 60) -> dict[str, Any]:
    """Coverage per held symbol, against the table that asset type belongs to.

    "Covered" means *enough* bars, not merely one.  A symbol with 19 bars is
    covered only in the sense that ``COUNT(*) > 0``, and treating that as done
    is how a holding ends up permanently short: the longest average the
    structure classifier needs is MA60, so anything under 60 bars cannot
    produce the levels the holdings side is supposed to be priced against.
    """
    entries: list[dict[str, object]] = []
    for raw in _holdings(store):
        symbol = normalize_thscode(raw)
        table = _TABLE_FOR_ASSET.get(symbol.asset_type)
        if table is None:
            entries.append(
                {
                    "thscode": symbol.thscode,
                    "asset_type": symbol.asset_type,
                    "table": None,
                    "rows": 0,
                    "covered": False,
                    "status": "unsupported_asset_type",
                }
            )
            continue
        rows = _count(store, table, symbol.thscode)
        if rows == 0:
            status = "missing"
        elif rows < min_rows:
            status = "insufficient_history"
        else:
            status = "covered"
        entries.append(
            {
                "thscode": symbol.thscode,
                "asset_type": symbol.asset_type,
                "table": table,
                "rows": rows,
                "covered": rows >= min_rows,
                "status": status,
            }
        )
    missing = [item for item in entries if not item["covered"]]
    return {
        "generated_at": datetime.now().astimezone().isoformat(),
        "min_rows": min_rows,
        "holdings": entries,
        "missing": missing,
        "missing_thscodes": [item["thscode"] for item in missing],
        "all_covered": not missing,
    }


def render_watchlist(report: dict[str, Any], *, only_missing: bool) -> str:
    """A watchlist YAML naming the holdings, grouped so asset types survive."""
    grouped: dict[str, list[str]] = {}
    for item in report["holdings"]:
        if only_missing and item["covered"]:
            continue
        asset = str(item["asset_type"])
        group = _GROUP_FOR_ASSET.get(asset)
        if group is None:
            continue
        grouped.setdefault(group, []).append(str(item["thscode"]))

    if not grouped:
        return "{}\n"

    lines: list[str] = [
        "# Generated by tools/fetch_holdings_coverage.py -- do not edit by hand.",
        "# Holdings-scoped, so the shipped configs/watchlist.yaml stays untouched",
        "# and the frozen evidence manifest stays reproducible.",
        "",
    ]
    for group, values in sorted(grouped.items()):
        lines.append(f"{group}:")
        lines.extend(f"  - {value}" for value in sorted(values))
        lines.append("")
    return "\n".join(lines)


def _run_fetch(root: Path, watchlist: Path, target: date, start: date) -> int:
    command = [
        sys.executable,
        str(root / "tools" / "fetch_hithink.py"),
        "--date",
        target.isoformat(),
        "--start-date",
        start.isoformat(),
        "--watchlist",
        str(watchlist),
    ]
    print("+ " + " ".join(command), flush=True)
    return subprocess.call(command, cwd=str(root))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument("--database", default=None)
    parser.add_argument(
        "--date",
        default=None,
        help="target trading date, YYYY-MM-DD (default: today)",
    )
    parser.add_argument(
        "--start-date",
        default=None,
        help="history start; defaults to one year before the target date",
    )
    parser.add_argument(
        "--write-watchlist",
        default=None,
        help="write the holdings-scoped watchlist here",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="name every holding in the watchlist, not just the missing ones",
    )
    parser.add_argument(
        "--min-rows",
        type=int,
        default=60,
        help=(
            "bars a holding needs before it counts as covered (default 60: the "
            "longest average the structure classifier uses is MA60)"
        ),
    )
    parser.add_argument(
        "--emit-json",
        default=None,
        help="write the coverage report here",
    )
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="run tools/fetch_hithink.py against the generated watchlist",
    )
    args = parser.parse_args()

    config = load_config(args.root)
    database = Path(args.database) if args.database else config.storage.database
    target = (
        date.fromisoformat(args.date)
        if args.date
        else datetime.now().astimezone().date()
    )
    start = (
        date.fromisoformat(args.start_date)
        if args.start_date
        else target.replace(year=target.year - 1)
    )

    with DuckDBStore(database) as store:
        report = build_report(store, min_rows=args.min_rows)

    if args.emit_json:
        Path(args.emit_json).write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    print(
        f"holdings: {len(report['holdings'])}  "
        f"needing bars: {len(report['missing'])}  (min_rows={report['min_rows']})"
    )
    for item in report["holdings"]:
        marker = "ok      " if item["covered"] else "NEEDS   "
        print(
            f"  {marker}{item['thscode']} ({item['asset_type']}) "
            f"{item['table']}={item['rows']} [{item['status']}]"
        )

    if report["all_covered"] and not args.write_watchlist and not args.fetch:
        print("every holding has local bars")
        return 0

    watchlist_path = (
        Path(args.write_watchlist)
        if args.write_watchlist
        else config.root / "configs" / "watchlist.holdings.local.yaml"
    )
    watchlist_path.parent.mkdir(parents=True, exist_ok=True)
    watchlist_path.write_text(
        render_watchlist(report, only_missing=not args.all), encoding="utf-8"
    )
    print(f"watchlist: {watchlist_path}")

    if not args.fetch:
        return 0
    return _run_fetch(config.root, watchlist_path, target, start)


if __name__ == "__main__":
    raise SystemExit(main())
