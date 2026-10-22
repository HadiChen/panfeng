"""P1-2: the budget ladder is the documented order, and total risk goes first.

``docs/v2/portfolio-and-capital-allocation.md`` §四 fixes the order:

    市场风险预算 -> 行业或主题预算 -> 策略预算 -> 个股预算 -> 核心仓/交易仓分配

with the rule that matters underneath it: 先确定总风险，再决定单票仓位；不能因为
某只股票的信号很强，就跳过组合约束.

What was actually there before this batch was a dict of four caps and an
unordered ``min``.  The numbers happened to be right - narrowing through
independent caps is the same as taking their minimum - but two things were
missing, and both are about the *portfolio* rather than the arithmetic:

- there was no total-risk level at all, so nothing above the single name ever
  said no;
- the order existed only as the dict's insertion order, so a decision could not
  show what each level allowed or which one was really in charge.

The tests below hold the order as a fact about the code, not as a comment.
"""

from __future__ import annotations

from decimal import Decimal

from panfeng.contracts import ActionType, Classification
from panfeng.portfolio.budget import (
    _BUDGET_LADDER,
    BudgetContext,
    BudgetPolicy,
    allocate_budget,
    propose_budget,
)
from tests.test_portfolio_budget import request


def policy(**overrides: Decimal | None) -> BudgetPolicy:
    # ``correlation_cap`` defaults to a level that cannot bind: today
    # ``correlation_id`` falls back to the symbol, so a tight correlation cap
    # would shadow every test that means to exercise another level.  The tests
    # that do exercise it set it explicitly.
    values: dict[str, Decimal | None] = {
        "symbol_cap": Decimal("20000"),
        "strategy_cap": Decimal("40000"),
        "sector_cap": Decimal("40000"),
        "correlation_cap": Decimal("1000000"),
        "hard_risk_cash_reserve": Decimal("0"),
        "market_risk_cap": None,
    }
    values.update(overrides)
    return BudgetPolicy(**values)  # type: ignore[arg-type]


def context(**overrides: object) -> BudgetContext:
    values: dict[str, object] = {
        "as_of": None,
        "available_cash": Decimal("100000"),
    }
    values.update(overrides)
    return BudgetContext(**values)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# The order itself
# --------------------------------------------------------------------------- #


def test_the_ladder_is_the_documented_order() -> None:
    """Total risk first, the single name last.

    Written out longhand so a reorder shows up as a diff in a test rather than
    as a silently different tie-break in production.
    """
    assert _BUDGET_LADDER == (
        "market_risk",
        "correlation",
        "sector",
        "strategy",
        "symbol",
    )


def test_every_level_reports_its_headroom_in_ladder_order() -> None:
    decision = propose_budget(request(), context(), policy())

    recorded = [name for name, _value in decision.level_headrooms]
    assert recorded == list(_BUDGET_LADDER)


def test_an_unset_ceiling_is_recorded_as_unset_not_as_unlimited() -> None:
    """``None`` must survive into the decision.

    Reading a missing ceiling as infinite would let the report say a level was
    satisfied when in fact nobody ever set one - a decision the operator never
    made, presented as if they had.
    """
    decision = propose_budget(request(), context(), policy())

    headrooms = dict(decision.level_headrooms)
    assert headrooms["market_risk"] is None
    # The four configured levels still carry numbers.
    assert headrooms["symbol"] == Decimal("20000")


# --------------------------------------------------------------------------- #
# Total risk decides before the single name
# --------------------------------------------------------------------------- #


def test_a_portfolio_ceiling_binds_above_a_generous_symbol_cap() -> None:
    """The point of the ladder: the portfolio says no, not the stock.

    The symbol cap would allow the whole order; the portfolio-wide ceiling is
    what stops it.  If the single name were consulted first, a strong signal
    could spend the portfolio's risk on itself.
    """
    decision = propose_budget(
        request(desired_quantity=100000),
        context(),
        policy(
            market_risk_cap=Decimal("5000"),
            symbol_cap=Decimal("20000"),
        ),
    )

    assert decision.binding_cap == "market_risk"
    assert "capped_by_market_risk_exposure" in decision.reason_codes
    # 5000 / 10 / 100 = 5 lots of 100.
    assert decision.proposed_quantity == 500


def test_an_exhausted_portfolio_leaves_nothing_for_the_stock() -> None:
    """Existing exposure eats the portfolio ceiling before the name is asked."""
    decision = propose_budget(
        request(desired_quantity=5000),
        context(symbol_exposure={"600000.SH": Decimal("6000")}),
        policy(market_risk_cap=Decimal("5000")),
    )

    assert decision.binding_cap == "market_risk"
    assert decision.proposed_quantity == 0
    assert decision.status == "rejected"


def test_the_portfolio_ceiling_counts_every_symbol_not_just_this_one() -> None:
    """Total risk is the sum of the book, so another name's exposure binds here."""
    decision = propose_budget(
        request(symbol="000001.SZ", desired_quantity=100000),
        context(symbol_exposure={"600000.SH": Decimal("8000")}),
        policy(market_risk_cap=Decimal("10000")),
    )

    assert decision.binding_cap == "market_risk"
    assert decision.proposed_quantity == 200


def test_without_a_portfolio_ceiling_the_ladder_still_holds() -> None:
    """Unset must not mean "the ladder is off".

    With no total-risk ceiling the lower levels still decide, exactly as they
    did before - the new level adds a constraint, it does not replace one.
    """
    decision = propose_budget(
        request(desired_quantity=100000),
        context(),
        policy(symbol_cap=Decimal("20000")),
    )

    assert decision.binding_cap == "symbol"
    assert decision.proposed_quantity == 2000


# --------------------------------------------------------------------------- #
# Ties bind upwards
# --------------------------------------------------------------------------- #


def test_a_tie_binds_to_the_higher_level() -> None:
    """When two levels allow the same amount, the higher one is in charge.

    Under the old unordered ``min`` a tie broke by dict insertion order, which
    happened to name the single name first.  Naming the symbol here would say
    the stock was the constraint when the sector said the same thing first -
    and the report would read as if the portfolio had nothing to do with it.
    """
    decision = propose_budget(
        request(desired_quantity=100000),
        context(),
        policy(sector_cap=Decimal("20000"), symbol_cap=Decimal("20000")),
    )

    assert decision.binding_cap == "sector"
    assert "capped_by_sector_exposure" in decision.reason_codes


def test_the_single_name_still_binds_when_it_is_the_tightest() -> None:
    """A tighter symbol cap is not masked by the reorder."""
    decision = propose_budget(
        request(desired_quantity=100000),
        context(),
        policy(sector_cap=Decimal("40000"), symbol_cap=Decimal("3000")),
    )

    assert decision.binding_cap == "symbol"
    assert decision.proposed_quantity == 300


# --------------------------------------------------------------------------- #
# The fifth level: core before new money
# --------------------------------------------------------------------------- #


def test_core_maintenance_is_served_before_a_new_entry() -> None:
    """The ladder's last level is an ordering, not a ceiling.

    核心仓/交易仓分配 is realized here as *who is served first*: topping up a
    core position outranks a fresh trading entry at the same classification.
    """
    core = request(
        symbol="600000.SH",
        core_maintenance=True,
        # ``confirmed_entry`` is the only classification that may emit ``add``;
        # the priority that matters here is ``core_maintenance``, not the
        # classification.
        action_type=ActionType.ADD,
        classification=Classification.CONFIRMED_ENTRY,
    )
    fresh = request(
        symbol="000001.SZ",
        action_type=ActionType.OPEN,
        classification=Classification.CONFIRMED_ENTRY,
    )
    tight = context(available_cash=Decimal("6000"))

    decisions = allocate_budget((fresh, core), tight, policy())

    # Decisions come back in input order, so index 0 is the fresh entry even
    # though the core top-up was served first.
    assert decisions[0].status == "proposed"
    assert decisions[1].status == "proposed"
    # The core top-up got its whole order; the fresh entry is what was squeezed
    # down to the cash that was left.  Reversing the service order would have
    # left the core position under-funded while a new position opened in full.
    assert decisions[1].proposed_quantity == 500
    assert decisions[0].proposed_quantity == 100
