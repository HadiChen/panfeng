#!/usr/bin/env python3
"""Convert a pasted or exported broker statement into an account snapshot.

This is the data-prep entry point in front of ``tools/import_account.py``.  It
exists because "export 交割单 to Excel" is not an available step everywhere: the
macOS 同花顺 client ships no export code path at all, so the practical input is
whatever the user can actually obtain -- a copied table, an OCR of a screenshot,
or a CSV from a broker web portal.

The output is the JSON contract consumed by ``import_account_snapshot``.  It is
written next to the other account inputs and stays out of version control.

Never connects to a broker, never places an order, never reaches the network.

Exit codes:
  0  converted cleanly
  1  converted, but some rows were rejected or some securities lack a code
  2  hard failure (unreadable input, no table found, invalid arguments)
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.portfolio.account import _HOLDING_HORIZONS, _POSITION_ROLES
from panfeng.portfolio.statement import (
    StatementDefaults,
    build_account_payload,
    parse_statement,
)

_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030")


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
        raise ValueError(f"{resolved.name} does not exist")
    return resolved


def _read_statement_text(source: Path | None) -> str:
    if source is None:
        return sys.stdin.read()
    raw = source.read_bytes()
    for encoding in _ENCODINGS:
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError(
        "cannot decode the statement; re-save it as UTF-8 or GBK, or paste it via stdin"
    )


def _load_annotations(path: Path) -> dict[str, dict[str, str]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("annotations must be a JSON object")
    annotations: dict[str, dict[str, str]] = {}
    for key, value in payload.items():
        if not isinstance(key, str) or not isinstance(value, dict):
            raise ValueError("annotations must map a key to an object")
        entry: dict[str, str] = {}
        for field in ("role", "strategy_id", "holding_horizon"):
            raw = value.get(field)
            if raw is None:
                continue
            if not isinstance(raw, str):
                raise ValueError(f"annotation {field} must be a string")
            entry[field] = raw
        annotations[key] = entry
    return annotations


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", default=None, help="project root (defaults to this checkout)"
    )
    parser.add_argument(
        "--input",
        default=None,
        help="statement file (CSV/TSV/text inside the project root); reads stdin when omitted",
    )
    parser.add_argument("--account-id", required=True, help="desensitised account id")
    parser.add_argument(
        "--snapshot-at",
        required=True,
        help="snapshot timestamp, e.g. 2026-09-15T15:00:00+08:00",
    )
    parser.add_argument(
        "--cash-available", required=True, help="closing available cash at the snapshot"
    )
    parser.add_argument(
        "--starting-cash",
        default=None,
        help="opening cash; omit to derive it from the flow (see the warning)",
    )
    parser.add_argument("--cash-reserved", default="0")
    parser.add_argument("--total-equity", default=None)
    parser.add_argument("--risk-budget", default="0")
    parser.add_argument("--used-risk-budget", default="0")
    parser.add_argument("--version", type=int, default=1)
    parser.add_argument(
        "--strategy-id", required=True, help="default strategy for lots"
    )
    parser.add_argument(
        "--reconciliation-source",
        required=True,
        help="provenance string recorded on every transaction",
    )
    parser.add_argument(
        "--role",
        default="core",
        choices=sorted(_POSITION_ROLES),
        help="default position role when no annotation matches",
    )
    parser.add_argument(
        "--holding-horizon",
        default="swing_position",
        choices=sorted(_HOLDING_HORIZONS),
    )
    parser.add_argument(
        "--annotations",
        default=None,
        help="optional JSON file mapping 'symbol:<code>' or a transaction id to "
        "{role, strategy_id, holding_horizon}",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="output snapshot JSON inside the project root "
        "(defaults to data/account/account-snapshot-<snapshot date>.json)",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print the report without writing"
    )
    return parser.parse_args(argv)


def _report(
    *,
    result: Any,
    payload: dict[str, Any],
    defaults: StatementDefaults,
    starting_cash: str | None,
) -> int:
    account = payload["account"]
    transactions = result.transactions
    total_fees = sum((item.fee for item in transactions), Decimal("0"))
    buys = sum(
        (item.price * item.quantity for item in transactions if item.side == "buy"),
        Decimal("0"),
    )
    sells = sum(
        (item.price * item.quantity for item in transactions if item.side == "sell"),
        Decimal("0"),
    )

    print(f"statement rows accepted : {len(transactions)}")
    print(f"statement rows rejected : {len(result.rejected)}")
    detected = ", ".join(
        f"{role}=#{indices[0]}" for role, indices in sorted(result.columns.items())
    )
    print(f"columns detected        : {detected or 'none'}")

    if transactions:
        first = min(item.executed_at for item in transactions)
        last = max(item.executed_at for item in transactions)
        print(f"window                  : {first.isoformat()} -> {last.isoformat()}")
    print(f"gross buy / sell        : {buys} / {sells}")
    print(f"total fees              : {total_fees}")
    print()
    print(f"account_id              : {account['account_id']}")
    print(f"snapshot_at             : {account['snapshot_at']}")
    print(
        f"starting_cash           : {account['starting_cash']}"
        f"{'' if starting_cash is not None else '  (derived)'}"
    )
    print(f"cash_available          : {account['cash_available']}")
    print(f"reconciliation_status   : {account['reconciliation_status']}")

    if transactions:
        by_symbol: dict[str, list[int]] = {}
        for item in transactions:
            bucket = by_symbol.setdefault(item.symbol, [0, 0])
            bucket[0] += item.quantity if item.side == "buy" else -item.quantity
            bucket[1] += 1
        print()
        print("net position change per symbol:")
        for symbol in sorted(by_symbol):
            net, count = by_symbol[symbol]
            print(f"  {symbol:>12s} net {net:>8d} across {count} fill(s)")

    if result.rejected:
        print()
        print("rejected rows (NOT in the ledger):")
        for row in result.rejected:
            print(f"  row {row.row_number}: {row.reason}")
    if result.unresolved_names:
        print()
        print("securities named without a code:")
        for name in result.unresolved_names:
            print(f"  {name}")

    print()
    print("human annotation still required (the broker cannot supply these):")
    symbols = sorted({item.symbol for item in transactions})
    print(
        f"  role / strategy_id / holding_horizon default to "
        f"{defaults.role} / {defaults.strategy_id} / {defaults.holding_horizon}"
    )
    print("  override per symbol with --annotations, e.g.")
    print(
        '    {"symbol:600183.SH": {"role": "trading", "strategy_id": "sector_rotation",'
        ' "holding_horizon": "tactical_position"}}'
    )
    if symbols:
        print(f"  symbols in this statement: {', '.join(symbols)}")

    for warning in result.warnings:
        print(f"warning: {warning}")
    for warning in payload["warnings"]:
        print(f"warning: {warning}")

    return 1 if (result.rejected or result.unresolved_names) else 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = (
        Path(args.root).expanduser().resolve()
        if args.root
        else Path(__file__).resolve().parents[1]
    )

    try:
        defaults = StatementDefaults(
            strategy_id=args.strategy_id,
            reconciliation_source=args.reconciliation_source,
            role=args.role,
            holding_horizon=args.holding_horizon,
        )
        source = (
            _confine(args.input, root=root, must_exist=True) if args.input else None
        )
        annotations = (
            _load_annotations(_confine(args.annotations, root=root, must_exist=True))
            if args.annotations
            else {}
        )
        text = _read_statement_text(source)
        result = parse_statement(text, defaults=defaults, annotations=annotations)
        if not result.transactions and not result.rejected:
            raise ValueError("the statement contains no data rows")
        payload = build_account_payload(
            account_id=args.account_id,
            snapshot_at=args.snapshot_at,
            cash_available=args.cash_available,
            transactions=result.transactions,
            starting_cash=args.starting_cash,
            cash_reserved=args.cash_reserved,
            total_equity=args.total_equity,
            risk_budget=args.risk_budget,
            used_risk_budget=args.used_risk_budget,
            version=args.version,
        )
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    exit_code = _report(
        result=result,
        payload=payload,
        defaults=defaults,
        starting_cash=args.starting_cash,
    )

    if args.dry_run:
        print()
        print("dry run: nothing written")
        return exit_code

    try:
        if args.output:
            output = _confine(args.output, root=root, must_exist=False)
        else:
            snapshot_date = payload["account"]["snapshot_at"][:10]
            output = _confine(
                f"data/account/account-snapshot-{snapshot_date}.json",
                root=root,
                must_exist=False,
            )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    print()
    print(f"wrote {output.relative_to(root).as_posix()}")
    print(
        "next: python tools/import_account.py --snapshot "
        f"{output.relative_to(root).as_posix()}"
    )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
