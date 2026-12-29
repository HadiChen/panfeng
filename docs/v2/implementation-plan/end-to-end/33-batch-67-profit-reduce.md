# 批次 67：持仓动作策略 Phase 3（G2b 高位走弱兑现减仓）

- 日期：2026-12-29
- 对应设计：`docs/v2.1/position-action-strategies.md` §三 目标 G2b（Phase 3）
- 前置：`ed29437`（批次 66 / Phase 2：G2a 移动止损线）

## 一、目标与约束

- 对盈利的**机动仓（`trading_position`）**，在高位上下文成立且至少 **2 个独立证据族**同时走弱时，合成 `REDUCE` 减仓计划。
- 复用既有信号（顶背离、放量滞涨、顶部结构、VWAP 失守、加速风险、资金逃逸、板块退潮/相对走弱、假突破），**不发明新指标、不做固定百分比止盈、不做固定减仓比例**。
- 防重复计数：`top_structure` 与 `high_volume_stalling` 同属 `volume_price` 证据族，单个顶部结构柱体不会被重复计为 2 族。
- 核心仓保护（§5.2）：`core_position` 单独持有不自动兑现（`profit_reduce_core_only_untouched`）；多组 `(trading_position, strategy_id)` fail-closed 不拆单（`mixed_role_strategy_position`）；`classification` 保持 `hold_manage` 而非 `temporary_exit_watch`。
- 动态 A 股整手：`total_lots = sellable // 100`；单手直接出清 `100` 股；多手按 `ceil(total_lots * (family_count - 1) / 3)` 计算整手减仓量（2 族≈1/3，3 族≈2/3，4 族全出）。
- 严格优先级：`stop_exit` (`EXIT`) > `stop_reduce` (`REDUCE`) > `TEMPORARY_EXIT` (`REDUCE`) > `profit_reduce` (`REDUCE`) > 常规候选；受 `source_gate == AVAILABLE` 与 `refuse_untradable` 约束。

## 二、改动文件清单

- 新增：`panfeng/automation/profit_reduce.py`
  - `ProfitReduceSizing`、`ProfitReduceVerdict`
  - `compute_profit_reduce_quantity`
  - `evaluate_profit_reduce`
  - `build_profit_reduce_items`（走 `resolve_conflicts` 压制竞争动作，保持 `ExecutionPlan.reason_codes == ["execution_plan_pending"]`）
- 修改：`panfeng/automation/v2_pipeline.py`
  - 在 `stop_rulings` 块之后接入 `build_profit_reduce_items`，替换命中标的并前置候选（不覆盖既有止损 `EXIT`/`REDUCE` 与暂离减仓）。
- 前端展示：
  - `web/src/display/labels.ts`：新增 `profit_reduce` 及 4 个证据族、核心仓保护中文标签
  - `web/src/pages/DecisionPage.test.tsx`：验证 `action_source="profit_reduce"` 渲染「高位走弱兑现减仓」标签
- 测试与文档：
  - `tests/test_profit_reduce.py`（17 条红绿测试）
  - `docs/v2.1/position-action-strategies.md`、`docs/v2/implementation-plan/end-to-end/07-hard-work-progress-tracker.md`

## 三、真实数据回放证据（临时副本，未动生产库）

对 `data/panfeng.duckdb` 临时副本（`paper-account-001`，`2026-12-28` 收盘）：

- **负对照**（真实 `2026-12-28` 收盘证据，仅单族预警）：`profit_reduce` 触发数 `0`。
- **正例端到端**（`601000.SH` 真实 `500` 股持仓，成本 `5.12512`，收盘 `5.41`，真实最高 `5.47 >= 压力位 5.42`，真实 `bearish_divergence=True` + 叠加 `vwap_lost=True`）：
  - 产出 `reduce sell 200`（`classification=hold_manage`、`action_source=profit_reduce`、`matched_families=['momentum', 'intraday']`、`high_level_reasons=['pressure_touched_high']`）
  - 遵循反前视规则按 `2026-12-29` 真实开盘价 `5.42` 以 `next_open` 撮合：成交 `200` 股、成交价 `5.41458`、成交额 `1082.92`、手续费 `0.54`
  - 持仓 `500 → 300`，可用现金 `58595.617 → 59677.993`（`+1082.376`），`reconciliation_status=reconciled`，总权益 `102428.993`

## 四、验证结果

- `ruff format --check` / `ruff check`（3 个 Python 文件）：0 问题
- `mypy`（2 个源码文件）：0 问题
- 定向 pytest（`test_profit_reduce`, `test_stop_reduce_execution`, `test_stop_trailing`）：`38 passed`
- 全量后端 pytest（arm64 git wrapper + scratch `--basetemp`）：`3826 passed, 0 failed`（1 warning，`328.11s`）
- 全量前端校验：`api:types:check` 通过；`typecheck` 通过；`biome check .`（93 个文件）零问题；`rstest` 24/24 文件 `140/140` 全部通过；`build` 通过；Playwright `test:e2e` `36/36` 通过（桌面 + 移动端，含 axe 与 GET-only；其中 `mobile-chromium` 键盘导航用例首次并行超时 30s，单跑 `6.5s` 通过）
