"""P1-5: entry levels exist in the chain, and a runaway price is refused.

Two things are pinned here and they are the same story from both ends.

**The gap.** The signal input row carries every ingredient of an entry band -
close, MA5, MA20, the 20-day low and high, the prior high, both distances and
RSI - but never a band itself, and nothing in the v2 chain computed one.  The
buy side therefore reached ``ActionPlan`` with no levels on every run and was
refused with ``required_action_levels_missing``.  ``compute_risk_levels`` had
existed all along, called only by the retired v1 rule scanner.

**The product rule.** A strong stock can be perfectly healthy and still have
left its low-risk entry behind.  The band must then stay where the plan put it
and the trade must be refused - never widened upward to reach a price that has
run away.

The guard is asserted as an inequality on real numbers rather than by reading
the implementation: whatever else changes, ``entry_band.high`` must stay below
the current price once the entry is gone.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from panfeng.automation.v2_pipeline import (
    build_v2_candidates_from_signal_input,
    run_minimal_v2_pipeline,
)
from panfeng.contracts import ActionPlan, ActionType, Classification, DecisionStatus
from panfeng.contracts import EvidenceStatus, RiskOverlay, SetupType, SourceGate
from panfeng.contracts import StructureStage
from panfeng.portfolio.budget import BudgetContext, BudgetPolicy
from panfeng.risk.levels import (
    MISSED_LOW_RISK_ENTRY_MA5_PCT,
    compute_risk_levels,
)


TZ = timezone(timedelta(hours=8))
TRADE_DATE = "2026-09-22"
GENERATED_AT = datetime(2026, 9, 22, 7, 30, tzinfo=TZ)
SYMBOL = "600000.SH"

ROOT = Path(__file__).resolve().parents[1]
REAL_INPUT = (
    ROOT
    / "data"
    / "reports"
    / "automation"
    / "2026-09-23"
    / "2026-09-23-close-20260923T100557000000Z"
    / "signal-input-final.json"
)


def row(**overrides: object) -> dict[str, object]:
    """A minimal signal-input row: only what the level computation reads."""
    base: dict[str, object] = {
        "code": SYMBOL,
        "name": "test",
        "trade_date": TRADE_DATE,
        "close": 10.0,
        "ma5": 9.9,
        "ma20": 10.0,
        "ma60": 9.5,
        "low_20": 9.0,
        "high_20": 11.0,
        "prior_high_20": 10.2,
        "distance_ma20_pct": 0.0,
        "distance_ma5_pct": 1.0,
        "rsi14": 55.0,
        "invalidation_price": 9.0,
        "pressure": 11.0,
        # ``build_v2_candidates_from_signal_input`` skips any row without these
        # two: an artifact old enough to lack them does not claim the
        # structure/setup capability.  A fixture that omits them produces no
        # candidate at all rather than a malformed one.
        "ma5_slope_pct_5d": 0.4,
        "ma20_slope_pct_5d": 0.2,
        "ma60_slope_pct_5d": 0.1,
        "ma_convergence_score": 1.0,
        "market_regime": "trend",
        "sector_stage": "strengthening",
    }
    base.update(overrides)
    return base


# --------------------------------------------------------------------------- #
# The level computation itself
# --------------------------------------------------------------------------- #


def test_the_band_is_anchored_by_setup() -> None:
    """Pullback anchors on MA5, breakout on the prior high, everything else MA20.

    The breakout case uses a close above the prior high because that is what a
    breakout *is*: with price below it there is no band to speak of, which the
    next test covers.
    """
    pullback = compute_risk_levels(row(), setup="range_pullback")
    assert pullback["entry_band"]["low"] == pytest.approx(9.9 * 0.99, abs=1e-4)

    breakout = compute_risk_levels(row(close=10.3), setup="trend_breakout")
    assert breakout["entry_band"]["low"] == pytest.approx(10.2 * 0.995, abs=1e-4)

    other = compute_risk_levels(row(), setup="trend_reclaim_vwap")
    assert other["entry_band"]["low"] == pytest.approx(10.0 * 0.99, abs=1e-4)


def test_chase_is_forbidden_above_the_structural_top_not_the_clamped_one() -> None:
    """The two numbers differ, and the difference is what refuses a chase.

    ``entry_band.high`` is clamped to the close so the band never asks for more
    than today's market.  ``chase_forbidden_above`` is the unclamped anchor, so
    a price that has run past the plan sits above it and is refused.
    """
    # A close inside the band: above the anchor's lower edge, below its top.
    levels = compute_risk_levels(row(close=10.05), setup="trend_reclaim_vwap")

    anchor_top = 10.0 * 1.02
    assert levels["chase_forbidden_above"] == pytest.approx(anchor_top, abs=1e-4)
    # Close is below the structural top, so the band is clamped to the close.
    assert levels["entry_band"]["high"] == pytest.approx(10.05, abs=1e-4)
    assert levels["entry_band"]["high"] < levels["chase_forbidden_above"]


def test_a_price_already_past_the_plan_gets_an_unwidden_band() -> None:
    """The guard, stated as an inequality on the numbers."""
    levels = compute_risk_levels(row(close=11.0), setup="trend_reclaim_vwap")

    assert levels["entry_band"]["high"] < 11.0
    assert 11.0 > levels["chase_forbidden_above"]


def test_a_band_is_not_invented_when_price_is_below_its_own_anchor() -> None:
    """A band whose top is under its bottom is not a band.

    When price sits below the anchor, buying "near support" would mean buying
    above the market.  Reporting no band is the honest answer; a fabricated one
    would be a level nobody can trade.
    """
    levels = compute_risk_levels(row(close=9.0), setup="trend_reclaim_vwap")

    assert levels["entry_band"] is None
    # The structural top is still computable and still meaningful.
    assert levels["chase_forbidden_above"] == pytest.approx(10.0 * 1.02, abs=1e-4)


def test_missing_close_leaves_both_the_band_and_the_top_unavailable() -> None:
    levels = compute_risk_levels({"ma20": 10.0}, setup="trend_reclaim_vwap")

    assert levels["entry_band"] is None
    assert levels["chase_forbidden_above"] is None


# --------------------------------------------------------------------------- #
# The product rule: the low-risk entry can be missed
# --------------------------------------------------------------------------- #


def test_a_stock_far_from_ma5_reports_a_missed_low_risk_entry() -> None:
    levels = compute_risk_levels(
        row(close=10.6, ma5=10.0, distance_ma5_pct=MISSED_LOW_RISK_ENTRY_MA5_PCT)
    )

    assert levels["missed_low_risk_entry"] is True


def test_a_stock_near_ma5_is_not_reported_as_missed() -> None:
    levels = compute_risk_levels(
        row(close=10.1, ma5=10.0, distance_ma5_pct=MISSED_LOW_RISK_ENTRY_MA5_PCT - 0.1)
    )

    assert levels["missed_low_risk_entry"] is False


def test_an_unknown_distance_is_not_reported_as_missed() -> None:
    """No evidence must not read as "the entry is gone" either."""
    levels = compute_risk_levels(row(distance_ma5_pct=None))

    assert levels["missed_low_risk_entry"] is False


# --------------------------------------------------------------------------- #
# The levels reach the candidate
# --------------------------------------------------------------------------- #


def test_a_signal_input_row_produces_a_candidate_with_levels() -> None:
    """The wiring that was missing: the row has inputs, the candidate has levels."""
    candidates = build_v2_candidates_from_signal_input({"rows": [row()]})

    assert candidates, "a row must produce a candidate"
    candidate = candidates[0]
    assert candidate["entry_band"] is not None
    assert candidate["chase_forbidden_above"] == pytest.approx(10.0 * 1.02, abs=1e-4)
    assert candidate["missed_low_risk_entry"] is False


def test_an_explicit_row_level_wins_over_a_derived_one() -> None:
    """The row is what the risk layer assessed; do not second-guess it."""
    candidates = build_v2_candidates_from_signal_input(
        {"rows": [row(invalidation_price=8.5, pressure=12.25)]}
    )

    candidate = candidates[0]
    assert candidate["invalidation"] == 8.5
    assert candidate["pressure"] == 12.25


def test_a_runaway_row_reaches_the_candidate_flagged() -> None:
    candidates = build_v2_candidates_from_signal_input(
        {"rows": [row(close=11.0, ma5=10.0, distance_ma5_pct=10.0)]}
    )

    assert candidates[0]["missed_low_risk_entry"] is True


@pytest.mark.skipif(not REAL_INPUT.is_file(), reason="shipped signal input is absent")
def test_the_shipped_signal_input_now_yields_entry_levels() -> None:
    """Real bytes: the buying side has levels it previously never had."""
    payload = json.loads(REAL_INPUT.read_text(encoding="utf-8"))
    candidates = build_v2_candidates_from_signal_input(payload)

    assert candidates
    for candidate in candidates:
        # Every candidate now carries a structural top it can be refused above.
        forbidden = candidate["chase_forbidden_above"]
        assert isinstance(forbidden, float)
        price = candidate["current_price"]
        assert isinstance(price, (int, float)) and not isinstance(price, bool)

        band = candidate["entry_band"]
        if band is None:
            continue
        assert isinstance(band, dict)
        high = band["high"]
        assert isinstance(high, float)

        # The guard, on real numbers: a band never reaches past the plan to
        # meet a price that has run away.
        assert high <= forbidden + 1e-9
        if float(price) > forbidden:
            assert high < float(price)


# --------------------------------------------------------------------------- #
# The contract refuses the chase
# --------------------------------------------------------------------------- #


def _action_plan(**overrides: object) -> ActionPlan:
    values: dict[str, object] = {
        "action_type": ActionType.OPEN,
        "classification": Classification.CONFIRMED_ENTRY,
        "decision_status": DecisionStatus.READY,
        "structure_stage": StructureStage.TREND_EXTENSION,
        "setup_type": SetupType.TREND_RECLAIM_VWAP,
        "risk_overlay": RiskOverlay.NONE,
        "evidence_status": EvidenceStatus.AVAILABLE,
        "generated_at": GENERATED_AT,
        "as_of": GENERATED_AT,
        "source": "test",
        "data_date": TRADE_DATE,
        "confidence": 1.0,
        "is_hard_constraint": False,
        "evidence_refs": ("evidence:test",),
    }
    values.update(overrides)
    return ActionPlan(**values)  # type: ignore[arg-type]


def test_a_price_above_the_forbidden_level_is_refused_by_the_contract() -> None:
    plan = _action_plan(
        entry_band=(9.9, 10.2),
        pressure=11.0,
        invalidation=9.0,
        no_chase=True,
        current_price=11.5,
        chase_forbidden_above=10.2,
    )

    assert "chase_forbidden" in plan.reason_codes
    assert plan.executable is False


def test_a_price_inside_the_forbidden_level_is_left_alone() -> None:
    plan = _action_plan(
        entry_band=(9.9, 10.2),
        pressure=11.0,
        invalidation=9.0,
        no_chase=True,
        current_price=10.0,
        chase_forbidden_above=10.2,
    )

    assert "chase_forbidden" not in plan.reason_codes


# --------------------------------------------------------------------------- #
# The chain refuses the buy
# --------------------------------------------------------------------------- #


def _gate() -> SourceGate:
    return SourceGate(
        gate_id=f"source-gate:{TRADE_DATE}",
        status=EvidenceStatus.AVAILABLE,
        reason="sources available",
        evidence_refs=("fact:2026-09-22",),
    )


def _policy() -> BudgetPolicy:
    return BudgetPolicy(
        symbol_cap=Decimal("50000"),
        strategy_cap=Decimal("50000"),
        sector_cap=Decimal("50000"),
        correlation_cap=Decimal("50000"),
        hard_risk_cash_reserve=Decimal("1000"),
    )


def candidate(**overrides: object) -> dict[str, object]:
    """A flat-account buy candidate: no position, so the gate stays out of it."""
    base: dict[str, object] = {
        "candidate_id": f"{SYMBOL}:{TRADE_DATE}:trend_reclaim_vwap",
        "code": SYMBOL,
        "structure_stage": "trend_extension",
        "setup_type": "trend_reclaim_vwap",
        "setup_status": "signal",
        "classification": "confirmed_entry",
        # 生产候选真实带 market_regime；批次 60 的组合层仓位总闸读它。
        # trend 档 cap=1.0，不改变本 fixture 的 sizing 语义。
        "market_regime": "trend",
        "action_type": "open",
        "entry_band": [9.9, 10.2],
        "pressure": 11.0,
        "invalidation": 9.0,
        "current_price": 10.0,
        "role": "trading",
        "strategy_id": "trend_reclaim_vwap",
        "evidence_refs": ["evidence:test"],
        "has_position": False,
    }
    base.update(overrides)
    return base


def run_chain(
    tmp_path: Path,
    *,
    cand: dict[str, object],
    snapshot: Any | None = None,
    policy: Any | None = None,
    tradability: Any | None = None,
) -> dict[str, Any]:
    """Run the chain and hand back the decision payload.

    Typed loosely because the assertions walk the heterogeneous report the
    pipeline publishes.  ``snapshot`` overrides the default flat account so a
    test can hold a position; ``policy`` overrides the budget caps.
    """
    from panfeng.portfolio.ledger import LotLedger

    if snapshot is None:
        snapshot = LotLedger(
            starting_cash=Decimal("100000"),
            calendar=None,
        ).snapshot_at(GENERATED_AT)
    result = run_minimal_v2_pipeline(
        run_id=f"{TRADE_DATE}-close-entry-levels",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "c" * 64,
        source_gate=_gate(),
        output_dir=tmp_path,
        candidate_provider=lambda: (cand,),
        portfolio_snapshot=snapshot,
        budget_context=BudgetContext(
            as_of=GENERATED_AT, available_cash=snapshot.cash_balance
        ),
        budget_policy=policy if policy is not None else _policy(),
        tradability=tradability,
    )
    return result.bundle.to_dict()["payload"]


def test_a_missed_low_risk_entry_is_labelled_not_vetoed(tmp_path: Path) -> None:
    """It is a label, not a refusal.

    The product requirement is to *show* that the low-risk entry is gone and
    refuse to widen the band — not to veto the trade.  Refusing is
    ``chase_forbidden_above``'s job, and it asks the precise question: is the
    price inside the band the plan allows?

    A veto here would bite exactly where the band is still valid: MA5=10 /
    MA20=11 / price 10.8 is eight percent above MA5 yet still under MA20,
    which is a recovering pullback rather than an extended chase.
    """
    payload = run_chain(tmp_path, cand=candidate(missed_low_risk_entry=True))

    assert payload["strategy_candidates"][0]["missed_low_risk_entry"] is True
    assert "missed_low_risk_entry" not in payload["position_actions"][0]["reason_codes"]


def test_a_normal_candidate_is_not_blocked_by_the_new_reason(tmp_path: Path) -> None:
    """The new reason must not leak onto ordinary candidates."""
    payload = run_chain(tmp_path, cand=candidate())

    assert "missed_low_risk_entry" not in payload["position_actions"][0]["reason_codes"]


def test_a_dict_shaped_band_reaches_the_execution_plan(tmp_path: Path) -> None:
    """The real producer emits ``{"low": x, "high": y}``; the chain must read it.

    ``compute_risk_levels`` / ``build_v2_candidates_from_signal_input`` carry the
    band as a mapping, while older fixtures carried a bare pair.  A parser that
    only accepted the sequence form silently dropped every real candidate's band,
    so every open action failed ``required_action_levels_missing`` and the paper
    account could never fill.  This pins both shapes through the whole chain.
    """
    payload = run_chain(
        tmp_path,
        cand=candidate(entry_band={"low": 9.9, "high": 10.2}),
    )

    plan = payload["execution_plans"][0]["plan"]
    assert plan["entry_band"] == [9.9, 10.2]
    assert "required_action_levels_missing" not in plan["reason_codes"]
    assert (
        "required_action_levels_missing"
        not in payload["position_actions"][0]["reason_codes"]
    )


def test_a_real_shaped_pending_buy_crosses_the_paper_order_boundary(
    tmp_path: Path,
) -> None:
    """The producer shape and execution state must work together, not separately."""
    from panfeng.execution.orders import PaperAccountState, build_paper_orders

    payload = run_chain(
        tmp_path,
        cand=candidate(entry_band={"low": 9.9, "high": 10.2}, desired_quantity=500),
    )
    plan = payload["execution_plans"][0]["plan"]
    assert plan["executable"] is False
    assert plan["reason_codes"] == ["execution_plan_pending"]
    assert plan["entry_band"] == [9.9, 10.2]

    state = PaperAccountState(
        account_id="paper-account-001",
        cash_available=Decimal("100000"),
        cash_reserved=Decimal("1000"),
        risk_budget=Decimal("2000"),
        used_risk_budget=Decimal("0"),
        max_positions=8,
    )
    batch = build_paper_orders(
        {"report_id": f"{TRADE_DATE}-close-entry-levels", **payload},
        account=state,
        policy=_policy(),
        trade_date=TRADE_DATE,
        session="close",
        created_at="2026-09-22T17:30:00+08:00",
    )
    assert [(order.symbol, order.quantity) for order in batch.orders] == [(SYMBOL, 500)]
    assert batch.rejections == ()


def test_the_chain_refuses_a_buy_whose_price_passed_the_forbidden_level(
    tmp_path: Path,
) -> None:
    """End to end: a runaway price is refused rather than chased."""
    payload = run_chain(
        tmp_path,
        cand=candidate(
            no_chase=True,
            current_price=11.5,
            chase_forbidden_above=10.2,
        ),
    )

    action = payload["position_actions"][0]
    assert "chase_forbidden" in action["reason_codes"]
    assert action["executable"] is False


def test_a_candidate_missing_its_band_is_still_refused_as_before(
    tmp_path: Path,
) -> None:
    """Anchoring a new reason must not weaken the older missing-levels guard."""
    payload = run_chain(
        tmp_path,
        cand=candidate(entry_band=None, pressure=None, invalidation=None),
    )

    action = payload["position_actions"][0]
    assert action["executable"] is False
    assert "required_action_levels_missing" in action["reason_codes"]
