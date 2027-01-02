"""Plan v2 §4 / P2: the read-only replay report for legacy fills."""

from __future__ import annotations

from decimal import Decimal

from tools.paper_price_replay_report import _touch_buy, replay_one


def _report(*, current_price: float = 5.95) -> dict:
    return {
        "report_id": "2026-12-17-intraday-x",
        "payload": {
            "execution_plans": [
                {
                    "symbol": "600018.SH",
                    "plan": {
                        "action_type": "open",
                        "action_source": None,
                        "entry_band": [5.8727, 5.95],
                        "pressure": 6.02,
                        "current_price": None,
                    },
                }
            ],
            "strategy_candidates": [
                {"code": "600018.SH", "current_price": current_price}
            ],
        },
    }


def test_replay_uses_the_production_formula() -> None:
    row = replay_one(
        report=_report(),
        symbol="600018.SH",
        bar=(Decimal("5.90"), Decimal("5.97"), Decimal("5.88"), Decimal("5.89")),
    )
    assert row["status"] == "ok"
    # clamp(round(5.95), ceil(5.8727), floor(5.95)) -> 5.95
    assert row["order_price"] == Decimal("5.95")
    # open 5.90 <= 5.95 -> gap-through fill at the open
    assert row["touch"] == "gap_open"
    assert row["fill_price"] == Decimal("5.90")


def test_touch_rules_gap_touch_and_miss() -> None:
    assert _touch_buy(Decimal("5.95"), Decimal("5.90"), Decimal("5.88")) == (
        "gap_open",
        Decimal("5.90"),
    )
    assert _touch_buy(Decimal("5.95"), Decimal("6.00"), Decimal("5.93")) == (
        "touched",
        Decimal("5.95"),
    )
    assert _touch_buy(Decimal("5.95"), Decimal("6.00"), Decimal("5.96")) == (
        "not_touched",
        None,
    )
