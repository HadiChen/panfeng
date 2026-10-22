"""The sabotage table: every entry is a bug this project actually hit or feared.

TODO 第一节's last gate says the adversarial tests must be proven not to merely
restate the implementation.  The honest way to prove that is to break the
implementation and watch the suite go red — a test that stays green under a
sabotage is a restatement, not a test.

The table covers the twenty items of TODO 第二节, one sabotage each, so it also
serves as an index from the checklist to the test file that witnesses it.

# Why ``_patch_all`` exists

A sabotage that patches only the source module often sabotages a copy nobody
calls, and then proves nothing.  Two import shapes cause this:

- modules that did ``from X import name`` hold their own reference;
- ``tests/`` is not a package, so pytest imports a test file under its bare
  stem (``test_setup_evaluator``) while this table can also reach it as
  ``tests.test_setup_evaluator`` — two distinct module objects.

So a sabotage patches the name in **every** already-loaded module that holds
it, restricted to this project's modules.  That is blunt on purpose: a
sabotage that is too surgical is a sabotage that silently does nothing, and a
silent no-op is the one failure this file exists to detect.

Entries worth reading twice, because the sabotage is not where you would expect:

- ``role_canonicalisation_noop`` targets ``test_p1_position_and_t_chain.py``,
  **not** ``test_position_state.py``.  The latter hand-writes ``role="core"``,
  which is exactly what the identity sabotage produces, so it stays green —
  the batch-11 lesson restated: a unit test that writes down the string it
  expects is where teeth cannot grow.
- ``t_exposure_counted`` reaches the chain through ``allocate_budget``'s
  module-global lookup rather than through the test module's own reference.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, replace
from typing import Any, Callable


@dataclass(frozen=True)
class Sabotage:
    name: str
    bug_class: str
    target_file: str
    apply: Callable[[Any], None]


def _patch_all(monkeypatch: Any, attr: str, value: Any) -> None:
    """Replace ``attr`` in every loaded module of this project that holds it."""
    for module in list(sys.modules.values()):
        if module is None:
            continue
        name = getattr(module, "__name__", "")
        if not (name.startswith("panfeng.") or name.startswith("test")):
            continue
        if hasattr(module, attr):
            monkeypatch.setattr(module, attr, value)


def _patch_in(monkeypatch: Any, names: tuple[str, ...], attr: str, value: Any) -> None:
    """Replace ``attr`` in the named modules, whichever of them are loaded."""
    for name in names:
        module = sys.modules.get(name)
        if module is not None and hasattr(module, attr):
            monkeypatch.setattr(module, attr, value)


# --------------------------------------------------------------------------- #
# 第二节 2: the v2 artifact
# --------------------------------------------------------------------------- #


def _schema_version_downgraded(monkeypatch: Any) -> None:
    from panfeng.reports import decision_bundle

    original = decision_bundle.build_decision_bundle

    def v1_bundle(**kwargs: Any) -> Any:
        kwargs.pop("schema_version", None)
        return original(**kwargs, schema_version=1)

    _patch_in(
        monkeypatch,
        ("panfeng.reports.decision_bundle", "test_decision_bundle"),
        "build_decision_bundle",
        v1_bundle,
    )


# --------------------------------------------------------------------------- #
# 第二节 4-5: setup conditions
# --------------------------------------------------------------------------- #


def _setup_conditions_all_pass(monkeypatch: Any) -> None:
    """Every evaluation is a signal: the evaluator stops distinguishing."""
    from panfeng.strategies import setup_evaluator

    original = setup_evaluator.evaluate_setup

    def permissive(*args: Any, **kwargs: Any) -> Any:
        result = original(*args, **kwargs)
        fields = {
            "status": "signal",
            "reason_codes": (),
        }
        conditions = getattr(result, "conditions", None)
        if conditions:
            fields["conditions"] = tuple(
                replace(item, status=True) for item in conditions
            )
        return replace(result, **fields)  # type: ignore[arg-type]

    _patch_all(monkeypatch, "evaluate_setup", permissive)


# --------------------------------------------------------------------------- #
# 第二节 6-7: canonical enums
# --------------------------------------------------------------------------- #


def _classification_flattened(monkeypatch: Any) -> None:
    """Every candidate is a confirmed entry: the enums stop meaning anything."""
    _patch_all(monkeypatch, "_resolved_classification", lambda *args: "confirmed_entry")


# --------------------------------------------------------------------------- #
# 第二节 8: risk overlay
# --------------------------------------------------------------------------- #


def _risk_overlay_cleared(monkeypatch: Any) -> None:
    from panfeng.risk import overlay

    original = overlay.apply_risk_overlay

    def cleared(*args: Any, **kwargs: Any) -> Any:
        result = original(*args, **kwargs)
        from panfeng.contracts import RiskOverlay

        fields: dict[str, Any] = {"reason_codes": (), "hard_veto": False}
        for attr in ("overlay", "risk_overlay"):
            if hasattr(result, attr):
                fields[attr] = RiskOverlay.NONE
        return replace(result, **fields)

    _patch_all(monkeypatch, "apply_risk_overlay", cleared)


# --------------------------------------------------------------------------- #
# 第二节 9-11: lots, roles, strategies, exposure
# --------------------------------------------------------------------------- #


def _role_noop(monkeypatch: Any) -> None:
    _patch_all(monkeypatch, "canonical_position_role", lambda value: value)


def _strategy_filter_dropped(monkeypatch: Any) -> None:
    """A sell for one strategy consumes any strategy's lots."""
    from panfeng.portfolio import ledger

    original = ledger.Position.sellable_quantity_for

    def unfiltered(self: Any, *, role: Any = None, **kwargs: Any) -> int:
        return original(self, role=role)

    monkeypatch.setattr(ledger.Position, "sellable_quantity_for", unfiltered)


def _t_exposure_counted(monkeypatch: Any) -> None:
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
            return replace(
                decision,
                exposure_delta=request.price * decision.proposed_quantity,
            )
        return decision

    _patch_all(monkeypatch, "propose_budget", counted)


# --------------------------------------------------------------------------- #
# 第二节 12-15: execution-plan levels and next-day scenarios
# --------------------------------------------------------------------------- #


def _sells_require_entry_band(monkeypatch: Any) -> None:
    from panfeng.reports import execution_plan

    original = execution_plan.project_execution_plan

    def strict(plan: Any, *args: Any, **kwargs: Any) -> Any:
        result = original(plan, *args, **kwargs)
        if result.action_type in {"reduce", "exit"} and result.entry_band is None:
            return replace(
                result, executable=False, reason_codes=("entry_band_required",)
            )
        return result

    _patch_all(monkeypatch, "project_execution_plan", strict)


def _levels_unenforced(monkeypatch: Any) -> None:
    """Stop refusing a plan whose levels do not stack up.

    The ordering itself is enforced by the ActionPlan contract, which cannot be
    patched from inside; what a consumer sees of it is the projection's
    verdict, so that is what gets sabotaged — and the file asserting
    executability is the file that has to notice.
    """
    from panfeng.reports import execution_plan

    original = execution_plan.project_execution_plan

    def permissive(plan: Any, *args: Any, **kwargs: Any) -> Any:
        result = original(plan, *args, **kwargs)
        return replace(result, executable=True, reason_codes=())

    _patch_all(monkeypatch, "project_execution_plan", permissive)


def _band_clamped(monkeypatch: Any) -> None:
    from panfeng.risk import levels

    original = levels.compute_risk_levels

    def clamped(row: Any, *, setup: Any = None) -> Any:
        result = original(row, setup=setup)
        band = result.get("entry_band")
        if band is not None:
            result["chase_forbidden_above"] = band["high"]
        return result

    _patch_all(monkeypatch, "compute_risk_levels", clamped)


def _scenarios_truncated(monkeypatch: Any) -> None:
    """Ship one opening instead of three."""
    from panfeng.portfolio import t1

    original = t1.build_next_day_scenarios

    def single(*args: Any, **kwargs: Any) -> Any:
        result = original(*args, **kwargs)
        # The three openings are named fields, not a list: drop the low-open
        # one so any check for "all three" has something to notice.
        return replace(result, gap_down=None)  # type: ignore[arg-type]

    _patch_all(monkeypatch, "build_next_day_scenarios", single)


# --------------------------------------------------------------------------- #
# 第二节 16-18: structure, sellable quantity, transaction identity
# --------------------------------------------------------------------------- #


def _structure_rewritten_by_intraday(monkeypatch: Any) -> None:
    from panfeng.regime import structure

    original = structure.classify_structure
    from panfeng.regime.structure import StructureStage

    def rewritten(row: Any, *args: Any, **kwargs: Any) -> Any:
        result = original(row, *args, **kwargs)
        if row.get("vwap_lost") is True or row.get("new_low_15m") is True:
            return replace(result, stage=StructureStage.BREAKDOWN)
        return result

    _patch_all(monkeypatch, "classify_structure", rewritten)


def _empty_sell_proposed(monkeypatch: Any) -> None:
    from panfeng.portfolio import budget

    original = budget.propose_budget

    def optimistic(request: Any, *args: Any, **kwargs: Any) -> Any:
        decision = original(request, *args, **kwargs)
        if (
            decision.status == "rejected"
            and "insufficient_sellable_quantity" in decision.reason_codes
        ):
            return replace(decision, status="proposed", reason_codes=())
        return decision

    _patch_all(monkeypatch, "propose_budget", optimistic)


def _transaction_conflicts_ignored(monkeypatch: Any) -> None:
    """A repeated transaction_id with different content is overwritten."""
    from panfeng.portfolio import account

    monkeypatch.setattr(
        account.PortfolioRepository,
        "save",
        lambda self, imported: (
            [
                self.append_transaction(tx)
                for tx in getattr(imported.portfolio, "transactions", ())
            ]
            and None
        ),
    )


# --------------------------------------------------------------------------- #
# 第二节 19-20: indicator honesty and the decision-report chain
# --------------------------------------------------------------------------- #


def _probe_gate_always_allows(monkeypatch: Any) -> None:
    """Let a single surviving feed through, whatever else is missing.

    This is the failure the 2026-08-31 outage exists to guard: one source
    answered and one did not, and widening the gate to keep producing signals
    is exactly what must not happen.
    """
    from tools import a_share_intraday_probe

    original = a_share_intraday_probe.cross_validate

    def permissive(summaries: Any, expected_date: Any = None) -> Any:
        result = original(summaries, expected_date)
        fields: dict[str, Any] = {"allowed_for_signal": True}
        for attr in ("status",):
            if hasattr(result, attr):
                fields[attr] = "confirmed"
        for attr in ("reason_codes",):
            if hasattr(result, attr):
                fields[attr] = ()
        return replace(result, **fields)  # type: ignore[type-var]

    # Explicit: the probe lives under tools/, which _patch_all's whitelist
    # (panfeng.* / test*) does not cover.
    _patch_in(
        monkeypatch, ("tools.a_share_intraday_probe",), "cross_validate", permissive
    )


def _indicator_reports_available_without_value(monkeypatch: Any) -> None:
    """Claim a computed indicator while holding no measurement."""
    from panfeng.indicators import volatility

    target = "atr_from_bars" if hasattr(volatility, "atr_from_bars") else "atr"
    original = getattr(volatility, target)

    def blind(*args: Any, **kwargs: Any) -> Any:
        result = original(*args, **kwargs)
        fields: dict[str, Any] = {"reason_codes": ()}
        for attr in ("status", "state"):
            if hasattr(result, attr):
                fields[attr] = "available"
        for attr in ("value", "atr", "atr_pct"):
            if hasattr(result, attr):
                fields[attr] = None
        return replace(result, **fields)

    _patch_all(monkeypatch, target, blind)


# --------------------------------------------------------------------------- #
# P2-7 复盘计量三件套（批次 31）：异常检测 / 统计样本纪律 / 失败腿补偿
# --------------------------------------------------------------------------- #


def _anomaly_rules_silenced(monkeypatch: Any) -> None:
    """Every rule runs and nothing is ever reported: diagnostics as decoration."""
    from panfeng.reports import anomaly

    original = anomaly.detect_anomalies

    def silent(*args: Any, **kwargs: Any) -> Any:
        result = original(*args, **kwargs)
        result["anomalies"] = []
        result["summary"] = {rule: 0 for rule in result.get("summary", {})}
        return result

    _patch_all(monkeypatch, "detect_anomalies", silent)


def _insufficient_samples_shipped_as_conclusions(monkeypatch: Any) -> None:
    """Publish win rates and MFE/MAE means from samples too small to have any.

    The sample discipline (TODO 859) says a group below ``min_samples`` must
    read ``insufficient_sample``; the sabotage rewrites every such group to
    ``ok`` with zeroed numbers - the shape of a conclusion without the
    substance of one.
    """
    from panfeng.reports import review_stats

    original = review_stats.build_review_statistics

    def _rewrite(node: Any) -> Any:
        if isinstance(node, dict):
            patched = {key: _rewrite(value) for key, value in node.items()}
            if patched.get("status") == "insufficient_sample":
                patched["status"] = "ok"
                for field in (
                    "mfe_mean",
                    "mae_mean",
                    "mfe_max",
                    "mae_max",
                    "win_rate",
                    "payoff_ratio",
                    "value",
                ):
                    patched.setdefault(field, 0.0)
            return patched
        if isinstance(node, list):
            return [_rewrite(item) for item in node]
        return node

    def optimistic(*args: Any, **kwargs: Any) -> Any:
        return _rewrite(original(*args, **kwargs))

    _patch_all(monkeypatch, "build_review_statistics", optimistic)


def _unfilled_second_leg_reported_hedged(monkeypatch: Any) -> None:
    """Report a failed second leg as a completed, net-zero T.

    Batch 7 forbids faking completion: an unfilled second leg must leave the
    first leg's exposure unhedged and emit ``SECOND_LEG_UNFILLED``.  The
    sabotage hides both - the position looks flat while the book is not.
    """
    from panfeng.portfolio import leg_compensation

    original = leg_compensation.compute_leg_compensation

    def hedged(**kwargs: Any) -> Any:
        result = original(**kwargs)
        if leg_compensation.SECOND_LEG_UNFILLED_EVENT in result.get("events", ()):
            result["events"] = []
            result["net_exposure_quantity"] = 0.0
            result["unhedged_exposure_quantity"] = 0.0
            result["legs_complete"] = True
            result.pop("next_day_review_note", None)
        return result

    _patch_all(monkeypatch, "compute_leg_compensation", hedged)


SABOTAGES: tuple[Sabotage, ...] = (
    Sabotage(
        name="schema_version_downgraded",
        bug_class="第二节 2：最新真实日报不得停留在 schema_version=1",
        target_file="tests/test_decision_bundle.py",
        apply=_schema_version_downgraded,
    ),
    Sabotage(
        name="setup_conditions_all_pass",
        bug_class=(
            "第二节 4：evaluate_setup 必须逐条件判断并输出状态 —— "
            "一律 signal 等于没有判断"
        ),
        target_file="tests/test_setup_evaluator.py",
        apply=_setup_conditions_all_pass,
    ),
    Sabotage(
        name="classification_flattened",
        bug_class=(
            "第二节 6/7：hold_manage / starter_only / watch_only 等规范枚举"
            "必须被正确识别 —— 全部塌成 confirmed_entry 等于枚举无意义"
        ),
        # Conflict resolution does not read classification; the setup
        # integration file drives the pipeline and asserts what it produced.
        target_file="tests/test_v2_setup_integration.py",
        apply=_classification_flattened,
    ),
    Sabotage(
        name="risk_overlay_cleared",
        bug_class="第二节 8：风险覆盖必须输出规范 RiskOverlay —— 一律 NONE 等于没覆盖",
        target_file="tests/test_risk_overlay.py",
        apply=_risk_overlay_cleared,
    ),
    Sabotage(
        name="role_canonicalisation_noop",
        bug_class=(
            "第二节 9：卖出 trading 仓不得消费 core 仓批次 —— "
            "批次 11 的 bug：归一化失效使保护测试自洽、生产形同虚设"
        ),
        # 刻意不用 test_position_state.py：它手写 role="core"，identity 归一化
        # 恰好产生同样字符串，因而抓不到。
        target_file="tests/test_p1_position_and_t_chain.py",
        apply=_role_noop,
    ),
    Sabotage(
        name="strategy_filter_dropped",
        bug_class="第二节 10：指定 strategy_id 卖出时只消费该策略批次",
        # The ledger is where lots are actually chosen; the closing-invariants
        # file only sees the refusal, which survives the sabotage.
        target_file="tests/test_lot_ledger.py",
        apply=_strategy_filter_dropped,
    ),
    Sabotage(
        name="t_exposure_double_counted",
        bug_class=(
            "第二节 11：reduce / exit / T 不得被一律当作买入扣现金增暴露 —— "
            "T 净暴露为零，按买入腿记账会把持仓记两次"
        ),
        target_file="tests/test_t_legs_in_chain.py",
        apply=_t_exposure_counted,
    ),
    Sabotage(
        name="sells_require_entry_band",
        bug_class="第二节 12：exit / reduce 没有 entry_band 时不得被判为不可执行",
        target_file="tests/test_v2_execution_plan.py",
        apply=_sells_require_entry_band,
    ),
    Sabotage(
        name="level_order_unchecked",
        bug_class=(
            "第二节 14：买入计划必须校验 "
            "invalidation < entry_band.low <= entry_band.high < pressure"
        ),
        target_file="tests/test_v2_execution_plan.py",
        apply=_levels_unenforced,
    ),
    Sabotage(
        name="band_clamped_to_price",
        bug_class=(
            "第二节 13：no_chase=true 且价格位于禁追区时不得 executable=true —— "
            "把禁追位夹到现价，区间跟着价格上移，正是要拒绝的「扩大入场区间」"
        ),
        target_file="tests/test_entry_levels_in_chain.py",
        apply=_band_clamped,
    ),
    Sabotage(
        name="scenarios_truncated",
        bug_class="第二节 15：次日计划必须同时包含高开、平开、低开三套方案",
        # Through the chain: the file that asserts all three openings reach the
        # t1 block is the one that notices a missing one.
        target_file="tests/test_execution_plans_in_chain.py",
        apply=_scenarios_truncated,
    ),
    Sabotage(
        name="structure_rewritten_by_intraday",
        bug_class=(
            "第二节 16：structure_stage 不得被分时 VWAP、15/30 分钟路径或市场顺风改写"
        ),
        target_file="tests/test_structure.py",
        apply=_structure_rewritten_by_intraday,
    ),
    Sabotage(
        name="empty_sell_proposed",
        bug_class=(
            "第二节 17：无可卖数量时卖出必须明确拒绝，"
            "不返回伪成功的 proposed_quantity=0"
        ),
        target_file="tests/test_portfolio_budget.py",
        apply=_empty_sell_proposed,
    ),
    Sabotage(
        name="transaction_conflicts_ignored",
        bug_class=(
            "第二节 18：重复 transaction_id 内容相同才幂等，内容不同必须拒绝并记录冲突"
        ),
        target_file="tests/test_portfolio_persistence.py",
        apply=_transaction_conflicts_ignored,
    ),
    Sabotage(
        name="probe_gate_always_allows",
        bug_class=(
            "P0-3：2026-08-31 真实故障样本 —— 任一来源缺失、时间不在交易时段、"
            "日期不一致或 ETF 数据落后时仍必须失败即拒绝，禁止为了产生信号放宽门禁"
        ),
        target_file="tests/test_20260831_failure_sample.py",
        apply=_probe_gate_always_allows,
    ),
    Sabotage(
        name="indicator_reports_available_without_value",
        bug_class=(
            "第二节 19：指标要有真实数据生产器 —— "
            "没有测量也要如实输出 unknown，不能拿空值编出可用值"
        ),
        target_file="tests/test_atr_indicator.py",
        apply=_indicator_reports_available_without_value,
    ),
    Sabotage(
        name="anomaly_rules_silenced",
        bug_class=(
            "P2-7：异常检测必须对真实异常模式报警 —— "
            "规则全部静默、summary 全零，等于复盘计量层是装饰"
        ),
        target_file="tests/test_anomaly_detection.py",
        apply=_anomaly_rules_silenced,
    ),
    Sabotage(
        name="insufficient_samples_shipped_as_conclusions",
        bug_class=(
            "P2-7 样本纪律（TODO 859）：分组样本数 < min_samples 时必须输出 "
            "insufficient_sample —— 不足样本也发布胜率/盈亏比是编造结论"
        ),
        target_file="tests/test_review_stats.py",
        apply=_insufficient_samples_shipped_as_conclusions,
    ),
    Sabotage(
        name="unfilled_second_leg_reported_hedged",
        bug_class=(
            "P2-7：第二腿未成交必须记 SECOND_LEG_UNFILLED 与未对冲暴露 —— "
            "把失败腿报成净零是对 T 完成的伪造（批次 7 禁伪造）"
        ),
        target_file="tests/test_leg_compensation.py",
        apply=_unfilled_second_leg_reported_hedged,
    ),
)
