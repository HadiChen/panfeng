"""The sabotage table: every entry is a bug this project actually hit or feared.

TODO 第一节's last gate says the adversarial tests must be proven not to merely
restate the implementation.  The honest way to prove that is to break the
implementation and watch the suite go red — a test that stays green under a
sabotage is a restatement, not a test.

Each entry below stands for a failure mode with a name and a history:

- role canonicalisation no-op — the batch-11 bug: the ledger stores lots in
  canonical form while a comparison used the raw string, so the core-lot guard
  looked correct in tests and did nothing in production;
- band clamped to price — the widening hazard batch 22 documented: clamping the
  chase ceiling to the close lets the band ride up with the price;
- market-risk level dropped — batch 23: without the top of the ladder,
  "decide total risk first" is a sentence, not a constraint;
- tradability gate no-op — batch 28: suspension and limit data in the database
  while nothing refused an order a market would not accept;
- T exposure double-counted — batch 25: both legs are the same size in one
  session, so the net exposure change is zero; counting the buy leg would book
  the position twice;
- suspension ignored when unlocking lots — a halted name's locked lot turning
  sellable because the calendar was consulted and its answer discarded.

``apply`` patches every binding a consumer actually uses.  Modules that did
``from X import name`` hold their own reference, so patching the source module
alone would sabotage a copy nobody calls — which would prove nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Sabotage:
    name: str
    bug_class: str
    target_file: str
    apply: Callable[[Any], None]


def _role_noop(monkeypatch: Any) -> None:
    from panfeng.portfolio import ledger, position_gate, position_state

    for module in (ledger, position_state, position_gate):
        monkeypatch.setattr(module, "canonical_position_role", lambda value: value)


def _band_clamped(monkeypatch: Any) -> None:
    from panfeng.automation import v2_pipeline
    from panfeng.risk import levels

    original = levels.compute_risk_levels

    def clamped(row: Any, *, setup: Any = None) -> Any:
        result = original(row, setup=setup)
        band = result.get("entry_band")
        if band is not None:
            # The widening: the ceiling rides up to whatever the band already
            # allows, instead of staying at the plan's structural top.
            result["chase_forbidden_above"] = band["high"]
        return result

    for module in (levels, v2_pipeline):
        monkeypatch.setattr(module, "compute_risk_levels", clamped)


def _market_risk_dropped(monkeypatch: Any) -> None:
    from panfeng.portfolio import budget

    original = budget._ladder_headrooms

    def without_top(*args: Any, **kwargs: Any) -> Any:
        headrooms = original(*args, **kwargs)
        headrooms.pop("market_risk", None)
        return headrooms

    monkeypatch.setattr(budget, "_ladder_headrooms", without_top)


def _tradability_noop(monkeypatch: Any) -> None:
    from panfeng.automation import v2_pipeline
    from panfeng.portfolio import tradability

    for module in (tradability, v2_pipeline):
        monkeypatch.setattr(module, "refuse_untradable", lambda *args: ())


def _t_exposure_counted(monkeypatch: Any) -> None:
    from dataclasses import replace

    from panfeng.contracts import ActionType
    from panfeng.portfolio import budget

    original = budget.propose_budget

    def counted(request: Any, *args: Any, **kwargs: Any) -> Any:
        decision = original(request, *args, **kwargs)
        is_t = request.action_plan.action_type in {
            ActionType.POSITIVE_T,
            ActionType.INVERSE_T,
        }
        if is_t and decision.status == "proposed":
            # Booking the buy leg as a lasting exposure: the position is held
            # twice by the end of the day it was only reversed in.
            return replace(
                decision,
                exposure_delta=request.price * decision.proposed_quantity,
            )
        return decision

    # Only the budget module needs patching: allocate_budget resolves
    # propose_budget through it, so the chain reaches the sabotage without a
    # second binding.
    monkeypatch.setattr(budget, "propose_budget", counted)


def _suspension_ignored(monkeypatch: Any) -> None:
    from panfeng.portfolio import suspension

    monkeypatch.setattr(
        suspension.SuspensionCalendar,
        "is_suspended",
        lambda self, symbol, trade_date: False,
    )


SABOTAGES: tuple[Sabotage, ...] = (
    Sabotage(
        name="role_canonicalisation_noop",
        bug_class=(
            "批次 11：账本 canonical 后是 core_position，比较却用裸字符串 core —— "
            "角色归一化失效使核心仓保护在测试里自洽、在生产里形同虚设"
        ),
        # Deliberately NOT tests/test_position_state.py: those tests hand-write
        # role="core", which is already what the identity sabotage produces, so
        # they stay green — the batch-11 lesson restated.  The file that takes
        # its roles from real lots is the one with teeth here.
        target_file="tests/test_p1_position_and_t_chain.py",
        apply=_role_noop,
    ),
    Sabotage(
        name="band_clamped_to_price",
        bug_class=(
            "批次 22 记录过的失败模式：把禁追位夹到现价，区间跟着价格上移 —— "
            "这正是产品要求拒绝的「扩大入场区间」"
        ),
        target_file="tests/test_entry_levels_in_chain.py",
        apply=_band_clamped,
    ),
    Sabotage(
        name="market_risk_level_dropped",
        bug_class=(
            "批次 23：阶梯顶端的总风险层不存在时，「先确定总风险，再决定单票仓位」"
            "是一句话而不是约束"
        ),
        target_file="tests/test_budget_ladder_order.py",
        apply=_market_risk_dropped,
    ),
    Sabotage(
        name="tradability_gate_noop",
        bug_class=(
            "批次 28：停牌与涨停的数据在库里、评估也算出了最坏情况，"
            "却没有任何东西拒绝市场不会接受的单"
        ),
        target_file="tests/test_tradability_gate.py",
        apply=_tradability_noop,
    ),
    Sabotage(
        name="t_exposure_double_counted",
        bug_class=(
            "批次 25：T 的两腿同尺寸同会话，净暴露变化为零；"
            "按买入腿记账会把当天只是反转过的持仓记两次"
        ),
        # Through the chain, not a direct call: the test module holds its own
        # imported reference, and tests/ is not a package, so patching the test
        # module would patch a copy pytest never imports.
        target_file="tests/test_t_legs_in_chain.py",
        apply=_t_exposure_counted,
    ),
    Sabotage(
        name="suspension_ignored_on_unlock",
        bug_class=(
            "批次 11 / 26：标的停牌时不得仅因交易日推进而把锁定批次转为可卖 —— "
            "问了日历又把答案丢掉，锁定仓会提前解锁"
        ),
        target_file="tests/test_suspension_unlock.py",
        apply=_suspension_ignored,
    ),
)
