"""Match paper orders against a session bar and produce fills.

PT-3.  An order is a claim; a fill is what the market did with it.  This module
is deliberately unable to invent a price: no bar, no fill, and the refusal is
recorded rather than dropped -- "could not be filled" must never be written down
as "was filled".

**Which price is used is a real decision, not a convenience.**

- ``close`` fills at the session's close.  Only legal for an order whose
  decision existed *while the market was still open* (``preopen`` / ``intraday``
  -- the 14:30 round can still reach the 14:57 closing auction).  A decision
  produced by the 17:30 ``close`` round cannot buy at a close that had already
  happened; that would earn a return nobody could have taken.
- ``next_open`` fills at the following session's open, which is what a
  post-close decision can actually reach.

Refusing the wrong basis is enforced here rather than left to whoever wires the
scheduler, because the mistake is silent and it inflates every downstream
statistic.

Fees and slippage come from the account-bound ``BudgetPolicy`` -- the same
``buy_cost`` / ``sell_proceeds`` caliber the budget layer and the t1 sell leg
use.  (``backtesting/brokers.py`` carries its own older constants; those are the
backtest's, and this is not them.)

``gross``, ``fee`` and ``cash_impact`` are stated in **cents**, because that is
what a broker statement shows and what the ledger has to reconcile against.

``price`` is the *modelled* per-share price (slippage applied) and is left at
full precision on purpose: rounding a per-share price before multiplying it by a
500-share lot turns a sub-cent rounding into a quarter of a yuan, which would
show up as a silent disagreement with the cash the order already reserved.  The
amounts that move money are rounded once, at the total -- and ``cash_impact`` is
computed with the very ``buy_cost`` / ``sell_proceeds`` the order was sized
with, so what was reserved and what was booked are the same number, not two
numbers that happen to be close.  ``gross`` and ``fee`` are that number's
components, each rounded, so their sum may differ from it by at most one cent;
the ledger books ``cash_impact``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from panfeng.contracts import ActionType, Session, Side
from panfeng.portfolio.budget import (
    BudgetPolicy,
    buy_cost,
    buy_fee,
    sell_proceeds,
)
from panfeng.portfolio.tradability import TradabilityEvidence, refuse_untradable

from .orders import (
    LOT_SIZE,
    SCHEMA_VERSION,
    PaperAccountState,
    PaperOrder,
    _iso_date,
    _jsonable,
    _money,
    _text,
)

FILL_BASIS_CLOSE = "close"
FILL_BASIS_NEXT_OPEN = "next_open"
FILL_BASIS_PROBE = "probe"
_FILL_BASES = frozenset({FILL_BASIS_CLOSE, FILL_BASIS_NEXT_OPEN, FILL_BASIS_PROBE})


def _is_valid_fill_basis(value: str) -> bool:
    if value in _FILL_BASES:
        return True
    if value.startswith("probe@") and len(value) == 11 and value[8] == ":":
        hh, mm = value[6:8], value[9:11]
        return hh.isdigit() and mm.isdigit() and 0 <= int(hh) < 24 and 0 <= int(mm) < 60
    return False


#: Sessions whose decision exists while the market is still open.  Only these
#: may be filled at that session's own close.
SESSIONS_DECIDED_BEFORE_CLOSE = frozenset({Session.PREOPEN, Session.INTRADAY})

REASON_ORDER_NOT_FOR_SESSION = "order_not_for_session"
REASON_DECISION_AFTER_CLOSE = "decision_after_close"
REASON_ALREADY_FILLED = "already_filled"
REASON_BAR_MISSING = "session_bar_missing"
REASON_PROBE_MISSING = "probe_bar_missing"
REASON_PRICE_ABOVE_BAND = "price_above_entry_band"
REASON_PRICE_BELOW_BAND = "price_below_exit_band"
REASON_LIMIT_NOT_TOUCHED = "limit_not_touched"
REASON_T1_NOT_SELLABLE = "t1_not_sellable"
REASON_CASH_SHORT = "insufficient_cash"

#: ``Fill.fill_model`` vocabulary (plan v2 §3.4).
FILL_MODEL_LIMIT = "limit"
FILL_MODEL_LEGACY = "legacy_benchmark"
FILL_MODEL_PROBE = "probe"
_FILL_MODELS = frozenset({FILL_MODEL_LIMIT, FILL_MODEL_LEGACY, FILL_MODEL_PROBE})

_INTENT_TO_ACTION = {
    "open": ActionType.OPEN,
    "add": ActionType.ADD,
    "reduce": ActionType.REDUCE,
    "exit": ActionType.EXIT,
    "t_buy": ActionType.POSITIVE_T,
    "t_sell": ActionType.INVERSE_T,
}

_CENT = Decimal("0.01")


def _cents(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


def _executed_at(trade_date: str, fill_basis: str) -> str:
    """When the fill happened, derived rather than passed.

    A close-basis fill is the 14:57 closing auction; a next-open fill is the
    opening auction.  Deriving it from the basis keeps replay deterministic and
    stops a caller from quietly back-dating a fill.
    """

    if fill_basis == FILL_BASIS_CLOSE:
        return f"{trade_date}T14:57:00+08:00"
    return f"{trade_date}T09:30:00+08:00"


@dataclass(frozen=True)
class SessionBar:
    """One symbol's bar for the session the order is matched against."""

    symbol: str
    trade_date: str
    close: Decimal
    open: Decimal | None = None
    high: Decimal | None = None
    low: Decimal | None = None
    prev_close: Decimal | None = None
    probe_price: Decimal | None = None
    probe_at: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "symbol", _text(self.symbol, "symbol"))
        object.__setattr__(self, "trade_date", _iso_date(self.trade_date, "trade_date"))
        if not isinstance(self.close, Decimal) or self.close <= 0:
            raise ValueError("close must be a positive Decimal")
        for name in ("open", "high", "low", "prev_close", "probe_price"):
            value = getattr(self, name)
            if value is None:
                continue
            if not isinstance(value, Decimal) or value <= 0:
                raise ValueError(f"{name} must be a positive Decimal or None")

    def price_for(self, fill_basis: str) -> Decimal | None:
        if fill_basis == FILL_BASIS_CLOSE:
            return self.close
        if fill_basis == FILL_BASIS_PROBE or fill_basis.startswith("probe@"):
            return self.probe_price
        return self.open

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(
            {
                "symbol": self.symbol,
                "trade_date": self.trade_date,
                "open": self.open,
                "high": self.high,
                "low": self.low,
                "close": self.close,
                "prev_close": self.prev_close,
            }
        )


@dataclass(frozen=True)
class Fill:
    """What the market did with an order."""

    fill_id: str
    order_id: str
    account_id: str
    symbol: str
    side: str
    intent: str
    quantity: int
    #: the price the market printed
    market_price: Decimal
    #: modelled per-share fill price (slippage applied), full precision
    price: Decimal
    #: turnover after slippage
    gross: Decimal
    fee: Decimal
    #: Signed -- negative for a buy, positive for a sell.  This is the
    #: authoritative number: it is computed with the same ``buy_cost`` /
    #: ``sell_proceeds`` caliber the order reserved cash with, so the two agree
    #: to the cent.  ``gross`` and ``fee`` are its components, each rounded, so
    #: their sum may differ from it by at most one cent; the ledger books this.
    cash_impact: Decimal
    trade_date: str
    executed_at: str
    fill_basis: str
    session: str
    report_id: str
    candidate_id: str | None = None
    role: str = "trading_position"
    strategy_id: str = "unassigned"
    holding_horizon: str = "swing_position"
    #: the limit price that triggered a touch fill (None for benchmark fills)
    order_price: Decimal | None = None
    #: which pricing regime produced this fill: limit / legacy_benchmark / probe
    fill_model: str | None = None
    schema_version: int = SCHEMA_VERSION
    research_only: bool = True

    def __post_init__(self) -> None:
        for name in (
            "fill_id",
            "order_id",
            "account_id",
            "symbol",
            "trade_date",
            "executed_at",
            "report_id",
        ):
            object.__setattr__(self, name, _text(getattr(self, name), name))
        if self.side not in frozenset(Side):
            raise ValueError("side must be buy or sell")
        if not _is_valid_fill_basis(self.fill_basis):
            raise ValueError("fill_basis must be close, next_open, or probe")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int):
            raise ValueError("quantity must be an integer")
        if self.quantity <= 0 or self.quantity % LOT_SIZE != 0:
            raise ValueError(f"quantity must be a positive multiple of {LOT_SIZE}")
        for name in ("market_price", "price", "gross", "fee", "cash_impact"):
            value = getattr(self, name)
            if not isinstance(value, Decimal):
                raise ValueError(f"{name} must be a Decimal")
        for name in ("gross", "fee", "cash_impact"):
            value = getattr(self, name)
            if value != _cents(value):
                raise ValueError(f"{name} must be stated in cents")
        # Direction is part of the contract: a buy takes money out, a sell
        # brings it in.  `from_dict` round-trips must not be able to hand back
        # a fill whose sign says the opposite of its side.
        if self.side == "buy" and self.cash_impact > 0:
            raise ValueError("a buy fill cannot have a positive cash_impact")
        if self.side == "sell" and self.cash_impact < 0:
            raise ValueError("a sell fill cannot have a negative cash_impact")
        if self.research_only is not True:
            raise ValueError("a paper fill must stay research_only")
        if self.order_price is not None and (
            not isinstance(self.order_price, Decimal) or self.order_price <= 0
        ):
            raise ValueError("order_price must be a positive Decimal or None")
        if self.fill_model is not None and self.fill_model not in _FILL_MODELS:
            raise ValueError("fill_model must be limit, legacy_benchmark, or probe")

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(
            {
                "schema_version": self.schema_version,
                "fill_id": self.fill_id,
                "order_id": self.order_id,
                "account_id": self.account_id,
                "symbol": self.symbol,
                "side": self.side,
                "intent": self.intent,
                "quantity": self.quantity,
                "market_price": self.market_price,
                "price": self.price,
                "gross": self.gross,
                "fee": self.fee,
                "cash_impact": self.cash_impact,
                "trade_date": self.trade_date,
                "executed_at": self.executed_at,
                "fill_basis": self.fill_basis,
                "session": self.session,
                "report_id": self.report_id,
                "candidate_id": self.candidate_id,
                "role": self.role,
                "strategy_id": self.strategy_id,
                "holding_horizon": self.holding_horizon,
                **(
                    {"order_price": self.order_price}
                    if self.order_price is not None
                    else {}
                ),
                **(
                    {"fill_model": self.fill_model}
                    if self.fill_model is not None
                    else {}
                ),
                "research_only": True,
            }
        )

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> Fill:
        def money(key: str) -> Decimal:
            value = payload.get(key)
            try:
                parsed = Decimal(str(value)) if value is not None else None
            except ArithmeticError as error:
                raise ValueError(f"{key} is not a number: {value!r}") from error
            if parsed is None:
                raise ValueError(f"{key} must be a number")
            return parsed

        if "quantity" not in payload:
            raise ValueError("payload has no quantity")

        return cls(
            fill_id=_text(payload.get("fill_id"), "fill_id"),
            order_id=_text(payload.get("order_id"), "order_id"),
            account_id=_text(payload.get("account_id"), "account_id"),
            symbol=_text(payload.get("symbol"), "symbol"),
            side=_text(payload.get("side"), "side"),
            intent=_text(payload.get("intent"), "intent"),
            quantity=payload["quantity"],
            market_price=money("market_price"),
            price=money("price"),
            gross=money("gross"),
            fee=money("fee"),
            cash_impact=money("cash_impact"),
            trade_date=_text(payload.get("trade_date"), "trade_date"),
            executed_at=_text(payload.get("executed_at"), "executed_at"),
            fill_basis=_text(payload.get("fill_basis"), "fill_basis"),
            session=_text(payload.get("session"), "session"),
            report_id=_text(payload.get("report_id"), "report_id"),
            candidate_id=payload.get("candidate_id"),
            role=payload.get("role") or "trading_position",
            strategy_id=payload.get("strategy_id") or "unassigned",
            holding_horizon=payload.get("holding_horizon") or "swing_position",
            order_price=(
                Decimal(str(payload["order_price"]))
                if payload.get("order_price") is not None
                else None
            ),
            fill_model=payload.get("fill_model"),
        )


def _fill_id(**parts: Any) -> str:
    """Content-addressed, and stable across replays.

    Paired with the order id (which also excludes the clock), re-running a
    session produces the *same* fill id -- which is what lets the ledger reject
    a double booking instead of silently doubling the position.
    """

    digest = hashlib.sha256(
        json.dumps(parts, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return f"pf-{digest[:24]}"


@dataclass(frozen=True)
class FillRejection:
    """An order the market (or the account) would not fill."""

    order_id: str
    symbol: str
    side: str
    reason_code: str
    trade_date: str
    fill_basis: str
    executed_at: str
    detail: Mapping[str, Any] = field(default_factory=dict)
    propagated_reason_codes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("order_id", "symbol", "reason_code", "trade_date", "fill_basis"):
            object.__setattr__(self, name, _text(getattr(self, name), name))

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(
            {
                "order_id": self.order_id,
                "symbol": self.symbol,
                "side": self.side,
                "reason_code": self.reason_code,
                "trade_date": self.trade_date,
                "fill_basis": self.fill_basis,
                "executed_at": self.executed_at,
                "detail": dict(self.detail),
                "propagated_reason_codes": list(self.propagated_reason_codes),
            }
        )


@dataclass(frozen=True)
class FillBatch:
    """Fills and refusals for one matching run."""

    account_id: str
    trade_date: str
    fill_basis: str
    executed_at: str
    fills: tuple[Fill, ...] = ()
    rejections: tuple[FillRejection, ...] = ()
    schema_version: int = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "account_id": self.account_id,
            "trade_date": self.trade_date,
            "fill_basis": self.fill_basis,
            "executed_at": self.executed_at,
            "fills": [fill.to_dict() for fill in self.fills],
            "rejections": [rejection.to_dict() for rejection in self.rejections],
        }


def match_orders(
    orders: Sequence[PaperOrder],
    *,
    account: PaperAccountState,
    policy: BudgetPolicy,
    bars: Mapping[str, SessionBar],
    trade_date: str,
    fill_basis: str,
    tradability: Mapping[str, TradabilityEvidence] | None = None,
    already_filled: frozenset[str] = frozenset(),
) -> FillBatch:
    """Fill orders against one session's bars.

    ``bars`` is keyed by symbol; a symbol with no bar is a refusal, never a
    price.  ``already_filled`` holds order ids the book has already absorbed --
    passing it is what makes a repeated run idempotent instead of doubling.
    """

    if not isinstance(account, PaperAccountState):
        raise ValueError("account must be a PaperAccountState")
    if not isinstance(policy, BudgetPolicy):
        raise ValueError("policy must be a BudgetPolicy")
    if not _is_valid_fill_basis(fill_basis):
        raise ValueError("fill_basis must be close, next_open, or probe")
    is_probe = fill_basis == FILL_BASIS_PROBE or fill_basis.startswith("probe@")
    trade_date = _iso_date(trade_date, "trade_date")
    executed_at = _executed_at(trade_date, fill_basis)
    evidence = tradability or {}

    fills: list[Fill] = []
    rejections: list[FillRejection] = []
    cash_left = account.spendable_cash
    seen: set[str] = set()

    for order in orders:
        if not isinstance(order, PaperOrder):
            raise ValueError("orders must contain PaperOrder objects")

        def reject(
            reason_code: str,
            *,
            detail: Mapping[str, Any] | None = None,
            propagated: tuple[str, ...] = (),
        ) -> None:
            rejections.append(
                FillRejection(
                    order_id=order.order_id,
                    symbol=order.symbol,
                    side=order.side,
                    reason_code=reason_code,
                    trade_date=trade_date,
                    fill_basis=fill_basis,
                    executed_at=executed_at,
                    detail=dict(detail or {}),
                    propagated_reason_codes=propagated,
                )
            )

        if order.order_id in seen or order.order_id in already_filled:
            reject(REASON_ALREADY_FILLED)
            continue
        seen.add(order.order_id)

        if is_probe:
            if order.trade_date != trade_date or order.session != Session.INTRADAY:
                reject(
                    REASON_ORDER_NOT_FOR_SESSION,
                    detail={
                        "order_trade_date": order.trade_date,
                        "session": order.session,
                    },
                )
                continue
        elif fill_basis == FILL_BASIS_CLOSE:
            if order.trade_date != trade_date:
                reject(
                    REASON_ORDER_NOT_FOR_SESSION,
                    detail={"order_trade_date": order.trade_date},
                )
                continue
            if order.session not in SESSIONS_DECIDED_BEFORE_CLOSE:
                # The 17:30 close round decides after the market is shut; buying
                # at that day's close would be retroactive.
                reject(REASON_DECISION_AFTER_CLOSE, detail={"session": order.session})
                continue
        elif order.trade_date >= trade_date:
            reject(
                REASON_ORDER_NOT_FOR_SESSION,
                detail={"order_trade_date": order.trade_date},
            )
            continue

        action = _INTENT_TO_ACTION.get(order.intent)
        if action is None:
            raise ValueError(f"order intent is not matchable: {order.intent}")
        untradable = refuse_untradable(action, evidence.get(order.symbol))
        if untradable:
            reject(untradable[0], propagated=untradable)
            continue

        bar = bars.get(order.symbol)
        if bar is None:
            reject(REASON_PROBE_MISSING if is_probe else REASON_BAR_MISSING)
            continue
        if bar.trade_date != trade_date:
            reject(
                REASON_PROBE_MISSING if is_probe else REASON_BAR_MISSING,
                detail={"bar_trade_date": bar.trade_date},
            )
            continue
        market_price = bar.price_for(fill_basis)
        if market_price is None or market_price <= 0:
            reject(
                REASON_PROBE_MISSING if is_probe else REASON_BAR_MISSING,
                detail={"missing_field": fill_basis},
            )
            continue
        fill_executed_at = (
            bar.probe_at or f"{trade_date}T10:30:00+08:00" if is_probe else executed_at
        )
        recorded_basis = (
            f"probe@{bar.probe_at[11:16]}"
            if (is_probe and bar.probe_at and len(bar.probe_at) >= 16)
            else fill_basis
        )

        # Limit-touch matching (plan v2 §3.2): only the previous-close batch
        # (filled at next_open) resolves a limit leg, and only by whether the
        # bar actually traded through the order price.  A missed touch is a
        # terminal refusal (``limit_not_touched``), not a benchmark fill.
        is_limit_touch = False
        exec_price = market_price
        if (
            fill_basis == FILL_BASIS_NEXT_OPEN
            and order.order_style == "limit"
            and order.order_price is not None
        ):
            is_limit_touch = True
            limit = order.order_price
            if order.side == "buy":
                if bar.open is not None and bar.open <= limit:
                    exec_price = bar.open
                elif bar.low is not None and bar.low <= limit:
                    exec_price = limit
                elif bar.open is None or bar.low is None:
                    reject(REASON_BAR_MISSING, detail={"missing_field": "open/low"})
                    continue
                else:
                    reject(
                        REASON_LIMIT_NOT_TOUCHED,
                        detail={"order_price": limit, "bar_low": bar.low},
                    )
                    continue
            else:
                if bar.open is not None and bar.open >= limit:
                    exec_price = bar.open
                elif bar.high is not None and bar.high >= limit:
                    exec_price = limit
                elif bar.open is None or bar.high is None:
                    reject(REASON_BAR_MISSING, detail={"missing_field": "open/high"})
                    continue
                else:
                    reject(
                        REASON_LIMIT_NOT_TOUCHED,
                        detail={"order_price": limit, "bar_high": bar.high},
                    )
                    continue

        # Skip limit band refusal on matched T sell legs when the probe price
        # itself is the execution observation point; keep band checks for
        # open/add/reduce/exit.  A limit leg is priced by its own order price
        # (already clamped to the band upstream): an open outside the band can
        # still trade back through the limit intraday, so the benchmark band
        # check does not apply to it.
        if is_limit_touch:
            pass
        elif order.side == "buy" and order.intent != "t_buy":
            if order.limit_high is not None and market_price > order.limit_high:
                reject(
                    REASON_PRICE_ABOVE_BAND,
                    detail={
                        "market_price": market_price,
                        "limit_high": order.limit_high,
                    },
                )
                continue
        elif order.side == "sell" and order.intent != "t_sell":
            if order.limit_low is not None and market_price < order.limit_low:
                reject(
                    REASON_PRICE_BELOW_BAND,
                    detail={"market_price": market_price, "limit_low": order.limit_low},
                )
                continue

        if order.side == "sell":
            state = account.positions.get(order.symbol)
            sellable = 0 if state is None else state.sellable_quantity
            if order.quantity > sellable:
                reject(
                    REASON_T1_NOT_SELLABLE,
                    detail={"quantity": order.quantity, "sellable_quantity": sellable},
                )
                continue

        booked_price = exec_price if is_limit_touch else market_price
        notional = Decimal(order.quantity) * booked_price
        if order.side == "buy":
            if is_limit_touch:
                # Limit leg: fills AT the order price or better; no slippage is
                # layered on top (plan v2 §3.3).
                price = exec_price
                gross = _cents(Decimal(order.quantity) * exec_price)
                fee = _cents(buy_fee(notional, policy))
                cash_impact = -_cents(notional + buy_fee(notional, policy))
            else:
                price = market_price * (Decimal("1") + policy.slippage_rate)
                gross = _cents(Decimal(order.quantity) * price)
                fee = _cents(buy_fee(notional, policy))
                # Same function the order reserved cash with.  Recomputing it
                # here rather than from gross + fee is what keeps the estimate
                # and the booked amount identical to the cent.
                cash_impact = -_cents(buy_cost(order.quantity, market_price, policy))
            if -cash_impact > cash_left:
                reject(
                    REASON_CASH_SHORT,
                    detail={"cost": -cash_impact, "cash_remaining": cash_left},
                )
                continue
            cash_left += cash_impact
        else:
            if is_limit_touch:
                price = exec_price
                gross = _cents(Decimal(order.quantity) * exec_price)
                fee = _cents(notional * policy.sell_fee_rate)
                cash_impact = _cents(notional - notional * policy.sell_fee_rate)
            else:
                price = market_price * (Decimal("1") - policy.slippage_rate)
                gross = _cents(Decimal(order.quantity) * price)
                fee = _cents(notional * policy.sell_fee_rate)
                cash_impact = _cents(
                    sell_proceeds(order.quantity, market_price, policy)
                )
            cash_left += cash_impact

        fill_model = (
            FILL_MODEL_LIMIT
            if is_limit_touch
            else (FILL_MODEL_PROBE if is_probe else FILL_MODEL_LEGACY)
        )
        fills.append(
            Fill(
                fill_id=_fill_id(
                    schema_version=SCHEMA_VERSION,
                    order_id=order.order_id,
                    trade_date=trade_date,
                    fill_basis=recorded_basis,
                    quantity=order.quantity,
                    price=_money(price),
                ),
                order_id=order.order_id,
                account_id=order.account_id,
                symbol=order.symbol,
                side=order.side,
                intent=order.intent,
                quantity=order.quantity,
                market_price=market_price,
                price=price,
                gross=gross,
                fee=fee,
                cash_impact=cash_impact,
                trade_date=trade_date,
                executed_at=fill_executed_at,
                fill_basis=recorded_basis,
                session=order.session,
                report_id=order.report_id,
                candidate_id=order.candidate_id,
                role=order.role,
                strategy_id=order.strategy_id,
                holding_horizon=order.holding_horizon,
                order_price=order.order_price if is_limit_touch else None,
                fill_model=fill_model,
            )
        )

    return FillBatch(
        account_id=account.account_id,
        trade_date=trade_date,
        fill_basis=fill_basis,
        executed_at=executed_at,
        fills=tuple(fills),
        rejections=tuple(rejections),
    )
