#!/usr/bin/env python3
"""Expand the industry-index coverage in ``index_daily_bars`` (batch 45).

Pipeline (fail-closed at every step):

1. Trading-calendar guard — refuses to run for a non-trading day (a holiday
   run would let upstream snapshot fallback fabricate placeholder bars).
2. Fetch the standard index catalog (``index catalog --tag industry``) and
   parse it fail-closed: envelope ``ok`` must be true, ``meta.count`` must
   match the item list, every thscode must resolve to a sector index, no
   duplicates, non-empty.
3. Write a derived watchlist file under ``data/screening/`` (never
   ``configs/watchlist.yaml`` — that path is protected).  Content drift vs an
   existing file is blocked unless ``--allow-recatalog`` is passed.
4. Delegate the actual history/snapshot fetching to ``tools/fetch_hithink.py``
   with the derived watchlist, limit-pool fetches disabled and
   ``--symbol-source sector_catalog`` so the ``symbols`` table does not claim
   catalog indices came from the trading watchlist.

Idempotent: rerunning for the same date re-upserts the same bars.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.symbols import normalize_thscode

CatalogRunner = Callable[..., dict[str, Any]]
FetchRunner = Callable[[list[str]], int]


class CatalogBlockedError(RuntimeError):
    """Raised when the catalog step cannot produce a trustworthy code list."""


def _iso_date(value: str):
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid ISO date: {value}") from exc


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--date", required=True, type=_iso_date, help="target trading date, YYYY-MM-DD"
    )
    parser.add_argument("--tag", default="industry")
    parser.add_argument(
        "--start-date",
        default="2022-01-04",
        type=_iso_date,
        help="history backfill start (matches the existing index coverage floor)",
    )
    parser.add_argument(
        "--output-dir",
        default="data/screening",
        help="directory for the derived watchlist file",
    )
    parser.add_argument(
        "--symbol-source",
        default="sector_catalog",
        help="source label recorded in the symbols table for the catalog indices",
    )
    parser.add_argument(
        "--allow-recatalog",
        action="store_true",
        help="overwrite a diverging derived watchlist (catalog composition changed)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="stop after writing the derived watchlist; no market data calls",
    )
    return parser.parse_args(argv)


def parse_catalog_thscodes(payload: dict[str, Any], *, tag: str) -> tuple[str, ...]:
    """Fail-closed catalog parse: envelope, count, suffix, duplicates."""

    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise CatalogBlockedError(
            f"index catalog ({tag}): envelope not ok — refusing to guess the code list"
        )
    data = payload.get("data")
    items = data.get("item") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise CatalogBlockedError(f"index catalog ({tag}): missing data.item list")
    if not items:
        raise CatalogBlockedError(f"index catalog ({tag}): empty item list")
    meta = payload.get("meta")
    declared = meta.get("count") if isinstance(meta, dict) else None
    if declared != len(items):
        raise CatalogBlockedError(
            f"index catalog ({tag}): count mismatch — meta.count={declared!r} "
            f"vs {len(items)} item(s)"
        )
    codes: list[str] = []
    for item in items:
        raw = item.get("thscode") if isinstance(item, dict) else None
        if not isinstance(raw, str) or not raw.strip():
            raise CatalogBlockedError(f"index catalog ({tag}): item without thscode")
        try:
            symbol = normalize_thscode(raw)
        except ValueError as exc:
            raise CatalogBlockedError(
                f"index catalog ({tag}): invalid thscode {raw!r}: {exc}"
            ) from exc
        if symbol.asset_type != "sector_index":
            raise CatalogBlockedError(
                f"index catalog ({tag}): {symbol.thscode} resolves to "
                f"{symbol.asset_type}, expected sector_index"
            )
        if symbol.thscode in codes:
            raise CatalogBlockedError(
                f"index catalog ({tag}): duplicate thscode {symbol.thscode}"
            )
        codes.append(symbol.thscode)
    return tuple(sorted(codes))


def render_watchlist_yaml(thscodes: tuple[str, ...]) -> str:
    """Deterministic single-group watchlist YAML (sector_indices)."""

    lines = ["sector_indices:"]
    lines.extend(f"  - {code}" for code in thscodes)
    return "\n".join(lines) + "\n"


def write_watchlist(
    path: Path,
    thscodes: tuple[str, ...],
    *,
    allow_recatalog: bool = False,
) -> str:
    """Write the derived watchlist; drift is blocked unless explicitly allowed."""

    content = render_watchlist_yaml(thscodes).encode("utf-8")
    existed = path.is_file()
    if existed:
        if path.read_bytes() == content:
            return "unchanged"
        if not allow_recatalog:
            raise CatalogBlockedError(
                f"derived watchlist drift: {path} differs from the current "
                "catalog — pass --allow-recatalog to overwrite deliberately"
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return "overwritten" if existed else "written"


def main(
    argv: list[str] | None = None,
    *,
    catalog_runner: CatalogRunner | None = None,
    fetch_runner: FetchRunner | None = None,
    _skip_calendar_guard: bool = False,
) -> tuple[int, dict[str, Any]]:
    args = parse_args(argv)
    root = Path.cwd().resolve()

    if not _skip_calendar_guard:
        from tools.fetch_hithink import _guard_target_date

        guard_error, non_trading_day = _guard_target_date(
            args.date, allow_non_trading_day=False
        )
        if guard_error is not None:
            refusal: dict[str, Any] = {"errors": [guard_error]}
            if non_trading_day:
                refusal["non_trading_day"] = True
            print(json.dumps(refusal, ensure_ascii=False, indent=2))
            return 1, refusal

    runner: CatalogRunner = catalog_runner or _default_catalog_runner
    payload = runner(command=("index", "catalog", "--tag", args.tag))
    thscodes = parse_catalog_thscodes(payload, tag=args.tag)

    watchlist = root / args.output_dir / f"sector-index-watchlist-{args.tag}.yaml"
    status = write_watchlist(watchlist, thscodes, allow_recatalog=args.allow_recatalog)

    summary: dict[str, Any] = {
        "tag": args.tag,
        "indices": len(thscodes),
        "watchlist": str(watchlist),
        "watchlist_status": status,
        "date": args.date.isoformat(),
        "start_date": args.start_date.isoformat(),
        "dry_run": args.dry_run,
    }
    if args.dry_run:
        print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
        return 0, summary

    fetch_argv = [
        str(root / "tools" / "fetch_hithink.py"),
        "--date",
        args.date.isoformat(),
        "--start-date",
        args.start_date.isoformat(),
        "--watchlist",
        str(watchlist),
        "--symbol-source",
        args.symbol_source,
        "--no-limit-up-pool",
        "--no-limit-down-pool",
    ]
    fetch = fetch_runner or _default_fetch_runner
    exit_code = fetch(fetch_argv)
    summary["fetch_exit_code"] = exit_code
    summary["fetch_argv"] = fetch_argv[1:]
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return exit_code, summary


def _default_catalog_runner(*, command: tuple[str, ...]) -> dict[str, Any]:
    from panfeng.screening.hithink_cli import run_hithink_json

    return run_hithink_json(*command)


def _default_fetch_runner(argv: list[str]) -> int:
    completed = subprocess.run(
        [sys.executable, *argv],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.stdout:
        print(completed.stdout, end="" if completed.stdout.endswith("\n") else "\n")
    if completed.returncode != 0 and completed.stderr:
        print(completed.stderr, file=sys.stderr)
    return completed.returncode


if __name__ == "__main__":
    code, _summary = main()
    raise SystemExit(code)
