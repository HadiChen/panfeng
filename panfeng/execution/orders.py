"""Project an executable plan into a paper order the broker can match.

The decision chain proposes; nothing in it may place an order.  This module is
the missing object between "the report says buy 500" and "the ledger absorbed a
fill" -- a ``PaperOrder`` that is deterministic, round-lotted, and refused with
a reason whenever the account cannot honour it.

Why an order object and not just the fill ``tools/paper_execute`` already
produces: an order is a claim that can be *refused*; a fill is an outcome.
Collapsing the two is how a plan the account cannot afford silently becomes "no
trade" with no trace, and "the system said but never did" is exactly what PT-5
has to reconcile against the signal.

Rules enforced here (模拟盘铁律 -- identical to real trading except the broker
leg):

- quantity is rounded **down** to a whole lot of 100 shares; a plan that rounds
  to zero is a recorded refusal, never a phantom order;
- a buy must carry an entry band and an invalidation.  Without them the cash at
  risk cannot be stated, and risk that cannot be stated is risk the account
  never agreed to take;
- cash and risk budget are consumed **cumulatively across the batch** -- two
  orders that are each affordable are not affordable together;
- T actions (``positive_t`` / ``inverse_t``) are two-legged and are refused
  here rather than half-turned into a single order.  Leg expansion is 批次 7's
  job; inventing one leg would manufacture a trade the plan never described.

Input is the serialized decision bundle (``execution_plans`` +
``account_constraints`` + ``strategy_candidates``).  The legacy flat ``rows``
shape is **not** accepted: it does not carry the band/invalidation fields a
risk-checked order needs, and accepting it would mean inventing them.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Any

from panfeng.portfolio.budget import BudgetPolicy, buy_cost, buy_fee, sell_proceeds
from panfeng.contracts import (
    BUY_DIRECTION_ACTIONS,
    SELL_DIRECTION_ACTIONS,
    T_LEG_ACTIONS,
)

SCHEMA_VERSION = 1

#: A-share round lot.  Odd-lot sells are legal but the whole bookkeeping layer
#: (lots, T+1 availability, consumption) is lot-based, so anything that is not a
#: whole lot is refused rather than silently carried as a fraction.
LOT_SIZE = 100

# P0-2: was literal copies with membership drifting from the report-side
# copies; now derived from the single contracts subsets (this module's buy
# side deliberately excludes the T buy leg, which is refused here).
_BUY_ACTIONS = BUY_DIRECTION_ACTIONS - T_LEG_ACTIONS
_SELL_ACTIONS = SELL_DIRECTION_ACTIONS - T_LEG_ACTIONS
_T_ACTIONS = T_LEG_ACTIONS
#: Actions that *claim* a trade.  Anything outside this set (no_action, hold,
#: watch, temporary_exit_watch) claimed nothing and therefore owes no refusal --
#: recording one per symbol per day would bury the ones that matter.
_CLAIM_ACTIONS = _BUY_ACTIONS | _SELL_ACTIONS | _T_ACTIONS

#: The budget layer's approval status.  "proposed" is its word for "this fits
#: the caps"; anything else is a refusal it already explained.
_BUDGET_APPROVED = "proposed"

REASON_T_LEG = "t_legs_require_leg_expansion"
REASON_PLAN_MISSING = "plan_missing"
REASON_NOT_EXECUTABLE = "plan_not_executable"
REASON_BUDGET_MISSING = "budget_decision_missing"
REASON_BUDGET_REJECTED = "budget_not_approved"
REASON_BUDGET_QUANTITY_MISSING = "budget_quantity_missing"
REASON_PLAN_SIZE_MISSING = "plan_size_missing"
REASON_NON_POSITIVE_SIZE = "non_positive_size"
REASON_SELLABLE_UNKNOWN = "sellable_quantity_unknown"
REASON_NOTHING_SELLABLE = "nothing_sellable"
REASON_LOT_ZERO = "lot_rounding_zeroes_quantity"
REASON_BAND_MISSING = "entry_band_missing"
REASON_BAND_INVALID = "invalid_entry_band"
REASON_INVALIDATION_MISSING = "invalidation_missing"
REASON_INVALIDATION_INVALID = "invalid_invalidation"
REASON_PRICE_MISSING = "reference_price_missing"
REASON_ORDER_PRICE_MISSING = "order_price_missing"
REASON_ORDER_CANCELLED = "order_cancelled"
REASON_RISK_EXCEEDED = "risk_budget_exceeded"
REASON_CASH_SHORT = "insufficient_cash"
REASON_MAX_POSITIONS = "max_positions_exceeded"
REASON_DUPLICATE = "duplicate_symbol"
# 回撤熔断（可选开启，见 PortfolioBinding.drawdown_circuit_breaker）：权益自峰值
# 回撤达到 10% 后只允许减风险（卖出），买入新开/加仓被拒并留有记录。
REASON_DRAWDOWN_HALT = "drawdown_circuit_breaker"


# --------------------------------------------------------------------------- #
# serialisation helpers
# --------------------------------------------------------------------------- #


def _money(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return _money(value)
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _text(value: object, name: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise ValueError(f"{name} must be a non-empty string")


def _opt_text(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _opt_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _opt_decimal(value: object) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        return None
    try:
        result = Decimal(str(value))
    except Exception:
        return None
    if not result.is_finite():
        return None
    return result


def _iso_date(value: object, name: str) -> str:
    text = _text(value, name)
    try:
        date.fromisoformat(text)
    except ValueError as exc:  # pragma: no cover - message differs by build
        raise ValueError(f"{name} must be an ISO date") from exc
    return text


def _codes(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value.strip(),) if value.strip() else ()
    if isinstance(value, Sequence):
        seen: set[str] = set()
        ordered: list[str] = []
        for item in value:
            code = _opt_text(item)
            if code is not None and code not in seen:
                seen.add(code)
                ordered.append(code)
        return tuple(ordered)
    return ()


#: The single blocking reason a decision-report plan carries when it is approved
#: for a buy but not yet placed.  ``execution_plan_pending`` means exactly
#: "waiting for execution", and the paper round is the execution.  It is the one
#: non-executable state that a paper round is expected to consume.
EXECUTION_PENDING_REASON = "execution_plan_pending"


def plan_is_fillable(plan: Mapping[str, Any]) -> bool:
    """Whether a decision-report plan is offered for paper execution.

    The decision layer approves a buy ("proposed" budget) but marks the plan
    ``executable=False`` with only ``execution_plan_pending`` until it is placed.
    Placing it is the execution layer's job, so that state is fillable here.  A
    plan carrying any other blocking reason (missing levels, non-positive size,
    chase forbidden, not-today-actionable, ...) is not.  Keeping this predicate
    in one place lets the order builder and the reconciler agree on which plans
    were "offered for execution".
    """
    if plan.get("executable") is True:
        return True
    reasons = _codes(plan.get("reason_codes"))
    return bool(reasons) and set(reasons) == {EXECUTION_PENDING_REASON}


def _band(value: object) -> tuple[Decimal, Decimal] | None:
    """Return (low, high) or ``None``; ``False``-ish garbage is reported by caller."""

    if value is None:
        return None
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        return None
    if len(value) != 2:
        return None
    low = _opt_decimal(value[0])
    high = _opt_decimal(value[1])
    if low is None or high is None:
        return None
    return (low, high)


# --------------------------------------------------------------------------- #
# account state
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class PositionState:
    """What the account holds of one symbol, as the ledger reports it."""

    symbol: str
    total_quantity: int = 0
    sellable_quantity: int = 0
    locked_quantity: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "symbol", _text(self.symbol, "symbol"))
        for name in ("total_quantity", "sellable_quantity", "locked_quantity"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "total_quantity": self.total_quantity,
            "sellable_quantity": self.sellable_quantity,
            "locked_quantity": self.locked_quantity,
        }


@dataclass(frozen=True)
class PaperAccountState:
    """The numbers an order has to be checked against.

    Every field is required: a missing ceiling read as "unlimited" is a decision
    the operator never made.  ``used_risk_budget`` in particular is not in the
    decision report -- it lives on the account row -- so the caller has to bring
    it rather than have this module assume the whole budget is still free.
    """

    account_id: str
    cash_available: Decimal
    cash_reserved: Decimal
    #: 单笔风险预算（权益×1%）：每笔新开/加仓的最坏情况风险上限。
    risk_budget: Decimal
    used_risk_budget: Decimal
    max_positions: int
    #: 总在场风险帽（权益×3%），独立于单笔。缺省回退为 ``risk_budget``
    #: （旧语义：单笔与总帽混用；fail-closed，不凭空放大到 3 倍）。
    total_risk_budget: Decimal | None = None
    positions: Mapping[str, PositionState] = field(default_factory=dict)
    # 同轮多批次滚动（补扫各日 pending / preopen+intraday）时，前一批已下单
    # 新开仓但撮合尚未发生，positions 里还没有真实持仓数量；仅按 total_quantity>0
    # 统计槽位会让下一批重新看见空槽 → 跨批次超开。这里显式记录已预留槽位的标的。
    reserved_open_symbols: frozenset[str] = field(default_factory=frozenset)
    #: 回撤熔断开关开启且已触发时，买单被拒（卖单/止损照常）。
    buy_halted: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "account_id", _text(self.account_id, "account_id"))
        for name in (
            "cash_available",
            "cash_reserved",
            "risk_budget",
            "used_risk_budget",
        ):
            value = getattr(self, name)
            if not isinstance(value, Decimal):
                raise ValueError(f"{name} must be a Decimal")
        total_budget = self.total_risk_budget
        if total_budget is None:
            total_budget = self.risk_budget
        elif not isinstance(total_budget, Decimal):
            raise ValueError("total_risk_budget must be a Decimal")
        if total_budget < 0:
            raise ValueError("total_risk_budget must not be negative")
        object.__setattr__(self, "total_risk_budget", total_budget)
        if not isinstance(self.buy_halted, bool):
            raise ValueError("buy_halted must be a boolean")
        if self.cash_reserved < 0:
            raise ValueError("cash_reserved must not be negative")
        if self.used_risk_budget < 0:
            raise ValueError("used_risk_budget must not be negative")
        if isinstance(self.max_positions, bool) or not isinstance(
            self.max_positions, int
        ):
            raise ValueError("max_positions must be an integer")
        if self.max_positions < 1:
            raise ValueError("max_positions must be at least 1")
        for symbol, position in self.positions.items():
            if not isinstance(position, PositionState) or position.symbol != symbol:
                raise ValueError("positions must map symbol -> PositionState")
        for symbol in self.reserved_open_symbols:
            if not isinstance(symbol, str) or not symbol.strip():
                raise ValueError("reserved_open_symbols must be non-empty strings")

    @property
    def spendable_cash(self) -> Decimal:
        """Cash an order may spend: the account's own reservation stands."""

        return self.cash_available - self.cash_reserved

    @property
    def remaining_risk_budget(self) -> Decimal:
        """总在场风险剩余额度（总额 - 已用）；可能为负（在险超帽 → 只许减仓）。"""

        total_budget = self.total_risk_budget
        if total_budget is None:
            raise ValueError("total_risk_budget must be a Decimal")
        return total_budget - self.used_risk_budget

    @property
    def single_trade_risk_cap(self) -> Decimal:
        """单笔风险上限（不随已用额度递减：它是每笔交易各自的门槛）。"""

        return self.risk_budget

    @property
    def held_symbols(self) -> frozenset[str]:
        return frozenset(
            symbol
            for symbol, position in self.positions.items()
            if position.total_quantity > 0
        )

    @property
    def slot_symbols(self) -> frozenset[str]:
        """已占槽位的标的：真实持仓 ∪ 同轮前批次已预留的新开仓。"""

        return self.held_symbols | self.reserved_open_symbols

    @property
    def open_slots(self) -> int:
        return max(0, self.max_positions - len(self.slot_symbols))

    def to_dict(self) -> dict[str, Any]:
        return {
            "account_id": self.account_id,
            "cash_available": _money(self.cash_available),
            "cash_reserved": _money(self.cash_reserved),
            "risk_budget": _money(self.risk_budget),
            "total_risk_budget": _money(
                self.total_risk_budget
                if isinstance(self.total_risk_budget, Decimal)
                else self.risk_budget
            ),
            "used_risk_budget": _money(self.used_risk_budget),
            "max_positions": self.max_positions,
            "reserved_open_symbols": sorted(self.reserved_open_symbols),
            "buy_halted": self.buy_halted,
            "positions": [position.to_dict() for position in self.positions.values()],
        }

    @classmethod
    def from_report(
        cls,
        report: Mapping[str, Any],
        *,
        account_id: str,
        max_positions: int,
        used_risk_budget: Decimal,
    ) -> PaperAccountState:
        """Read the account section a decision report carries.

        ``used_risk_budget`` and ``max_positions`` are not in the report: the
        report knows what the budget *policy* is, not how much of it the book
        has already spent.  Both are arguments so the caller has to say where
        they came from.
        """

        constraints = report.get("account_constraints")
        if not isinstance(constraints, Mapping):
            raise ValueError("report has no account_constraints section")
        cash_available = _opt_decimal(constraints.get("cash_available"))
        if cash_available is None:
            raise ValueError("account_constraints.cash_available must be a number")
        cash_reserved = _opt_decimal(constraints.get("cash_reserved")) or Decimal("0")
        risk_budget = _opt_decimal(constraints.get("risk_budget"))
        if risk_budget is None:
            raise ValueError("account_constraints.risk_budget must be a number")
        total_risk_budget = _opt_decimal(constraints.get("total_risk_budget"))

        positions: dict[str, PositionState] = {}
        raw_positions = constraints.get("positions")
        if isinstance(raw_positions, Sequence) and not isinstance(
            raw_positions, (str, bytes)
        ):
            for item in raw_positions:
                if not isinstance(item, Mapping):
                    continue
                symbol = _opt_text(item.get("symbol"))
                if symbol is None:
                    continue
                positions[symbol] = PositionState(
                    symbol=symbol,
                    total_quantity=_opt_int(item.get("total_quantity")) or 0,
                    sellable_quantity=_opt_int(item.get("sellable_quantity")) or 0,
                    locked_quantity=_opt_int(item.get("locked_quantity")) or 0,
                )
        return cls(
            account_id=account_id,
            cash_available=cash_available,
            cash_reserved=cash_reserved,
            risk_budget=risk_budget,
            used_risk_budget=used_risk_budget,
            max_positions=max_positions,
            total_risk_budget=total_risk_budget,
            positions=positions,
        )

    @classmethod
    def from_account_row(
        cls,
        row: Mapping[str, Any],
        *,
        max_positions: int,
        positions: Mapping[str, PositionState] | None = None,
        buy_halted: bool = False,
    ) -> PaperAccountState:
        """Read a ``holding_accounts`` row -- the authority on risk already used."""

        def money(key: str) -> Decimal:
            value = _opt_decimal(row.get(key))
            if value is None:
                raise ValueError(f"account row {key} must be a number")
            return value

        total_budget = _opt_decimal(row.get("total_risk_budget"))
        return cls(
            account_id=_text(row.get("account_id"), "account_id"),
            cash_available=money("cash_available"),
            cash_reserved=money("cash_reserved"),
            risk_budget=money("risk_budget"),
            used_risk_budget=money("used_risk_budget"),
            max_positions=max_positions,
            total_risk_budget=total_budget,
            positions=dict(positions or {}),
            buy_halted=buy_halted,
        )


# --------------------------------------------------------------------------- #
# the order itself
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class PaperOrder:
    """A simulated order: what would be sent, if a broker were attached.

    ``research_only`` is pinned to ``True``.  It is the only thing standing
    between this object and a real submission path, so it is asserted in
    ``__post_init__`` rather than left as documentation.
    """

    order_id: str
    account_id: str
    symbol: str
    side: str
    intent: str
    quantity: int
    trade_date: str
    session: str
    created_at: str
    report_id: str
    limit_low: Decimal | None = None
    limit_high: Decimal | None = None
    reference_price: Decimal | None = None
    order_price: Decimal | None = None
    order_style: str | None = None
    #: Set on an amended order (plan v2 §3.5): the order it replaces.  A
    #: cancel leaves no successor; an amend mints a new order id and points
    #: back at the cancelled parent.
    parent_order_id: str | None = None
    invalidation: Decimal | None = None
    risk_amount: Decimal | None = None
    cash_impact: Decimal | None = None
    candidate_id: str | None = None
    role: str = "trading_position"
    strategy_id: str = "unassigned"
    holding_horizon: str = "swing_position"
    buyback_commitment: Mapping[str, Any] | None = None
    schema_version: int = SCHEMA_VERSION
    research_only: bool = True

    def __post_init__(self) -> None:
        for name in (
            "order_id",
            "account_id",
            "symbol",
            "trade_date",
            "session",
            "created_at",
            "report_id",
        ):
            object.__setattr__(self, name, _text(getattr(self, name), name))
        if self.side not in {"buy", "sell"}:
            raise ValueError("side must be buy or sell")
        if self.intent == "t_buy":
            expected_side = "buy"
        elif self.intent == "t_sell":
            expected_side = "sell"
        elif self.intent in _CLAIM_ACTIONS:
            expected_side = "buy" if self.intent in _BUY_ACTIONS else "sell"
        else:
            raise ValueError("intent must agree with side")
        if expected_side != self.side:
            raise ValueError("intent must agree with side")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int):
            raise ValueError("quantity must be an integer")
        if self.quantity <= 0 or self.quantity % LOT_SIZE != 0:
            raise ValueError(f"quantity must be a positive multiple of {LOT_SIZE}")
        for name in (
            "limit_low",
            "limit_high",
            "reference_price",
            "order_price",
            "invalidation",
            "risk_amount",
            "cash_impact",
        ):
            value = getattr(self, name)
            if value is not None and not isinstance(value, Decimal):
                raise ValueError(f"{name} must be a Decimal or None")
        if self.limit_low is not None and self.limit_high is not None:
            if self.limit_low > self.limit_high:
                raise ValueError("limit_low must not exceed limit_high")
        if self.order_style is not None and self.order_style not in _ORDER_STYLES:
            raise ValueError("order_style must be limit, market, or None")
        if self.order_style == "limit":
            if self.order_price is None or self.order_price <= 0:
                raise ValueError("a limit order needs a positive order_price")
        if self.research_only is not True:
            raise ValueError("a paper order must stay research_only")

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(
            {
                "schema_version": self.schema_version,
                "order_id": self.order_id,
                "account_id": self.account_id,
                "symbol": self.symbol,
                "side": self.side,
                "intent": self.intent,
                "quantity": self.quantity,
                "limit_low": self.limit_low,
                "limit_high": self.limit_high,
                "reference_price": self.reference_price,
                **(
                    {"order_price": self.order_price}
                    if self.order_price is not None
                    else {}
                ),
                **(
                    {"order_style": self.order_style}
                    if self.order_style is not None
                    else {}
                ),
                **(
                    {"parent_order_id": self.parent_order_id}
                    if self.parent_order_id is not None
                    else {}
                ),
                "invalidation": self.invalidation,
                "risk_amount": self.risk_amount,
                "cash_impact": self.cash_impact,
                "trade_date": self.trade_date,
                "session": self.session,
                "created_at": self.created_at,
                "report_id": self.report_id,
                "candidate_id": self.candidate_id,
                "role": self.role,
                "strategy_id": self.strategy_id,
                "holding_horizon": self.holding_horizon,
                **(
                    {"buyback_commitment": self.buyback_commitment}
                    if self.buyback_commitment is not None
                    else {}
                ),
                "research_only": True,
            }
        )

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> PaperOrder:
        def money(key: str) -> Decimal | None:
            value = payload.get(key)
            if value is None:
                return None
            parsed = _opt_decimal(value)
            if parsed is None:
                raise ValueError(f"{key} must be a number")
            return parsed

        return cls(
            order_id=_text(payload.get("order_id"), "order_id"),
            account_id=_text(payload.get("account_id"), "account_id"),
            symbol=_text(payload.get("symbol"), "symbol"),
            side=_text(payload.get("side"), "side"),
            intent=_text(payload.get("intent"), "intent"),
            quantity=payload["quantity"],
            trade_date=_text(payload.get("trade_date"), "trade_date"),
            session=_text(payload.get("session"), "session"),
            created_at=_text(payload.get("created_at"), "created_at"),
            report_id=_text(payload.get("report_id"), "report_id"),
            limit_low=money("limit_low"),
            limit_high=money("limit_high"),
            reference_price=money("reference_price"),
            order_price=money("order_price"),
            order_style=_opt_text(payload.get("order_style")),
            parent_order_id=_opt_text(payload.get("parent_order_id")),
            invalidation=money("invalidation"),
            risk_amount=money("risk_amount"),
            cash_impact=money("cash_impact"),
            candidate_id=_opt_text(payload.get("candidate_id")),
            role=_opt_text(payload.get("role")) or "trading_position",
            strategy_id=_opt_text(payload.get("strategy_id")) or "unassigned",
            holding_horizon=_opt_text(payload.get("holding_horizon"))
            or "swing_position",
            buyback_commitment=(
                dict(payload["buyback_commitment"])
                if isinstance(payload.get("buyback_commitment"), Mapping)
                else None
            ),
        )


def _order_id(**parts: Any) -> str:
    """Content-addressed id.

    ``created_at`` is deliberately excluded: two runs of the same decision must
    produce the *same* order, otherwise re-running a session silently doubles
    the book (and PT-3's idempotency check has nothing stable to key on).
    """

    digest = hashlib.sha256(
        json.dumps(parts, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return f"po-{digest[:24]}"


# --- limit-leg money (plan v2 §3.3) ----------------------------------------
# A limit fill executes AT the order price or better (the broker decides
# which), so no slippage is layered on its cash figures.  The legacy
# ``buy_cost`` / ``sell_proceeds`` keep their slippage for benchmark fills.
def _limit_buy_cost(quantity: int, price: Decimal, policy: BudgetPolicy) -> Decimal:
    notional = price * quantity
    return notional + buy_fee(notional, policy)


def _limit_sell_proceeds(
    quantity: int, price: Decimal, policy: BudgetPolicy
) -> Decimal:
    notional = price * quantity
    return notional - notional * policy.sell_fee_rate


_ORDER_STYLES = frozenset({"limit", "market"})


# --- open-before-market amendments (plan v2 §3.5 / P3) ----------------------
# A cancel/amend is an explicit event written before the market opens -- the
# only unambiguous window when the day's limit orders have not entered the
# market -- not a resend of the same order id.  A cancel removes the order
# behind an ``order_cancelled`` order rejection (so reconcile still sees one
# outcome per plan); an amend mints a successor order with a fresh content id
# that points back at its parent.

#: Tick grid of an amended limit price (same grid the plan prices on).
AMEND_TICK = Decimal("0.01")


def _tick_aligned(price: Decimal) -> bool:
    return price == price.quantize(AMEND_TICK)


def build_amended_order(
    parent: PaperOrder,
    new_order_price: Decimal,
    policy: BudgetPolicy,
) -> PaperOrder:
    """The successor order of an amended limit order (plan v2 §3.5).

    Same instrument (report/session/symbol/quantity), new limit price: a new
    content-addressed id (the parent id joins the hash) and a fresh
    reservation recomputed at the new price, so reserve == booked cost still
    holds to the cent.  Two fail-closed rails:

    - the price must be tick-aligned and inside the parent's band (a manual
      price outside the band is not a tighter version of the plan, it is a
      different trade);
    - the amendment may only move the price in the conservative direction --
      a buy limit lower, a sell limit higher.  Chasing a price (buy higher /
      sell lower) is a fresh attack decision that belongs to a same-day
      session's own report, not to the amend channel; the conservative-only
      rule also keeps ``risk_amount`` monotone non-increasing, so the round's
      budget state needs no re-validation.
    """
    if parent.order_style != "limit":
        raise ValueError("only a limit order can be amended")
    if not isinstance(new_order_price, Decimal) or new_order_price <= 0:
        raise ValueError("new_order_price must be a positive Decimal")
    if not _tick_aligned(new_order_price):
        raise ValueError("new_order_price must be tick-aligned (0.01)")
    if parent.limit_low is not None and new_order_price < parent.limit_low:
        raise ValueError("new_order_price must stay inside the band")
    if parent.limit_high is not None and new_order_price > parent.limit_high:
        raise ValueError("new_order_price must stay inside the band")
    if parent.side == "buy":
        if parent.order_price is None:  # a limit order always carries one
            raise ValueError("a limit order needs a positive order_price")
        if new_order_price > parent.order_price:
            raise ValueError("a buy limit can only be amended downwards")
    elif parent.side == "sell":
        if parent.order_price is None:
            raise ValueError("a limit order needs a positive order_price")
        if new_order_price < parent.order_price:
            raise ValueError("a sell limit can only be amended upwards")

    if parent.side == "buy":
        cash_impact = -_limit_buy_cost(parent.quantity, new_order_price, policy)
        risk_amount = (
            parent.quantity * (new_order_price - parent.invalidation)
            if parent.invalidation is not None
            else None
        )
    else:
        cash_impact = _limit_sell_proceeds(parent.quantity, new_order_price, policy)
        risk_amount = None

    order_id = _order_id(
        schema_version=parent.schema_version,
        account_id=parent.account_id,
        report_id=parent.report_id,
        trade_date=parent.trade_date,
        session=parent.session,
        symbol=parent.symbol,
        side=parent.side,
        intent=parent.intent,
        quantity=parent.quantity,
        limit_low=None if parent.limit_low is None else _money(parent.limit_low),
        limit_high=None if parent.limit_high is None else _money(parent.limit_high),
        order_price=_money(new_order_price),
        parent_order_id=parent.order_id,
    )
    return replace(
        parent,
        order_id=order_id,
        order_price=new_order_price,
        parent_order_id=parent.order_id,
        cash_impact=cash_impact,
        risk_amount=risk_amount,
    )


def apply_order_amendments(
    batch: PaperOrderBatch,
    amendments: Sequence[Mapping[str, Any]],
    policy: BudgetPolicy,
) -> tuple[PaperOrderBatch, list[dict[str, Any]], list[dict[str, Any]]]:
    """Apply pre-open amendments to one order batch (plan v2 §3.5).

    Each amendment addresses a plan by ``(symbol, intent)`` -- the identity a
    human can see in the frozen report before the order id exists.  Returns
    ``(batch, applied, ignored)``: ``applied`` rows are the audit trail of
    what was cancelled or amended; ``ignored`` rows are explicit refusals
    (unknown address, duplicate instruction, bad price) -- nothing is dropped
    silently.
    """
    applied: list[dict[str, Any]] = []
    ignored: list[dict[str, Any]] = []
    if not amendments:
        return batch, applied, ignored

    def _amend_note(amendment: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "created_at": amendment.get("created_at"),
            "reason_code": amendment.get("reason_code"),
            "note": amendment.get("note"),
        }

    by_address: dict[tuple[str, str], PaperOrder] = {}
    for order in batch.orders:
        by_address.setdefault((order.symbol, order.intent), order)

    seen: set[tuple[str, str]] = set()
    for amendment in amendments:
        symbol = str(amendment.get("symbol") or "")
        intent = str(amendment.get("intent") or "")
        address = (symbol, intent)
        action = amendment.get("action")
        record = {"symbol": symbol, "intent": intent, "action": action}
        if address in seen:
            ignored.append({**record, "reason": "duplicate_amendment"})
            continue
        seen.add(address)
        parent = by_address.get(address)
        if parent is None:
            ignored.append({**record, "reason": "order_not_found"})
            continue
        if action == "cancel":
            rejection = OrderRejection(
                symbol=parent.symbol,
                intent=parent.intent,
                side=parent.side,
                reason_code=REASON_ORDER_CANCELLED,
                trade_date=parent.trade_date,
                session=parent.session,
                report_id=parent.report_id,
                detail={"amendment": "cancel", **_amend_note(amendment)},
                requested_quantity=parent.quantity,
            )
            batch = replace(
                batch,
                orders=tuple(
                    order for order in batch.orders if order.order_id != parent.order_id
                ),
                rejections=(*batch.rejections, rejection),
            )
            by_address.pop(address)
            applied.append(
                {
                    **record,
                    "order_id": parent.order_id,
                    "report_id": parent.report_id,
                    **_amend_note(amendment),
                }
            )
        elif action == "amend":
            try:
                price = Decimal(str(amendment.get("new_order_price")))
                successor = build_amended_order(parent, price, policy)
            except (ValueError, ArithmeticError) as error:
                ignored.append(
                    {**record, "reason": "invalid_amend_price", "detail": str(error)}
                )
                continue
            batch = replace(
                batch,
                orders=tuple(
                    successor if order.order_id == parent.order_id else order
                    for order in batch.orders
                ),
            )
            by_address[address] = successor
            amended_price = successor.order_price
            applied.append(
                {
                    **record,
                    "parent_order_id": parent.order_id,
                    "order_id": successor.order_id,
                    "new_order_price": (
                        float(amended_price) if amended_price is not None else None
                    ),
                    "report_id": parent.report_id,
                    **_amend_note(amendment),
                }
            )
        else:
            ignored.append({**record, "reason": "unknown_action"})
    return batch, applied, ignored


@dataclass(frozen=True)
class OrderRejection:
    """A plan that claimed a trade and could not become one."""

    symbol: str
    intent: str
    side: str
    reason_code: str
    trade_date: str
    session: str
    report_id: str
    detail: Mapping[str, Any] = field(default_factory=dict)
    requested_quantity: int | None = None
    propagated_reason_codes: tuple[str, ...] = ()
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        for name in ("symbol", "reason_code", "trade_date", "session", "report_id"):
            object.__setattr__(self, name, _text(getattr(self, name), name))
        if self.requested_quantity is not None and (
            isinstance(self.requested_quantity, bool)
            or not isinstance(self.requested_quantity, int)
        ):
            raise ValueError("requested_quantity must be an integer or None")

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(
            {
                "schema_version": self.schema_version,
                "symbol": self.symbol,
                "intent": self.intent,
                "side": self.side,
                "reason_code": self.reason_code,
                "trade_date": self.trade_date,
                "session": self.session,
                "report_id": self.report_id,
                "detail": dict(self.detail),
                "requested_quantity": self.requested_quantity,
                "propagated_reason_codes": list(self.propagated_reason_codes),
            }
        )


@dataclass(frozen=True)
class PaperOrderBatch:
    """Orders plus refusals, for one report on one session."""

    account_id: str
    trade_date: str
    session: str
    report_id: str
    orders: tuple[PaperOrder, ...] = ()
    rejections: tuple[OrderRejection, ...] = ()
    schema_version: int = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "account_id": self.account_id,
            "trade_date": self.trade_date,
            "session": self.session,
            "report_id": self.report_id,
            "orders": [order.to_dict() for order in self.orders],
            "rejections": [rejection.to_dict() for rejection in self.rejections],
        }


# --------------------------------------------------------------------------- #
# projection
# --------------------------------------------------------------------------- #


def _budget_by_symbol(report: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    constraints = report.get("account_constraints")
    if not isinstance(constraints, Mapping):
        return {}
    decisions = constraints.get("budget_decisions")
    result: dict[str, Mapping[str, Any]] = {}
    if isinstance(decisions, Sequence) and not isinstance(decisions, (str, bytes)):
        for item in decisions:
            if not isinstance(item, Mapping):
                continue
            symbol = _opt_text(item.get("symbol"))
            if symbol is not None and symbol not in result:
                result[symbol] = item
    return result


def _candidate_by_symbol(report: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    candidates = report.get("strategy_candidates")
    result: dict[str, Mapping[str, Any]] = {}
    if isinstance(candidates, Sequence) and not isinstance(candidates, (str, bytes)):
        for item in candidates:
            if not isinstance(item, Mapping):
                continue
            symbol = _opt_text(item.get("symbol")) or _opt_text(item.get("code"))
            if symbol is not None and symbol not in result:
                result[symbol] = item
    return result


def build_paper_orders(
    report: Mapping[str, Any],
    *,
    account: PaperAccountState,
    policy: BudgetPolicy,
    trade_date: str,
    session: str,
    created_at: str,
    default_role: str = "trading_position",
    default_holding_horizon: str = "swing_position",
    lot_size: int = LOT_SIZE,
    expand_t_legs: bool = False,
) -> PaperOrderBatch:
    """Turn one decision report into orders and recorded refusals.

    Cash and risk are consumed in plan order, so a batch is checked the way a
    real session would spend them: sequentially, not each in isolation.
    """

    if not isinstance(report, Mapping):
        raise ValueError("report must be a mapping")
    if not isinstance(policy, BudgetPolicy):
        raise ValueError("policy must be a BudgetPolicy")
    if isinstance(lot_size, bool) or not isinstance(lot_size, int) or lot_size < 1:
        raise ValueError("lot_size must be a positive integer")

    trade_date = _iso_date(trade_date, "trade_date")
    session = _text(session, "session")
    created_at = _text(created_at, "created_at")

    # Shape before identity: a report with no plans is the more fundamental
    # problem, and reporting it first means the caller is not told to fix an id
    # on an artifact that cannot be projected at all.
    plans = report.get("execution_plans")
    if not isinstance(plans, Sequence) or isinstance(plans, (str, bytes)):
        raise ValueError("report has no execution_plans list")

    report_id = _text(report.get("report_id"), "report_id")

    budget_by_symbol = _budget_by_symbol(report)
    candidate_by_symbol = _candidate_by_symbol(report)

    orders: list[PaperOrder] = []
    rejections: list[OrderRejection] = []
    cash_left = account.spendable_cash
    risk_left = account.remaining_risk_budget
    slots_left = account.open_slots
    claimed: set[str] = set()

    for entry in plans:
        if not isinstance(entry, Mapping):
            continue
        symbol = _opt_text(entry.get("symbol"))
        if symbol is None:
            continue
        plan = entry.get("plan")
        if not isinstance(plan, Mapping):
            rejections.append(
                OrderRejection(
                    symbol=symbol,
                    intent="",
                    side="none",
                    reason_code=REASON_PLAN_MISSING,
                    trade_date=trade_date,
                    session=session,
                    report_id=report_id,
                )
            )
            continue

        action = _opt_text(plan.get("action_type"))
        if action is None or action not in _CLAIM_ACTIONS:
            # Nothing was claimed, so nothing was refused.
            continue

        intent = action
        side = (
            "buy"
            if action in _BUY_ACTIONS
            else ("sell" if action in _SELL_ACTIONS else "")
        )

        def reject(
            reason_code: str,
            *,
            detail: Mapping[str, Any] | None = None,
            requested: int | None = None,
            propagated: tuple[str, ...] = (),
        ) -> None:
            rejections.append(
                OrderRejection(
                    symbol=symbol,
                    intent=intent,
                    side=side or "none",
                    reason_code=reason_code,
                    trade_date=trade_date,
                    session=session,
                    report_id=report_id,
                    detail=dict(detail or {}),
                    requested_quantity=requested,
                    propagated_reason_codes=propagated,
                )
            )

        if symbol in claimed:
            reject(REASON_DUPLICATE)
            continue
        claimed.add(symbol)

        if not side:
            if not expand_t_legs:
                reject(
                    REASON_T_LEG,
                    detail={
                        "note": (
                            "a T action is two legs; one order cannot express it. "
                            "Expand the legs before projecting."
                        )
                    },
                    propagated=_codes(plan.get("reason_codes")),
                )
                continue
            if not plan_is_fillable(plan):
                reject(
                    REASON_NOT_EXECUTABLE,
                    propagated=_codes(plan.get("reason_codes")),
                )
                continue
            if account.buy_halted:
                reject(REASON_DRAWDOWN_HALT, detail={"drawdown_halt": True})
                continue
            budget = budget_by_symbol.get(symbol)
            if budget is None:
                reject(REASON_BUDGET_MISSING)
                continue
            if _opt_text(budget.get("status")) != _BUDGET_APPROVED:
                reject(
                    REASON_BUDGET_REJECTED,
                    detail={
                        "budget_status": _opt_text(budget.get("status")) or "unknown"
                    },
                    propagated=_codes(budget.get("reason_codes")),
                )
                continue
            candidate = candidate_by_symbol.get(symbol, {})
            t_legs = candidate.get("t_legs")
            if not isinstance(t_legs, Sequence) or len(t_legs) != 2:
                reject(REASON_T_LEG, detail={"note": "t_legs missing"})
                continue
            qty_a = (
                _opt_int(t_legs[0].get("quantity"))
                if isinstance(t_legs[0], Mapping)
                else None
            )
            qty_b = (
                _opt_int(t_legs[1].get("quantity"))
                if isinstance(t_legs[1], Mapping)
                else None
            )
            if (
                qty_a is None
                or qty_b is None
                or qty_a != qty_b
                or qty_a <= 0
                or qty_a % lot_size != 0
            ):
                reject(REASON_LOT_ZERO, detail={"t_legs": t_legs})
                continue
            state = account.positions.get(symbol)
            sellable = (
                _opt_int(plan.get("sellable_quantity"))
                if _opt_int(plan.get("sellable_quantity")) is not None
                else (None if state is None else state.sellable_quantity)
            )
            if sellable is None or sellable < qty_a:
                reject(
                    REASON_NOTHING_SELLABLE,
                    detail={"sellable_quantity": sellable or 0},
                    requested=qty_a,
                )
                continue
            band = _band(plan.get("entry_band"))
            ref_price = _opt_decimal(plan.get("trigger_price")) or (
                band[1] if band is not None else None
            )
            if ref_price is None or ref_price <= 0:
                reject(REASON_PRICE_MISSING, requested=qty_a)
                continue
            buy_leg_cost = buy_cost(qty_a, ref_price, policy)
            if buy_leg_cost > cash_left:
                reject(
                    REASON_CASH_SHORT,
                    detail={
                        "estimated_cost": buy_leg_cost,
                        "cash_remaining": cash_left,
                    },
                    requested=qty_a,
                )
                continue
            commitment = candidate.get("buyback_commitment")
            commitment_dict = (
                dict(commitment)
                if (action == "inverse_t" and isinstance(commitment, Mapping))
                else None
            )
            leg_role = _opt_text(candidate.get("role")) or default_role
            leg_strategy = _opt_text(candidate.get("strategy_id")) or "unassigned"
            leg_horizon = (
                _opt_text(candidate.get("holding_horizon")) or default_holding_horizon
            )
            leg_cand_id = _opt_text(candidate.get("candidate_id"))
            leg_inv = _opt_decimal(plan.get("invalidation"))
            for leg_spec in t_legs:
                leg_side = str(leg_spec.get("side"))
                leg_intent = "t_buy" if leg_side == "buy" else "t_sell"
                leg_cash = (
                    -buy_leg_cost
                    if leg_side == "buy"
                    else sell_proceeds(qty_a, ref_price, policy)
                )
                orders.append(
                    PaperOrder(
                        order_id=_order_id(
                            schema_version=SCHEMA_VERSION,
                            account_id=account.account_id,
                            report_id=report_id,
                            trade_date=trade_date,
                            session=session,
                            symbol=symbol,
                            side=leg_side,
                            intent=leg_intent,
                            quantity=qty_a,
                        ),
                        account_id=account.account_id,
                        symbol=symbol,
                        side=leg_side,
                        intent=leg_intent,
                        quantity=qty_a,
                        trade_date=trade_date,
                        session=session,
                        created_at=created_at,
                        report_id=report_id,
                        limit_low=None if band is None else band[0],
                        limit_high=None if band is None else band[1],
                        reference_price=ref_price,
                        invalidation=leg_inv,
                        risk_amount=Decimal("0"),
                        cash_impact=leg_cash,
                        candidate_id=leg_cand_id,
                        role=leg_role,
                        strategy_id=leg_strategy,
                        holding_horizon=leg_horizon,
                        buyback_commitment=(
                            commitment_dict if leg_side == "sell" else None
                        ),
                    )
                )
            continue

        if not plan_is_fillable(plan):
            reject(
                REASON_NOT_EXECUTABLE,
                propagated=_codes(plan.get("reason_codes")),
            )
            continue

        if side == "buy" and account.buy_halted:
            reject(REASON_DRAWDOWN_HALT, detail={"drawdown_halt": True})
            continue

        budget = budget_by_symbol.get(symbol)
        if budget is None:
            reject(REASON_BUDGET_MISSING)
            continue
        budget_status = _opt_text(budget.get("status"))
        if budget_status != _BUDGET_APPROVED:
            reject(
                REASON_BUDGET_REJECTED,
                detail={"budget_status": budget_status or "unknown"},
                propagated=_codes(budget.get("reason_codes")),
            )
            continue
        proposed = _opt_int(budget.get("proposed_quantity"))
        if proposed is None:
            reject(REASON_BUDGET_QUANTITY_MISSING)
            continue
        plan_size = _opt_int(plan.get("size"))
        if plan_size is None:
            reject(REASON_PLAN_SIZE_MISSING)
            continue

        # The plan says what would be ideal; the budget says what fits the caps.
        # The smaller of the two is the only quantity both layers agreed to.
        requested = min(proposed, plan_size)
        if requested <= 0:
            reject(
                REASON_NON_POSITIVE_SIZE,
                detail={"proposed_quantity": proposed, "plan_size": plan_size},
                requested=max(0, requested),
            )
            continue

        if side == "sell":
            sellable = _opt_int(plan.get("sellable_quantity"))
            if sellable is None:
                state = account.positions.get(symbol)
                sellable = None if state is None else state.sellable_quantity
            if sellable is None:
                reject(REASON_SELLABLE_UNKNOWN, requested=requested)
                continue
            if sellable <= 0:
                reject(
                    REASON_NOTHING_SELLABLE,
                    detail={"sellable_quantity": 0},
                    requested=requested,
                )
                continue
            if requested > sellable:
                requested = sellable

        rounded = (requested // lot_size) * lot_size
        if rounded <= 0:
            reject(
                REASON_LOT_ZERO,
                detail={"requested_quantity": requested, "lot_size": lot_size},
                requested=requested,
            )
            continue

        band = _band(plan.get("entry_band"))
        if plan.get("entry_band") is not None and band is None:
            reject(REASON_BAND_INVALID, requested=rounded)
            continue
        if band is not None and band[0] > band[1]:
            reject(
                REASON_BAND_INVALID,
                detail={"limit_low": band[0], "limit_high": band[1]},
                requested=rounded,
            )
            continue

        invalidation = _opt_decimal(plan.get("invalidation"))
        reference_price = _opt_decimal(plan.get("trigger_price"))
        order_style_raw = _opt_text(plan.get("order_style"))
        order_style = order_style_raw if order_style_raw in _ORDER_STYLES else None
        order_price = _opt_decimal(plan.get("order_price"))
        is_limit = order_style == "limit"
        if is_limit and (order_price is None or order_price <= 0):
            # The plan declared a limit leg without a usable price: refuse
            # rather than silently falling back to the benchmark fill.
            reject(REASON_ORDER_PRICE_MISSING, requested=rounded)
            continue
        if order_price is not None and order_price <= 0:
            order_price = None
            order_style = None

        risk_amount: Decimal | None = None
        cash_impact: Decimal = Decimal("0")
        opens_new_slot = side == "buy" and symbol not in account.slot_symbols

        if side == "buy":
            if band is None:
                reject(REASON_BAND_MISSING, requested=rounded)
                continue
            if invalidation is None:
                reject(REASON_INVALIDATION_MISSING, requested=rounded)
                continue
            # A limit leg risks the distance from the order price, not from the
            # band top: the fill cannot happen above the order price.
            if is_limit:
                if order_price is None:  # unreachable: refused above
                    reject(REASON_ORDER_PRICE_MISSING, requested=rounded)
                    continue
                risk_ceiling = order_price
            else:
                risk_ceiling = band[1]
            if invalidation >= risk_ceiling:
                reject(
                    REASON_INVALIDATION_INVALID,
                    detail={"invalidation": invalidation, "limit_high": risk_ceiling},
                    requested=rounded,
                )
                continue
            # Worst case: legacy fills at the top of the band; a limit buy can
            # never fill above its order price.
            buy_price = risk_ceiling
            risk_amount = Decimal(rounded) * (buy_price - invalidation)
            single_remaining = account.single_trade_risk_cap
            total_remaining = risk_left
            # 两层预算：单笔最坏亏损 ≤ 单笔预算（权益×1%），且本批累计
            # 在险 + 这笔 ≤ 总在场风险帽余量（权益×3% − 已用）。两者任一
            # 不够就拒，detail 同时给出两个口径。
            if risk_amount > single_remaining or risk_amount > total_remaining:
                reject(
                    REASON_RISK_EXCEEDED,
                    detail={
                        "risk_amount": risk_amount,
                        "risk_budget_remaining": min(single_remaining, total_remaining),
                        "single_trade_remaining": single_remaining,
                        "total_risk_remaining": total_remaining,
                        "invalidation": invalidation,
                    },
                    requested=rounded,
                )
                continue
            cost = (
                _limit_buy_cost(rounded, buy_price, policy)
                if is_limit
                else buy_cost(rounded, buy_price, policy)
            )
            if cost > cash_left:
                reject(
                    REASON_CASH_SHORT,
                    detail={"estimated_cost": cost, "cash_remaining": cash_left},
                    requested=rounded,
                )
                continue
            if opens_new_slot and slots_left <= 0:
                reject(
                    REASON_MAX_POSITIONS,
                    detail={"max_positions": account.max_positions, "open_slots": 0},
                    requested=rounded,
                )
                continue
            cash_left -= cost
            cash_impact = -cost
        else:
            sell_price = (
                order_price
                if is_limit
                else (band[0] if band is not None else reference_price)
            )
            if sell_price is None:
                reject(REASON_PRICE_MISSING, requested=rounded)
                continue
            proceeds = (
                _limit_sell_proceeds(rounded, sell_price, policy)
                if is_limit
                else sell_proceeds(rounded, sell_price, policy)
            )
            cash_left += proceeds
            cash_impact = proceeds

        if opens_new_slot:
            slots_left -= 1

        candidate = candidate_by_symbol.get(symbol, {})
        order_id = _order_id(
            schema_version=SCHEMA_VERSION,
            account_id=account.account_id,
            report_id=report_id,
            trade_date=trade_date,
            session=session,
            symbol=symbol,
            side=side,
            intent=intent,
            quantity=rounded,
            limit_low=None if band is None else _money(band[0]),
            limit_high=None if band is None else _money(band[1]),
            # Legacy orders keep the exact pre-v2 id (adding a key would change
            # the hash and orphan every booked source_action_id).  A limit leg
            # is a different instrument, so its price joins the identity.
            **(
                {"order_price": _money(order_price)}
                if is_limit and order_price is not None
                else {}
            ),
        )
        orders.append(
            PaperOrder(
                order_id=order_id,
                account_id=account.account_id,
                symbol=symbol,
                side=side,
                intent=intent,
                quantity=rounded,
                trade_date=trade_date,
                session=session,
                created_at=created_at,
                report_id=report_id,
                limit_low=None if band is None else band[0],
                limit_high=None if band is None else band[1],
                reference_price=reference_price,
                order_price=order_price if is_limit else None,
                order_style=order_style,
                invalidation=invalidation,
                risk_amount=risk_amount,
                cash_impact=cash_impact,
                candidate_id=_opt_text(candidate.get("candidate_id")),
                role=_opt_text(candidate.get("role")) or default_role,
                strategy_id=_opt_text(candidate.get("strategy_id")) or "unassigned",
                holding_horizon=(
                    _opt_text(candidate.get("holding_horizon"))
                    or default_holding_horizon
                ),
            )
        )
        if risk_amount is not None:
            risk_left -= risk_amount

    return PaperOrderBatch(
        account_id=account.account_id,
        trade_date=trade_date,
        session=session,
        report_id=report_id,
        orders=tuple(orders),
        rejections=tuple(rejections),
    )
