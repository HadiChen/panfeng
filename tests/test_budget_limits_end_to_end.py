"""P1-2: every over-limit scenario is refused through the whole chain.

TODO line 349 asks for the eight over-limit cases to be covered.  This file pins
each reachable one **through the chain** rather than only at the budget unit,
because a cap that the unit test honours but the chain ignores is worse than no
cap at all - it is a cap that lies.

Three of the eight asked-for cases are deliberately not tested here:

- 锁定仓过多 and 组合回撤超限 have no mechanism at all: no locked-quantity cap
  exists in the budget, and drawdown lives in the strategy/validation layer, not
  the portfolio budget.  Both need a policy field and a decision about where the
  number comes from - the same question TODO line 337 defers for every other
  cap.  A test for something that does not exist can only pass by lying.
- 亏损补仓 is unreachable through the chain because a *stricter* guard sits in
  front of it: the position state machine refuses to add to a held position at
  all (``holding`` forbids new entry), so the budget's below-cost check is
  defense in depth behind it.  ``test_adding_to_a_held_position_is_refused``
  pins that ordering, which is the honest thing to assert.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

from panfeng.portfolio.budget import BudgetPolicy
from tests.test_entry_levels_in_chain import candidate, run_chain


def policy(**overrides: Decimal) -> Any:
    values: dict[str, Decimal] = {
        "symbol_cap": Decimal("50000"),
        "strategy_cap": Decimal("50000"),
        "sector_cap": Decimal("50000"),
        "correlation_cap": Decimal("50000"),
        "hard_risk_cash_reserve": Decimal("1000"),
    }
    values.update(overrides)
    return BudgetPolicy(**values)


def decision(payload: dict[str, Any]) -> dict[str, Any]:
    return payload["account_constraints"]["budget_decisions"][0]


def test_cash_short_of_the_reserve_caps_the_order(tmp_path: Path) -> None:
    """现金不足: the order is cut to what the account can actually fund.

    4600 of cash minus the 1000 hard reserve leaves 3600, which at 10 a share
    is 3 round lots - not the 200 asked for.  The reserve is not available for
    orders, which is what makes it hard.
    """
    from panfeng.portfolio.ledger import LotLedger
    from tests.test_entry_levels_in_chain import GENERATED_AT

    poor = LotLedger(starting_cash=Decimal("4600"), calendar=None).snapshot_at(
        GENERATED_AT
    )
    payload = run_chain(tmp_path, cand=candidate(desired_quantity=20000), snapshot=poor)

    assert decision(payload)["status"] == "proposed"
    assert "available_cash_cap" in decision(payload)["reason_codes"]
    assert decision(payload)["proposed_quantity"] == 300


def test_cash_that_cannot_fund_one_lot_is_refused(tmp_path: Path) -> None:
    """Fewer than 100 shares of headroom is zero, not a fractional order."""
    from panfeng.portfolio.ledger import LotLedger

    poor = LotLedger(starting_cash=Decimal("1200"), calendar=None).snapshot_at(
        __import__(
            "tests.test_entry_levels_in_chain", fromlist=["GENERATED_AT"]
        ).GENERATED_AT
    )
    payload = run_chain(tmp_path, cand=candidate(desired_quantity=5000), snapshot=poor)

    assert decision(payload)["status"] == "rejected"
    assert "available_cash_cap" in decision(payload)["reason_codes"]
    assert decision(payload)["proposed_quantity"] == 0


def test_a_single_name_cannot_exceed_its_cap(tmp_path: Path) -> None:
    """单票超限: the symbol cap binds even with cash to spare."""
    payload = run_chain(
        tmp_path,
        cand=candidate(desired_quantity=5000),
        policy=policy(symbol_cap=Decimal("3000")),
    )

    assert decision(payload)["binding_cap"] == "symbol"
    assert "capped_by_symbol_exposure" in decision(payload)["reason_codes"]
    assert decision(payload)["proposed_quantity"] == 300


def test_a_sector_cannot_exceed_its_cap(tmp_path: Path) -> None:
    """行业超限: the sector bucket is its own ceiling, above the symbol."""
    payload = run_chain(
        tmp_path,
        cand=candidate(desired_quantity=5000),
        policy=policy(sector_cap=Decimal("2000")),
    )

    assert decision(payload)["binding_cap"] == "sector"
    assert "capped_by_sector_exposure" in decision(payload)["reason_codes"]
    assert decision(payload)["proposed_quantity"] == 200


def test_a_strategy_cannot_exceed_its_cap(tmp_path: Path) -> None:
    """策略超限: the strategy bucket is its own ceiling."""
    payload = run_chain(
        tmp_path,
        cand=candidate(desired_quantity=5000),
        policy=policy(strategy_cap=Decimal("1500")),
    )

    assert decision(payload)["binding_cap"] == "strategy"
    assert "capped_by_strategy_exposure" in decision(payload)["reason_codes"]
    assert decision(payload)["proposed_quantity"] == 100


def test_the_correlation_bucket_cannot_be_exceeded(tmp_path: Path) -> None:
    """高相关暴露：显式声明的相关性分组仍受 correlation_cap 约束。

    2026-12-30 起相关性帽只对显式 correlation_groups 生效（不再按板块兜底），
    所以候选必须带 correlation_id 才走这一档。
    """
    payload = run_chain(
        tmp_path,
        cand=candidate(desired_quantity=5000, correlation_id="container_pair"),
        policy=policy(correlation_cap=Decimal("2500")),
    )

    assert decision(payload)["binding_cap"] == "correlation"
    assert "capped_by_correlation_exposure" in decision(payload)["reason_codes"]
    assert decision(payload)["proposed_quantity"] == 200


def test_a_candidate_without_a_declared_group_skips_the_correlation_cap(
    tmp_path: Path,
) -> None:
    """未进任何显式分组：相关性档为 None，不被 20% 相关性帽误伤。"""

    payload = run_chain(
        tmp_path,
        cand=candidate(desired_quantity=100),
        policy=policy(correlation_cap=Decimal("1")),
    )

    assert decision(payload)["status"] == "proposed"
    assert decision(payload)["binding_cap"] != "correlation"
    assert "capped_by_correlation_exposure" not in decision(payload)["reason_codes"]
    headrooms = {
        entry["level"]: entry["headroom"]
        for entry in decision(payload).get("level_headrooms", ())
    }
    assert "correlation" in headrooms
    assert headrooms["correlation"] is None


def test_adding_to_a_held_position_is_refused_before_the_budget(tmp_path: Path) -> None:
    """亏损补仓 is guarded upstream, by a stricter rule.

    The state machine refuses to add to a held position at all, so the budget's
    below-cost check never fires here.  Asserting the *ordering* is the honest
    version of this case: the budget check exists as defense in depth, and the
    unit test for it stays in test_portfolio_budget.
    """
    from tests.test_t_legs_in_chain import held_snapshot

    payload = run_chain(
        tmp_path,
        cand=candidate(
            action_type="add",
            classification="confirmed_entry",
            desired_quantity=500,
            current_price=8.0,
            has_fresh_setup=False,
        ),
        snapshot=held_snapshot(),
    )

    assert payload["position_actions"][0]["action_type"] == "hold"
    assert (
        "position_state_holding_no_new_entry"
        in payload["position_actions"][0]["reason_codes"]
    )


def test_the_run_is_still_publishable_when_everything_is_capped(
    tmp_path: Path,
) -> None:
    """A cap is a refusal, not a failure: the run completes and says why.

    Capping must not degrade the whole day's report - the ladder narrows one
    order, the bundle still publishes, and the reason travels with it.
    """
    payload = run_chain(
        tmp_path,
        cand=candidate(desired_quantity=5000),
        policy=policy(symbol_cap=Decimal("3000")),
    )

    assert payload["data_integrity"]["status"] == "ready"
    # The chain runs to the end and hands the (narrowed) plan to review.
    assert payload["pipeline_stage"] == "review_pending"
    assert payload["execution_plans"][0]["plan"]["size"] == 300
    assert payload["execution_plan"]["reason_codes"]
