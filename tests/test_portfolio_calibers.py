"""2026-10-12 口径决策落地：费率表 / 相关性分组 / 流动性参与率。

- 费用估算进入预算与仓位层（BudgetPolicy 费率表，账本 cost_basis 维持不含费
  的成交均价口径，两个口径各自声明不混同）；默认 0 时与旧行为逐字节一致。
- correlation_id 只取显式分组（2026-12-30 取消板块指数兜底），敞口聚合与候选
  请求侧同链——correlation_cap 不再与 sector_cap 落在同一个桶上重复设限。
- 流动性参与率上限（近 5 日均量 × 参与率）喂给 T 交易的 max_liquidity_shares。
"""

from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from panfeng.automation.v2_pipeline import _liquidity_cap, _size_candidate
from panfeng.contracts import ActionPlan
from panfeng.portfolio.budget import (
    BudgetContext,
    BudgetPolicy,
    BudgetRequest,
    propose_budget,
)
from panfeng.portfolio.ledger import Lot, PortfolioSnapshot, Position
from panfeng.portfolio.resolution import (
    PortfolioBinding,
    _exposures,
    _parse_correlation_groups,
    _parse_policy,
)

_NOW = datetime(2026, 10, 12, 1, 0, tzinfo=timezone.utc)


def _plan_dict(**overrides):
    stamp = "2026-10-12T01:00:00+00:00"
    plan = {
        "object_type": "action_plan",
        "action_plan_id": "plan-1",
        "candidate_id": "cand-1",
        "account_id": None,
        "action_type": "open",
        "classification": "confirmed_entry",
        "decision_status": "ready",
        "structure_stage": "trend_reclaim",
        "setup_type": "trend_reclaim_vwap",
        "risk_overlay": "none",
        "evidence_status": "available",
        "generated_at": stamp,
        "as_of": stamp,
        "source": "v2_minimal_pipeline",
        "data_date": "2026-10-12",
        "confidence": 1.0,
        "is_hard_constraint": False,
        "executable": True,
        "entry_band": [9.8, 10.2],
        "no_chase": False,
        "current_price": 10.0,
        "chase_forbidden_above": 10.2,
        "pressure": 11.0,
        "invalidation": 9.0,
        "position_precondition": "none",
        "sellable_quantity": 0,
        "locked_quantity": 0,
        "research_only": True,
        "evidence_refs": ("fact:signal_input:2026-10-12:600000.SH",),
        "reason_codes": [],
    }
    plan.update(overrides)
    return plan


def _policy(**overrides: Decimal) -> BudgetPolicy:
    policy = BudgetPolicy(
        symbol_cap=Decimal("1000000"),
        strategy_cap=Decimal("1000000"),
        sector_cap=Decimal("1000000"),
        correlation_cap=Decimal("1000000"),
    )
    if overrides:
        policy = replace(policy, **overrides)
    return policy


def _request(
    *,
    action_plan: ActionPlan | None = None,
    desired_quantity: int = 1000,
    t_buy_leg_quantity: int | None = None,
) -> BudgetRequest:
    return BudgetRequest(
        symbol="600000.SH",
        action_plan=action_plan or ActionPlan.from_dict(_plan_dict()),
        desired_quantity=desired_quantity,
        price=Decimal("10"),
        role="tactical",
        strategy_id="trend_reclaim_vwap",
        sector_id="tech_index",
        correlation_id="tech_index",
        has_fresh_setup=True,
        t_buy_leg_quantity=t_buy_leg_quantity,
    )


def _context(available: str = "10000") -> BudgetContext:
    return BudgetContext(as_of=None, available_cash=Decimal(available))


# --------------------------------------------------------------------------- #
# 费率表：预算层
# --------------------------------------------------------------------------- #


def test_buy_fee_rate_shrinks_cash_affordable_quantity():
    decision = propose_budget(
        _request(), _context("10000"), _policy(buy_fee_rate=Decimal("0.001"))
    )
    assert decision.status == "proposed"
    # 10000 / (10 × 1.001) = 999.0… → 900 整手（裸价下是 1000）。
    assert decision.proposed_quantity == 900
    assert "available_cash_cap" in decision.reason_codes
    # 现金增量按含费总支出滚动：9000 + 9.0。
    assert decision.cash_delta == Decimal("-9009.000")


def test_buy_fee_minimum_binds_for_small_cash():
    # available 1004：100 股成本 1000 + 最低佣金 5 = 1005 > 1004 → 一手都买不起。
    decision = propose_budget(
        _request(), _context("1004"), _policy(buy_fee_minimum=Decimal("5"))
    )
    assert decision.status == "rejected"
    assert decision.proposed_quantity == 0
    assert "available_cash_cap" in decision.reason_codes

    # available 1005：恰好可负担一手。
    ok = propose_budget(
        _request(), _context("1005"), _policy(buy_fee_minimum=Decimal("5"))
    )
    assert ok.status == "proposed"
    assert ok.proposed_quantity == 100


def test_fee_takes_max_of_rate_and_minimum():
    policy = _policy(buy_fee_rate=Decimal("0.0003"), buy_fee_minimum=Decimal("5"))
    decision = propose_budget(_request(), _context("10000"), policy)
    # 900 股：9000 + max(2.7, 5) = 9005 ≤ 10000。
    assert decision.proposed_quantity == 900
    assert decision.cash_delta == Decimal("-9005.000")


def test_sell_proceeds_net_of_sell_fee():
    plan = ActionPlan.from_dict(
        _plan_dict(
            action_type="reduce",
            classification="hold_manage",
            sellable_quantity=500,
        )
    )
    decision = propose_budget(
        _request(action_plan=plan),
        _context(),
        _policy(sell_fee_rate=Decimal("0.0008")),
    )
    assert decision.status == "proposed"
    # 净回款 5000 − 4 = 4996；敞口增量保持成交额 5000（成本代理口径）。
    assert decision.cash_delta == Decimal("4996.000")
    assert decision.exposure_delta == Decimal("-5000")


def test_t_leg_funding_uses_buy_cost():
    plan = ActionPlan.from_dict(
        _plan_dict(action_type="positive_t", classification="hold_manage")
    )
    request = _request(action_plan=plan, t_buy_leg_quantity=500)
    # 500 股 × 10 × 1.001 = 5010 > 5000 可用 → 拒绝。
    decision = propose_budget(
        request, _context("5000"), _policy(buy_fee_rate=Decimal("0.001"))
    )
    assert decision.status == "rejected"
    assert "t_action_insufficient_cash" in decision.reason_codes


def test_zero_fee_policy_is_byte_stable_with_bare_price():
    decision = propose_budget(_request(), _context("10000"), _policy())
    assert decision.proposed_quantity == 1000
    assert decision.cash_delta == Decimal("-10000")


def test_policy_parser_validates_rates():
    parsed = _parse_policy(
        {
            "symbol_cap_ratio": "0.20",
            "strategy_cap_ratio": "0.80",
            "sector_cap_ratio": "0.40",
            "correlation_cap_ratio": "0.20",
            "buy_fee_rate": "0.00025",
            "buy_fee_minimum": "5",
            "sell_fee_rate": "0.0008",
            "liquidity_participation_rate": "0.10",
        }
    )
    assert parsed.buy_fee_rate == Decimal("0.00025")
    assert parsed.liquidity_participation_rate == Decimal("0.10")
    assert parsed.strategy_cap_ratio == Decimal("0.80")
    with pytest.raises(ValueError, match="below 1"):
        _parse_policy(
            {
                "symbol_cap_ratio": "0.2",
                "strategy_cap_ratio": "0.2",
                "sector_cap_ratio": "0.2",
                "correlation_cap_ratio": "0.2",
                "buy_fee_rate": "1.5",
            }
        )


# --------------------------------------------------------------------------- #
# 费率表：sizing 层与预算层同源
# --------------------------------------------------------------------------- #


def test_size_candidate_cash_cap_is_fee_aware():
    candidate = {
        "current_price": 10.0,
        "invalidation_price": 9.0,
    }
    _size_candidate(
        candidate,
        risk_budget=Decimal("100000"),
        available_cash=Decimal("10000"),
        buy_fee_rate=Decimal("0.001"),
    )
    # 10000 / 10.01 = 999.0… → 900 整手。
    assert candidate["desired_quantity"] == 900


# --------------------------------------------------------------------------- #
# 相关性分组
# --------------------------------------------------------------------------- #


def _binding(
    *, correlation_by_symbol: dict[str, str] | None = None
) -> PortfolioBinding:
    return PortfolioBinding(
        account_id="acct",
        budget_policy=_policy(),
        sector_by_symbol={
            "600000.SH": "bank_index",
            "300499.SZ": "gem_index",
        },
        correlation_by_symbol=correlation_by_symbol or {},
    )


def test_correlation_bucket_only_from_explicit_groups():
    binding = _binding(correlation_by_symbol={"600000.SH": "megabank_pair"})
    assert binding.correlation_bucket("600000.SH") == "megabank_pair"
    # 未显式分组 → 无相关性桶（2026-12-30：取消板块指数兜底，避免与板块帽同源）。
    assert binding.correlation_bucket("300499.SZ") is None
    assert binding.correlation_bucket("000001.SZ") is None


def test_correlation_groups_parse_and_reject_duplicates():
    flat = _parse_correlation_groups(
        {"pair_a": ["600000.SH", "601398.SH"], "gem_pair": ["300499.SZ"]}
    )
    assert flat == {
        "600000.SH": "pair_a",
        "601398.SH": "pair_a",
        "300499.SZ": "gem_pair",
    }
    with pytest.raises(ValueError, match="multiple groups"):
        _parse_correlation_groups({"a": ["600000.SH"], "b": ["600000.SH"]})
    with pytest.raises(ValueError, match="must be a list"):
        _parse_correlation_groups({"a": "600000.SH"})


def _snapshot() -> PortfolioSnapshot:
    def _lot(quantity: int, price: str) -> Lot:
        return Lot(
            quantity=quantity,
            price=Decimal(price),
            executed_at=_NOW,
            role="trading",
            strategy_id="trend_reclaim_vwap",
            reconciliation_source="test",
            available_on=_NOW.date(),
        )

    return PortfolioSnapshot(
        cash_balance=Decimal("1000"),
        transactions=(),
        positions=(
            Position(
                symbol="600000.SH",
                lots=(_lot(100, "10"),),
                snapshot_at=_NOW,
            ),
            Position(
                symbol="300499.SZ",
                lots=(_lot(200, "20"),),
                snapshot_at=_NOW,
            ),
        ),
    )


def test_exposures_aggregate_by_correlation_bucket_not_symbol_mirror():
    binding = _binding(correlation_by_symbol={"600000.SH": "megabank_pair"})
    buckets = _exposures(
        _snapshot(),
        sector_by_symbol=binding.sector_by_symbol,
        correlation_by_symbol=binding.correlation_by_symbol,
    )
    assert buckets["correlation_exposure"] == {
        "megabank_pair": Decimal("1000"),
    }
    # 不在显式分组里的持仓不进相关性桶（2026-12-30 取消板块兜底）；
    # 也不再是 symbol 敞口的镜像。
    assert "300499.SZ" not in buckets["correlation_exposure"]
    assert buckets["correlation_exposure"] != buckets["symbol_exposure"]


def test_candidate_correlation_id_follows_declared_groups_only():
    from panfeng.automation.v2_pipeline import build_v2_candidates_from_signal_input

    def _row():
        return {
            "code": "000426.SZ",
            "trade_date": "2026-10-12",
            "close": 100.0,
            "low": 98.0,
            "ma5": 99.0,
            "ma20": 98.0,
            "ma60": 105.0,
            "ma5_slope_pct_5d": 0.30,
            "ma20_slope_pct_5d": 0.02,
            "ma60_slope_pct_5d": 0.0,
            "ma_convergence_score": 2.2,
            "distance_ma5_pct": 1.01,
            "invalidation_price": 96.0,
            "structure_trigger_price": 99.0,
            "sector_stage": "pre_launch",
            "market_regime": "trend",
            "macd_histogram": 0.5,
        }

    grouped = build_v2_candidates_from_signal_input(
        {"rows": [_row()]},
        sector_by_symbol={"000426.SZ": "tech_index"},
        correlation_by_symbol={"000426.SZ": "algo_pair"},
    )
    assert grouped[0]["correlation_id"] == "algo_pair"

    sector_only = build_v2_candidates_from_signal_input(
        {"rows": [_row()]},
        sector_by_symbol={"000426.SZ": "tech_index"},
    )
    assert "correlation_id" not in sector_only[0]

    unmapped = build_v2_candidates_from_signal_input({"rows": [_row()]})
    assert "correlation_id" not in unmapped[0]


# --------------------------------------------------------------------------- #
# 流动性参与率
# --------------------------------------------------------------------------- #


def test_liquidity_cap_needs_both_rate_and_volume():
    policy = _policy(liquidity_participation_rate=Decimal("0.10"))
    assert _liquidity_cap({"volume_ma5": 100000}, policy) == 10000
    # 参与率未配置 → 不设上限。
    assert _liquidity_cap({"volume_ma5": 100000}, _policy()) is None
    # 缺证据 → 不伪造上限。
    assert _liquidity_cap({}, policy) is None
    assert _liquidity_cap({"volume_ma5": 0}, policy) is None
    # 无政策上下文（未绑账户）→ 不设上限。
    assert _liquidity_cap({"volume_ma5": 100000}, None) is None


def test_slippage_rate_shrinks_affordability_and_wires_to_t1():
    # 10000 / (10 × 1.002) = 998.0… → 900 整手（只有费率时也是 900，
    # 但现金增量按滑点上浮后的成交额滚动）。
    decision = propose_budget(
        _request(),
        _context("10000"),
        _policy(buy_fee_rate=Decimal("0.001"), slippage_rate=Decimal("0.001")),
    )
    assert decision.proposed_quantity == 900
    # 9000 × 1.001（滑点）+ 9（费用）= 9018。
    assert decision.cash_delta == Decimal("-9018.000")


def test_zero_slippage_is_byte_stable():
    decision = propose_budget(
        _request(), _context("10000"), _policy(buy_fee_rate=Decimal("0.001"))
    )
    assert decision.proposed_quantity == 900
    assert decision.cash_delta == Decimal("-9009.000")


def test_sell_proceeds_net_of_slippage_and_t1_sell_uses_sell_fee_rate():
    # budget 卖腿：滑点对称压低回款（与 t1 卖腿同口径）。
    plan = ActionPlan.from_dict(
        _plan_dict(
            action_type="reduce", classification="hold_manage", sellable_quantity=500
        )
    )
    decision = propose_budget(
        _request(action_plan=plan),
        _context(),
        _policy(sell_fee_rate=Decimal("0.0008"), slippage_rate=Decimal("0.001")),
    )
    assert decision.cash_delta == Decimal("4996.000") - Decimal("5.000")

    # t1 卖腿：sell_fee_rate 未给时回退 fee_rate（既有行为），给了用卖出费率。
    from panfeng.portfolio.t1 import MarketSession, _cash_and_exposure

    legacy = MarketSession(
        symbol="x", as_of=None, last_price=Decimal("10"), fee_rate=Decimal("0.001")
    )
    assert _cash_and_exposure(side="sell", quantity=100, market=legacy)[0] == Decimal(
        "999.000"
    )
    split = MarketSession(
        symbol="x",
        as_of=None,
        last_price=Decimal("10"),
        fee_rate=Decimal("0.001"),
        sell_fee_rate=Decimal("0.0008"),
        slippage_rate=Decimal("0.001"),
    )
    # 1000 × (1 − 0.0008 − 0.001) = 998.2。
    assert _cash_and_exposure(side="sell", quantity=100, market=split)[0] == Decimal(
        "998.200"
    )
