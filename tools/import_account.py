#!/usr/bin/env python3
"""Import a desensitised real broker account snapshot into the local ledger.

This is the missing production entry point for the v2 portfolio layer.  It only
reads a local JSON snapshot and the local DuckDB trading calendar: it never
touches a broker, never places an order and never reaches the network.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot
from panfeng.portfolio.resolution import (
    calendar_coverage_warnings,
    trading_calendar_from_bars,
)
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease


def _confine(path: str | Path, *, root: Path, must_exist: bool) -> Path:
    candidate = Path(path)
    if any(part in {"..", "."} for part in candidate.parts):
        raise ValueError("path must be inside the project root")
    resolved = (
        candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
    )
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("path must be inside the project root") from exc
    if must_exist and not resolved.is_file():
        raise ValueError("account snapshot file does not exist")
    return resolved


def _load_payload(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("account snapshot must be a JSON object")
    return payload


def _as_date(value: object, field: str) -> date:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO 8601 timestamp")
    try:
        return datetime.fromisoformat(value).date()
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO 8601 timestamp") from exc


def _snapshot_window(payload: dict[str, Any]) -> tuple[date, date]:
    account = payload.get("account")
    if not isinstance(account, dict):
        raise ValueError("account snapshot account is missing")
    snapshot_date = _as_date(account.get("snapshot_at"), "account.snapshot_at")
    transactions = payload.get("transactions")
    executed_dates: list[date] = []
    if isinstance(transactions, list):
        for index, entry in enumerate(transactions):
            if not isinstance(entry, dict):
                continue
            raw = entry.get("executed_at")
            if isinstance(raw, str):
                executed_dates.append(
                    _as_date(raw, f"transactions[{index}].executed_at")
                )
    earliest = min(executed_dates) if executed_dates else snapshot_date
    return earliest, snapshot_date


def _money(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _summary(
    *,
    imported: Any,
    snapshot_path: str,
    digest: str,
    row_counts: dict[str, int],
    warnings: list[str],
) -> dict[str, Any]:
    account = imported.account
    portfolio = imported.portfolio
    total_fees = sum(
        (transaction.fee for transaction in portfolio.transactions), Decimal("0")
    )
    return {
        "schema_version": 1,
        "artifact_type": "account_snapshot_import",
        "research_only": True,
        "offline": True,
        "snapshot_path": snapshot_path,
        "account": {
            "account_id": account.account_id,
            "snapshot_at": account.snapshot_at.isoformat(),
            "version": account.version,
            "reconciliation_status": account.reconciliation_status,
            "starting_cash": _money(account.starting_cash),
            "cash_available": _money(account.cash_available),
            "cash_balance": _money(portfolio.cash_balance),
            "cash_reserved": _money(account.cash_reserved),
            "total_equity": _money(account.total_equity),
            "risk_budget": _money(account.risk_budget),
            "used_risk_budget": _money(account.used_risk_budget),
            "total_fees": _money(total_fees),
            "transaction_count": len(portfolio.transactions),
            "reconciliation_ok": portfolio.cash_balance == account.cash_available,
        },
        "positions": [
            {
                "symbol": position.symbol,
                "total_quantity": position.total_quantity,
                "sellable_quantity": position.sellable_quantity,
                "locked_quantity": position.locked_quantity,
                "core_quantity": position.core_quantity,
                "trading_quantity": position.trading_quantity,
                "cost_basis": _money(position.cost_basis),
                "lots": [
                    {
                        "lot_id": lot.lot_id,
                        "quantity": lot.quantity,
                        "role": lot.role,
                        "holding_horizon": lot.holding_horizon,
                        "strategy_id": lot.strategy_id,
                        "available_on": lot.available_on.isoformat()
                        if lot.available_on is not None
                        else None,
                    }
                    for lot in position.lots
                ],
            }
            for position in sorted(portfolio.positions, key=lambda item: item.symbol)
        ],
        "persistence": {
            "digest": digest,
            "row_counts": row_counts,
        },
        "warnings": warnings,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", default=None, help="project root (defaults to this checkout)"
    )
    parser.add_argument(
        "--db", default=None, help="DuckDB path; defaults to project config"
    )
    parser.add_argument(
        "--snapshot",
        required=True,
        help="path to the account snapshot JSON inside the project root",
    )
    parser.add_argument(
        "--output-json",
        default=None,
        help="optional path for the import summary JSON inside the project root",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    config = load_config(args.root)
    root = Path(config.root).resolve()
    database = Path(args.db).expanduser() if args.db else config.storage.database
    if not database.is_absolute():
        database = (root / database).resolve()

    try:
        snapshot_file = _confine(args.snapshot, root=root, must_exist=True)
        payload = _load_payload(snapshot_file)
        start, end = _snapshot_window(payload)

        with (
            writer_lease(database, owner="import_account"),
            DuckDBStore(database) as store,
        ):
            connection = store.connection
            calendar = trading_calendar_from_bars(connection, start=start, end=end)
            warnings = calendar_coverage_warnings(calendar, start=start, end=end)
            imported = import_account_snapshot(payload, calendar=calendar)
            repository = PortfolioRepository(store)
            repository.save(imported)
            stored = repository.load(imported.account.account_id, calendar=calendar)
            digest = repository.digest(imported.account.account_id)
            row_counts = repository.row_counts(imported.account.account_id)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    summary = _summary(
        imported=stored,
        snapshot_path=snapshot_file.relative_to(root).as_posix(),
        digest=digest,
        row_counts=row_counts,
        warnings=warnings,
    )

    if args.output_json:
        try:
            output = _confine(args.output_json, root=root, must_exist=False)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    account = summary["account"]
    print(f"imported account {account['account_id']} (version {account['version']})")
    print(f"  snapshot_at        : {account['snapshot_at']}")
    print(f"  reconciliation     : {account['reconciliation_status']}")
    print(
        f"  cash               : starting {account['starting_cash']} "
        f"- fees {account['total_fees']} = {account['cash_balance']} "
        f"(available {account['cash_available']})"
    )
    print(f"  transactions       : {account['transaction_count']}")
    for position in summary["positions"]:
        print(
            f"  {position['symbol']}: total {position['total_quantity']} "
            f"sellable {position['sellable_quantity']} "
            f"locked {position['locked_quantity']} "
            f"core {position['core_quantity']} "
            f"trading {position['trading_quantity']} "
            f"cost {position['cost_basis']}"
        )
    print(f"  digest             : {digest}")
    print(f"  rows               : {json.dumps(row_counts, sort_keys=True)}")
    for warning in warnings:
        print(f"  warning            : {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
