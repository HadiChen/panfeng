#!/usr/bin/env python3
"""Run the paper execution round for one trade date (PT-5).

Reads the frozen v2 decision reports of the date (preopen / intraday / close)
plus the previous trading day's close report, verifies each report's sha256
sidecar, then hands everything to ``panfeng.execution.round.run_paper_round``:
orders, close/open matching, settlement into the paper account, a P&L replay
and the plans-vs-fills reconciliation.  The result bundle (JSON + Markdown) is
written next to the close report, under ``paper/``.

This tool never touches a broker and never writes to a non-paper account.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.automation.signal_input import load_automation_config
from panfeng.config import load_config, load_watchlist
from panfeng.data.time_context import TradingCalendar
from panfeng.execution.orders import plan_is_fillable
from panfeng.execution.round import PaperRoundError, run_paper_round
from panfeng.execution.settlement import SettlementError
from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot
from panfeng.portfolio.budget import (
    DEFAULT_MAX_POSITIONS,
    bootstrap_risk_caps,
    risk_caps_for_equity,
)
from panfeng.portfolio.resolution import trading_calendar_from_bars
from panfeng.reports.decision_bundle import expand_report_sections
from panfeng.storage.duckdb_store import DuckDBStore
from tools.heartbeat import _default_session  # reuse the same session clock

BEIJING = ZoneInfo("Asia/Shanghai")
PAPER_ACCOUNT_ID = "paper-account-001"
_SESSIONS = ("preopen", "intraday", "close")
#: How many past trade days the round re-scans for pending plans whose own
#: evening round never ran (automation outage).  A week is generous; older
#: pendings are stale by any swing definition and are left dead.
CARRYOVER_LOOKBACK_DAYS = 5


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--date", default=None, help="trade date, ISO (default: today, Beijing)"
    )
    parser.add_argument("--root", default=None)
    # 2026-12-24 老大授权：最大持仓数 3 → 6（原 12-17 补扫曾因槽位串批 bug 超到
    # 4 只，修复后保留 4 只，上限放开到 6 留 2 个空槽）。
    parser.add_argument("--max-positions", type=int, default=DEFAULT_MAX_POSITIONS)
    parser.add_argument(
        "--adjust",
        default="forward",
        help="daily_bars adjust label to read prices from (default: forward)",
    )
    parser.add_argument(
        "--bootstrap-starting-cash",
        default=None,
        help="create the paper account with this cash if it does not exist yet",
    )
    parser.add_argument(
        "--risk-budget",
        default=None,
        help=(
            "paper account single-trade risk budget for bootstrap "
            "(default: starting cash × 1%%)"
        ),
    )
    return parser.parse_args(argv)


def _frozen_report(
    run_root: Path, day: str, session: str
) -> tuple[dict | None, str | None]:
    """The newest run_dir of one session on one day, hash-checked.

    Returns the report plus a warning when it could not be verified: a frozen
    report without its sidecar is accepted, but the round must say the hash
    check did not happen -- silent acceptance is how a tampered plan slips in.
    """

    candidates = sorted(run_root.glob(f"{day}-{session}-*"))
    if not candidates:
        return None, None
    run_dir = candidates[-1]
    report_path = run_dir / "report.json"
    if not report_path.is_file():
        raise PaperRoundError(f"{run_dir} has no report.json")
    raw = report_path.read_bytes()
    sidecar = run_dir / "report.json.sha256"
    if sidecar.is_file():
        expected = sidecar.read_text(encoding="utf-8").strip().lower()
        actual = hashlib.sha256(raw).hexdigest()
        if expected != actual:
            raise PaperRoundError(
                f"{report_path} fails its sha256 sidecar "
                f"(expected {expected[:12]}..., got {actual[:12]}...)"
            )
        # 7c5c765 起落盘只写 payload envelope；execution 链仍从顶层读
        # account_constraints / strategy_candidates / execution_plans。
        # 与 daily_brief 一样在内存里补齐顶层视图（旧双份工件是 no-op）。
        return expand_report_sections(json.loads(raw.decode("utf-8"))), None
    return (
        expand_report_sections(json.loads(raw.decode("utf-8"))),
        f"{report_path} has no sha256 sidecar; accepted unverified",
    )


def _has_fillable_plan(report: dict) -> bool:
    """Whether any plan in the report is offered for paper execution.

    Only reports carrying an ``execution_plan_pending`` (or already
    executable) plan are worth re-matching; a blocked report produces
    rejections, not orders, and re-scanning it every day would just pile up
    noise.
    """

    plans = report.get("execution_plans")
    if not isinstance(plans, list):
        return False
    return any(
        isinstance(entry, dict) and plan_is_fillable(entry.get("plan") or {})
        for entry in plans
    )


#: Order outcomes that end a plan's day-valid limit chances for good.  A
#: missed touch is terminal (that day's opportunity is gone) and an
#: ``order_cancelled`` amendment is the user's explicit end; other refusals
#: (e.g. session_bar_missing while the bar was not ingested yet) stay
#: retryable, which is how the 12-24 round rescued 12-17's fills.
_TERMINAL_ORDER_REASONS = frozenset({"limit_not_touched", "order_cancelled"})


def _terminal_report_ids(run_root: Path) -> set[str]:
    """Reports whose every fillable plan has reached a terminal outcome.

    Reads the most recent paper round artifacts.  A plan is terminal when it
    got an order-level rejection (a build refusal or an ``order_cancelled``
    amendment), a fill, or a match rejection in ``_TERMINAL_ORDER_REASONS``.
    Only a report whose plans are ALL terminal is skipped by carryover
    (plan v2 P0-2): a report with one plan still waiting on missing bars
    keeps that plan's retry chance, while a plan whose limit order expired
    unfilled must not be re-ordered for up to five days, re-occupying cash
    and slots each time.
    """

    terminal: set[str] = set()
    round_paths = sorted(run_root.glob("*-paper/paper_round.json"))
    if not round_paths:
        return terminal
    # A report is only re-scanned for CARRYOVER_LOOKBACK_DAYS days, so the
    # rounds that could have finalised it are within a short tail of files.
    for path in round_paths[-30:]:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        order_info: dict[str, tuple[str, tuple[str, str]]] = {}
        # Later rounds in the loop (newer dates) overwrite earlier states of
        # the same report: the newest known outcome wins.
        plan_terminal: dict[str, dict[tuple[str, str], bool]] = {}
        for batch in payload.get("order_batches") or []:
            rid = batch.get("report_id")
            if not isinstance(rid, str):
                continue
            states = plan_terminal.setdefault(rid, {})
            for order in batch.get("orders") or []:
                oid = order.get("order_id")
                if isinstance(oid, str):
                    key = (str(order.get("symbol")), str(order.get("intent")))
                    order_info[oid] = (rid, key)
                    states[key] = False
            for rejection in batch.get("rejections") or []:
                key = (str(rejection.get("symbol")), str(rejection.get("intent")))
                # Any order-level rejection ends that plan: a build refusal
                # would re-evaluate to the same refusal, a cancel is the
                # user's explicit end.
                states[key] = True
        for batch in payload.get("fill_batches") or []:
            for fill in batch.get("fills") or []:
                entry = order_info.get(str(fill.get("order_id") or ""))
                if entry is not None:
                    plan_terminal[entry[0]][entry[1]] = True
            for rejection in batch.get("rejections") or []:
                entry = order_info.get(str(rejection.get("order_id") or ""))
                if entry is None:
                    continue
                if rejection.get("reason_code") in _TERMINAL_ORDER_REASONS:
                    plan_terminal[entry[0]][entry[1]] = True
                # A non-terminal match rejection (e.g. session_bar_missing)
                # leaves the plan's current state untouched: the retry chance
                # survives.
        for rid, states in plan_terminal.items():
            if states and all(states.values()):
                terminal.add(rid)
    return terminal


def _collect_carryover(
    run_root: Path,
    calendar: TradingCalendar,
    day: date,
    *,
    sessions: tuple[str, ...] = ("preopen", "intraday"),
) -> list[tuple[str, str, dict]]:
    """Past days' reports whose pending plans never got their evening round.

    Scans the last ``CARRYOVER_LOOKBACK_DAYS`` trade days before ``day`` and
    keeps, per day and session, the newest report that still carries a
    fillable plan.  Matching happens at each report's own close, so nothing
    here adds hindsight; duplicates are refused by ``already_filled`` in the
    broker, never doubled.  Reports whose limit orders already expired
    unfilled (``limit_not_touched``) are skipped: that outcome is terminal.
    """

    terminal = _terminal_report_ids(run_root)
    carryover: list[tuple[str, str, dict]] = []
    cursor = day
    for _ in range(CARRYOVER_LOOKBACK_DAYS):
        previous = calendar.previous_trade_date(cursor)
        if previous is None:
            break
        cursor = previous
        for session in sessions:
            report, hash_warning = _frozen_report(
                run_root, previous.isoformat(), session
            )
            if hash_warning:
                # The sidecar warning travels with the round like any other
                # unverified report; a bad hash raises instead of slipping in.
                continue
            if report is None or not _has_fillable_plan(report):
                continue
            report_id = report.get("report_id")
            if isinstance(report_id, str) and report_id in terminal:
                continue
            carryover.append((previous.isoformat(), session, report))
    return carryover


def _load_position_profiles(
    store: DuckDBStore, *, account_id: str
) -> dict[str, dict[str, str]]:
    """Persisted position files (P1-1 TODO:303) from the same store.

    Settlement refuses a held symbol with no stated stop, so the round reads
    the profiles the heartbeat chain records.  A missing table (migration 016
    on an old store) means no profiles, not an error.
    """

    table = store.connection.execute(
        """SELECT COUNT(*) FROM information_schema.tables
           WHERE table_name = 'position_profiles'"""
    ).fetchone()
    if not (table and table[0] == 1):
        return {}
    rows = store.connection.execute(
        """SELECT symbol, thesis_id, planned_invalidation,
                  last_action, last_action_date
           FROM position_profiles WHERE account_id = ?""",
        [account_id],
    ).fetchall()
    profiles: dict[str, dict[str, str]] = {}
    for symbol, thesis_id, invalidation, last_action, last_action_date in rows:
        profiles[str(symbol)] = {
            "thesis_id": thesis_id,
            "planned_invalidation": invalidation,
            "last_action": last_action,
            "last_action_date": last_action_date,
        }
    return profiles


def _bootstrap_account(
    store: DuckDBStore,
    calendar: TradingCalendar,
    *,
    starting_cash: Decimal,
    risk_budget: Decimal,
    cash_reserved: Decimal,
    snapshot_at: datetime,
    total_risk_budget: Decimal | None = None,
) -> None:
    total_budget = (
        risk_caps_for_equity(starting_cash)[1]
        if total_risk_budget is None
        else total_risk_budget
    )
    payload = {
        "account": {
            "account_id": PAPER_ACCOUNT_ID,
            "starting_cash": str(starting_cash),
            "cash_available": str(starting_cash),
            "cash_reserved": str(cash_reserved),
            "total_equity": str(starting_cash),
            "risk_budget": str(risk_budget),
            "total_risk_budget": str(total_budget),
            "used_risk_budget": "0",
            "peak_equity": str(starting_cash),
            "snapshot_at": snapshot_at.astimezone(BEIJING).isoformat(),
            "version": 1,
            "reconciliation_status": "reconciled",
        },
        "transactions": [],
    }
    PortfolioRepository(store).save(import_account_snapshot(payload, calendar=calendar))


def _load_amendments(root: Path, day: date) -> list[dict]:
    """Pre-open cancel/amend instructions for ``day``, if any (plan v2 §3.5).

    Reads ``data/paper/amendments/<date>.json``.  A missing file is the
    normal no-op; a malformed file is an error -- the round must not half-read
    a book-keeping input, and failing loudly is how a broken instruction file
    gets fixed instead of silently ignored.
    """

    path = root / "data" / "paper" / "amendments" / f"{day.isoformat()}.json"
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise PaperRoundError(f"{path} is not readable JSON: {error}") from error
    amendments = payload.get("amendments")
    if not isinstance(amendments, list):
        raise PaperRoundError(f"{path} must carry an 'amendments' list")
    for item in amendments:
        if not isinstance(item, dict):
            raise PaperRoundError(f"{path} has a non-object amendment: {item!r}")
    return amendments


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = (
        Path(args.root).expanduser().resolve()
        if args.root
        else Path(__file__).resolve().parents[1]
    )
    day = date.fromisoformat(args.date) if args.date else datetime.now(BEIJING).date()
    run_root = root / "data" / "reports" / "v2"
    reports: dict[str, dict] = {}
    unverified: list[str] = []
    for session in _SESSIONS:
        report, hash_warning = _frozen_report(run_root, day.isoformat(), session)
        if report is not None:
            reports[session] = report
            if hash_warning:
                unverified.append(hash_warning)
    app = load_config(root)
    database = app.storage.database
    # The fee caliber lives on the portfolio binding (automation.local.yaml),
    # exactly where the decision layer read it from.
    watchlist = load_watchlist(path=root / "configs" / "watchlist.yaml", root=root)
    automation = load_automation_config(
        root / "configs" / "automation.yaml",
        watchlist=watchlist,
        project_root=root,
    )
    policy = automation.portfolio.budget_policy if automation.portfolio else None
    drawdown_circuit_breaker = bool(
        automation.portfolio.drawdown_circuit_breaker
        if automation.portfolio is not None
        else False
    )
    if policy is None:
        print(
            "paper round blocked: no portfolio binding in "
            "configs/automation.local.yaml; the paper caliber must be bound, "
            "not assumed",
            file=sys.stderr,
        )
        return 1

    with DuckDBStore(database) as store:
        calendar = trading_calendar_from_bars(
            store.connection,
            start=day - timedelta(days=40),
            end=day,
        )
        snapshot_at = datetime.now(BEIJING)
        existing_ids = [
            row[0]
            for row in store.connection.execute(
                "SELECT account_id FROM holding_accounts WHERE account_id = ?",
                [PAPER_ACCOUNT_ID],
            ).fetchall()
        ]
        created = False
        if not existing_ids:
            if args.bootstrap_starting_cash is None:
                print(
                    "paper round blocked: no paper account; pass "
                    "--bootstrap-starting-cash once to create it",
                    file=sys.stderr,
                )
                return 1
            starting = Decimal(args.bootstrap_starting_cash)
            risk_budget, total_risk_budget = bootstrap_risk_caps(
                starting,
                single_trade_override=(
                    None if args.risk_budget is None else Decimal(args.risk_budget)
                ),
            )
            _bootstrap_account(
                store,
                calendar,
                starting_cash=starting,
                risk_budget=risk_budget,
                total_risk_budget=total_risk_budget,
                cash_reserved=policy.hard_risk_cash_reserve,
                snapshot_at=snapshot_at,
            )
            created = True
        previous_day = calendar.previous_trade_date(day)
        previous_close = None
        if previous_day is not None and reports:
            previous_report, previous_hash_warning = _frozen_report(
                run_root, previous_day.isoformat(), "close"
            )
            if previous_hash_warning:
                unverified.append(previous_hash_warning)
            if previous_report is not None:
                previous_close = (previous_day.isoformat(), previous_report)
        carryover = _collect_carryover(run_root, calendar, day)
        if not reports and not carryover and args.bootstrap_starting_cash is None:
            print(f"paper round blocked: no frozen report for {day}", file=sys.stderr)
            return 1
        position_profiles = _load_position_profiles(store, account_id=PAPER_ACCOUNT_ID)
        try:
            result = (
                run_paper_round(
                    store=store,
                    calendar=calendar,
                    trade_date=day.isoformat(),
                    reports=reports,
                    previous_close=previous_close,
                    policy=policy,
                    max_positions=args.max_positions,
                    now=snapshot_at,
                    adjust=args.adjust,
                    position_profiles=position_profiles,
                    carryover=carryover,
                    drawdown_circuit_breaker=drawdown_circuit_breaker,
                    amendments=_load_amendments(root, day),
                )
                if reports or carryover
                else None
            )
        except (PaperRoundError, SettlementError, InvalidOperation) as exc:
            # 有报告、有绑定、进了执行仍失败 = 需要留痕的异常。落盘后按原
            # 语义抛出（stderr + 退出码 1），调度层的升级路径不变。
            _write_blocked_report(run_root, day, sorted(reports), len(carryover), exc)
            raise

    if result is None:
        # Bootstrap-only invocation: there is nothing to execute, and
        # inventing a round without a frozen report would be exactly the
        # "run a market session on a non-trading day" shape the calendar
        # guard refuses.
        verb = "created" if created else "already exists"
        print(f"paper account {PAPER_ACCOUNT_ID} {verb}; no report for {day}")
        return 0

    if unverified:
        result = replace(result, warnings=(*result.warnings, *sorted(unverified)))

    bundle_dir = run_root / f"{day.isoformat()}-paper"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    payload = result.to_dict()
    payload["session_clock"] = _default_session(datetime.now(BEIJING))
    (bundle_dir / "paper_round.json").write_text(
        json.dumps(
            payload, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
        )
        + "\n",
        encoding="utf-8",
    )
    (bundle_dir / "paper_round.md").write_text(_markdown(result), encoding="utf-8")
    violations = payload["reconciliation"]["violations"]
    print(
        f"paper round {day}: fills={payload['reconciliation']['counts']['fills']} "
        f"executed={payload['reconciliation']['counts']['executed']} "
        f"refused={payload['reconciliation']['counts']['refused']} "
        f"violations={len(violations)} -> {bundle_dir}"
    )
    review = payload["swing_t_review"]
    drift = review.get("probe_drift_disclosures") or []
    if review["buyback_anomalies"] or review["probe_slippage_disclosures"] or drift:
        print(
            f"swing t review {day}: "
            f"buyback_anomalies={len(review['buyback_anomalies'])} "
            f"probe_disclosures={len(review['probe_slippage_disclosures'])} "
            f"probe_drift={len(drift)}"
        )
    if violations:
        # A violation is a process break, not a loss.  Schedulers cannot read
        # markdown; the exit code is how automation learns to escalate.
        for violation in violations:
            print(f"violation: {json.dumps(violation, ensure_ascii=False)}")
        return 2
    return 0


def _write_blocked_report(
    run_root: Path,
    day: date,
    sessions: list[str],
    carryover_count: int,
    exc: Exception,
) -> Path:
    """结算/撮合失败时把 blocked 原因落盘成持久证据。

    stderr 只活一次，调度重试与人工巡检都读不到；文件才是证据。文件名
    独立于 ``paper_round.json``，不会遮蔽成功轮的产物；同轮重试再失败时
    覆盖同一文件，不堆积。
    """
    bundle_dir = run_root / f"{day.isoformat()}-paper"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "trade_date": day.isoformat(),
        "blocked_at": datetime.now(BEIJING).isoformat(),
        "sessions": sorted(sessions),
        "carryover_reports": carryover_count,
        "error_type": type(exc).__name__,
        "reason": str(exc),
    }
    path = bundle_dir / "paper_round_blocked.json"
    path.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def _markdown(result) -> str:  # noqa: ANN001 - PaperRoundResult, kept import-light
    payload = result.to_dict()
    counts = payload["reconciliation"]["counts"]
    settlement = payload.get("settlement") or {}
    pnl = payload.get("pnl") or {}
    lines = [
        f"# Paper round {result.trade_date}",
        "",
        f"- fills: {counts['fills']} (executed {counts['executed']}, "
        f"refused {counts['refused']})",
        f"- violations: {counts['violations']}",
        f"- settlement: {settlement.get('new_transactions', 0)} new transaction(s), "
        f"cash_drift {settlement.get('cash_drift', 'n/a')}",
        f"- realized pnl: {pnl.get('realized_pnl', 'n/a')}, "
        f"win rate: {pnl.get('win_rate', 'n/a')}, "
        f"max drawdown: {pnl.get('max_drawdown', 'n/a')}",
        "",
    ]
    if payload["state_mismatches"]:
        lines.append("## Account state mismatches")
        lines.append("")
        lines.extend(
            f"- {json.dumps(item, ensure_ascii=False)}"
            for item in payload["state_mismatches"]
        )
        lines.append("")
    amendments = payload.get("amendments") or {}
    if amendments.get("applied") or amendments.get("ignored"):
        lines.append("## Open-before-market amendments")
        lines.append("")
        for item in amendments.get("applied") or []:
            detail = (
                f"-> {item.get('order_id')}"
                if item.get("action") == "cancel"
                else f"-> new price {item.get('new_order_price')}"
                f" ({item.get('order_id')})"
            )
            lines.append(
                f"- APPLIED {item.get('action')} {item.get('symbol')} "
                f"{item.get('intent')} {detail}"
                f" (reason {item.get('reason_code') or 'n/a'})"
            )
        for item in amendments.get("ignored") or []:
            lines.append(
                f"- IGNORED {item.get('action')} {item.get('symbol')} "
                f"{item.get('intent')}: {item.get('reason')}"
            )
        lines.append("")
    if payload["warnings"]:
        lines.append("## Warnings")
        lines.append("")
        lines.extend(f"- {item}" for item in payload["warnings"])
        lines.append("")
    if payload["reconciliation"]["violations"]:
        lines.append("## Violations")
        lines.append("")
        lines.extend(
            f"- {json.dumps(item, ensure_ascii=False)}"
            for item in payload["reconciliation"]["violations"]
        )
        lines.append("")
    review = payload.get("swing_t_review") or {}
    drift = review.get("probe_drift_disclosures") or []
    if (
        review.get("buyback_anomalies")
        or review.get("probe_slippage_disclosures")
        or drift
    ):
        lines.append("## Swing T review")
        lines.append("")
        for anomaly in review["buyback_anomalies"]:
            lines.append(
                f"- unfulfilled buyback commitment: {anomaly['symbol']} sold "
                f"{anomaly['sold_quantity']} bought back "
                f"{anomaly['bought_back_quantity']} (shortfall "
                f"{anomaly['shortfall_quantity']}) on {anomaly['trade_date']}"
            )
        for item in review["probe_slippage_disclosures"]:
            lines.append(
                f"- probe slippage: {item['symbol']} {item['side']} "
                f"{item['fill_basis']} fill {item['probe_price']} vs close "
                f"{item['close_price']} ({item['diff_pct']}%)"
            )
        for item in drift:
            lines.append(
                f"- probe drift: {item['symbol']} @{item['probe_at']} "
                f"{item['probe_price']} vs close {item['close_price']} "
                f"({item['diff_pct']}%)"
            )
        lines.append("")
    if pnl.get("closed_trades"):
        lines.append("## Closed trades")
        lines.append("")
        lines.append("| symbol | qty | opened | closed | cost | proceeds | pnl |")
        lines.append("|---|---|---|---|---|---|---|")
        for trade in pnl["closed_trades"]:
            lines.append(
                f"| {trade['symbol']} | {trade['quantity']} | "
                f"{trade['opened_at']} | {trade['closed_at']} | "
                f"{trade['cost']} | {trade['proceeds']} | {trade['pnl']} |"
            )
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        PaperRoundError,
        SettlementError,
        InvalidOperation,
        OSError,
        ValueError,
        json.JSONDecodeError,
    ) as exc:
        print(f"paper round blocked: {exc}", file=sys.stderr)
        raise SystemExit(1)
