# 批次 65：持仓动作策略 Phase 1（G1 减仓自动通道）

日期：2026-12-29。状态：**已落地（Phase 1 / G1 闭环；Phase 2–5 尚未排期实现）**。
来源：`docs/v2.1/position-action-strategies.md` 目标 G1 + 2026-12-29 用户拍板：
- 减仓比例**动态计算**，禁止固定百分比；
- A 股整数手硬不变量：只要触发且 `sellable_quantity >= 100`，减仓量必为 100 股整数倍且至少 1 手；只有 1 手时直接整手出清。
- 触发范围：同时打通两档梯度：
  1. `suspected_breakdown`（`panfeng/stop/actions.py`）→ **动态减仓**机动仓可卖部分；
  2. `TEMPORARY_EXIT`（`panfeng/portfolio/position_gate.py`）→ **清出全部可卖机动仓**（核心仓不动）。

## 一、动态减仓公式（`compute_dynamic_reduce_quantity`）

定义于 `panfeng/stop/actions.py`，复用既有 `StopPolicy` 的三风险线（间距源自个股 `ATR14`）与账户单笔 `risk_budget`，**不引入任何新拍数阈值**：

1. **破位深度（主项）**：
   - `depth = clamp((structural_stop - current_price) / (structural_stop - disaster_stop), 0, 1)`
   - `sellable_lots = max(0, sellable_quantity) // 100`
   - 若 `sellable_lots == 0`：返回 `0`（T+1 全锁定，不下单，输出次日情景）。
   - 若 `sellable_lots == 1`：直接返回 `100`（`single_lot_exit = True`，防止 1 手票取整归零）。
   - 若 `sellable_lots >= 2`：`depth_lots = clamp(ceil(sellable_lots * depth), 1, sellable_lots)`。
2. **残余风险帽兜底（安全带）**：
   - 若提供正 `risk_budget`，计算现价到 `disaster_stop` 的每股风险，若按 `depth_lots` 减完后剩余仓位最坏亏损仍超过 `risk_budget`，自动加码减仓至剩余风险回落至 `risk_budget` 内（`risk_cap_triggered = True`）。
   - 最终整手数 `final_lots = max(depth_lots, min(sellable_lots, risk_cut_lots))`，`quantity = final_lots * 100`。
3. **几何异常 fail-closed**：`current_price <= 0` 或 `structural_stop <= disaster_stop` 或 `disaster_stop <= 0` 直接抛 `ValueError`。

## 二、改动清单

- `panfeng/stop/actions.py`：新增 `LOT_SIZE`、`DynamicReduceSizing`、`compute_dynamic_reduce_quantity`；扩展 `decide_position_actions` 支持 `current_price` / `risk_budget` 并在 `suspected_breakdown` 下仅对 `trading_position` 计算动态可执行减仓量（冲突 → `"unknown"`，跌停/停牌 → `0`，锁定 → `next_day_scenarios`）。
- `panfeng/automation/heartbeat.py`：将 `risk_budget` 与 `current_price` 传入 `_compute_stop_rulings` / `decide_position_actions`；新增 `prepare_reduce_trading` 单组可卖汇总（多组 fail-closed 记 `mixed_role_strategy_position`）；返回 dict 补充 `structural_stop` / `disaster_stop` / `reduce_sizing`。
- `panfeng/automation/stop_exit.py`：新增 `build_stop_reduce_items`（与 `build_stop_exit_items` 同构，仅单 `(trading_position, strategy_id)` 组、按实时 `sellable_quantity` 动态重算）；为 `build_stop_exit_items` 补齐 `action_source="position_stop_exit"`。
- `panfeng/reports/execution_plan.py`：`ExecutionPlan` 新增可选 `action_source` / `action_source_detail`（为 `None` 时不输出键，保持向后兼容）。
- `panfeng/automation/v2_pipeline.py`：
  - 接线 `TEMPORARY_EXIT` → 单组 `trading_position` 全量整手 `REDUCE`（`action_source="position_state_temporary_exit"`；将触发该动作的原有风险原因码迁入 `candidate.reason_codes` 审计并清空 `base_blocking_reasons`，避免风控原因反过来阻断自己的卖单；`refuse_untradable` 仍在紧随其后执行）；核心仓单独持有或混组分别 fail-closed（`temporary_exit_core_only_no_auto_reduce` / `mixed_role_strategy_position`）；
  - 在 `build_stop_exit_items` 后接线 `build_stop_reduce_items`（`EXIT` 严格优先于 `REDUCE`）；
  - `_size_candidate` 跳过 `REDUCE` / `EXIT`，防止买入定仓覆写卖出数量；
  - 将 `action_source` / `action_source_detail` 透传进 `project_execution_plan`。
- `web/src/display/labels.ts`、`web/src/pages/DecisionPage.tsx`、`web/src/pages/DecisionPage.test.tsx`：补齐减仓/清仓来源与止损状态中文术语映射，在每标的执行计划头部展示橙色 `action_source` 标签。
- `tests/test_stop_reduce_execution.py`（新增 13 例）与 `tests/test_stop_heartbeat_wiring.py`（+1 例）。

## 三、关键缺陷与修复（TDD 实测发现）

- `TEMPORARY_EXIT` 由 `ma20_reclaim_failure` 等风险原因触发，但该原因原本留在 `base_blocking_reasons` 中，导致下游预算层以 `action_plan_blocked` 拒绝执行自己的 `REDUCE` 卖单（`size=0`）。已在 `v2_pipeline.py` 将原风险原因迁至 `candidate.reason_codes` 审计并清空 `base_blocking_reasons`（仅限 `source_gate == available` 的单组 `trading_position` 可卖 `REDUCE`），且后续停牌/跌停 `refuse_untradable` 校验保持原样生效。

## 四、真实数据回放验证（临时副本，未动生产 `data/panfeng.duckdb`）

基于 `paper-account-001` 真实持仓与 `2026-12-28` 真实日线收盘价，注入浅破位 `suspected_breakdown`（`structural = close * 1.01`, `disaster = close * 0.96`, `breach_depth = 0.20`）：

| 标的 | 持仓 | 收盘价 | 动态减仓量 | 剩余持仓 | 成交价 | 费用 | 净回款 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `600018.SH` | 2800 股（28 手） | `6.34` | **600 股（6 手）** | 2200 股 | `6.33366` | `1.90` | `3798.29` | `ceil(28 * 0.20) = 6` 手，风险帽未触发 |
| `601225.SH` | 100 股（1 手） | `29.10` | **100 股（1 手）** | 0 股 | `29.0709` | `1.46` | `2905.64` | `single_lot_exit = True`，整手出清 |

- 现金变动：`58595.617000` → `65299.543000`；
- 对账差额：`-0.004000`（2 笔成交容差 `0.02` 内，0 violations）；
- 其余持仓 `601000.SH`（500 股）、`601919.SH`（1100 股）保持不变。

## 五、边界与后续

- `plan_is_fillable` 契约不变：来源标识写入 `action_source` 与 `candidate.reason_codes`，`plan.reason_codes` 保持 `["execution_plan_pending"]`。
- 未改动 `configs/watchlist.yaml` / `configs/automation.yaml`。
- 下一阶段：批次 66（Phase 2 / G2a 移动止损线，需先补 `StopPolicy` 与调整审计持久化迁移）。
