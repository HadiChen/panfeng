#!/usr/bin/env python3
"""Open-before-market cancel/amend of the previous close's limit orders (P3).

Plan v2 §3.5: a cancel/amend is an explicit event, written BEFORE the market
opens -- the only unambiguous window without minute bars -- and addressed to a
plan by ``(symbol, intent)`` as seen in the frozen previous-close report.
This CLI is the entry point that writes the instruction file the evening
round consumes:

    python -m tools.paper_amend list                 # what can be amended today
    python -m tools.paper_amend cancel --symbol 600018.SH --intent open \\
        --reason news_risk --note "盘前利空"
    python -m tools.paper_amend amend --symbol 600018.SH --intent open \\
        --price 5.90 --reason widen

Rules baked in (fail-closed):
  * the target date must be a trading day and "now" must be before 09:30
    market time of that date -- after the open the order may already have
    traded, and this round does not model cancel-or-fill races (P4);
  * a buy limit can only be amended downwards, a sell limit upwards, and the
    new price must stay tick-aligned inside the plan's entry band;
  * the instruction file is written once -- an existing file must be removed
    by hand before rewriting, so nothing is silently overwritten.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.data.trading_calendar import is_trading_day  # noqa: E402
from panfeng.reports.decision_bundle import expand_report_sections  # noqa: E402

BEIJING = ZoneInfo("Asia/Shanghai")
MARKET_OPEN = time(9, 30)
AMEND_TICK = Decimal("0.01")
_BUY_ACTIONS = {"open", "add"}
_SELL_ACTIONS = {"reduce", "exit", "profit_reduce", "position_stop_reduce"}


def _base_report(payload: dict) -> dict:
    inner = payload.get("payload")
    return inner if isinstance(inner, dict) else payload


def _previous_report(reports_root: Path, day: date) -> tuple[Path, dict] | None:
    """The previous trade day's close report (the orders amendable today)."""

    close_dirs = sorted(
        path
        for path in reports_root.glob("*-close-*/report.json")
        if (_day := _dir_date(path)) is not None and _day < day
    )
    if not close_dirs:
        return None
    path = close_dirs[-1]
    return path, expand_report_sections(json.loads(path.read_text(encoding="utf-8")))


def _dir_date(path: Path) -> date | None:
    raw = "-".join(path.parent.name.split("-", 3)[:3])
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _limit_plans(report: dict) -> list[dict]:
    """The report's plans that would go out as an order today.

    Only executable trade legs matter for amendments: a no_action or blocked
    plan never becomes an order, so there is nothing to cancel or amend.
    """

    rows: list[dict] = []
    for item in _base_report(report).get("execution_plans") or []:
        if not isinstance(item, dict):
            continue
        plan = item.get("plan") or {}
        if not plan.get("executable") or plan.get("action_type") == "no_action":
            continue
        rows.append(
            {
                "symbol": str(item.get("symbol")),
                "intent": str(plan.get("action_type")),
                "order_style": plan.get("order_style"),
                "order_price": plan.get("order_price"),
                "order_validity": plan.get("order_validity"),
                "entry_band": plan.get("entry_band"),
                "pressure": plan.get("pressure"),
                "quantity": plan.get("quantity"),
                "trigger_price": plan.get("trigger_price"),
                "executable": bool(plan.get("executable")),
            }
        )
    return rows


def _target_plan(report: dict, symbol: str, intent: str) -> dict | None:
    for row in _limit_plans(report):
        if row["symbol"] == symbol and row["intent"] == intent:
            return row
    return None


def _amendable(row: dict) -> bool:
    return row.get("order_style") == "limit" and row.get("order_price") is not None


def _guard_window(day: date) -> None:
    if not is_trading_day(day):
        raise SystemExit(f"{day.isoformat()} is not a trading day; nothing to amend")
    now = datetime.now(BEIJING)
    cutoff = datetime.combine(day, MARKET_OPEN, tzinfo=BEIJING)
    if now >= cutoff:
        raise SystemExit(
            f"now {now.isoformat(timespec='seconds')} is at/after market open "
            f"({cutoff.isoformat(timespec='seconds')}); the pre-open window has "
            "closed -- an open order cannot be cancelled without minute bars (P4)"
        )


def _write_instruction(root: Path, day: date, record: dict) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / "data" / "paper" / "amendments" / f"{day.isoformat()}.json"
    if path.is_file():
        raise SystemExit(
            f"{path} already exists; edit or remove it by hand -- "
            "this CLI never silently overwrites an instruction file"
        )
    payload = {
        "trade_date": day.isoformat(),
        "created_at": datetime.now(BEIJING).isoformat(timespec="seconds"),
        "amendments": [record],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def _parse_price(raw: str) -> Decimal:
    try:
        price = Decimal(raw)
    except InvalidOperation as error:
        raise SystemExit(f"--price {raw!r} is not a number") from error
    if price <= 0:
        raise SystemExit("--price must be positive")
    if price != price.quantize(AMEND_TICK):
        raise SystemExit("--price must be tick-aligned (0.01)")
    return price


def _check_amend_price(row: dict, price: Decimal, side: str) -> None:
    if not _amendable(row):
        raise SystemExit(
            f"{row['symbol']} {row['intent']} is not a limit leg "
            f"(style={row.get('order_style')}); nothing to amend"
        )
    old = Decimal(str(row["order_price"]))
    if side == "buy" and price > old:
        raise SystemExit(
            f"a buy limit can only be amended downwards (old {old}, got {price})"
        )
    if side == "sell" and price < old:
        raise SystemExit(
            f"a sell limit can only be amended upwards (old {old}, got {price})"
        )
    band = row.get("entry_band")
    if isinstance(band, (list, tuple)) and len(band) == 2:
        low, high = Decimal(str(band[0])), Decimal(str(band[1]))
        if price < low or price > high:
            raise SystemExit(f"--price {price} leaves the entry band [{low}, {high}]")


def _side_of(intent: str) -> str:
    if intent in _BUY_ACTIONS:
        return "buy"
    if intent in _SELL_ACTIONS:
        return "sell"
    raise SystemExit(f"intent {intent!r} is not a trade leg this CLI can address")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["list", "cancel", "amend"])
    parser.add_argument(
        "--date",
        default=None,
        help="trade date the orders execute on (default: today, Beijing)",
    )
    parser.add_argument("--root", default=None)
    parser.add_argument("--symbol")
    parser.add_argument("--intent", default="open")
    parser.add_argument("--price", help="new limit price (amend only)")
    parser.add_argument("--reason", default="manual", help="free-form reason code")
    parser.add_argument("--note", default=None)
    args = parser.parse_args(argv)

    root = (
        Path(args.root).expanduser().resolve()
        if args.root
        else Path(__file__).resolve().parents[1]
    )
    day = date.fromisoformat(args.date) if args.date else datetime.now(BEIJING).date()
    reports_root = root / "data" / "reports" / "v2"

    if args.command == "list":
        found = _previous_report(reports_root, day)
        if found is None:
            print(f"no previous close report before {day.isoformat()}")
            return 1
        path, report = found
        print(f"# amendable plans from {path.parent.name}")
        for row in _limit_plans(report):
            flag = "AMENDABLE" if _amendable(row) else "not-a-limit-leg"
            print(
                f"  {row['symbol']:<12} {row['intent']:<8} {flag:<14} "
                f"style={row.get('order_style')} price={row.get('order_price')} "
                f"qty={row.get('quantity')}"
            )
        return 0

    if not args.symbol:
        raise SystemExit(f"{args.command} needs --symbol")
    _guard_window(day)
    found = _previous_report(reports_root, day)
    if found is None:
        raise SystemExit(f"no previous close report before {day.isoformat()}")
    _path, report = found
    row = _target_plan(report, args.symbol, args.intent) or {}
    if not row:
        raise SystemExit(
            f"{args.symbol} {args.intent} is not a plan in the previous close "
            f"report ({_path.parent.name})"
        )

    record: dict = {
        "symbol": args.symbol,
        "intent": args.intent,
        "action": args.command,
        "reason_code": args.reason,
    }
    if args.note:
        record["note"] = args.note

    if args.command == "cancel":
        if not _amendable(row) and row.get("order_style") is not None:
            raise SystemExit(
                f"{args.symbol} {args.intent} is not a limit leg "
                f"(style={row.get('order_style')}); nothing to cancel"
            )
    else:  # amend
        if not args.price:
            raise SystemExit("amend needs --price")
        price = _parse_price(args.price)
        _check_amend_price(row, price, _side_of(args.intent))
        record["new_order_price"] = float(price)

    path = _write_instruction(root, day, record)
    print(f"WROTE: {path}")
    print(json.dumps(record, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
