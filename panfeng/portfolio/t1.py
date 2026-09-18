from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from panfeng.contracts import ActionType


@dataclass(frozen=True)
class T1Position:
    symbol: str
    sellable_quantity: int
    locked_quantity: int
    available_cash: Decimal


@dataclass(frozen=True)
class MarketSession:
    symbol: str
    as_of: object
    last_price: Decimal
    fee_rate: Decimal = Decimal("0")
    slippage_rate: Decimal = Decimal("0")
    max_liquidity_shares: int | None = None
    suspended: bool = False
    price_limit: str | None = None


@dataclass(frozen=True)
class TradeDecision:
    status: str
    approved_quantity: int
    reason_codes: tuple[str, ...]


def build_t1_position(snapshot, symbol: str) -> T1Position:
    position = snapshot.position(symbol)
    return T1Position(
        symbol,
        position.sellable_quantity if position else 0,
        position.locked_quantity if position else 0,
        snapshot.cash_balance,
    )


def propose_trade(
    state: T1Position, market: MarketSession, *, side: str, desired_quantity: int
) -> TradeDecision:
    if side not in {"buy", "sell"}:
        raise ValueError("side must be buy or sell")
    if (
        isinstance(desired_quantity, bool)
        or not isinstance(desired_quantity, int)
        or desired_quantity < 1
    ):
        raise ValueError("desired_quantity must be a positive integer")
    desired_quantity = (desired_quantity // 100) * 100
    if desired_quantity == 0:
        return TradeDecision("rejected", 0, ("below_round_lot",))
    if market.suspended:
        return TradeDecision("rejected", 0, ("suspended",))
    if side == "buy" and market.price_limit == "up":
        return TradeDecision("rejected", 0, ("limit_up_buy_blocked",))
    if side == "sell" and market.price_limit == "down":
        return TradeDecision("rejected", 0, ("limit_down_sell_blocked",))
    reasons: list[str] = []
    if side == "sell":
        quantity = min(desired_quantity, state.sellable_quantity)
        if quantity == 0:
            return TradeDecision("rejected", 0, ("insufficient_sellable_quantity",))
        if quantity < desired_quantity:
            reasons.append("sellable_quantity_cap")
        if (
            market.max_liquidity_shares is not None
            and quantity > market.max_liquidity_shares
        ):
            quantity = (market.max_liquidity_shares // 100) * 100
            reasons.append("liquidity_cap")
        return TradeDecision("proposed", quantity, tuple(reasons))
    unit = market.last_price * (Decimal("1") + market.fee_rate + market.slippage_rate)
    quantity = min(desired_quantity, int(state.available_cash / unit / 100) * 100)
    if quantity < desired_quantity:
        reasons.append("available_cash_cap")
    if (
        market.max_liquidity_shares is not None
        and quantity > market.max_liquidity_shares
    ):
        quantity = (market.max_liquidity_shares // 100) * 100
        reasons.append("liquidity_cap")
    return TradeDecision("proposed", quantity, tuple(dict.fromkeys(reasons)))


def validate_t_action(
    action: ActionType, *, state: T1Position, desired_quantity: int
) -> TradeDecision:
    if (
        isinstance(desired_quantity, bool)
        or not isinstance(desired_quantity, int)
        or desired_quantity < 1
    ):
        raise ValueError("desired_quantity must be a positive integer")
    desired_quantity = (desired_quantity // 100) * 100
    if desired_quantity == 0:
        return TradeDecision("rejected", 0, ("below_round_lot",))
    if (
        action in {ActionType.POSITIVE_T, ActionType.INVERSE_T}
        and state.sellable_quantity < desired_quantity
    ):
        return TradeDecision("rejected", 0, ("missing_sellable_base",))
    return TradeDecision("proposed", desired_quantity, ())
