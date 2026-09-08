#!/usr/bin/env python3
"""Run Panfeng Phase-5 research backtests from DuckDB."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import date
import fcntl
import sys
from pathlib import Path
from typing import Iterator

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.backtesting.engine import (
    BACKTEST_STRATEGIES,
    BacktestConfig,
    BacktestError,
    dump_report_json,
    parse_symbol_limit_pcts,
    render_run_markdown,
    run_backtest,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="DuckDB path")
    parser.add_argument(
        "--strategy", required=True, choices=sorted(BACKTEST_STRATEGIES)
    )
    parser.add_argument("--start", required=True, type=_iso_date)
    parser.add_argument("--end", required=True, type=_iso_date)
    parser.add_argument("--symbols", default="", help="comma-separated stock symbols")
    parser.add_argument(
        "--watchlist-groups", default="", help="comma-separated watchlist stock groups"
    )
    parser.add_argument(
        "--allowed-market-regimes",
        default="trend,range",
        help="comma-separated market regimes allowed for observations and entries",
    )
    parser.add_argument("--watchlist", default=None, help="watchlist YAML path")
    parser.add_argument("--cash", type=float, default=100_000.0)
    parser.add_argument("--commission-rate", type=float, default=None)
    parser.add_argument("--minimum-commission", type=float, default=None)
    parser.add_argument("--stamp-tax-rate", type=float, default=None)
    parser.add_argument("--slippage-perc", type=float, default=0.0)
    parser.add_argument("--limit-pct", type=float, default=None)
    parser.add_argument(
        "--symbol-limit-pcts", default=None, help="SYMBOL=pct,SYMBOL=pct"
    )
    parser.add_argument("--position-cash-pct", type=float, default=0.2)
    parser.add_argument("--max-positions", type=int, default=3)
    parser.add_argument("--warmup-bars", type=int, default=60)
    parser.add_argument("--source", default="hithink")
    parser.add_argument("--adjust", default="forward")
    parser.add_argument("--split-date", type=_iso_date, default=None)
    parser.add_argument("--walk-forward-train-days", type=int, default=None)
    parser.add_argument("--walk-forward-test-days", type=int, default=None)
    parser.add_argument("--sensitivity", action="store_true")
    parser.add_argument("--output-json", default=None)
    parser.add_argument("--output-markdown", default=None)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        config = BacktestConfig(
            strategy=args.strategy,
            start=args.start,
            end=args.end,
            cash=args.cash,
            source=args.source,
            adjust=args.adjust,
            symbols=_csv(args.symbols),
            watchlist_groups=_csv(args.watchlist_groups),
            allowed_market_regimes=_csv(args.allowed_market_regimes),
            watchlist_path=Path(args.watchlist) if args.watchlist else None,
            commission_rate=args.commission_rate
            if args.commission_rate is not None
            else 0.0003,
            minimum_commission=args.minimum_commission
            if args.minimum_commission is not None
            else 5.0,
            stamp_tax_rate=args.stamp_tax_rate
            if args.stamp_tax_rate is not None
            else 0.001,
            slippage_perc=args.slippage_perc,
            limit_pct=args.limit_pct if args.limit_pct is not None else 0.10,
            symbol_limit_pcts=parse_symbol_limit_pcts(args.symbol_limit_pcts),
            position_cash_pct=args.position_cash_pct,
            max_positions=args.max_positions,
            warmup_bars=args.warmup_bars,
            split_date=args.split_date,
            walk_forward_train_days=args.walk_forward_train_days,
            walk_forward_test_days=args.walk_forward_test_days,
            sensitivity=args.sensitivity,
        )
        with _database_lock(args.db):
            report = run_backtest(config, db_path=args.db)
        json_text = dump_report_json(report)
        markdown_text = render_run_markdown(report)
        if args.output_json:
            output_json = Path(args.output_json)
            output_json.parent.mkdir(parents=True, exist_ok=True)
            output_json.write_text(json_text, encoding="utf-8")
        if args.output_markdown:
            output_markdown = Path(args.output_markdown)
            output_markdown.parent.mkdir(parents=True, exist_ok=True)
            output_markdown.write_text(markdown_text, encoding="utf-8")
        print(json_text)
        return 0
    except (BacktestError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _csv(raw: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in raw.split(",") if item.strip())


@contextmanager
def _database_lock(db_path: str | Path) -> Iterator[None]:
    """Serialize CLI backtests that target the same DuckDB file."""

    database = Path(db_path).expanduser().resolve(strict=False)
    database.parent.mkdir(parents=True, exist_ok=True)
    lock_path = database.with_name(f".{database.name}.backtest.lock")
    with lock_path.open("a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _iso_date(raw: str) -> date:
    try:
        parsed = date.fromisoformat(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid ISO date: {raw}") from exc
    if parsed.isoformat() != raw:
        raise argparse.ArgumentTypeError(f"invalid ISO date: {raw}")
    return parsed


if __name__ == "__main__":
    raise SystemExit(main())
