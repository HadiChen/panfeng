#!/usr/bin/env python
"""Read-only counterfactual replay of booked paper fills under v2 limit pricing.

Plan v2 section 4 (P2): the four legacy fills booked at 2026-12-17 / 12-21 are
kept untouched (the ledger is immutable; ``position_lots`` is derived).  This
tool answers the only question that remains about them: **if the same plan had
gone out as a v2 limit order, what would the order price be, would that day's
bar have touched it, and at what price would it have filled?**

Reads (never writes): the portfolio transactions, the frozen decision report
that produced each order, the strategy candidate's current price, and that
day's daily bar.  Recomputes the order price with the production formula
(``panfeng.reports.execution_plan._limit_order_terms``) instead of restating
it, so the report cannot drift from the code.

Caveat recorded in the report itself: these four were same-day intraday fills
(``close`` basis).  Under the v2 session layering they stay on the legacy
close basis; the replay is a counterfactual, not a claim that the batch would
have used limit matching.

Usage:
    python tools/paper_price_replay_report.py [--database PATH] [--account ID]
        [--out PATH]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.reports.execution_plan import _limit_order_terms  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "panfeng.duckdb"
REPORTS_ROOT = ROOT / "data" / "reports" / "v2"
OUT_ROOT = ROOT / "data" / "reports" / "analysis"
ACCOUNT_ID = "paper-account-001"


def _base_report(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    """Unwrap the payload envelope when the frozen report uses one."""

    inner = payload.get("payload")
    return inner if isinstance(inner, Mapping) else payload


def _load_order_report_index(reports_root: Path) -> dict[str, str]:
    """order_id -> report_id from the paper round artifacts."""

    index: dict[str, str] = {}
    for path in sorted(reports_root.glob("*-paper/paper_round.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for batch in payload.get("order_batches") or []:
            rid = batch.get("report_id")
            if not isinstance(rid, str):
                continue
            for order in batch.get("orders") or []:
                oid = order.get("order_id")
                if isinstance(oid, str):
                    index.setdefault(oid, rid)
    return index


def _bar_for(connection: Any, thscode: str, day: date) -> tuple[Decimal, ...] | None:
    row = connection.execute(
        """SELECT open, high, low, close FROM daily_bars
           WHERE thscode = ? AND trade_date = ?
             AND open > 0 AND high > 0 AND low > 0 AND close > 0
           ORDER BY ingested_at DESC LIMIT 1""",
        [thscode, day],
    ).fetchone()
    if row is None:
        return None
    return tuple(Decimal(str(value)) for value in row)


def _touch_buy(
    order_price: Decimal, bar_open: Decimal, bar_low: Decimal
) -> tuple[str, Decimal | None]:
    """v2 touch rule for a buy limit (plan v2 §3.2)."""

    if bar_open <= order_price:
        return "gap_open", bar_open
    if bar_low <= order_price:
        return "touched", order_price
    return "not_touched", None


def replay_one(
    *,
    report: Mapping[str, Any],
    symbol: str,
    bar: tuple[Decimal, ...],
) -> dict[str, Any]:
    """Counterfactual terms for one symbol's plan from its frozen report."""

    payload = _base_report(report)
    plan_entry = None
    for item in payload.get("execution_plans") or []:
        if isinstance(item, Mapping) and item.get("symbol") == symbol:
            plan_entry = item
            break
    if plan_entry is None:
        return {"status": "plan_missing"}
    plan = plan_entry.get("plan") or {}
    action = plan.get("action_type")
    if action not in {"open", "add"}:
        return {"status": "not_a_buy", "action_type": action}

    current_price = plan.get("current_price")
    if current_price is None:
        for candidate in payload.get("strategy_candidates") or []:
            if isinstance(candidate, Mapping) and candidate.get("code") == symbol:
                current_price = candidate.get("current_price")
                break

    band = plan.get("entry_band")
    entry_band = (
        (float(band[0]), float(band[1]))
        if isinstance(band, Sequence) and len(band) == 2
        else None
    )
    current: float | None = None
    if current_price is not None:
        current = float(current_price)
    pressure_value = plan.get("pressure")
    pressure: float | None = None
    if pressure_value is not None:
        pressure = float(pressure_value)
    order_price, order_style = _limit_order_terms(
        str(action),
        plan.get("action_source"),
        current,
        entry_band,
        pressure,
    )
    if order_style != "limit" or order_price is None:
        return {
            "status": "no_limit_price",
            "order_style": order_style,
            "order_price": order_price,
        }
    limit = Decimal(str(order_price)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    bar_open, _high, bar_low, _close = bar
    kind, fill_price = _touch_buy(limit, bar_open, bar_low)
    return {
        "status": "ok",
        "order_price": limit,
        "touch": kind,
        "fill_price": fill_price,
        "bar": bar,
    }


def build_report(
    connection: Any,
    *,
    account_id: str,
    reports_root: Path,
) -> list[dict[str, Any]]:
    """Replay every booked buy of ``account_id``; rows ready for markdown."""

    order_report = _load_order_report_index(reports_root)
    rows = connection.execute(
        """SELECT symbol, side, executed_at, price, quantity, source_action_id
           FROM portfolio_transactions
           WHERE account_id = ? AND side = 'buy'
           ORDER BY executed_at""",
        [account_id],
    ).fetchall()
    report_cache: dict[str, Mapping[str, Any]] = {}
    replay_rows: list[dict[str, Any]] = []
    for symbol, _side, executed_at, price, quantity, source_action_id in rows:
        executed: datetime = executed_at
        day = executed.date()
        row: dict[str, Any] = {
            "symbol": symbol,
            "day": day.isoformat(),
            "booked_price": Decimal(str(price)),
            "quantity": quantity,
            "order_id": source_action_id,
        }
        report_id = order_report.get(str(source_action_id))
        if report_id is None:
            row["status"] = "report_unknown"
            replay_rows.append(row)
            continue
        if report_id not in report_cache:
            path = reports_root / report_id / "report.json"
            report_cache[report_id] = (
                json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            )
        report = report_cache[report_id]
        if not report:
            row["status"] = "report_missing"
            row["report_id"] = report_id
            replay_rows.append(row)
            continue
        bar = _bar_for(connection, symbol, day)
        if bar is None:
            row["status"] = "bar_missing"
            row["report_id"] = report_id
            replay_rows.append(row)
            continue
        outcome = replay_one(report=report, symbol=symbol, bar=bar)
        row.update(outcome)
        row["report_id"] = report_id
        replay_rows.append(row)
    return replay_rows


def _fmt(value: Decimal | None) -> str:
    return "—" if value is None else f"{value:.2f}"


def render_markdown(rows: list[dict[str, Any]]) -> str:
    lines = [
        "# 模拟盘旧成交限价口径重放对照(只读,plan v2 §4 / P2)",
        "",
        f"> 生成于 {datetime.now().astimezone().isoformat(timespec='seconds')}",
        "> 只读:未改账本、未改成本价;历史 4 笔按原账面保留(ledger 不可变)。",
        "> 口径:按 v2 定价公式(取当时候选 current_price 夹到 tick 安全带)得委托价,"
        "再用当日日线 (open, low) 判触达:开盘≤限价按开盘,盘中 low≤限价按限价,否则流单。",
        "> 注意:这 4 笔均为 intraday 当日决策 → close basis 成交;v2 的限价触达只对"
        " previous-close(next_open)批生效,故本表是**反事实对照**,不是生效口径。",
        "",
        "| 买入日 | 代码 | 账面成交价 | 限价委托价 | 触达 | 反事实成交价 | 差额(元/股) | 差额% |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        raw_status = row.get("status")
        status = raw_status if isinstance(raw_status, str) else "unknown"
        if status != "ok":
            detail = {
                "report_unknown": "订单找不到报告",
                "report_missing": "报告工件缺失",
                "bar_missing": "当日日线缺失",
                "plan_missing": "报告无该标的计划",
                "not_a_buy": "计划非买入腿",
                "no_limit_price": "取不到限价委托价",
            }.get(status, status)
            lines.append(
                f"| {row['day']} | {row['symbol']} | {_fmt(row['booked_price'])} |"
                f" {detail} | — | — | — | — |"
            )
            continue
        booked: Decimal = row["booked_price"]
        fill_price: Decimal | None = row["fill_price"]
        if fill_price is None:
            lines.append(
                f"| {row['day']} | {row['symbol']} | {_fmt(booked)} |"
                f" {_fmt(row['order_price'])} | 未触达(流单) | — | — | — |"
            )
            continue
        diff = fill_price - booked
        diff_pct = (diff / booked * 100) if booked else Decimal("0")
        lines.append(
            f"| {row['day']} | {row['symbol']} | {_fmt(booked)} |"
            f" {_fmt(row['order_price'])} | {row['touch']} | {_fmt(fill_price)} |"
            f" {diff:+.2f} | {diff_pct:+.2f}% |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DB)
    parser.add_argument("--account", default=ACCOUNT_ID)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    import duckdb

    if not args.database.is_file():
        print(f"database not found: {args.database}", file=sys.stderr)
        return 1
    try:
        connection = duckdb.connect(str(args.database), read_only=True)
    except Exception as error:  # noqa: BLE001 - report, don't crash opaquely
        print(f"cannot open database read-only: {error}", file=sys.stderr)
        return 2
    try:
        rows = build_report(
            connection, account_id=args.account, reports_root=REPORTS_ROOT
        )
    finally:
        connection.close()

    out = args.out or (
        OUT_ROOT / f"paper-price-migration-{date.today().strftime('%Y%m%d')}.md"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_markdown(rows), encoding="utf-8")
    print(f"WROTE: {out}")
    ok = sum(1 for row in rows if row.get("status") == "ok")
    print(f"rows={len(rows)} replayed={ok}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
