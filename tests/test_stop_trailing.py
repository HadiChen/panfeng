"""Batch 66 (Phase 2 / G2a): Trailing stop raise, persistence, heartbeat & API."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
from fastapi.testclient import TestClient
import pytest

from panfeng.automation.heartbeat import _compute_stop_rulings
from panfeng.automation.stop_exit import build_stop_exit_items, build_stop_reduce_items
from panfeng.contracts import EvidenceStatus, SourceGate
from panfeng.dashboard.api import create_app
from panfeng.dashboard.config import DashboardConfig
from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot
from panfeng.portfolio.budget import BudgetPolicy
from panfeng.portfolio.resolution import PortfolioBinding, resolve_portfolio
from panfeng.stop.persistence import (
    latest_policy_lines,
    list_policy_adjustments,
    record_policy_adjustment,
)
from panfeng.stop.policy import (
    StopPolicy,
    StopPolicyAdjustment,
    StopPolicyError,
    default_trailing_rule,
    evaluate_trailing_stop_raise,
)
from panfeng.storage.duckdb_store import DuckDBStore
from tests.test_heartbeat_portfolio import (
    ACCOUNT_ID,
    BAR_DATES,
    CANDIDATE_DEFAULT_ROLE,
    HELD_SYMBOL,
    TRADE_DATE,
    account_payload,
)

CST = ZoneInfo("Asia/Shanghai")


def _sample_policy(
    *,
    warning_price: str = "10.20",
    structural_stop: str = "10.00",
    disaster_stop: str = "9.50",
    trailing_reference: str | None = "ma20",
    trailing_activation: str | None = "floating_profit",
) -> StopPolicy:
    return StopPolicy(
        stop_policy_id="policy:test:600018.SH",
        created_at="2026-12-17T15:00:00+08:00",
        setup_type="range_pullback",
        holding_horizon="swing_position",
        warning_price=Decimal(warning_price),
        structural_stop=Decimal(structural_stop),
        disaster_stop=Decimal(disaster_stop),
        breach_atr_factor=Decimal("0.3"),
        reclaim_atr_factor=Decimal("0.2"),
        confirmation_window_minutes=30,
        affected_roles=("trading_position",),
        thesis_invalidation="test-thesis",
        trailing_reference=trailing_reference,
        trailing_activation=trailing_activation,
    )


def _gate(trade_date: str = TRADE_DATE) -> SourceGate:
    return SourceGate(
        gate_id="gate",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("source:sample",),
        data_date=trade_date,
    )


def _make_heartbeat_db(
    tmp_path: Path,
    *,
    role: str = CANDIDATE_DEFAULT_ROLE,
    planned_invalidation: str = "9.00",
    cost_price: str = "10.00",
) -> Path:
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
                    float(cost_price),
                    float(cost_price),
                    float(cost_price),
                    float(cost_price),
                    100,
                    1000.0,
                    "hithink",
                    "none",
                ],
            )
        calendar = TradingCalendar(
            {trade_date: ("preopen", "intraday", "close") for trade_date in BAR_DATES}
        )
        payload = account_payload(role=role)
        PortfolioRepository(store).save(
            import_account_snapshot(payload, calendar=calendar)
        )
        store.connection.execute(
            """INSERT OR REPLACE INTO position_profiles
               (account_id, symbol, thesis_id, planned_invalidation,
                last_action, last_action_date)
               VALUES (?, ?, ?, ?, ?, ?)""",
            [
                ACCOUNT_ID,
                HELD_SYMBOL,
                "test-thesis-001",
                planned_invalidation,
                "entered",
                TRADE_DATE,
            ],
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


# ---------------------------------------------------------------------------
# 1. StopPolicy trailing rule fields & validation
# ---------------------------------------------------------------------------


def test_stop_policy_trailing_fields_backward_compatible() -> None:
    legacy = StopPolicy(
        stop_policy_id="legacy:1",
        created_at="2026-12-17T15:00:00+08:00",
        setup_type="range_pullback",
        holding_horizon="swing_position",
        warning_price=Decimal("10.20"),
        structural_stop=Decimal("10.00"),
        disaster_stop=Decimal("9.50"),
        breach_atr_factor=Decimal("0.3"),
        reclaim_atr_factor=Decimal("0.2"),
        confirmation_window_minutes=30,
        affected_roles=("trading_position",),
        thesis_invalidation="legacy-thesis",
    )
    assert legacy.trailing_reference is None
    assert legacy.trailing_activation is None

    with pytest.raises(StopPolicyError):
        _sample_policy(trailing_reference="ema999")
    with pytest.raises(StopPolicyError):
        _sample_policy(trailing_activation="fixed_pct_10")


def test_default_trailing_rule_by_horizon_and_role() -> None:
    assert default_trailing_rule("core_position") == ("ma60", "floating_profit")
    assert default_trailing_rule("cycle_position") == ("ma60", "floating_profit")
    assert default_trailing_rule("swing_position", primary_role="core_position") == (
        "ma60",
        "floating_profit",
    )
    assert default_trailing_rule("swing_position") == ("ma20", "floating_profit")
    assert default_trailing_rule("trading_position") == ("ma20", "floating_profit")


# ---------------------------------------------------------------------------
# 2. evaluate_trailing_stop_raise pure semantics
# ---------------------------------------------------------------------------


def test_evaluate_trailing_stop_raise_moves_warning_before_structural_and_disaster() -> (
    None
):
    # Old warning is 10.20, new structural is 10.80 (> old warning!).
    # Calling structural_stop before warning_price would violate line order.
    policy = _sample_policy(
        warning_price="10.20",
        structural_stop="10.00",
        disaster_stop="9.50",
    )
    updated, adjustments = evaluate_trailing_stop_raise(
        policy,
        current_price=Decimal("11.50"),
        average_cost=Decimal("10.00"),
        trailing_price=Decimal("10.80004"),
        atr14=Decimal("0.20"),
        adjusted_at="2026-12-28T15:00:00+08:00",
        reason_detail="trade_date=2026-12-28",
    )
    assert [a.field for a in adjustments] == [
        "warning_price",
        "structural_stop",
        "disaster_stop",
    ]
    assert updated.structural_stop == Decimal("10.8000")
    assert updated.warning_price >= updated.structural_stop > updated.disaster_stop
    assert updated.disaster_stop == Decimal("10.5000")
    assert all(
        a.reason == "trailing_stop_raise:ma20 (trade_date=2026-12-28)"
        for a in adjustments
    )


def test_evaluate_trailing_stop_raise_no_op_cases() -> None:
    policy = _sample_policy()
    stamp = "2026-12-28T15:00:00+08:00"

    # Underwater (current_price <= average_cost)
    updated, adj = evaluate_trailing_stop_raise(
        policy,
        current_price=Decimal("10.50"),
        average_cost=Decimal("10.50"),
        trailing_price=Decimal("10.20"),
        atr14=Decimal("0.20"),
        adjusted_at=stamp,
    )
    assert updated == policy and adj == ()

    # Trailing line <= current structural_stop (never lowers)
    updated, adj = evaluate_trailing_stop_raise(
        policy,
        current_price=Decimal("11.00"),
        average_cost=Decimal("10.00"),
        trailing_price=Decimal("9.80"),
        atr14=Decimal("0.20"),
        adjusted_at=stamp,
    )
    assert updated == policy and adj == ()

    # Trailing line >= current_price (never forces instant breakdown)
    updated, adj = evaluate_trailing_stop_raise(
        policy,
        current_price=Decimal("10.50"),
        average_cost=Decimal("10.00"),
        trailing_price=Decimal("10.50"),
        atr14=Decimal("0.20"),
        adjusted_at=stamp,
    )
    assert updated == policy and adj == ()

    # above_pressure without pressure_price -> fail-closed
    pressure_policy = _sample_policy(trailing_activation="above_pressure")
    updated, adj = evaluate_trailing_stop_raise(
        pressure_policy,
        current_price=Decimal("11.50"),
        average_cost=Decimal("10.00"),
        trailing_price=Decimal("10.50"),
        atr14=Decimal("0.20"),
        adjusted_at=stamp,
        pressure_price=None,
    )
    assert updated == pressure_policy and adj == ()

    # above_pressure with close <= pressure -> no-op
    updated, adj = evaluate_trailing_stop_raise(
        pressure_policy,
        current_price=Decimal("11.50"),
        average_cost=Decimal("10.00"),
        trailing_price=Decimal("10.50"),
        atr14=Decimal("0.20"),
        adjusted_at=stamp,
        pressure_price=Decimal("11.50"),
    )
    assert updated == pressure_policy and adj == ()

    # Missing/non-positive inputs -> fail-closed
    updated, adj = evaluate_trailing_stop_raise(
        policy,
        current_price=None,
        average_cost=Decimal("10.00"),
        trailing_price=Decimal("10.50"),
        atr14=Decimal("0.20"),
        adjusted_at=stamp,
    )
    assert updated == policy and adj == ()

    # Policy without trailing_reference -> no-op
    no_ref = _sample_policy(trailing_reference=None)
    updated, adj = evaluate_trailing_stop_raise(
        no_ref,
        current_price=Decimal("11.50"),
        average_cost=Decimal("10.00"),
        trailing_price=Decimal("10.50"),
        atr14=Decimal("0.20"),
        adjusted_at=stamp,
    )
    assert updated == no_ref and adj == ()


# ---------------------------------------------------------------------------
# 3. Migration 025 & persistence lifecycle scoping
# ---------------------------------------------------------------------------


def test_stop_policy_adjustments_migration_and_persistence(tmp_path: Path) -> None:
    db_path = tmp_path / "trailing.duckdb"
    with DuckDBStore(db_path) as store:
        exists = store.connection.execute(
            """SELECT COUNT(*) FROM information_schema.tables
               WHERE table_name = 'stop_policy_adjustments'"""
        ).fetchone()
        assert exists and exists[0] == 1

        t1 = datetime(2026, 12, 18, 15, 0, tzinfo=CST)
        t2 = datetime(2026, 12, 21, 15, 0, tzinfo=CST)
        t_reopen = datetime(2026, 12, 25, 14, 57, tzinfo=CST)

        adj1 = StopPolicyAdjustment(
            stop_policy_id="hb:2026-12-18:600018.SH",
            field="structural_stop",
            previous_value=Decimal("5.8500"),
            new_value=Decimal("5.9250"),
            reason="trailing_stop_raise:ma20",
            adjusted_at=t1.isoformat(),
        )
        id1 = record_policy_adjustment(
            store.connection,
            account_id=ACCOUNT_ID,
            symbol="600018.SH",
            position_role="trading_position",
            adjustment=adj1,
            adjusted_at=t1,
        )
        # Idempotent insert
        id1_dup = record_policy_adjustment(
            store.connection,
            account_id=ACCOUNT_ID,
            symbol="600018.SH",
            position_role="trading_position",
            adjustment=adj1,
            adjusted_at=t1,
        )
        assert id1 == id1_dup

        adj2 = StopPolicyAdjustment(
            stop_policy_id="hb:2026-12-21:600018.SH",
            field="structural_stop",
            previous_value=Decimal("5.9250"),
            new_value=Decimal("5.9815"),
            reason="trailing_stop_raise:ma20",
            adjusted_at=t2.isoformat(),
        )
        record_policy_adjustment(
            store.connection,
            account_id=ACCOUNT_ID,
            symbol="600018.SH",
            position_role="trading_position",
            adjustment=adj2,
            adjusted_at=t2,
        )

        # Validation rejects naive datetime and unknown field
        with pytest.raises(ValueError, match="timezone-aware"):
            record_policy_adjustment(
                store.connection,
                account_id=ACCOUNT_ID,
                symbol="600018.SH",
                position_role="trading_position",
                adjustment=adj2,
                adjusted_at=datetime(2026, 12, 22, 15, 0),
            )
        with pytest.raises(ValueError, match="field"):
            record_policy_adjustment(
                store.connection,
                account_id=ACCOUNT_ID,
                symbol="600018.SH",
                position_role="trading_position",
                adjustment=StopPolicyAdjustment(
                    stop_policy_id="hb:bad",
                    field="unknown_line",
                    previous_value=Decimal("1"),
                    new_value=Decimal("2"),
                    reason="bad",
                    adjusted_at=t2.isoformat(),
                ),
                adjusted_at=t2,
            )

        # Active lifecycle sees highest raised structural_stop
        lines = latest_policy_lines(
            store.connection,
            account_id=ACCOUNT_ID,
            symbol="600018.SH",
            position_role="trading_position",
            since=datetime(2026, 12, 17, 14, 57, tzinfo=CST),
        )
        assert lines["structural_stop"] == Decimal("5.9815")

        # Reopened position after t2 ignores stale adjustments
        lines_reopened = latest_policy_lines(
            store.connection,
            account_id=ACCOUNT_ID,
            symbol="600018.SH",
            position_role="trading_position",
            since=t_reopen,
        )
        assert lines_reopened == {}

        # Trajectory listing is newest-first
        rows = list_policy_adjustments(
            store.connection, account_id=ACCOUNT_ID, symbol="600018.SH", limit=10
        )
        assert len(rows) == 2
        assert rows[0]["new_value"] == "5.9815"
        assert rows[1]["new_value"] == "5.9250"


# ---------------------------------------------------------------------------
# 4. Multi-day heartbeat persistence + monotonic up-only + EXIT trigger
# ---------------------------------------------------------------------------


def test_heartbeat_trailing_stop_raise_persists_and_triggers_exit(
    tmp_path: Path,
) -> None:
    db_path = _make_heartbeat_db(
        tmp_path, planned_invalidation="9.00", cost_price="10.00"
    )
    binding = _binding()
    with DuckDBStore(db_path, read_only=True) as store:
        resolved = resolve_portfolio(
            connection=store.connection,
            binding=binding,
            trade_date=date(2026, 9, 16),
            as_of=datetime(2026, 9, 16, 15, 0, tzinfo=CST),
        )
    assert resolved.snapshot is not None
    snapshot = resolved.snapshot

    # Day 1 (close): close=11.50 > cost(10), ma20=10.80 > planned(9.00) -> raises!
    d1_now = datetime(2026, 9, 16, 15, 0, tzinfo=CST)
    r1 = _compute_stop_rulings(
        portfolio_snapshot=snapshot,
        database=db_path,
        account_id=ACCOUNT_ID,
        trade_date="2026-09-16",
        signal_input_rows={
            HELD_SYMBOL: {
                "code": HELD_SYMBOL,
                "close": 11.50,
                "ma20": 10.80,
                "atr": 0.20,
            }
        },
        profiles={HELD_SYMBOL: {"planned_invalidation": "9.00", "thesis_id": "t1"}},
        now=d1_now,
        session="close",
    )[HELD_SYMBOL]
    assert r1["structural_stop"] == pytest.approx(10.80)
    assert r1["stop_raised_from_initial"] is True
    assert r1["trailing_reference"] == "ma20"
    assert any(a["field"] == "structural_stop" for a in r1["trailing_adjustments"])

    # Day 2 (intraday): higher ma20 must NOT raise intraday, but must load Day 1's 10.80
    d2_now = datetime(2026, 9, 17, 10, 30, tzinfo=CST)
    r2 = _compute_stop_rulings(
        portfolio_snapshot=snapshot,
        database=db_path,
        account_id=ACCOUNT_ID,
        trade_date="2026-09-17",
        signal_input_rows={
            HELD_SYMBOL: {
                "code": HELD_SYMBOL,
                "close": 12.00,
                "ma20": 11.10,
                "atr": 0.20,
            }
        },
        profiles={HELD_SYMBOL: {"planned_invalidation": "9.00", "thesis_id": "t1"}},
        now=d2_now,
        session="intraday",
    )[HELD_SYMBOL]
    assert r2["structural_stop"] == pytest.approx(10.80)
    assert r2["trailing_adjustments"] == []
    assert r2["stop_raised_from_initial"] is True

    # Day 3 (close): ma20 drops to 10.40 -> structural_stop stays at 10.80 (monotonic!)
    d3_now = datetime(2026, 9, 18, 15, 0, tzinfo=CST)
    r3 = _compute_stop_rulings(
        portfolio_snapshot=snapshot,
        database=db_path,
        account_id=ACCOUNT_ID,
        trade_date="2026-09-18",
        signal_input_rows={
            HELD_SYMBOL: {
                "code": HELD_SYMBOL,
                "close": 11.20,
                "ma20": 10.40,
                "atr": 0.20,
            }
        },
        profiles={HELD_SYMBOL: {"planned_invalidation": "9.00", "thesis_id": "t1"}},
        now=d3_now,
        session="close",
    )[HELD_SYMBOL]
    assert r3["structural_stop"] == pytest.approx(10.80)
    assert r3["trailing_adjustments"] == []

    # Day 4 (close): close drops to 10.60 (< 10.80 - 0.06 breach_buf) without minute bars
    # -> confirmed_breakdown -> exit_available -> EXIT item attributed to trailing_stop_raise
    d4_now = datetime(2026, 9, 21, 15, 0, tzinfo=CST)
    rulings_d4 = _compute_stop_rulings(
        portfolio_snapshot=snapshot,
        database=db_path,
        account_id=ACCOUNT_ID,
        trade_date="2026-09-21",
        signal_input_rows={
            HELD_SYMBOL: {
                "code": HELD_SYMBOL,
                "close": 10.60,
                "ma20": 10.40,
                "atr": 0.20,
            }
        },
        profiles={HELD_SYMBOL: {"planned_invalidation": "9.00", "thesis_id": "t1"}},
        now=d4_now,
        session="close",
    )
    r4 = rulings_d4[HELD_SYMBOL]
    assert r4["position_stop_state"] == "confirmed_breakdown"
    assert r4["position_action"] == "exit_available"
    assert r4["stop_raised_from_initial"] is True

    items, cands = build_stop_exit_items(
        stop_rulings=rulings_d4,
        portfolio_snapshot=snapshot,
        source_gate=_gate("2026-09-21"),
        generated_at=d4_now,
        run_id="test-run",
        trade_date="2026-09-21",
    )
    assert len(items) == 1
    assert "trailing_stop_raise" in cands[0]["reason_codes"]
    assert cands[0]["trailing_stop_raised"] is True

    # Also verify reduce attribution helper sets trailing_stop_raised when raised
    reduce_rulings = {
        HELD_SYMBOL: {
            **r4,
            "position_stop_state": "suspected_breakdown",
            "position_action": "prepare_reduce_trading",
            "role": "trading_position",
        }
    }
    _ritems, rcands = build_stop_reduce_items(
        stop_rulings=reduce_rulings,
        portfolio_snapshot=snapshot,
        source_gate=_gate("2026-09-21"),
        generated_at=d4_now,
        run_id="test-run",
        trade_date="2026-09-21",
        risk_budget=Decimal("1000"),
    )
    if rcands:
        assert "trailing_stop_raise" in rcands[0]["reason_codes"]
        assert rcands[0]["trailing_stop_raised"] is True


# ---------------------------------------------------------------------------
# 5. Dashboard GET-only endpoint tests
# ---------------------------------------------------------------------------


def test_dashboard_stop_adjustments_endpoint_and_read_only(tmp_path: Path) -> None:
    db_path = tmp_path / "dash.duckdb"
    with DuckDBStore(db_path) as store:
        t1 = datetime(2026, 12, 18, 15, 0, tzinfo=CST)
        record_policy_adjustment(
            store.connection,
            account_id="paper-account-001",
            symbol="600018.SH",
            position_role="trading_position",
            adjustment=StopPolicyAdjustment(
                stop_policy_id="hb:2026-12-18:600018.SH",
                field="structural_stop",
                previous_value=Decimal("5.8500"),
                new_value=Decimal("5.9250"),
                reason="trailing_stop_raise:ma20",
                adjusted_at=t1.isoformat(),
            ),
            adjusted_at=t1,
        )
        record_policy_adjustment(
            store.connection,
            account_id="other-account",
            symbol="000001.SZ",
            position_role="core_position",
            adjustment=StopPolicyAdjustment(
                stop_policy_id="hb:2026-12-18:000001.SZ",
                field="structural_stop",
                previous_value=Decimal("10.0000"),
                new_value=Decimal("10.5000"),
                reason="trailing_stop_raise:ma60",
                adjusted_at=t1.isoformat(),
            ),
            adjusted_at=t1,
        )

    config = DashboardConfig(
        database_path=db_path,
        project_root=tmp_path,
        daily_reports_root=tmp_path / "daily",
        static_root=tmp_path / "static",
    )
    client = TestClient(create_app(config))

    resp = client.get(
        "/api/v2/account/stop-adjustments?account_id=paper-account-001&symbol=600018.SH"
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["row_count"] == 1
    assert body["truncated"] is False
    row = body["adjustments"][0]
    assert row["symbol"] == "600018.SH"
    assert row["field"] == "structural_stop"
    assert row["previous_value"] == pytest.approx(5.85)
    assert row["new_value"] == pytest.approx(5.925)
    assert row["reason"] == "trailing_stop_raise:ma20"

    # Write method must be rejected
    post_resp = client.post("/api/v2/account/stop-adjustments", json={})
    assert post_resp.status_code == 405
    assert post_resp.json()["error"]["code"] == "v2_read_only"


def test_dashboard_stop_adjustments_legacy_db_returns_empty(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute("CREATE TABLE holding_accounts (account_id VARCHAR)")
    con.close()

    config = DashboardConfig(
        database_path=db_path,
        project_root=tmp_path,
        daily_reports_root=tmp_path / "daily",
        static_root=tmp_path / "static",
    )
    client = TestClient(create_app(config))
    resp = client.get("/api/v2/account/stop-adjustments?account_id=paper-account-001")
    assert resp.status_code == 200
    assert resp.json() == {"row_count": 0, "truncated": False, "adjustments": []}
