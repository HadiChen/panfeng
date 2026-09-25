"""P1-2/P1-4: a T is planned against the real account, or it is not a T.

Until this batch a ``positive_t`` or ``inverse_t`` candidate reached the budget
and was waved off with a generic ``t_action_execution_legs_required`` - the two
legs were never planned, so the report could not say what the T actually does,
and the one thing TODO insists on (验证现金、暴露和失败腿补偿语义) had nothing to
check.  The legs are now planned in the chain against the real account state,
and a T that cannot be grounded fails closed with the specific reason.

The budget side follows from what a T *is*: both legs are the same size and run
in the same session, so the net exposure change over the day is zero and the
real question is whether the account can fund the buy leg before the sell leg
settles.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from panfeng.portfolio.budget import BudgetContext, BudgetPolicy, propose_budget
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from tests.test_entry_levels_in_chain import (
    GENERATED_AT,
    SYMBOL,
    TZ,
    candidate,
    run_chain,
)
from tests.test_portfolio_budget import request


def _policy() -> BudgetPolicy:
    return BudgetPolicy(
        symbol_cap=Decimal("50000"),
        strategy_cap=Decimal("50000"),
        sector_cap=Decimal("50000"),
        correlation_cap=Decimal("50000"),
        hard_risk_cash_reserve=Decimal("1000"),
    )


def held_snapshot(
    *,
    trading: int = 500,
    core: int = 0,
    starting_cash: str = "100000",
) -> Any:
    """An account holding the tested symbol, optionally split by role."""
    ledger = LotLedger(starting_cash=Decimal(starting_cash), calendar=None)
    day = 21
    if trading:
        ledger.record(
            PortfolioTransaction(
                transaction_id="tx-trading",
                symbol=SYMBOL,
                side="buy",
                quantity=trading,
                price=Decimal("9"),
                executed_at=datetime(2026, 9, day, 10, 0, tzinfo=TZ),
                role="trading",
                strategy_id="trend_reclaim_vwap",
                reconciliation_source="broker_import",
                account_id="paper-account-001",
                holding_horizon="swing_position",
                source_action_id=None,
                fee=Decimal("0"),
            )
        )
    if core:
        ledger.record(
            PortfolioTransaction(
                transaction_id="tx-core",
                symbol=SYMBOL,
                side="buy",
                quantity=core,
                price=Decimal("9"),
                executed_at=datetime(2026, 9, day, 10, 30, tzinfo=TZ),
                role="core",
                strategy_id="trend_core",
                reconciliation_source="broker_import",
                account_id="paper-account-001",
                holding_horizon="cycle_position",
                source_action_id=None,
                fee=Decimal("0"),
            )
        )
    return ledger.snapshot_at(GENERATED_AT)


def t_candidate(**overrides: object) -> dict[str, object]:
    base = candidate(
        action_type="positive_t",
        classification="hold_manage",
        desired_quantity=500,
        current_price=10.0,
    )
    base.update(overrides)
    return base


# --------------------------------------------------------------------------- #
# In the chain
# --------------------------------------------------------------------------- #


def test_a_grounded_positive_t_reports_both_legs(tmp_path: Path) -> None:
    """Both legs, same size, buy first: that is what a positive T is."""
    payload = run_chain(tmp_path, cand=t_candidate(), snapshot=held_snapshot())

    cand = payload["strategy_candidates"][0]
    legs = cand["t_legs"]
    assert legs[0]["side"] == "buy"
    assert legs[1]["side"] == "sell"
    # The legs are matched: a T reverses part of a position, it does not
    # quietly become a reduction.
    assert legs[0]["quantity"] == legs[1]["quantity"] == 500
    # Buy first: cash goes out before it comes back.
    assert Decimal(legs[0]["cash_impact"]) < 0
    assert Decimal(legs[1]["cash_impact"]) > 0


def test_the_budget_confirms_the_buy_leg_and_leaves_exposure_alone(
    tmp_path: Path,
) -> None:
    """Net zero over the session, so the book does not double-count it."""
    payload = run_chain(tmp_path, cand=t_candidate(), snapshot=held_snapshot())

    decision = payload["account_constraints"]["budget_decisions"][0]
    assert decision["status"] == "proposed"
    assert decision["proposed_quantity"] == 500
    assert "t_legs_matched" in decision["reason_codes"]
    assert Decimal(decision["exposure_delta"]) == 0
    # The account does fund the buy leg before the sell leg settles.
    assert Decimal(decision["cash_delta"]) < 0


def test_a_t_without_a_sellable_base_fails_closed(tmp_path: Path) -> None:
    """A flat account has nothing to T against, and the report says which."""
    payload = run_chain(tmp_path, cand=t_candidate(), snapshot=held_snapshot(trading=0))

    assert "missing_sellable_base" in payload["position_actions"][0]["reason_codes"]
    assert payload["position_actions"][0]["executable"] is False
    assert payload["execution_plan"]["executable"] is False


def test_a_t_never_trades_against_a_core_lot(tmp_path: Path) -> None:
    """The core share of the sellable base is carved out before legs are matched.

    With 300 core and 800 trading shares held, the legs are matched on the 800
    trading ones even though 1100 shares are sellable in total - the same rule
    that keeps a trading sell from consuming a core lot, applied to the T's
    planning instead of only to its fills.
    """
    payload = run_chain(
        tmp_path,
        cand=t_candidate(desired_quantity=1100),
        snapshot=held_snapshot(trading=800, core=300),
    )

    legs = payload["strategy_candidates"][0]["t_legs"]
    assert legs[0]["quantity"] == legs[1]["quantity"] == 800


def test_a_t_without_a_price_says_so_rather_than_blaming_cash(tmp_path: Path) -> None:
    """A missing quote must not be reported as missing cash.

    With a zero price the two-leg machine cannot fund any buy leg and reports
    ``insufficient_cash`` — which sends whoever reads the report chasing cash
    when what is actually absent is the quote.
    """
    payload = run_chain(
        tmp_path,
        cand=t_candidate(current_price=None),
        snapshot=held_snapshot(),
    )

    assert "t_current_price_missing" in payload["position_actions"][0]["reason_codes"]
    assert "insufficient_cash" not in payload["position_actions"][0]["reason_codes"]


def test_a_t_the_cash_cannot_fund_is_refused(tmp_path: Path) -> None:
    """Cash is checked before the legs are matched, so this fails specifically.

    The account bought its 500 shares at 9 out of 4600, leaving 100 - not enough
    for one more lot of the buy leg at 10, which is exactly the case the
    two-leg machine is there to catch.
    """
    payload = run_chain(
        tmp_path,
        cand=t_candidate(),
        snapshot=held_snapshot(starting_cash="4600"),
    )

    assert "insufficient_cash" in payload["position_actions"][0]["reason_codes"]


# --------------------------------------------------------------------------- #
# The budget's own rule
# --------------------------------------------------------------------------- #


def _context(cash: str = "100000") -> BudgetContext:
    return BudgetContext(as_of=None, available_cash=Decimal(cash))


def _t_request(*, buy_leg: int | None = None) -> Any:
    from dataclasses import replace

    from panfeng.contracts import ActionType, Classification

    req = request(
        action_type=ActionType.POSITIVE_T,
        classification=Classification.HOLD_MANAGE,
        desired_quantity=500,
    )
    if buy_leg is None:
        return req
    return replace(req, t_buy_leg_quantity=buy_leg)


def test_a_t_without_legs_is_still_refused_by_the_budget() -> None:
    """No planned legs means no T, exactly as before this batch."""
    decision = propose_budget(_t_request(), _context(), _policy())

    assert decision.status == "rejected"
    assert decision.reason_codes == ("t_action_execution_legs_required",)


def test_a_t_with_legs_is_approved_at_the_leg_size() -> None:
    decision = propose_budget(_t_request(buy_leg=500), _context(), _policy())

    assert decision.status == "proposed"
    assert decision.proposed_quantity == 500
    assert "t_legs_matched" in decision.reason_codes
    # Net zero over the session: the legs are the same size and the same day.
    assert decision.exposure_delta == 0


def test_a_t_the_budget_cannot_fund_is_refused() -> None:
    """The reserve is respected: cash short of it does not fund the buy leg."""
    decision = propose_budget(_t_request(buy_leg=500), _context(cash="2000"), _policy())

    assert decision.status == "rejected"
    assert "t_action_insufficient_cash" in decision.reason_codes
