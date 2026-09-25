"""Close the paper-trading loop: turn a decision into fills the ledger absorbs.

The decision chain proposes; it never executes.  In live use a human places the
order and exports a broker statement, which `tools/import_account.py` reads back.
In paper trading nobody places that order, so without this step the account stays
empty forever and every subsequent decision is made against an empty book — the
simulation accumulates nothing.

Fill price is the **next session's open**, not the decision-day close.  The
decision exists only after the close, so filling at that close quietly assumes
you could transact at a price that was knowable only once trading had ended.

Fees follow the 同花顺 model the project reconciles against: commission
`max(5.00, turnover x rate)`, stamp duty `0.05%` on stock sales only, transfer
fee `0.001%` on Shanghai stocks only.  ETFs are exempt from stamp duty.
"""

from __future__ import annotations

import sys
from pathlib import Path

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Mapping

BUY_ACTIONS = frozenset({"open", "add"})
SELL_ACTIONS = frozenset({"reduce", "exit"})
TRADABLE_ACTIONS = BUY_ACTIONS | SELL_ACTIONS
LOT_SIZE = 100

DEFAULT_COMMISSION_RATE = Decimal("0.00025")
MIN_COMMISSION = Decimal("5.00")
STAMP_DUTY_RATE = Decimal("0.0005")
TRANSFER_FEE_RATE = Decimal("0.00001")
SHANGHAI_SUFFIX = ".SH"


@dataclass(frozen=True)
class Fill:
    symbol: str
    side: str
    quantity: int
    price: Decimal
    executed_at: str
    role: str
    strategy_id: str
    holding_horizon: str
    fee: Decimal
    candidate_id: str | None = None


def estimate_fee(
    *,
    symbol: str,
    side: str,
    quantity: int,
    price: Decimal,
    commission_rate: Decimal = DEFAULT_COMMISSION_RATE,
    min_commission: Decimal = MIN_COMMISSION,
) -> Decimal:
    """同花顺 fee model: commission + stamp duty (stock sells) + transfer (SH)."""

    turnover = Decimal(quantity) * price
    commission = max(min_commission, turnover * commission_rate)
    fee = commission
    if side == "sell" and not symbol.startswith("1"):
        # Stamp duty applies to stock sales; ETFs (15xxxx / 51xxxx / 58xxxx) are exempt.
        fee += turnover * STAMP_DUTY_RATE
    if symbol.endswith(SHANGHAI_SUFFIX):
        fee += turnover * TRANSFER_FEE_RATE
    return fee.quantize(Decimal("0.01"))


def _budgeted_quantity(report: Mapping[str, Any], symbol: str) -> int:
    constraints = report.get("account_constraints")
    if not isinstance(constraints, Mapping):
        return 0
    decisions = constraints.get("budget_decisions")
    if not isinstance(decisions, list):
        return 0
    for decision in decisions:
        if not isinstance(decision, Mapping) or decision.get("symbol") != symbol:
            continue
        quantity = decision.get("proposed_quantity")
        if isinstance(quantity, bool) or not isinstance(quantity, int):
            return 0
        return max(0, quantity)
    return 0


def _money(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _transaction_id(entry: Mapping[str, Any]) -> str:
    """Deterministic id from the fill content, so the ledger can be replayed."""

    import hashlib
    import json

    payload = {
        "symbol": entry["symbol"],
        "side": entry["side"],
        "quantity": entry["quantity"],
        "price": entry["price"],
        "executed_at": entry["executed_at"],
        "fee": entry["fee"],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return f"paper-{digest[:24]}"


def _fill_to_transaction(fill: Fill) -> dict[str, Any]:
    entry = {
        "symbol": fill.symbol,
        "side": fill.side,
        "quantity": fill.quantity,
        "price": _money(fill.price),
        "executed_at": fill.executed_at,
        "role": fill.role,
        "strategy_id": fill.strategy_id,
        "reconciliation_source": "paper_simulation",
        "holding_horizon": fill.holding_horizon,
        "source_action_id": fill.candidate_id,
        "fee": _money(fill.fee),
    }
    entry["transaction_id"] = _transaction_id(entry)
    return entry


def append_fills(
    ledger: Mapping[str, Any],
    fills: tuple[Fill, ...],
    *,
    fill_date: str,
) -> dict[str, Any]:
    """Return a new ledger with the fills appended. The input is not mutated."""

    transactions = [
        dict(item)
        for item in ledger.get("transactions", [])
        if isinstance(item, Mapping)
    ]
    for fill in fills:
        transactions.append(_fill_to_transaction(fill))
    updated = {key: value for key, value in ledger.items()}
    updated["transactions"] = transactions
    return updated


def mark_to_market(
    ledger: Mapping[str, Any],
    *,
    prices: Mapping[str, Decimal],
    as_of: str,
) -> dict[str, Any]:
    """Recompute cash and equity from the whole transaction history.

    Equity has to track prices: `risk_budget` and the caps are percentages, so a
    book that never marks to market quietly drifts away from the risk it claims
    to be taking.
    """

    starting_cash = Decimal(str(ledger.get("account", {}).get("starting_cash", "0")))
    cash = starting_cash
    positions: dict[str, int] = {}
    for item in ledger.get("transactions", []):
        if not isinstance(item, Mapping):
            continue
        quantity = int(item.get("quantity") or 0)
        price = Decimal(str(item.get("price") or "0"))
        fee = Decimal(str(item.get("fee") or "0"))
        symbol = str(item.get("symbol"))
        if item.get("side") == "buy":
            cash -= quantity * price + fee
            positions[symbol] = positions.get(symbol, 0) + quantity
        elif item.get("side") == "sell":
            cash += quantity * price - fee
            positions[symbol] = positions.get(symbol, 0) - quantity

    market_value = sum(
        (Decimal(quantity) * Decimal(str(prices.get(symbol, "0"))))
        for symbol, quantity in positions.items()
        if quantity
    )

    account = {key: value for key, value in dict(ledger.get("account", {})).items()}
    account["cash_available"] = _money(cash)
    account["total_equity"] = _money(cash + market_value)
    account["snapshot_at"] = f"{as_of}T15:00:00+08:00"
    updated = {key: value for key, value in ledger.items()}
    updated["account"] = account
    return updated


def _load_session_prices(
    store: Any, symbols: list[str], trade_date: str
) -> tuple[dict[str, Decimal], dict[str, Decimal]]:
    """Return (open, close) for the fill session, looking in the right tables.

    Stocks live in `daily_bars`; indices and ETFs live in their own tables, so a
    stock-only lookup would silently report "no price" for them.
    """

    opens: dict[str, Decimal] = {}
    closes: dict[str, Decimal] = {}
    tables = ("daily_bars", "index_daily_bars", "fund_daily_bars")
    for symbol in symbols:
        for table in tables:
            try:
                row = store.connection.execute(
                    f"SELECT open, close FROM {table} WHERE thscode=? AND trade_date=?",
                    [symbol, trade_date],
                ).fetchone()
            except Exception:  # table shape differs; try the next one
                continue
            if row is not None and row[0] is not None:
                opens[symbol] = Decimal(str(row[0]))
                closes[symbol] = Decimal(str(row[1] if row[1] is not None else row[0]))
                break
    return opens, closes


def main(argv: list[str] | None = None) -> int:
    """Fill a day's decision into the paper ledger and import it."""

    import argparse
    import json

    from panfeng.config import load_config
    from panfeng.storage.duckdb_store import DuckDBStore

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decision-report", required=True, type=Path)
    parser.add_argument("--fill-date", required=True, help="session the fills land on")
    parser.add_argument(
        "--ledger",
        default="data/account/paper-ledger.json",
        help="accumulated paper ledger (never committed)",
    )
    parser.add_argument("--root", default=None)
    parser.add_argument(
        "--apply", action="store_true", help="write the ledger and import"
    )
    args = parser.parse_args(argv)

    config = load_config(args.root)
    root = Path(config.root).resolve()
    ledger_path = Path(args.ledger)
    if not ledger_path.is_absolute():
        ledger_path = root / ledger_path

    report = json.loads(Path(args.decision_report).read_text(encoding="utf-8"))
    symbols = [
        str(row.get("symbol"))
        for row in (report.get("rows") or [])
        if isinstance(row, Mapping) and row.get("symbol")
    ]

    if ledger_path.is_file():
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    else:
        seed = root / "data" / "account" / "paper-account-snapshot.json"
        ledger = (
            json.loads(seed.read_text(encoding="utf-8"))
            if seed.is_file()
            else {
                "account": {
                    "account_id": "paper-account-001",
                    "starting_cash": "100000",
                    "cash_available": "100000",
                    "cash_reserved": "0",
                    "total_equity": "100000",
                    "risk_budget": "2000",
                    "used_risk_budget": "0",
                    "snapshot_at": f"{args.fill_date}T15:00:00+08:00",
                    "version": 1,
                    "reconciliation_status": "reconciled",
                },
                "transactions": [],
            }
        )

    database = config.storage.database
    if not database.is_absolute():
        database = root / database
    with DuckDBStore(database) as store:
        opens, closes = _load_session_prices(store, symbols, args.fill_date)
        # The ledger rejects an overwrite at the same version, so each round of
        # fills has to advance it. Without this the import fails with
        # "account snapshot version conflict" the moment anything actually trades.
        version_row = store.connection.execute(
            "SELECT version FROM holding_accounts WHERE account_id=?",
            [str(ledger.get("account", {}).get("account_id", ""))],
        ).fetchone()
    current_version = int(version_row[0]) if version_row else 0

    fills = plan_fills(report, opening_prices=opens, fill_date=args.fill_date)

    ledger = mark_to_market(
        append_fills(ledger, fills, fill_date=args.fill_date),
        prices=closes,
        as_of=args.fill_date,
    )
    ledger["account"]["version"] = current_version + 1

    print(f"交易日 {args.fill_date}：成交 {len(fills)} 笔")
    for fill in fills:
        print(
            f"  {fill.symbol} {fill.side} {fill.quantity}股 @{_money(fill.price)}"
            f" 费{_money(fill.fee)}  ({fill.strategy_id})"
        )
    print(
        f"  现金 {ledger['account']['cash_available']}  权益 {ledger['account']['total_equity']}"
    )

    if not args.apply:
        print("（--apply 未指定，未写入账本）")
        return 0

    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_path.write_text(
        json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"  账本已写入 {ledger_path}")

    from tools.import_account import main as import_main

    return import_main(["--snapshot", str(ledger_path), "--root", str(root)])


def plan_fills(
    report: Mapping[str, Any],
    *,
    opening_prices: Mapping[str, Decimal],
    fill_date: str,
    executed_at: str | None = None,
    commission_rate: Decimal = DEFAULT_COMMISSION_RATE,
) -> tuple[Fill, ...]:
    """Derive fills from one v2 decision report.

    Raises when a tradable symbol has no next-open price: inventing a fill price
    would manufacture a return the simulation never actually earned.
    """

    if not isinstance(fill_date, str) or not fill_date.strip():
        raise ValueError("fill_date must be a non-empty string")

    rows = report.get("rows")
    if not isinstance(rows, list):
        return ()

    fills: list[Fill] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        symbol = row.get("symbol")
        if not isinstance(symbol, str) or not symbol or symbol in seen:
            continue
        action = row.get("action")
        if not isinstance(action, Mapping):
            continue
        action_type = action.get("action_type")
        if action_type not in TRADABLE_ACTIONS:
            continue
        if action.get("executable") is not True:
            continue

        quantity = _budgeted_quantity(report, symbol)
        if action_type in SELL_ACTIONS:
            sellable = action.get("sellable_quantity")
            if isinstance(sellable, int) and not isinstance(sellable, bool):
                quantity = min(quantity, max(0, sellable))
        quantity = (quantity // LOT_SIZE) * LOT_SIZE
        if quantity <= 0:
            continue

        price = opening_prices.get(symbol)
        if price is None:
            raise ValueError(f"missing next open price for {symbol} on {fill_date}")
        if not isinstance(price, Decimal):
            price = Decimal(str(price))
        if price <= 0:
            raise ValueError(f"next open price for {symbol} must be positive")

        side = "buy" if action_type in BUY_ACTIONS else "sell"
        seen.add(symbol)
        fills.append(
            Fill(
                symbol=symbol,
                side=side,
                quantity=quantity,
                price=price,
                executed_at=executed_at or f"{fill_date.strip()}T09:30:00+08:00",
                role=str(row.get("role") or "trading_position"),
                strategy_id=str(row.get("strategy_id") or "unassigned"),
                holding_horizon=str(row.get("holding_horizon") or "swing_position"),
                fee=estimate_fee(
                    symbol=symbol,
                    side=side,
                    quantity=quantity,
                    price=price,
                    commission_rate=commission_rate,
                ),
                candidate_id=(
                    str(action["candidate_id"])
                    if isinstance(action.get("candidate_id"), str)
                    else None
                ),
            )
        )
    return tuple(fills)


if __name__ == "__main__":
    raise SystemExit(main())
