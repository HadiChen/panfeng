# 批次 68：持仓动作策略 Phase 4（G4 浮盈回踩加仓）

- 日期：2026-12-29
- 对应设计：`docs/v2.1/position-action-strategies.md` §三 目标 G4（Phase 4）
- 前置：`4139147`（批次 67 / Phase 3：G2b 高位走弱兑现减仓）

## 一、目标与约束

- 仅对**单一 `(role, strategy_id)` 组**、处于浮盈（`current_price > average_cost`）、`confirmed_entry` 分类、具备回踩+企稳证据（`trend_pullback`/`trend_reclaim` 或对应形态 + `last_above_vwap`/`price_above_ma20`/`close_above_ma`）且买点三价位（`entry_band`、`pressure`、`invalidation < band_high`）完备的持仓产出 `ADD`。
- **默认观察计数模式（`allow_position_add_execution=False`）**：走预算层记录建议量与敞口帽，但带 `position_add_observation_only` 阻断，不自动下单（待回放积累后拍板放开）。
- 严格遵守 `stop_ruling["add_allowed"]`、风险硬否决、`refuse_untradable` 与 `source_gate == AVAILABLE`；优先级严格低于 `EXIT`/`REDUCE`/`TEMPORARY_EXIT_WATCH`；保留 `budget.py:337` 的 `loss_without_fresh_setup` 硬闸。

## 二、改动文件清单

- 新增：`panfeng/automation/position_add.py`（`AddVerdict`、`evaluate_position_add`、`build_position_add_items`；补全 `build_next_day_scenarios`）
- 修改：`panfeng/automation/v2_pipeline.py`（新增可选 `allow_position_add_execution: bool = False`，在 `build_profit_reduce_items` 之后接入 `build_position_add_items`，透传 `add_detail` 至 `action_source_detail`）
- 修改：`web/src/display/labels.ts`（增补 `position_add`、`position_add_observation_only`、`stop_state_forbids_add`、`add_pullback_evidence_missing` 中文标签）
- 新增：`tests/test_position_add.py`（4 条综合测试：单测守卫、观察模式默认、放开实跑 E2E + `symbol_cap` + 槽位复用、`loss_without_fresh_setup` 回归 + 优先级 + 涨停阻断）
- 文档：`docs/v2.1/position-action-strategies.md`、`docs/v2/implementation-plan/end-to-end/07-hard-work-progress-tracker.md`

## 三、真实数据回放证据（临时副本，未动生产库）

对 `data/panfeng.duckdb` 临时副本（`paper-account-001`，`600018.SH` `2800` 股持仓，成本 `5.89589`，`2026-12-28` 收盘 `6.34`）：
- 未传 `sector_by_symbol` 时：`ADD` 被 `capped_by_correlation_exposure`（`headroom=-11384.343`）正确拦下；
- 传入板块/相关性分组后：
  - 默认观察模式（`allow_position_add_execution=False`）：`add size=0 fillable=False reasons=['position_add_observation_only', 'budget_action_plan_blocked', 'non_positive_size']`；
  - 放开模式（`allow_position_add_execution=True`）：预算层按 `symbol_cap=30000` 限幅给出 `add size=2100 fillable=True budget_binding=symbol`；进入 `build_paper_orders` 后因真实账户当前 `used_risk_budget=3487.00 > total_risk_budget=3080.93`（`remaining=-406.07`），订单层准确拒单 `risk_budget_exceeded`，守住总风险帽。
- 单元测试 E2E（风险预算充足）：`1000 → 1400`（复用原持仓槽位，`max_positions=1` 不超槽），`reconciliation_status=reconciled`。

## 四、验证结果

- `ruff format --check` / `ruff check`（3 文件）、`mypy`（2 源码文件）：0 问题
- 定向 pytest（`test_position_add`, `test_profit_reduce`, `test_stop_reduce_execution`, `test_stop_trailing`）：`42 passed`
