"""P1-6: the report answers about holdings before it answers about purchases.

Two properties carry the section and both are asserted rather than assumed:

1. **Holdings are never crowded out.**  The opportunity cap applies to
   opportunities only, so a candidate-rich day cannot shorten the part of the
   report that describes risk already taken.
2. **Missing inputs are reported, not filled.**  The failure mode worth
   guarding is not a blank field but a *stale* value quietly standing in for a
   live one, so every unsourced field is named and a holding with any of them
   is not executable.

The monitoring checks are also layered by what the lot is, and the tests pin
that too: a trading lot watched on the thesis, or a core lot watched on VWAP,
would bury the signal that matters under checks that do not apply.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.reports.positions import (
    DEFAULT_MAX_OPPORTUNITIES,
    build_holding_view,
    order_report,
)


TZ = timezone.utc
SYMBOL = "600000.SH"


def ts(day: int, hour: int = 10) -> datetime:
    return datetime(2026, 9, day, hour, tzinfo=TZ)


def calendar() -> TradingCalendar:
    return TradingCalendar(
        {
            "2026-09-21": ("close",),
            "2026-09-22": ("preopen", "intraday", "close"),
            "2026-09-23": ("preopen", "intraday", "close"),
        }
    )


def buy(
    tx_id: str,
    *,
    day: int = 21,
    quantity: int = 300,
    price: str = "10",
    role: str = "trading",
    horizon: str = "swing_position",
) -> PortfolioTransaction:
    return PortfolioTransaction(
        transaction_id=tx_id,
        symbol=SYMBOL,
        side="buy",
        quantity=quantity,
        price=Decimal(price),
        executed_at=ts(day),
        role=role,
        strategy_id="swing_trade",
        reconciliation_source="broker_import",
        account_id="paper-account-001",
        holding_horizon=horizon,
        source_action_id=None,
        fee=Decimal("0"),
    )


def snapshot(*transactions: PortfolioTransaction, at_day: int = 22):
    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=calendar())
    for item in transactions:
        ledger.record(item)
    return ledger.snapshot_at(ts(at_day, 15))


FULL_EVIDENCE = {
    "price": Decimal("11"),
    "ma5": Decimal("10.8"),
    "ma20": Decimal("10.5"),
    "ma60": Decimal("10.2"),
    "vwap": Decimal("10.9"),
    "structure_stage": "trend_extension",
}


def view(**overrides: object):
    evidence = dict(FULL_EVIDENCE)
    action = {"action_type": "hold", "position_state": "holding"}
    if "evidence" in overrides:
        evidence = overrides.pop("evidence")  # type: ignore[assignment]
    if "action" in overrides:
        action = overrides.pop("action")  # type: ignore[assignment]
    return build_holding_view(
        snapshot(buy("tx-base", **overrides)),  # type: ignore[arg-type]
        symbol=SYMBOL,
        action=action,
        evidence=evidence,
    )


# --------------------------------------------------------------------------- #
# The fields the report owes about a holding
# --------------------------------------------------------------------------- #


def test_a_holding_carries_everything_the_report_owes() -> None:
    """Role, horizon, stage, price, cost, P&L, quantities and the averages."""
    view_ = view()

    assert view_.symbol == SYMBOL
    assert view_.role == "trading_position"
    assert view_.holding_horizon == "swing_position"
    assert view_.structure_stage == "trend_extension"
    assert view_.price == Decimal("11")
    assert view_.cost_per_share == Decimal("10")
    # 300 shares bought at 10, marked at 11.
    assert view_.unrealized_pnl == Decimal("300")
    assert view_.total_quantity == 300
    assert view_.sellable_quantity == 300
    assert view_.locked_quantity == 0
    assert view_.ma5 == Decimal("10.8")
    assert view_.ma20 == Decimal("10.5")
    assert view_.ma60 == Decimal("10.2")


def test_a_lot_bought_today_is_not_yet_sellable() -> None:
    """The quantities have to reflect T+1, not just the total."""
    view_ = build_holding_view(
        snapshot(buy("tx-today", day=22), at_day=22),
        symbol=SYMBOL,
        action={"action_type": "hold"},
        evidence=dict(FULL_EVIDENCE),
    )

    assert view_.total_quantity == 300
    assert view_.sellable_quantity == 0
    assert view_.locked_quantity == 300


def test_the_action_and_the_state_reach_the_report() -> None:
    view_ = view(action={"action_type": "reduce", "position_state": "temporary_exit"})

    assert view_.action_type == "reduce"
    assert view_.position_state == "temporary_exit"


def test_a_position_that_is_not_held_is_refused() -> None:
    """The report describes holdings; asking about a flat symbol is a mistake."""
    with pytest.raises(ValueError, match="no held position"):
        build_holding_view(
            snapshot(),
            symbol=SYMBOL,
            action={},
            evidence=dict(FULL_EVIDENCE),
        )


# --------------------------------------------------------------------------- #
# Missing inputs are named, never filled
# --------------------------------------------------------------------------- #


def test_a_missing_price_makes_the_holding_not_executable() -> None:
    evidence = {key: value for key, value in FULL_EVIDENCE.items() if key != "price"}
    view_ = view(evidence=evidence)

    assert view_.price is None
    assert view_.unrealized_pnl is None
    assert view_.executable is False
    assert "price_missing" in view_.unknowns


def test_a_missing_structure_stage_is_named() -> None:
    evidence = {
        key: value for key, value in FULL_EVIDENCE.items() if key != "structure_stage"
    }
    view_ = view(evidence=evidence)

    assert view_.structure_stage is None
    assert "structure_stage_missing" in view_.unknowns


def test_unknowns_are_scoped_to_what_the_lot_is_watched_on() -> None:
    """A missing MA20 matters for a core lot and not for a tactical one.

    Flagging every absent field on every lot would produce a list long enough
    that the one line which matters gets skipped.
    """
    trading_evidence = {
        key: value for key, value in FULL_EVIDENCE.items() if key != "ma20"
    }
    trading = view(evidence=trading_evidence)
    assert "ma20_missing" not in trading.unknowns

    core = build_holding_view(
        snapshot(buy("tx-core", role="core", horizon="cycle_position")),
        symbol=SYMBOL,
        action={"action_type": "hold"},
        evidence={key: value for key, value in FULL_EVIDENCE.items() if key != "ma20"},
    )
    assert "ma20_missing" in core.unknowns


def test_a_missing_ma5_matters_for_a_trading_lot() -> None:
    evidence = {key: value for key, value in FULL_EVIDENCE.items() if key != "ma5"}
    view_ = view(evidence=evidence)

    assert "ma5_missing" in view_.unknowns
    assert view_.executable is False


def test_a_missing_vwap_matters_for_a_trading_lot() -> None:
    evidence = {key: value for key, value in FULL_EVIDENCE.items() if key != "vwap"}
    view_ = view(evidence=evidence)

    assert "vwap_missing" in view_.unknowns


def test_a_complete_holding_is_executable() -> None:
    assert view().unknowns == ()
    assert view().executable is True


def test_serialisation_keeps_unknowns_distinguishable_from_zero() -> None:
    """``None`` survives; a consumer must not read it as a measured zero."""
    evidence = {key: value for key, value in FULL_EVIDENCE.items() if key != "price"}
    payload = view(evidence=evidence).to_dict()

    assert payload["price"] is None
    assert payload["unrealized_pnl"] is None
    assert payload["executable"] is False
    assert payload["unknowns"]


# --------------------------------------------------------------------------- #
# Monitoring is layered by what the lot is
# --------------------------------------------------------------------------- #


def test_a_long_term_lot_is_watched_on_the_thesis_and_the_daily_structure() -> None:
    view_ = view(role="trading", horizon="cycle_position")

    assert view_.monitoring[:2] == ("research_thesis", "daily_structure")


def test_a_core_lot_is_watched_on_the_averages_and_the_sector() -> None:
    view_ = view(role="core", horizon="cycle_position")

    for dimension in ("ma20_ma60", "sector_relative_strength", "top_risk"):
        assert dimension in view_.monitoring


def test_a_trading_lot_is_watched_on_the_intraday_tape() -> None:
    view_ = view(role="trading", horizon="swing_position")

    for dimension in ("vwap", "ma5", "volume", "intraday_low"):
        assert dimension in view_.monitoring


def test_a_lot_bought_today_is_watched_on_the_unlock_and_the_gap() -> None:
    view_ = build_holding_view(
        snapshot(buy("tx-today", day=22), at_day=22),
        symbol=SYMBOL,
        action={"action_type": "hold"},
        evidence=dict(FULL_EVIDENCE),
    )

    for dimension in ("t1_unlock", "gap_risk", "invalidation"):
        assert dimension in view_.monitoring


def test_monitoring_order_is_stable() -> None:
    """Two runs must describe the same position the same way."""
    assert (
        view(role="core", horizon="cycle_position").monitoring
        == view(role="core", horizon="cycle_position").monitoring
    )


# --------------------------------------------------------------------------- #
# Holdings first, opportunities capped
# --------------------------------------------------------------------------- #


def test_holdings_come_first() -> None:
    report = order_report(
        holdings=[view()],
        opportunities=[{"candidate_id": "c1"}],
    )
    keys = list(report)
    assert keys.index("holdings") < keys.index("opportunities")


def test_the_cap_applies_to_opportunities_only() -> None:
    """A busy day of candidates must not shorten the holdings section."""
    holdings = [view(), view(), view()]
    opportunities = [{"candidate_id": f"c{index}"} for index in range(10)]

    report = order_report(holdings=holdings, opportunities=opportunities)

    assert len(report["holdings"]) == 3
    assert len(report["opportunities"]) == DEFAULT_MAX_OPPORTUNITIES
    assert report["suppressed_opportunities"] == 8


def test_holdings_are_listed_even_with_no_opportunities() -> None:
    report = order_report(holdings=[view()], opportunities=[])

    assert len(report["holdings"]) == 1
    assert report["opportunities"] == []
    assert report["suppressed_opportunities"] == 0


def test_holdings_with_unknowns_are_called_out() -> None:
    """The report says which holdings it could not fully describe."""
    evidence = {key: value for key, value in FULL_EVIDENCE.items() if key != "price"}
    incomplete = view(evidence=evidence)

    report = order_report(holdings=[incomplete, view()], opportunities=[])

    assert report["holdings_with_unknowns"] == [SYMBOL]


def test_a_custom_cap_is_honoured() -> None:
    report = order_report(
        holdings=[],
        opportunities=[{"candidate_id": f"c{index}"} for index in range(5)],
        max_opportunities=1,
    )

    assert len(report["opportunities"]) == 1
    assert report["suppressed_opportunities"] == 4


def test_a_zero_cap_suppresses_everything() -> None:
    report = order_report(
        holdings=[view()],
        opportunities=[{"candidate_id": "c1"}],
        max_opportunities=0,
    )

    assert report["opportunities"] == []
    assert report["suppressed_opportunities"] == 1
    assert len(report["holdings"]) == 1


@pytest.mark.parametrize("bad", [-1, True, "2", 1.5])
def test_an_invalid_cap_is_refused(bad) -> None:
    with pytest.raises(ValueError, match="max_opportunities"):
        order_report(holdings=[], opportunities=[], max_opportunities=bad)


def test_the_report_is_research_only() -> None:
    assert order_report(holdings=[], opportunities=[])["research_only"] is True
    assert view().research_only is True


def test_the_same_holding_serialises_the_same_way_twice() -> None:
    first = view().to_dict()
    second = view().to_dict()

    assert first == second
