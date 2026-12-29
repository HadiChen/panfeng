"""Batch 49: stop module heartbeat wiring tests.

Pins two contract guarantees from design §2.1 / §14:
1. Stop module exceptions never break the heartbeat (fail-closed).
2. position_action is a separate field and never overwrites action_state.
"""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
from typing import Any

import pytest

from panfeng.automation.heartbeat import run_heartbeat
from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot
from panfeng.portfolio.budget import BudgetPolicy
from panfeng.portfolio.resolution import PortfolioBinding
from panfeng.data.time_context import TradingCalendar
from panfeng.storage.duckdb_store import DuckDBStore
from tests.test_heartbeat_portfolio import (
    ACCOUNT_ID,
    BAR_DATES,
    CANDIDATE_DEFAULT_ROLE,
    GENERATED_AT,
    HELD_SYMBOL,
    RUN_ID,
    TRADE_DATE,
    _PortfolioRunner,
    account_payload,
)


def _make_db(tmp_path: Path, *, role: str = CANDIDATE_DEFAULT_ROLE) -> Path:
    database = tmp_path / "db.duckdb"
    with DuckDBStore(database) as store:
        for trade_date in BAR_DATES:
            store.connection.execute(
                """INSERT INTO daily_bars
                (thscode, trade_date, open, high, low, close, volume, turnover,
                 source, adjust, ingested_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, current_timestamp)""",
                [
                    HELD_SYMBOL,
                    trade_date,
                    10.0,
                    10.0,
                    10.0,
                    10.0,
                    100,
                    1000.0,
                    "hithink",
                    "none",
                ],
            )
        calendar = TradingCalendar(
            {trade_date: ("preopen", "intraday", "close") for trade_date in BAR_DATES}
        )
        PortfolioRepository(store).save(
            import_account_snapshot(account_payload(role=role), calendar=calendar)
        )
    return database


def _binding() -> PortfolioBinding:
    return PortfolioBinding(
        account_id=ACCOUNT_ID,
        budget_policy=BudgetPolicy(
            symbol_cap=Decimal("30000"),
            strategy_cap=Decimal("60000"),
            sector_cap=Decimal("80000"),
            correlation_cap=Decimal("30000"),
            hard_risk_cash_reserve=Decimal("1000"),
        ),
        sector_by_symbol={},
    )


def _run(
    tmp_path: Path,
    *,
    db_path: Path,
    binding: PortfolioBinding | None,
    runner: _PortfolioRunner | None = None,
) -> tuple[dict[str, Any], Path]:
    run_dir = tmp_path / "automation" / TRADE_DATE / RUN_ID
    if runner is None:
        runner = _PortfolioRunner(run_dir)
    # Create minimal watchlist + config files in tmp_path so run_heartbeat
    # can load them.  We piggyback on the fixture runner which supplies the
    # signal-input artifact; the watchlist and config paths just need to
    # exist as valid files (the runner overrides the signal-input step).
    watchlist_path = tmp_path / "watchlist.yaml"
    watchlist_path.write_text("watchlist:\n  - 000426.SZ\n", encoding="utf-8")
    config_path = tmp_path / "automation.yaml"
    config_path.write_text(
        "max_probe_candidates: 0\nhistory_lookback_calendar_days: 400\n"
        "output_directory: automation\nsector_by_symbol: {}\n",
        encoding="utf-8",
    )
    result = run_heartbeat(
        trade_date=TRADE_DATE,
        session="close",
        refresh="none",
        root=tmp_path,
        db=db_path,
        watchlist=watchlist_path,
        automation_config=config_path,
        run_dir=run_dir,
        generated_at=GENERATED_AT,
        max_probe_candidates=0,
        runner=runner,
        portfolio_binding=binding,
    )
    return result, run_dir


# ---------------------------------------------------------------------------
# Test 1: stop state machine exception → heartbeat still produces a report
# with v2 action_state intact (fail-closed, §14).
# ---------------------------------------------------------------------------


def test_stop_exception_does_not_break_heartbeat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An exception in _compute_stop_rulings must not kill the heartbeat."""
    from panfeng.automation import heartbeat as hb_mod

    db_path = _make_db(tmp_path)

    def _boom(*args: Any, **kwargs: Any) -> dict[str, dict[str, Any]]:
        raise RuntimeError("simulated stop state machine crash")

    monkeypatch.setattr(hb_mod, "_compute_stop_rulings", _boom)

    result, run_dir = _run(tmp_path, db_path=db_path, binding=_binding())

    # The heartbeat must not fail — stop module degradation is a read-layer
    # issue, not a decision-layer failure.
    assert result["status"] in ("completed", "degraded"), (
        f"stop exception broke the heartbeat: status={result['status']} "
        f"errors={result['errors']}"
    )
    # final_actions may legitimately be empty in this minimal fixture
    # (no action-producing strategy); what matters is the v2 decision ran
    # and the hold report carries v2 fields untouched.
    assert result.get("decision_status") != "unavailable", (
        "v2 decision should still be available despite stop failure"
    )
    # 静默吞异常会掩盖止损链路失效；必须有界、无路径地记入 errors
    assert any("stop_rulings_failed" in err for err in result["errors"]), result[
        "errors"
    ]
    assert not any("/" in err for err in result["errors"]), result["errors"]

    holdings_path = run_dir / "holdings.json"
    assert holdings_path.is_file(), f"holdings report missing at {holdings_path}"

    report = json.loads(holdings_path.read_text(encoding="utf-8"))
    holdings = report.get("holdings", [])
    assert holdings, "no holdings in report"
    for h in holdings:
        assert "action_type" in h, "v2 action_type missing after stop failure"
        assert "position_state" in h, "v2 position_state missing"
        # Schema keys always exist.
        assert "position_stop_state" in h
        assert "position_action" in h


# ---------------------------------------------------------------------------
# Test 2: position_stop_state / position_action are separate fields and
# DO NOT overwrite v2's action_state / position_state (§2.1).
# ---------------------------------------------------------------------------


def test_stop_action_does_not_overwrite_v2_action_state(
    tmp_path: Path,
) -> None:
    """Stop fields are additive; v2 fields must be preserved (design §2.1)."""
    db_path = _make_db(tmp_path)
    # Give the position a planned_invalidation so the stop policy builds.
    with DuckDBStore(db_path) as store:
        # INSERT OR REPLACE: the position_profiles PK is (account_id, symbol).
        # Import may have created a placeholder row; we want our test values.
        store.connection.execute(
            """INSERT OR REPLACE INTO position_profiles
               (account_id, symbol, thesis_id, planned_invalidation,
                last_action, last_action_date)
               VALUES (?, ?, ?, ?, ?, ?)""",
            [
                ACCOUNT_ID,
                HELD_SYMBOL,
                "test-thesis-001",
                "9.00",
                "entered",
                TRADE_DATE,
            ],
        )

    result, run_dir = _run(tmp_path, db_path=db_path, binding=_binding())
    assert result["status"] in ("completed", "degraded"), (
        f"unexpected status: {result['status']} errors={result['errors']}"
    )

    holdings_path = run_dir / "holdings.json"
    assert holdings_path.is_file()
    report = json.loads(holdings_path.read_text(encoding="utf-8"))
    holdings = report.get("holdings", [])
    assert holdings, "no holdings in report"

    holding = holdings[0]
    # v2 fields must exist.
    assert "action_type" in holding
    assert "position_state" in holding
    v2_action = holding["action_type"]
    _ = holding["position_state"]

    # Stop fields must exist as independent dimensions (§2.1).
    assert "position_stop_state" in holding
    assert "position_action" in holding

    stop_state = holding["position_stop_state"]
    stop_action = holding["position_action"]

    # Stop state vocabulary is the 7-state machine (or None if degraded).
    stop_state_vocab = {
        "normal",
        "warning",
        "suspected_breakdown",
        "false_break_reclaimed",
        "confirmed_breakdown",
        "disaster_stop",
        "data_insufficient",
    }
    if stop_state is not None:
        assert stop_state in stop_state_vocab, (
            f"position_stop_state has unexpected value: {stop_state!r}"
        )

    # §2.1: position_stop_state and position_action are a separate dimension
    # from v2's position_state and action_type.  We assert they are not
    # literally the same string value — different dimensions produce
    # different vocabularies.
    assert stop_action != v2_action, (
        f"stop action {stop_action!r} equals v2 action_type {v2_action!r} — "
        "they are different dimensions (§2.1)"
    )


# ---------------------------------------------------------------------------
# Test 3: stop_state_history table exists after DuckDBStore init
# (migration 019 is active in the heartbeat DB path).
# ---------------------------------------------------------------------------


def test_stop_state_history_migration_applied(tmp_path: Path) -> None:
    """Migration 019 must be available on the DuckDBStore used by heartbeat."""
    db_path = tmp_path / "fresh.duckdb"
    with DuckDBStore(db_path) as store:
        row = store.connection.execute(
            """SELECT COUNT(*) FROM information_schema.tables
               WHERE table_name = 'stop_state_history'"""
        ).fetchone()
        assert row and row[0] == 1, (
            "stop_state_history table missing — migration 019 not applied"
        )


# ---------------------------------------------------------------------------
# Test 4: no portfolio binding → stop rulings skipped, heartbeat still works.
# ---------------------------------------------------------------------------


def test_stop_skipped_when_no_portfolio_binding(tmp_path: Path) -> None:
    """Without a portfolio binding, the stop module simply doesn't run."""
    db_path = _make_db(tmp_path)
    result, _run_dir = _run(tmp_path, db_path=db_path, binding=None)
    assert result["status"] in ("completed", "degraded"), (
        f"heartbeat failed without portfolio binding: {result['status']}"
    )


# ---------------------------------------------------------------------------
# Test 5: exit_available stop ruling is wired into the v2 decision and becomes
# a sellable exit plan + heartbeat final action (自动止损接执行).
# ---------------------------------------------------------------------------


def test_exit_available_stop_ruling_reaches_v2_exit_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from panfeng.automation import heartbeat as hb_mod
    from panfeng.automation.heartbeat import validate_heartbeat_result

    db_path = _make_db(tmp_path)
    captured: dict[str, Any] = {}

    def _fake_rulings(*args: Any, **kwargs: Any) -> dict[str, dict[str, Any]]:
        captured.update(kwargs)
        return {
            HELD_SYMBOL: {
                "position_stop_state": "confirmed_breakdown",
                "position_action": "exit_available",
                "stop_policy_id": f"heartbeat:{TRADE_DATE}:{HELD_SYMBOL}",
                "add_allowed": False,
                "t_allowed": False,
                "role": "trading_position",
                "strategy_id": "unassigned",
                "executable_quantity": 500,
                "requested_exit_quantity": 500,
                "blocked_quantity": 0,
                "blocked_reason": None,
                "ledger_conflict": False,
                "current_price": 10.0,
            }
        }

    monkeypatch.setattr(hb_mod, "_compute_stop_rulings", _fake_rulings)

    result, run_dir = _run(tmp_path, db_path=db_path, binding=_binding())
    assert captured, "stop rulings were not computed before the v2 decision"
    assert result["status"] == "completed", result["errors"]
    validated = validate_heartbeat_result(result)

    exit_actions = [
        action
        for action in validated["final_actions"]
        if action.get("action_type") == "exit"
    ]
    assert len(exit_actions) == 1
    assert HELD_SYMBOL in exit_actions[0]["action_plan_id"]
    assert exit_actions[0]["reason_codes"] == ["execution_plan_pending"]

    report_path = tmp_path / result["artifacts"]["v2_decision"]
    report = json.loads(report_path.read_text(encoding="utf-8"))
    payload = report.get("payload", report)
    assert [p["symbol"] for p in payload["execution_plans"]] == [HELD_SYMBOL]
    plan = payload["execution_plans"][0]["plan"]
    assert (plan["action_type"], plan["order_side"], plan["size"]) == (
        "exit",
        "sell",
        500,
    )
    assert plan["reason_codes"] == ["execution_plan_pending"]
    synthetic = payload["strategy_candidates"][0]
    assert synthetic["role"] == "trading_position"
    assert synthetic["strategy_id"] == "unassigned"

    holdings = json.loads((run_dir / "holdings.json").read_text(encoding="utf-8"))
    assert holdings["holdings"][0]["position_action"] == "exit_available"


def test_heartbeat_emits_dynamic_reduce_fields_for_suspected_breakdown(
    tmp_path: Path,
) -> None:
    """When a trading position is in suspected_breakdown, heartbeat emits sizing."""
    from datetime import datetime, timezone
    from panfeng.automation.heartbeat import _compute_stop_rulings
    from panfeng.portfolio.resolution import resolve_portfolio

    db_path = _make_db(tmp_path, role="trading_position")
    with DuckDBStore(db_path) as store:
        store.connection.execute(
            """INSERT OR REPLACE INTO position_profiles
               (account_id, symbol, thesis_id, planned_invalidation,
                last_action, last_action_date)
               VALUES (?, ?, ?, ?, ?, ?)""",
            [ACCOUNT_ID, HELD_SYMBOL, "thesis-1", "10.00", "entered", TRADE_DATE],
        )
        store.connection.execute(
            """INSERT INTO stop_state_history
               (record_id, account_id, symbol, position_role, stop_policy_id,
                state, previous_state, confidence, first_triggered_at,
                trigger_evidence, human_review_required, recorded_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                "rec-1",
                ACCOUNT_ID,
                HELD_SYMBOL,
                "trading_position",
                f"heartbeat:{TRADE_DATE}:{HELD_SYMBOL}",
                "suspected_breakdown",
                "warning",
                "medium",
                datetime(2026, 9, 16, 5, 0, tzinfo=timezone.utc),
                "break_structural",
                False,
                datetime(2026, 9, 16, 5, 5, tzinfo=timezone.utc),
            ],
        )
    from datetime import date

    with DuckDBStore(db_path, read_only=True) as store:
        resolution = resolve_portfolio(
            connection=store.connection,
            binding=_binding(),
            trade_date=date.fromisoformat(TRADE_DATE),
            as_of=GENERATED_AT,
        )
    rulings = _compute_stop_rulings(
        portfolio_snapshot=resolution.snapshot,
        database=db_path,
        account_id=ACCOUNT_ID,
        trade_date=TRADE_DATE,
        signal_input_rows={
            HELD_SYMBOL: {"code": HELD_SYMBOL, "close": 9.94, "atr": 0.3}
        },
        profiles={HELD_SYMBOL: {"planned_invalidation": "10.00"}},
        now=GENERATED_AT,
        risk_budget=Decimal("2000"),
    )
    ruling = rulings[HELD_SYMBOL]
    assert ruling["position_stop_state"] == "suspected_breakdown"
    assert ruling["position_action"] == "prepare_reduce_trading"
    assert ruling["role"] == "trading_position"
    assert isinstance(ruling["strategy_id"], str) and ruling["strategy_id"]
    assert ruling["executable_quantity"] >= 100
    assert ruling["executable_quantity"] % 100 == 0
    assert ruling["structural_stop"] == 10.0
    assert ruling["disaster_stop"] < 10.0
    assert ruling["reduce_sizing"] is not None
