"""P0-2 (TODO.md:98) guards: one vocabulary, one direction, one adapter.

These tests pin the contract-entry vocabularies introduced by the DTO
single-sourcing pass and the ledger -> contracts lot adapter.  They fail if a
module re-invents a literal copy of a contracts vocabulary or if the adapter
drops a field on the way across the layer boundary.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

import pytest

from panfeng.contracts import (
    BUY_DIRECTION_ACTIONS,
    HORIZON_ALIASES,
    POSITION_LOT_ROLES,
    POSITION_ROLE_ALIASES,
    SELL_DIRECTION_ACTIONS,
    T_LEG_ACTIONS,
    ActionType,
    CandidateClassification,
    DecisionStatus,
    EvidenceStatus,
    MarketRegime,
    PositionLot,
    Session,
    Side,
    canonical_holding_horizon,
    canonical_position_role,
)
from panfeng.portfolio.ledger import (
    Lot,
    canonical_position_role as ledger_canonical_position_role,
    lot_to_position_lot,
)


# ---------------------------------------------------------------------------


def test_side_vocabulary_is_the_only_one():
    assert {side.value for side in Side} == {"buy", "sell"}


def test_session_vocabulary_covers_trading_and_automation_modes():
    assert {session.value for session in Session} == {
        "preopen",
        "intraday",
        "close",
        "offline",
        "review",
    }


def test_market_regime_vocabulary():
    assert {regime.value for regime in MarketRegime} == {"trend", "range", "weak"}


def test_direction_subsets_membership():
    assert BUY_DIRECTION_ACTIONS == {
        ActionType.OPEN,
        ActionType.ADD,
        ActionType.POSITIVE_T,
    }
    assert SELL_DIRECTION_ACTIONS == {
        ActionType.REDUCE,
        ActionType.EXIT,
        ActionType.INVERSE_T,
    }
    assert T_LEG_ACTIONS == {ActionType.POSITIVE_T, ActionType.INVERSE_T}
    assert not BUY_DIRECTION_ACTIONS & SELL_DIRECTION_ACTIONS


def test_orders_side_sets_derive_from_contracts_without_t_legs():
    # orders.py refuses T actions outright, so its buy/sell sets must exclude
    # the T legs while still deriving from the contracts subsets.
    from panfeng.execution import orders

    assert orders._BUY_ACTIONS == BUY_DIRECTION_ACTIONS - T_LEG_ACTIONS
    assert orders._SELL_ACTIONS == SELL_DIRECTION_ACTIONS - T_LEG_ACTIONS
    assert orders._T_ACTIONS == T_LEG_ACTIONS
    assert orders._CLAIM_ACTIONS == BUY_DIRECTION_ACTIONS | SELL_DIRECTION_ACTIONS


def test_execution_plan_side_sets_use_the_full_directions():
    from panfeng.reports import execution_plan

    assert execution_plan._BUY_ACTIONS == BUY_DIRECTION_ACTIONS
    assert execution_plan._SELL_ACTIONS == SELL_DIRECTION_ACTIONS


def test_anomaly_sell_group_keeps_the_observation_posture():
    from panfeng.reports import anomaly

    assert anomaly.BUY_ACTION_TYPES == BUY_DIRECTION_ACTIONS
    # temporary_exit_watch is an observation posture presented on the sell
    # side; it must not leak into the contracts direction subset itself.
    assert anomaly.SELL_ACTION_TYPES == SELL_DIRECTION_ACTIONS | {
        ActionType.TEMPORARY_EXIT_WATCH
    }
    assert ActionType.TEMPORARY_EXIT_WATCH not in SELL_DIRECTION_ACTIONS


def test_role_vocabulary_long_forms_with_short_aliases():
    assert POSITION_LOT_ROLES == {"core_position", "trading_position"}
    assert POSITION_ROLE_ALIASES == {
        "core": "core_position",
        "trading": "trading_position",
    }
    assert canonical_position_role("core") == "core_position"
    assert canonical_position_role("trading_position") == "trading_position"
    # The contracts normaliser is lenient (unknown passes through for callers
    # that only normalise); the ledger wrapper is the strict gate.
    assert canonical_position_role("mystery") == "mystery"
    with pytest.raises(ValueError):
        ledger_canonical_position_role("mystery")
    with pytest.raises(ValueError):
        ledger_canonical_position_role(123)  # type: ignore[arg-type]


def test_horizon_alias_long_position_normalises_to_cycle_position():
    assert HORIZON_ALIASES == {"long_position": "cycle_position"}
    assert canonical_holding_horizon("long_position") == "cycle_position"
    assert canonical_holding_horizon("swing_position") == "swing_position"


def test_position_lot_from_dict_normalises_aliases():
    lot = PositionLot.from_dict(
        {
            "object_type": "position_lot",
            "lot_id": "tx:lot",
            "account_id": "acc",
            "symbol": "600000.SH",
            "quantity": 100,
            "price": 10.0,
            "executed_at": "2026-10-16T15:00:00+08:00",
            "strategy_id": "s",
            "role": "core",
            "holding_horizon": "long_position",
            "reconciliation_source": "test",
            "reconciliation_status": "reconciled",
        }
    )
    assert lot.role == "core_position"
    assert lot.holding_horizon == "cycle_position"


# ---------------------------------------------------------------------------


def _make_lot(**overrides) -> Lot:
    fields: dict[str, Any] = dict(
        quantity=500,
        price=Decimal("10.37"),
        executed_at=datetime(2026, 10, 16, 15, 0, tzinfo=timezone.utc),
        role="core_position",
        strategy_id="ma5_pullback_right_side",
        reconciliation_source="real-ths-import",
        lot_id="tx-1:lot",
        available_on=date(2026, 10, 19),
        opened_quantity=500,
        account_id="paper-account-001",
        holding_horizon="swing_position",
        source_action_id="action-1",
        status="open",
    )
    fields.update(overrides)
    return Lot(**fields)


def test_lot_to_position_lot_projects_every_field():
    lot = _make_lot()
    projected = lot_to_position_lot(lot, symbol="600000.SH")

    assert isinstance(projected, PositionLot)
    assert projected.lot_id == "tx-1:lot"
    # The transaction_id convention matches the repository's own projection:
    # the lot id minus its ":lot" suffix.
    assert projected.transaction_id == "tx-1"
    assert projected.account_id == "paper-account-001"
    assert projected.symbol == "600000.SH"
    assert projected.quantity == 500
    assert projected.price == 10.37
    assert projected.executed_at == lot.executed_at
    assert projected.strategy_id == "ma5_pullback_right_side"
    assert projected.role == "core_position"
    assert projected.holding_horizon == "swing_position"
    assert projected.available_on == "2026-10-19"
    assert projected.opened_quantity == 500
    assert projected.status == "open"
    assert projected.source_action_id == "action-1"
    assert projected.reconciliation_source == "real-ths-import"
    assert projected.reconciliation_status == "reconciled"
    # Decimal money becomes the float-shaped canonical record, value-equal.
    assert projected.cost_basis == 10.37


def test_lot_to_position_lot_locked_lot_has_no_available_on():
    locked = _make_lot(available_on=None, opened_quantity=0)
    projected = lot_to_position_lot(locked, symbol="000001.SZ")
    assert projected.available_on is None
    assert projected.opened_quantity is None


def test_lot_to_position_lot_normalises_short_role_and_alias_horizon():
    # The raw ledger Lot does not canonicalise on construction (only
    # PortfolioTransaction does), so an alias spelling can reach the adapter --
    # the contract entry normalises it instead of refusing it.
    projected = lot_to_position_lot(
        _make_lot(role="core", holding_horizon="long_position"),
        symbol="600000.SH",
    )
    assert projected.role == "core_position"
    assert projected.holding_horizon == "cycle_position"


def test_lot_to_position_lot_rejects_out_of_vocabulary_values():
    with pytest.raises(ValueError):
        lot_to_position_lot(_make_lot(role="mystery"), symbol="600000.SH")
    with pytest.raises(ValueError):
        lot_to_position_lot(_make_lot(holding_horizon="mystery"), symbol="600000.SH")


# ---------------------------------------------------------------------------


def test_consumer_vocabularies_derive_from_contracts():
    # Every module that used to re-type these vocabularies as literals must
    # now derive them (same values; the point is a single source of truth).
    from panfeng.automation import heartbeat, v2_pipeline
    from panfeng.data import time_context
    from panfeng.reports import snapshot
    from panfeng.storage import duckdb_store

    assert heartbeat.SESSIONS == {s.value for s in Session}
    assert v2_pipeline._MODES == {s.value for s in Session}
    assert time_context.SESSIONS == {"preopen", "intraday", "close"}
    assert duckdb_store.REPORT_SESSIONS == {s.value for s in Session}
    assert duckdb_store.DECISION_STATUSES == {s.value for s in DecisionStatus}
    assert duckdb_store.CLASSIFICATIONS == {s.value for s in CandidateClassification}
    assert snapshot.CLASSIFICATIONS == {s.value for s in CandidateClassification}
    assert snapshot.PROBE_VALIDATION_STATUSES == {
        EvidenceStatus.AVAILABLE,
        EvidenceStatus.STALE,
        EvidenceStatus.UNAVAILABLE,
        EvidenceStatus.CONFLICT,
        EvidenceStatus.SINGLE_SOURCE,
    }


def test_review_stats_account_statistics_speak_the_canonical_roles():
    from panfeng.reports.review_stats import _core_vs_tactical

    positions = [
        {"role": "core_position", "realized_pnl": 100.0},
        {"role": "trading_position", "realized_pnl": -50.0},
    ]
    result = _core_vs_tactical(positions, min_samples=1)
    assert result["status"] == "ok"
    assert result["n"] == 2
    assert result["core_position"]["n"] == 1
    assert result["trading_position"]["n"] == 1

    # The invented third vocabulary is gone: "tactical" is not a role.
    with pytest.raises(ValueError):
        _core_vs_tactical([{"role": "tactical", "realized_pnl": "1.0"}], min_samples=1)
