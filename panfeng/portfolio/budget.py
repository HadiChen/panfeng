from __future__ import annotations
from dataclasses import dataclass, replace
from decimal import Decimal, ROUND_HALF_UP
from panfeng.contracts import ActionPlan, ActionType
from .ledger import Position

# 2026-12-25 账户风险口径（老大拍板方案）：
#   * 单笔风险预算 = 权益 × 1%（试仓再 ÷3，仍由 sizing 层 `_size_candidate` 执行）；
#   * 总在场风险帽 = 权益 × 3%，独立于单笔——已用风险超过帽只禁止新开仓，
#     不会把事实中的 used_risk_budget 判为非法；
#   * 个股结构止损距离上限 = 成本 × 10%，超过的候选拒绝开仓（不截断止损）；
#   * 回撤熔断 = 权益从峰值回落 10%（可选开启，见 PortfolioBinding）。
# 2026-12-30 修订：在场风险改按「本金在险」计——Σ 股数 × (持仓成本 − 当前有效
# 结构止损)，止损线上移即释放占用；原「现价 − 原始失效位」口径把浮盈计入在险，
# 权益每涨 1 元占用涨 1 元而帽只涨 0.03 元，赢一笔就把总帽吃穿，已废除。
# 敞口帽（单票/策略/板块/相关性）自 2026-12-30 起按总权益比例逐日派生，不再是
# 写死的绝对金额（见 BudgetPolicy.scaled_to_equity 与 resolution._parse_policy）。
SINGLE_TRADE_RISK_RATIO = Decimal("0.01")
TOTAL_RISK_RATIO = Decimal("0.03")
MAX_STOP_DISTANCE_RATIO = Decimal("0.10")
DRAWDOWN_HALT_RATIO = Decimal("0.10")
# 模拟盘最大持仓数（心跳 MAX_ACTIONS 按 2× 派生：最多 max_positions 笔退出
# + max_positions 笔开/加仓意图，避免自动止损打爆信封连坐整轮心跳）。
DEFAULT_MAX_POSITIONS = 6
_RISK_MONEY_QUANTUM = Decimal("0.000001")


def risk_caps_for_equity(total_equity: Decimal) -> tuple[Decimal, Decimal]:
    """(单笔风险预算, 总在场风险帽) —— 由权益按固定比例派生，量化到列精度。"""

    if isinstance(total_equity, bool) or not isinstance(total_equity, Decimal):
        raise ValueError("total_equity must be a Decimal")
    if total_equity < 0:
        raise ValueError("total_equity must be non-negative")
    single = (total_equity * SINGLE_TRADE_RISK_RATIO).quantize(
        _RISK_MONEY_QUANTUM, rounding=ROUND_HALF_UP
    )
    total = (total_equity * TOTAL_RISK_RATIO).quantize(
        _RISK_MONEY_QUANTUM, rounding=ROUND_HALF_UP
    )
    return single, total


def bootstrap_risk_caps(
    starting_cash: Decimal, *, single_trade_override: Decimal | None = None
) -> tuple[Decimal, Decimal]:
    """账户初始化时的 (单笔预算, 总在场风险帽)。

    总帽始终由权益 × 3% 派生，不随显式单笔覆盖放大——两层预算独立；
    单笔覆盖只替换第一项，且必须非负 Decimal（fail-closed，不猜默认值）。
    """

    single, total = risk_caps_for_equity(starting_cash)
    if single_trade_override is not None:
        if isinstance(single_trade_override, bool) or not isinstance(
            single_trade_override, Decimal
        ):
            raise ValueError("single_trade_override must be a Decimal")
        if single_trade_override < 0:
            raise ValueError("single_trade_override must be non-negative")
        single = single_trade_override
    return single, total


def equity_drawdown_ratio(peak_equity: Decimal, total_equity: Decimal) -> Decimal:
    """权益自峰值的回撤比例（0 表示未回撤/创新高）。"""

    if isinstance(peak_equity, bool) or not isinstance(peak_equity, Decimal):
        raise ValueError("peak_equity must be a Decimal")
    if isinstance(total_equity, bool) or not isinstance(total_equity, Decimal):
        raise ValueError("total_equity must be a Decimal")
    if peak_equity <= 0 or total_equity >= peak_equity:
        return Decimal("0")
    return (peak_equity - total_equity) / peak_equity


def drawdown_halted(
    peak_equity: Decimal,
    total_equity: Decimal,
    *,
    enabled: bool,
    threshold: Decimal = DRAWDOWN_HALT_RATIO,
) -> bool:
    """是否触发回撤熔断：开关开启且回撤达到阈值。"""

    if not enabled:
        return False
    return equity_drawdown_ratio(peak_equity, total_equity) >= threshold


@dataclass(frozen=True)
class BudgetPolicy:
    symbol_cap: Decimal
    strategy_cap: Decimal
    sector_cap: Decimal
    correlation_cap: Decimal
    hard_risk_cash_reserve: Decimal = Decimal("0")
    # The portfolio-wide total-risk ceiling, decided *before* any per-symbol
    # question.  Unset means the level is recorded as unconstrained rather
    # than read as "unlimited": an absent ceiling must not silently become a
    # decision the operator never made.
    market_risk_cap: Decimal | None = None
    # 费率表（2026-10-12 口径决策：费用估算进入预算/仓位层，账本 cost_basis
    # 维持不含费的成交均价口径不变——两个口径各自声明，不混同）。默认 0 使
    # 旧配置下所有可负担量与现金增量逐字节不变。
    # 买入费率（佣金+过户费等，占成交额比例，如万 2.5 = 0.00025）。
    buy_fee_rate: Decimal = Decimal("0")
    # 佣金最低门槛（如 5 元）：单笔费用 = max(成交额×费率, 最低门槛)。
    buy_fee_minimum: Decimal = Decimal("0")
    # 卖出费率（印花税+卖出佣金等，占成交额比例，如 0.0005 印花税）。
    sell_fee_rate: Decimal = Decimal("0")
    # 滑点率（成交价上浮占比，如 0.001）：买卖两侧对称——买入抬高成本、
    # 卖出压低回款，与 t1 的 MarketSession.slippage_rate 同源同义。0 = 不计。
    slippage_rate: Decimal = Decimal("0")
    # 流动性参与率上限（如 0.10 = 单笔不超过近 5 日均量的 10%），
    # 由 T 交易计划经 max_liquidity_shares 消费；0 = 不设流动性上限。
    liquidity_participation_rate: Decimal = Decimal("0")
    # 2026-12-30：敞口帽改按总权益比例配置（0~1）。四个比例同时给出时，
    # 绝对金额由 scaled_to_equity(总权益) 在每次决策前派生——权益涨，帽子跟着涨；
    # 为 None 表示调用方直接给了上面四个绝对金额（测试/无绑定路径），行为不变。
    symbol_cap_ratio: Decimal | None = None
    strategy_cap_ratio: Decimal | None = None
    sector_cap_ratio: Decimal | None = None
    correlation_cap_ratio: Decimal | None = None
    # 记录比例帽已按哪个总权益缩放（None = 尚未缩放）。比例配置若未缩放直接
    # 进预算层，propose_budget 会显式报错，而不是靠 0 占位静默全拒。
    equity_scaled_from: Decimal | None = None

    def __post_init__(self) -> None:
        ratios = (
            self.symbol_cap_ratio,
            self.strategy_cap_ratio,
            self.sector_cap_ratio,
            self.correlation_cap_ratio,
        )
        if any(ratio is not None for ratio in ratios):
            if any(ratio is None for ratio in ratios):
                raise ValueError("exposure cap ratios must be configured together")
            for ratio in ratios:
                if (
                    isinstance(ratio, bool)
                    or not isinstance(ratio, Decimal)
                    or not ratio.is_finite()
                    or ratio <= 0
                    or ratio > 1
                ):
                    raise ValueError(
                        "exposure cap ratios must be finite Decimals in (0, 1]"
                    )
        if self.equity_scaled_from is not None and (
            isinstance(self.equity_scaled_from, bool)
            or not isinstance(self.equity_scaled_from, Decimal)
            or not self.equity_scaled_from.is_finite()
            or self.equity_scaled_from < 0
        ):
            raise ValueError("equity_scaled_from must be a finite non-negative Decimal")

    @property
    def requires_equity_scaling(self) -> bool:
        """比例口径且尚未按当日总权益派生绝对帽。"""

        return self.symbol_cap_ratio is not None and self.equity_scaled_from is None

    def scaled_to_equity(self, total_equity: Decimal) -> BudgetPolicy:
        """把比例口径的敞口帽换算成当日绝对金额（与 1%/3% 风险帽同一基数：总权益）。"""

        if self.symbol_cap_ratio is None:
            return self
        if isinstance(total_equity, bool) or not isinstance(total_equity, Decimal):
            raise ValueError("total_equity must be a Decimal")
        if not total_equity.is_finite() or total_equity < 0:
            raise ValueError("total_equity must be a finite non-negative Decimal")
        quantum = Decimal("0.01")

        def cap(ratio: Decimal) -> Decimal:
            return (total_equity * ratio).quantize(quantum, rounding=ROUND_HALF_UP)

        return replace(
            self,
            symbol_cap=cap(self.symbol_cap_ratio),  # type: ignore[arg-type]
            strategy_cap=cap(self.strategy_cap_ratio),  # type: ignore[arg-type]
            sector_cap=cap(self.sector_cap_ratio),  # type: ignore[arg-type]
            correlation_cap=cap(self.correlation_cap_ratio),  # type: ignore[arg-type]
            equity_scaled_from=total_equity,
        )


def buy_fee(notional: Decimal, policy: BudgetPolicy) -> Decimal:
    """单笔买入费用：成交额×费率与最低门槛取大。"""

    fee = notional * policy.buy_fee_rate
    if policy.buy_fee_minimum > fee:
        fee = policy.buy_fee_minimum
    return fee


def buy_cost(quantity: int, price: Decimal, policy: BudgetPolicy) -> Decimal:
    """买入总现金支出：滑点上浮后的成交额 + 费用。

    预算与 sizing 层的唯一可负担口径，与 t1 的
    ``unit = price × (1 + fee_rate + slippage_rate)`` 同源。
    """

    notional = price * quantity
    return notional * (1 + policy.slippage_rate) + buy_fee(notional, policy)


def sell_proceeds(quantity: int, price: Decimal, policy: BudgetPolicy) -> Decimal:
    """卖出净现金回款：成交额 − 费用 − 滑点（与 t1 卖腿同口径）。

    敞口增量按现价成交额滚动（与市值敞口口径对齐）。
    """

    notional = price * quantity
    return notional * (1 - policy.sell_fee_rate - policy.slippage_rate)


@dataclass(frozen=True)
class BudgetContext:
    as_of: object
    available_cash: Decimal
    symbol_exposure: dict[str, Decimal] | None = None
    strategy_exposure: dict[str, Decimal] | None = None
    sector_exposure: dict[str, Decimal] | None = None
    correlation_exposure: dict[str, Decimal] | None = None


@dataclass(frozen=True)
class BudgetRequest:
    symbol: str
    action_plan: ActionPlan
    desired_quantity: int
    price: Decimal
    role: str
    strategy_id: str
    sector_id: str
    correlation_id: str | None
    has_fresh_setup: bool
    core_maintenance: bool = False
    position: Position | None = None
    # The buy leg of a planned T, already matched to the sellable base and the
    # available cash by the two-leg state machine.  ``None`` means no such plan
    # exists - which is exactly why a T without one is refused below: a T with
    # no legs is not a T, and budgeting it as if it were one would invent
    # liquidity the account does not have.
    t_buy_leg_quantity: int | None = None


@dataclass(frozen=True)
class BudgetDecision:
    status: str
    proposed_quantity: int
    binding_cap: str | None = None
    reason_codes: tuple[str, ...] = ()
    cash_delta: Decimal = Decimal("0")
    exposure_delta: Decimal = Decimal("0")
    # What every level of the ladder allowed, in ladder order.  Empty on the
    # decisions that are refused before the ladder runs (an action with no
    # budget leg, a blocked plan), where there was nothing to narrow.
    level_headrooms: tuple[tuple[str, Decimal | None], ...] = ()


# The portfolio order, fixed by docs/v2/portfolio-and-capital-allocation.md §四:
# total risk first, then sector, then strategy, then the single name.  A strong
# signal on one stock may not skip the constraint above it, so the order is a
# constant rather than a dict's insertion order - which is how it used to be
# expressed, and invisible to anyone auditing a decision.
#
# ``correlation`` is not named in the document's ladder, but §三 of the same
# document forbids configuring the same risk source twice at the portfolio
# level, which is a portfolio-level question.  It therefore sits directly under
# market risk, above the sector level.  Since 2026-12-30 the cap applies only
# to symbols carrying an **explicitly declared** ``correlation_groups`` bucket:
# the old "sector index fallback" made correlation a duplicate of the sector
# cap (20% silently overrode 40%), so a request without a bucket skips the rung
# (the headroom is None, exactly like an unset market-risk cap).
_BUDGET_LADDER = ("market_risk", "correlation", "sector", "strategy", "symbol")


def _ladder_headrooms(
    request: BudgetRequest, context: BudgetContext, policy: BudgetPolicy
) -> dict[str, Decimal | None]:
    """Headroom at every level, in the documented portfolio order.

    ``None`` means no ceiling is configured for that level.  It is carried
    through as ``None`` so a decision can say "this level was unset" instead of
    quietly treating it as infinite.
    """
    symbol_exposure = context.symbol_exposure or {}
    correlation_exposure = context.correlation_exposure or {}
    sector_exposure = context.sector_exposure or {}
    strategy_exposure = context.strategy_exposure or {}
    available = {
        "market_risk": (
            None
            if policy.market_risk_cap is None
            else policy.market_risk_cap - sum(symbol_exposure.values(), Decimal("0"))
        ),
        "correlation": (
            None
            if request.correlation_id is None
            else policy.correlation_cap
            - correlation_exposure.get(request.correlation_id, Decimal("0"))
        ),
        "sector": policy.sector_cap
        - sector_exposure.get(request.sector_id, Decimal("0")),
        "strategy": policy.strategy_cap
        - strategy_exposure.get(request.strategy_id, Decimal("0")),
        "symbol": policy.symbol_cap - symbol_exposure.get(request.symbol, Decimal("0")),
    }
    return {name: available[name] for name in _BUDGET_LADDER}


def propose_budget(
    request: BudgetRequest, context: BudgetContext, policy: BudgetPolicy
) -> BudgetDecision:
    if not isinstance(request.action_plan, ActionPlan):
        raise ValueError("action_plan must be the canonical ActionPlan")
    if not request.action_plan.executable:
        return BudgetDecision("rejected", 0, reason_codes=("action_plan_blocked",))
    if (
        isinstance(request.desired_quantity, bool)
        or not isinstance(request.desired_quantity, int)
        or request.desired_quantity < 1
    ):
        raise ValueError("desired_quantity must be a positive integer")
    if request.price <= 0:
        raise ValueError("price must be positive")
    if context.available_cash < 0:
        raise ValueError("available_cash must be non-negative")
    if policy.hard_risk_cash_reserve < 0:
        raise ValueError("hard_risk_cash_reserve must be non-negative")
    if policy.requires_equity_scaling:
        raise ValueError(
            "ratio-based BudgetPolicy must be scaled via scaled_to_equity(total_equity) "
            "before budgeting"
        )
    action_type = request.action_plan.action_type
    if action_type in {
        ActionType.HOLD,
        ActionType.NO_ACTION,
        ActionType.TEMPORARY_EXIT_WATCH,
    }:
        return BudgetDecision("rejected", 0, reason_codes=("action_has_no_budget_leg",))
    if action_type in {ActionType.POSITIVE_T, ActionType.INVERSE_T}:
        # Both kinds of T reverse part of an existing position inside one
        # session: the buy leg draws cash and the same-size sell leg gives it
        # back, so the *net* exposure change over the day is zero and the real
        # question is whether the account can fund the buy leg before the sell
        # leg settles.  The two-leg state machine has already matched the legs
        # to the sellable base and the cash; the budget's job is to confirm the
        # funding, not to re-derive the plan.
        legs = request.t_buy_leg_quantity
        if isinstance(legs, bool) or not isinstance(legs, int) or legs < 1:
            return BudgetDecision(
                "rejected", 0, reason_codes=("t_action_execution_legs_required",)
            )
        # 买入腿的真实现金支出含费用（卖腿回款净额在卖出分支处理）：
        # 两腿同口径才不会高估日内可动用资金。
        leg_cost = buy_cost(legs, request.price, policy)
        available = context.available_cash - policy.hard_risk_cash_reserve
        if leg_cost > available:
            return BudgetDecision(
                "rejected",
                0,
                reason_codes=("t_action_insufficient_cash",),
            )
        return BudgetDecision(
            "proposed",
            legs,
            reason_codes=("t_legs_matched",),
            cash_delta=-leg_cost,
            # Net zero: the legs are the same size and the same session.  Bumping
            # the symbol exposure here would double-count a position the account
            # ends the day holding exactly as much of as it started with.
            exposure_delta=Decimal("0"),
        )
    if action_type in {ActionType.REDUCE, ActionType.EXIT}:
        sellable = request.action_plan.sellable_quantity
        if request.position is not None:
            if request.position.symbol != request.symbol:
                return BudgetDecision(
                    "rejected",
                    0,
                    reason_codes=("position_symbol_mismatch",),
                )
            live_sellable = request.position.sellable_quantity_for(
                role=request.role,
                strategy_id=request.strategy_id,
            )
            if sellable != live_sellable:
                return BudgetDecision(
                    "rejected",
                    0,
                    reason_codes=("sellable_quantity_mismatch",),
                )
            sellable = live_sellable
        proposed = min(request.desired_quantity, sellable)
        if proposed == 0:
            return BudgetDecision(
                "rejected",
                0,
                reason_codes=("insufficient_sellable_quantity",),
            )
        notional = request.price * proposed
        sell_reasons = (
            ("capped_by_sellable_quantity",)
            if proposed < request.desired_quantity
            else ()
        )
        return BudgetDecision(
            "proposed",
            proposed,
            "sellable_quantity" if sell_reasons else None,
            sell_reasons,
            # 净回款（扣卖出费用）；敞口增量按现价成交额滚动（与市值敞口口径对齐）。
            cash_delta=sell_proceeds(proposed, request.price, policy),
            exposure_delta=-notional,
        )
    if (
        request.action_plan.action_type.value == "add"
        and request.position is not None
        and request.position.cost_basis > request.price
        and not request.has_fresh_setup
    ):
        return BudgetDecision("rejected", 0, reason_codes=("loss_without_fresh_setup",))
    available = context.available_cash - policy.hard_risk_cash_reserve
    cash_qty = _cash_capped_buy_quantity(available, request.price, policy)
    headrooms = _ladder_headrooms(request, context, policy)
    quantities = {
        name: max(0, int(value / request.price / 100) * 100)
        for name, value in headrooms.items()
        if value is not None
    }
    # Ties bind to the *higher* level: ``min`` over an ordered mapping picks the
    # first minimum, and the ladder is ordered portfolio-first.  When a symbol
    # cap and the sector cap would both allow the same amount, the sector is
    # what the report names - the portfolio constraint is the one that was
    # really in charge, per "先确定总风险，再决定单票仓位".
    binding, cap_qty = min(quantities.items(), key=lambda item: item[1])
    proposed = min(request.desired_quantity, cash_qty, cap_qty)
    buy_reasons: list[str] = []
    if cash_qty < request.desired_quantity:
        buy_reasons.append("available_cash_cap")
    if cap_qty < request.desired_quantity:
        buy_reasons.append(f"capped_by_{binding}_exposure")
    if proposed == 0:
        return BudgetDecision(
            "rejected",
            0,
            binding,
            tuple(dict.fromkeys(buy_reasons)),
            level_headrooms=tuple(headrooms.items()),
        )
    notional = request.price * proposed
    return BudgetDecision(
        "proposed",
        proposed,
        binding if cap_qty < request.desired_quantity else None,
        tuple(dict.fromkeys(buy_reasons)),
        # 现金增量按含费总支出滚动——allocation 的 remaining 才与真实账户一致。
        cash_delta=-buy_cost(proposed, request.price, policy),
        exposure_delta=notional,
        level_headrooms=tuple(headrooms.items()),
    )


def allocate_budget(
    requests: tuple[BudgetRequest, ...], context: BudgetContext, policy: BudgetPolicy
) -> tuple[BudgetDecision, ...]:
    ordered = sorted(
        enumerate(requests),
        key=lambda item: (
            _budget_priority(item[1]),
            item[1].symbol,
            item[1].strategy_id,
            item[1].action_plan.action_plan_id or "",
        ),
    )
    remaining = context.available_cash
    symbol_exposure = dict(context.symbol_exposure or {})
    strategy_exposure = dict(context.strategy_exposure or {})
    sector_exposure = dict(context.sector_exposure or {})
    correlation_exposure = dict(context.correlation_exposure or {})
    decisions: list[BudgetDecision | None] = [None] * len(requests)
    for index, request in ordered:
        decision = propose_budget(
            request,
            BudgetContext(
                context.as_of,
                remaining,
                symbol_exposure,
                strategy_exposure,
                sector_exposure,
                correlation_exposure,
            ),
            policy,
        )
        decisions[index] = decision
        remaining += decision.cash_delta
        if decision.exposure_delta:
            exposure_delta = decision.exposure_delta
            symbol_exposure[request.symbol] = max(
                Decimal("0"),
                symbol_exposure.get(request.symbol, Decimal("0")) + exposure_delta,
            )
            strategy_exposure[request.strategy_id] = max(
                Decimal("0"),
                strategy_exposure.get(request.strategy_id, Decimal("0"))
                + exposure_delta,
            )
            sector_exposure[request.sector_id] = max(
                Decimal("0"),
                sector_exposure.get(request.sector_id, Decimal("0")) + exposure_delta,
            )
            if request.correlation_id is not None:
                correlation_exposure[request.correlation_id] = max(
                    Decimal("0"),
                    correlation_exposure.get(request.correlation_id, Decimal("0"))
                    + exposure_delta,
                )
    return tuple(item for item in decisions if item is not None)


def _budget_priority(request: BudgetRequest) -> int:
    if request.action_plan.action_type in {ActionType.EXIT, ActionType.REDUCE}:
        return 0
    if request.core_maintenance:
        return 1
    if request.action_plan.classification.value == "confirmed_entry":
        return 2
    if request.action_plan.classification.value == "starter_only":
        return 3
    return 4


def _cash_capped_buy_quantity(
    available: Decimal, price: Decimal, policy: BudgetPolicy
) -> int:
    """现金可负担的最大整手买入量，费率表内含。

    费用 = max(成交额×费率, 最低门槛)。先按费率价上界取整手，若最低门槛把该量
    的实际费用顶高到不可负担，再逐手向下找最大可负担量。fee_rate 与
    fee_minimum 均为 0 时与裸价公式 ``available/price/100`` 逐字节一致。
    """

    if price <= 0:
        return 0

    def affordable(quantity: int) -> bool:
        return buy_cost(quantity, price, policy) <= available

    effective_price = price * (1 + policy.buy_fee_rate + policy.slippage_rate)
    quantity = max(0, int(available / effective_price / 100) * 100)
    while quantity > 0 and not affordable(quantity):
        quantity -= 100
    return quantity
