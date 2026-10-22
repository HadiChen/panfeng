"""失败腿补偿核算测试（TODO 338 行，批次 7 两腿语义的复盘计量面）。"""

from __future__ import annotations

from typing import Any

import pytest

from panfeng.portfolio.leg_compensation import (
    SECOND_LEG_UNFILLED_EVENT,
    compute_leg_compensation,
)


def _leg(
    *,
    status: str,
    side: str,
    quantity: float | None = 100.0,
    price: float | None = 10.0,
    leg_role: str,
) -> dict[str, Any]:
    leg: dict[str, Any] = {"status": status, "side": side, "leg_role": leg_role}
    if quantity is not None:
        leg["quantity"] = quantity
    if price is not None:
        leg["price"] = price
    return leg


def _both_filled(t_kind: str = "positive_t") -> dict[str, Any]:
    return compute_leg_compensation(
        t_kind=t_kind,
        code="000426.SZ",
        trade_date="2026-10-14",
        first_leg=_leg(status="filled", side="buy", leg_role="first_leg"),
        second_leg=_leg(status="filled", side="sell", leg_role="second_leg"),
    )


# ---------------------------------------------------------------------------
# 语义
# ---------------------------------------------------------------------------


def test_both_legs_filled_is_net_zero_and_no_events() -> None:
    result = _both_filled()
    assert result["legs_complete"] is True
    assert result["net_exposure_quantity"] == 0.0
    assert result["unhedged_exposure_quantity"] == 0.0
    assert result["events"] == []


def test_positive_t_second_leg_unfilled_leaves_long_exposure() -> None:
    """正 T 先买后卖：卖出腿（第二腿）未成交 → 持仓照常入账、净多头暴露。"""
    result = compute_leg_compensation(
        t_kind="positive_t",
        code="000426.SZ",
        trade_date="2026-10-14",
        first_leg=_leg(status="filled", side="buy", leg_role="first_leg"),
        second_leg=_leg(status="unfilled", side="sell", leg_role="second_leg"),
    )
    assert result["legs_complete"] is False
    assert result["net_exposure_quantity"] == 100.0
    assert result["unhedged_exposure_quantity"] == 100.0
    assert SECOND_LEG_UNFILLED_EVENT in result["events"]
    # 复盘提示：照常入账 + T+1 不豁免 + 现金不虚拟补偿
    assert "T+1" in result["next_day_review_note"]


def test_inverse_t_second_leg_unfilled_leaves_short_exposure() -> None:
    """反 T 先卖后买：买回腿未成交 → 旧仓减掉的量未回补，净暴露为负。"""
    result = compute_leg_compensation(
        t_kind="inverse_t",
        code="000426.SZ",
        trade_date="2026-10-14",
        first_leg=_leg(status="filled", side="sell", leg_role="first_leg"),
        second_leg=_leg(status="unfilled", side="buy", leg_role="second_leg"),
    )
    assert result["net_exposure_quantity"] == -100.0
    assert result["unhedged_exposure_quantity"] == 100.0
    assert SECOND_LEG_UNFILLED_EVENT in result["events"]


def test_first_leg_unfilled_means_plan_not_started() -> None:
    result = compute_leg_compensation(
        t_kind="positive_t",
        code="000426.SZ",
        trade_date="2026-10-14",
        first_leg=_leg(status="unfilled", side="buy", leg_role="first_leg"),
        second_leg=_leg(status="unfilled", side="sell", leg_role="second_leg"),
    )
    assert result["legs_complete"] is False
    assert result["net_exposure_quantity"] == 0.0
    assert result["events"] == []
    assert "next_day_review_note" not in result


def test_second_leg_must_not_fill_alone() -> None:
    """禁伪造：第一腿未成交时第二腿不得已成交。"""
    with pytest.raises(ValueError, match="second leg must not be filled"):
        compute_leg_compensation(
            t_kind="positive_t",
            code="000426.SZ",
            trade_date="2026-10-14",
            first_leg=_leg(status="unfilled", side="buy", leg_role="first_leg"),
            second_leg=_leg(status="filled", side="sell", leg_role="second_leg"),
        )


def test_booked_legs_preserve_first_leg_settlement() -> None:
    """已成交腿照常入账：quantity/price 原样保留，供账本对账。"""
    result = _both_filled()
    booked = result["booked_legs"]
    assert booked[0]["status"] == "filled"
    assert booked[0]["quantity"] == 100.0
    assert booked[0]["price"] == 10.0
    assert booked[1]["status"] == "filled"


# ---------------------------------------------------------------------------
# fail-closed 校验
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"t_kind": "invalid_kind"},
        {"code": ""},
        {"trade_date": "not-a-date"},
    ],
)
def test_top_level_validation(kwargs: dict[str, Any]) -> None:
    params: dict[str, Any] = {
        "t_kind": "positive_t",
        "code": "000426.SZ",
        "trade_date": "2026-10-14",
        "first_leg": _leg(status="filled", side="buy", leg_role="first_leg"),
        "second_leg": _leg(status="filled", side="sell", leg_role="second_leg"),
    }
    params.update(kwargs)
    with pytest.raises(ValueError):
        compute_leg_compensation(**params)


def test_leg_validation() -> None:
    base: dict[str, Any] = {
        "t_kind": "positive_t",
        "code": "000426.SZ",
        "trade_date": "2026-10-14",
    }
    with pytest.raises(ValueError, match="status"):
        compute_leg_compensation(
            **base,
            first_leg=_leg(status="pending", side="buy", leg_role="first_leg"),
            second_leg=_leg(status="unfilled", side="sell", leg_role="second_leg"),
        )
    with pytest.raises(ValueError, match="leg_role"):
        compute_leg_compensation(
            **base,
            first_leg=_leg(status="filled", side="buy", leg_role="second_leg"),
            second_leg=_leg(status="filled", side="sell", leg_role="second_leg"),
        )
    with pytest.raises(ValueError, match="quantity"):
        compute_leg_compensation(
            **base,
            first_leg=_leg(
                status="filled", side="buy", quantity=None, leg_role="first_leg"
            ),
            second_leg=_leg(status="unfilled", side="sell", leg_role="second_leg"),
        )
    with pytest.raises(ValueError, match="price"):
        compute_leg_compensation(
            **base,
            first_leg=_leg(status="filled", side="buy", price=0, leg_role="first_leg"),
            second_leg=_leg(status="unfilled", side="sell", leg_role="second_leg"),
        )


def test_unfilled_leg_may_omit_quantity_and_price() -> None:
    result = compute_leg_compensation(
        t_kind="positive_t",
        code="000426.SZ",
        trade_date="2026-10-14",
        first_leg=_leg(status="filled", side="buy", leg_role="first_leg"),
        second_leg=_leg(
            status="unfilled",
            side="sell",
            quantity=None,
            price=None,
            leg_role="second_leg",
        ),
    )
    booked = result["booked_legs"][1]
    assert booked["quantity"] is None
    assert booked["price"] is None
