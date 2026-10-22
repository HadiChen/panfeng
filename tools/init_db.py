#!/usr/bin/env python3
"""Initialize Panfeng's local DuckDB schema."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config, load_watchlist
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease
from panfeng.symbols import flatten_watchlist


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", default=None, help="project root (defaults to this checkout)"
    )
    parser.add_argument("--watchlist", default=None)
    args = parser.parse_args()
    config = load_config(args.root)
    config.storage.ensure()
    symbols = flatten_watchlist(load_watchlist(args.watchlist, config.root))
    with (
        writer_lease(config.storage.database, owner="init_db"),
        DuckDBStore(config.storage.database) as store,
    ):
        store.upsert_symbols(symbols)
        print(f"initialized {config.storage.database}")
        print(f"registered symbols: {len(symbols)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
