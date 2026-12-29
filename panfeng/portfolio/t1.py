from __future__ import annotations
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from typing import Any
from panfeng.contracts import ActionType, Side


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
    # 买入侧费率（佣金+过户费）。卖出侧费率单独给（印花税在卖侧），
    # 未给时回退到 fee_rate——保持既有测试与调用方的字节兼容。
    fee_rate: Decimal = Decimal("0")
    sell_fee_rate: Decimal | None = None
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
    if side not in frozenset(Side):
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


# --------------------------------------------------------------------------- #
# Batch 7: the two-leg plan behind positive T and inverse T.
#
# A T trade is two legs that are **not** assumed to fill together:
#   - positive T buys the mobile position first, then sells an equal or smaller
#     quantity of existing sellable lots once the move up is confirmed;
#   - inverse T sells sellable mobile lots first, then buys back lower.
#
# Two boundaries are load bearing here.  Only lots that are both sellable and
# non-core may be used - a T is a trading side manoeuvre - and with no sellable
# base there is no T at all rather than a fabricated one.
# --------------------------------------------------------------------------- #

POSITIVE_T = "positive_t"
INVERSE_T = "inverse_t"
_T_KINDS = (POSITIVE_T, INVERSE_T)

# The legs fill independently, so a plan whose first leg fills is not "done".
# That outcome is recorded instead of being assumed away.
SECOND_LEG_UNFILLED = "second_leg_unfilled"


LEG_PLANNED = "planned"
LEG_FILLED = "filled"
LEG_FAILED = "failed"
LEG_SKIPPED = "skipped"


@dataclass(frozen=True)
class PriceCondition:
    """What price a leg may trade at.

    Either a single ``limit_price`` or a ``band`` of (low, high).  A band whose
    low exceeds its high is nonsense and is rejected rather than silently
    swapped into something plausible.
    """

    limit_price: Decimal | None = None
    band: tuple[Decimal, Decimal] | None = None

    def __post_init__(self) -> None:
        if self.limit_price is None and self.band is None:
            raise ValueError("a price condition needs a limit_price or a band")
        if self.limit_price is not None and self.band is not None:
            raise ValueError("a price condition takes either a limit or a band")
        if self.band is not None:
            low, high = self.band
            if low > high:
                raise ValueError("entry band low must not exceed high")


@dataclass(frozen=True)
class TLeg:
    """One leg of a T trade, carrying everything a plan owes the operator.

    ``cash_impact`` and ``exposure_impact`` are signed: buying costs cash and
    adds exposure, selling does the reverse.  ``failure_reason`` and
    ``remedy`` stay empty until something goes wrong, at which point the leg is
    expected to say both what failed and what is to be done about it.
    """

    side: str
    quantity: int
    status: str = LEG_PLANNED
    price_condition: PriceCondition | None = None
    cash_impact: Decimal = Decimal("0")
    exposure_impact: Decimal = Decimal("0")
    failure_reason: str | None = None
    remedy: str | None = None


# Names match _ALLOWED_NEXT_DAY_PLANS in panfeng/reports/execution_plan.py - an
# overnight plan covers all three openings, not one opening chosen from three.
HIGH_OPEN = "high_open"
FLAT_OPEN = "flat_open"
LOW_OPEN = "low_open"
_NEXT_DAY_KINDS = (HIGH_OPEN, FLAT_OPEN, LOW_OPEN)


@dataclass(frozen=True)
class NextDayScenario:
    """One of the three next-day scenarios required for a new or locked lot.

    It must state what triggers it, what it waits for, what cancels it, what
    invalidates it, and when the lot becomes sellable.  Leaving any of those
    blank is how a position ends up being managed by improvisation later.
    """

    kind: str
    trigger: str
    wait: str
    cancel: str
    invalidation: str
    becomes_sellable: str

    def __post_init__(self) -> None:
        if self.kind not in _NEXT_DAY_KINDS:
            raise ValueError("scenario kind must be high_open, flat_open or low_open")
        for field in ("trigger", "wait", "cancel", "invalidation", "becomes_sellable"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"scenario {field} must be a non-empty string")


@dataclass(frozen=True)
class NextDayScenarios:
    """All three next-day scenarios.  A set missing one is not a plan."""

    gap_up: NextDayScenario
    flat_open: NextDayScenario
    gap_down: NextDayScenario

    def __post_init__(self) -> None:
        kinds = {self.gap_up.kind, self.flat_open.kind, self.gap_down.kind}
        if kinds != set(_NEXT_DAY_KINDS):
            raise ValueError("all three next-day scenarios are required")

    def as_tuple(self) -> tuple[NextDayScenario, ...]:
        return (self.gap_up, self.flat_open, self.gap_down)


def _fmt(value: Decimal) -> str:
    return f"{value:.2f}"


def build_next_day_scenarios(
    *,
    entry_band: tuple[Decimal, Decimal],
    pressure: Decimal,
    invalidation: Decimal,
    becomes_sellable: str = "T+1：次一交易日开盘起可卖",
) -> NextDayScenarios:
    """Derive the three mandated scenarios from the plan's own levels.

    The wording follows what batch 7 asks for: a high open has to say whether
    to take profit, hold or rotate; a flat open has to say what VWAP, MA5 and
    sector support need to look like; a low open has to say how to reduce, what
    invalidates it, and what happens to the locked lot.  Deriving them from the
    levels keeps the overnight plan consistent with the entry plan instead of
    letting the two drift apart.
    """

    low, high = entry_band
    return NextDayScenarios(
        gap_up=NextDayScenario(
            HIGH_OPEN,
            trigger=f"开盘高于 {_fmt(high)} 并逼近 {_fmt(pressure)}",
            wait="站稳压力位上方则持有或换手，逼近不破则兑现",
            cancel=f"冲高回落跌破 {_fmt(high)} 或日内 VWAP",
            invalidation=f"回落跌破 {_fmt(invalidation)} 视为兑现失败",
            becomes_sellable=becomes_sellable,
        ),
        flat_open=NextDayScenario(
            FLAT_OPEN,
            trigger=f"开盘落在 {_fmt(low)} 至 {_fmt(high)} 区间内",
            wait="观察日内 VWAP、MA5 与板块承接是否同步转强",
            cancel="板块同步转弱或 VWAP 持续失守",
            invalidation=f"跌破 {_fmt(invalidation)} 离场",
            becomes_sellable=becomes_sellable,
        ),
        gap_down=NextDayScenario(
            LOW_OPEN,
            trigger=f"开盘低于 {_fmt(low)}",
            wait="按计划减仓，锁定仓不追价，等解锁后再处理",
            cancel=f"收回 {_fmt(low)} 上方且放量",
            invalidation=f"跌破 {_fmt(invalidation)} 立即减仓",
            becomes_sellable=becomes_sellable,
        ),
    )


T_PLANNED = "planned"
T_FIRST_LEG_FILLED = "first_leg_filled"
T_COMPLETED = "completed"
T_SECOND_LEG_FAILED = "second_leg_failed"
T_CANCELLED = "cancelled"


@dataclass(frozen=True)
class TExecutionState:
    """Where a two-leg T actually stands.

    Legs fill independently, so filling the first leg advances the plan without
    completing it, and a second leg that never fills surfaces as its own state
    carrying a remedy instead of being quietly reported as done.
    """

    plan: TActionPlan
    status: str = T_PLANNED
    notes: tuple[str, ...] = ()

    def record_first_leg_filled(self) -> TExecutionState:
        if self.status != T_PLANNED:
            raise ValueError("the first leg can only be filled from a planned state")
        return replace(
            self,
            status=T_FIRST_LEG_FILLED,
            plan=replace(
                self.plan,
                first_leg=replace(self.plan.first_leg, status=LEG_FILLED),
            ),
            notes=(*self.notes, "first_leg_filled"),
        )

    def record_second_leg_filled(self) -> TExecutionState:
        if self.status != T_FIRST_LEG_FILLED:
            raise ValueError("the second leg can only fill after the first leg fills")
        return replace(
            self,
            status=T_COMPLETED,
            plan=replace(
                self.plan,
                second_leg=replace(self.plan.second_leg, status=LEG_FILLED),
            ),
            notes=(*self.notes, "second_leg_filled"),
        )

    def record_second_leg_failed(self, *, reason: str, remedy: str) -> TExecutionState:
        if self.status != T_FIRST_LEG_FILLED:
            raise ValueError("the second leg can only fail after the first leg fills")
        return replace(
            self,
            status=T_SECOND_LEG_FAILED,
            plan=replace(
                self.plan,
                second_leg=replace(
                    self.plan.second_leg,
                    status=LEG_FAILED,
                    failure_reason=reason,
                    remedy=remedy,
                ),
            ),
            notes=(*self.notes, f"second_leg_failed:{reason}"),
        )

    def cancel(self, *, reason: str) -> TExecutionState:
        return replace(
            self, status=T_CANCELLED, notes=(*self.notes, f"cancelled:{reason}")
        )


@dataclass(frozen=True)
class BuybackCommitment:
    """Mandatory buyback commitment attached to an ``inverse_t`` plan."""

    symbol: str
    quantity: int
    buyback_band: tuple[Decimal, Decimal] | None
    deadline: str
    committed_at: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "quantity": self.quantity,
            "buyback_band": (
                [format(self.buyback_band[0], "f"), format(self.buyback_band[1], "f")]
                if self.buyback_band is not None
                else None
            ),
            "deadline": self.deadline,
            "committed_at": self.committed_at,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class TActionPlan:
    kind: str
    first_leg: TLeg
    second_leg: TLeg
    second_leg_risk: tuple[str, ...]
    reason_codes: tuple[str, ...]
    executable: bool
    next_day: NextDayScenarios | None = None
    research_only: bool = True
    buyback_commitment: BuybackCommitment | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "kind": self.kind,
            "first_leg": {
                "side": self.first_leg.side,
                "quantity": self.first_leg.quantity,
                "cash_impact": str(self.first_leg.cash_impact),
                "exposure_impact": str(self.first_leg.exposure_impact),
                "status": self.first_leg.status,
            },
            "second_leg": {
                "side": self.second_leg.side,
                "quantity": self.second_leg.quantity,
                "cash_impact": str(self.second_leg.cash_impact),
                "exposure_impact": str(self.second_leg.exposure_impact),
                "status": self.second_leg.status,
            },
            "second_leg_risk": list(self.second_leg_risk),
            "reason_codes": list(self.reason_codes),
            "executable": self.executable,
            "research_only": self.research_only,
        }
        if self.buyback_commitment is not None:
            payload["buyback_commitment"] = self.buyback_commitment.to_dict()
        return payload


@dataclass(frozen=True)
class TRejection:
    kind: str
    reason_codes: tuple[str, ...]
    research_only: bool = True


def _affordable(*, market: MarketSession, cash: Decimal, desired: int) -> int:
    unit = market.last_price * (Decimal("1") + market.fee_rate + market.slippage_rate)
    if unit <= 0:
        return 0
    shares = int(cash / unit / 100) * 100
    return min(desired, max(shares, 0))


def buy_levels_are_coherent(
    *,
    entry_band: tuple[Decimal, Decimal] | None,
    pressure: Decimal | None,
    invalidation: Decimal | None,
) -> bool:
    """The buy leg must satisfy invalidation < entry_low <= entry_high < pressure.

    Levels that do not stack up leave no room between where the trade stops
    being wrong and where it stops being worth taking, so such a buy is not
    executable.  Sells do not depend on the entry band at all.
    """

    if entry_band is None or pressure is None or invalidation is None:
        return False
    low, high = entry_band
    return invalidation < low <= high < pressure


def _cash_and_exposure(
    *, side: str, quantity: int, market: MarketSession
) -> tuple[Decimal, Decimal]:
    """Signed (cash, exposure) effect of a leg traded at the current price."""

    notional = market.last_price * quantity
    if side == "buy":
        cost = notional * (Decimal("1") + market.fee_rate + market.slippage_rate)
        return -cost, notional
    # 卖出侧用卖出费率（印花税在卖侧）；未单独给时回退 fee_rate。
    sell_rate = (
        market.fee_rate if market.sell_fee_rate is None else market.sell_fee_rate
    )
    proceeds = notional * (Decimal("1") - sell_rate - market.slippage_rate)
    return proceeds, -notional


def build_t_action_plan(
    *,
    kind: str,
    state: T1Position,
    market: MarketSession,
    desired_quantity: int,
    sellable_core: int = 0,
    entry_band: tuple[Decimal, Decimal] | None = None,
    pressure: Decimal | None = None,
    invalidation: Decimal | None = None,
    next_day_scenarios: NextDayScenarios | None = None,
) -> TActionPlan | TRejection:
    """Plan the two legs of a positive or inverse T.

    A ``TRejection`` comes back whenever the T cannot be grounded: no sellable
    base, a suspended symbol, nothing affordable, or buy levels that do not
    stack up.  A T that cannot be traded is not a T, and pretending otherwise
    invents liquidity the account does not have.

    A plan missing any of the three next-day scenarios is still returned, but
    with ``executable=False`` - the same rule that keeps any new buy from being
    executable without a complete next-day plan.
    """

    if kind not in _T_KINDS:
        raise ValueError("kind must be positive_t or inverse_t")
    if (
        isinstance(desired_quantity, bool)
        or not isinstance(desired_quantity, int)
        or desired_quantity < 1
    ):
        raise ValueError("desired_quantity must be a positive integer")
    if (
        isinstance(sellable_core, bool)
        or not isinstance(sellable_core, int)
        or sellable_core < 0
    ):
        raise ValueError("sellable_core must be a non-negative integer")
    if entry_band is not None and entry_band[0] > entry_band[1]:
        return TRejection(kind, ("entry_band_inverted",))

    qty = (desired_quantity // 100) * 100
    if qty == 0:
        return TRejection(kind, ("below_round_lot",))
    if market.suspended:
        return TRejection(kind, ("suspended",))
    # Both kinds of T contain a buy leg, and a buy leg with incoherent levels
    # cannot be executed.
    if not buy_levels_are_coherent(
        entry_band=entry_band, pressure=pressure, invalidation=invalidation
    ):
        return TRejection(kind, ("invalid_buy_levels",))

    # A T may only trade against lots that are sellable and not core.
    tradeable = max(state.sellable_quantity - sellable_core, 0)
    if tradeable == 0:
        return TRejection(kind, ("missing_sellable_base",))

    reasons: list[str] = []
    sellable_leg_qty = min(qty, tradeable)
    if sellable_leg_qty < qty:
        reasons.append("sellable_quantity_cap")
    buy_leg_qty = _affordable(market=market, cash=state.available_cash, desired=qty)
    if buy_leg_qty < qty:
        reasons.append("available_cash_cap")
    if buy_leg_qty == 0:
        return TRejection(kind, tuple(dict.fromkeys((*reasons, "insufficient_cash"))))

    # The two legs must match in size.  A T reverses part of a position; it does
    # not quietly become a reduction, which is what happens when the sell leg is
    # left larger than the buy leg (for instance after cash capped the buy).
    leg_qty = min(sellable_leg_qty, buy_leg_qty)
    if leg_qty < sellable_leg_qty:
        reasons.append("leg_size_matched_to_buy")
    sellable_leg_qty = leg_qty
    buy_leg_qty = leg_qty

    def leg(side: str, quantity: int) -> TLeg:
        cash, exposure = _cash_and_exposure(side=side, quantity=quantity, market=market)
        condition = (
            PriceCondition(band=entry_band) if side == "buy" and entry_band else None
        )
        return TLeg(
            side=side,
            quantity=quantity,
            price_condition=condition,
            cash_impact=cash,
            exposure_impact=exposure,
        )

    if kind == POSITIVE_T:
        first_leg = leg("buy", buy_leg_qty)
        second_leg = leg("sell", sellable_leg_qty)
        commitment: BuybackCommitment | None = None
    else:
        first_leg = leg("sell", sellable_leg_qty)
        second_leg = leg("buy", buy_leg_qty)
        as_of_val = market.as_of
        if isinstance(as_of_val, datetime):
            committed_at = as_of_val.isoformat()
            trade_day = as_of_val.date().isoformat()
        else:
            committed_at = str(as_of_val)
            trade_day = committed_at[:10]
        commitment = BuybackCommitment(
            symbol=state.symbol,
            quantity=buy_leg_qty,
            buyback_band=entry_band,
            deadline=f"{trade_day}T14:57:00+08:00",
            committed_at=committed_at,
            reason="inverse_t_same_day_buyback",
        )

    if next_day_scenarios is None:
        reasons.append("next_day_scenarios_missing")

    return TActionPlan(
        kind=kind,
        first_leg=first_leg,
        second_leg=second_leg,
        second_leg_risk=(SECOND_LEG_UNFILLED,),
        reason_codes=tuple(dict.fromkeys(reasons)),
        executable=next_day_scenarios is not None,
        next_day=next_day_scenarios,
        buyback_commitment=commitment,
    )


@dataclass(frozen=True)
class TEvidence:
    """What a T decision is allowed to look at.

    Field names map onto evidence the pipeline already produces:
    ``reclaimed_vwap_or_ma5`` comes from last_above_intraday_vwap,
    ``fell_back_to_vwap_or_key_level`` from vwap_lost / closed_below_vwap,
    ``bearish_divergence`` from bearish_divergence, ``capital_escape_enhancing``
    from capital_escape_state being suspected or confirmed intraday, and
    ``sector_weakening`` from sector_retreat.
    """

    sellable_quantity: int = 0
    structure_invalidated: bool = False
    pullback_to_support: bool = False
    intraday_stopped_falling: bool = False
    reclaimed_vwap_or_ma5: bool = False
    sector_weakening: bool = False
    overextended: bool = False
    bearish_divergence: bool = False
    capital_escape_enhancing: bool = False
    fell_back_to_vwap_or_key_level: bool = False


def classify_t_action(evidence: TEvidence) -> ActionType | None:
    """Decide whether a T is warranted, and which kind.

    Returns ``None`` - meaning no T - far more often than it returns an action,
    and that is deliberate.  No sellable old lot means there is no T to do.  A
    failed structure means exit, not a T.  A strong trend with nothing turning
    is not a reason to sell.  And when both readings fire at once the path is
    not clear, so no_action beats a guess.
    """

    # Without a sellable old lot there is no T: fabricating one would claim
    # liquidity the account does not have.
    if evidence.sellable_quantity <= 0:
        return None
    # Core structure failed - that is an exit, never a T.
    if evidence.structure_invalidated:
        return None

    # Positive T: a base exists, price pulled back to support, the intraday fall
    # stopped, price reclaimed VWAP/MA5, and the sector is not going with it.
    positive = (
        evidence.pullback_to_support
        and evidence.intraday_stopped_falling
        and evidence.reclaimed_vwap_or_ma5
        and not evidence.sector_weakening
    )

    # Inverse T needs evidence that the move is actually turning - overextended,
    # a bearish divergence or capital leaving.  Rising a lot on its own is not
    # evidence of anything.
    turning = (
        evidence.overextended
        or evidence.bearish_divergence
        or evidence.capital_escape_enhancing
    )
    inverse = evidence.fell_back_to_vwap_or_key_level and turning

    if positive and inverse:
        return None
    if positive:
        return ActionType.POSITIVE_T
    if inverse:
        return ActionType.INVERSE_T
    return None
