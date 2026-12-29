# 批次 66：持仓动作策略 Phase 2（G2a 移动止损线）

- 日期：2026-12-29
- 对应设计：`docs/v2.1/position-action-strategies.md` §三 目标 G2a（Phase 2）
- 前置：`5643bf1`（批次 65 / Phase 1：G1 减仓自动通道）

## 一、目标与约束

- 让盈利持仓的结构失效线随周期参考线（机动仓/波段仓 `MA20`，核心仓/周期仓 `MA60`）**只上移、不下移**；不新增固定百分比止盈/止损、不引入总分系统、不新增止损状态机状态。
- 严格遵循 `adjust_stop_policy` 的三线顺序不变量 `warning_price >= structural_stop > disaster_stop`（先提 `warning_price`，再提 `structural_stop`，最后提 `disaster_stop`），浮点指标统一量化至 `0.0001`（`ROUND_HALF_UP`）防噪声。
- 仅在 `session == "close"` 时评估上移，避免盘中假突破把止损抬得过高导致次日被洗出；回落跌破上移后的结构线走既有 `confirmed_breakdown → exit_available → position_stop_exit` 自动清仓通道。
- 坚持按当前开仓生命周期隔离（`since = min(lot.executed_at)`）：全平后重新低位建仓不继承旧止损线。
- 看板维持严格只读（GET-only），同步 `web/openapi.json` 与 `web/src/api/schema.d.ts`。

## 二、改动文件清单

- 存储与持久化
  - `panfeng/storage/migrations/025_stop_policy_adjustments.sql`（新建）：`stop_policy_adjustments` 追加写表及 `(account_id, symbol, position_role, adjusted_at)` 索引
  - `panfeng/storage/duckdb_store.py`：在 `_init_schema` 注册迁移 025
  - `panfeng/stop/persistence.py`：新增 `record_policy_adjustment`、`latest_policy_lines`（生命周期隔离，结构线取历史最大）、`list_policy_adjustments`
- 策略纯逻辑
  - `panfeng/stop/policy.py`：`StopPolicy` 增加可选 `trailing_reference` / `trailing_activation`；新增 `default_trailing_rule`、`evaluate_trailing_stop_raise`
- 心跳与归因接线
  - `panfeng/automation/heartbeat.py`：传入 `session`；读取当前开仓生命周期内已上移的持久化线；收盘评估并落库；无分钟线时支持收盘价路径事件兜底；裁决输出 `warning_price` / `trailing_reference` / `trailing_adjustments` / `stop_raised_from_initial`
  - `panfeng/automation/stop_exit.py` & `panfeng/automation/v2_pipeline.py`：上移后的退出/减仓在候选 `reason_codes` 与 `ExecutionPlan.action_source_detail` 标注 `trailing_stop_raise` / `trailing_stop_raised=True`（保持 `ExecutionPlan.reason_codes == ["execution_plan_pending"]` 契约不变）
- 只读看板与前端
  - `panfeng/dashboard/account_schemas.py`、`panfeng/dashboard/account_api.py`、`panfeng/dashboard/api.py`：新增 `GET /api/v2/account/stop-adjustments`（老库无表时平滑返回空列表，写方法 405）
  - `web/openapi.json`、`web/src/api/schema.d.ts`：重新导出并格式化
  - `web/src/api/{models,client,queries}.ts`、`web/src/display/labels.ts`、`web/src/test/handlers.ts`
  - `web/src/pages/PaperPage.tsx`、`web/src/pages/PaperPage.test.tsx`：新增「止损线轨迹」卡片与中文标签测试
- 测试与文档
  - `tests/test_stop_trailing.py`（新建，8 条红绿测试）
  - `docs/v2.1/position-action-strategies.md`、`docs/v2/implementation-plan/end-to-end/07-hard-work-progress-tracker.md`

## 三、真实数据回放证据（临时副本，未动生产库）

对 `data/panfeng.duckdb` 的临时副本（`paper-account-001`）回放 `2026-12-18` 至 `2026-12-28` 收盘：

- 持久化调整记录：`53` 条（`stop_policy_adjustments`）
- 结构失效线单调上移轨迹：
  - `600018.SH`：`5.85 → 5.9250 → 5.9305 → 5.9410 → 5.9585 → 5.9815`
  - `601000.SH`：`5.07 → 5.1650 → 5.1660 → 5.1760 → 5.1880 → 5.2100`
  - `601225.SH`：`27.14 → 28.1930 → 28.3450 → 28.4755`（浮亏日保持不变）
  - `601919.SH`：`17.26 → 17.6625 → 17.7180 → 17.7540 → 17.8025 → 17.8595`
- 模拟回落端到端闭环（`2026-12-29` 收盘 `600018.SH` 跌至 `5.90` < `5.9815 - breach_buf`）：
  - `run_minimal_v2_pipeline` 产出 `exit sell 2800`、`action_source=position_stop_exit`、`detail={'stop_state': 'confirmed_breakdown', 'trailing_stop_raised': True}`
  - 遵循反前视规则（收盘决策 → 次日 `next_open` 成交）：`2026-12-30` 成交 `2800` 股，成交价 `5.89410`，成交额 `16503.48`，手续费 `8.26`
  - `600018.SH` 持仓 `2800 → 0`，可用现金 `58595.617 → 75090.837`（`+16495.220`），`reconciliation_status=reconciled`，总权益 `101361.837`
- 只读端点校验：`GET /api/v2/account/stop-adjustments?account_id=paper-account-001&limit=5` 返回 `200`、`row_count=5`、`truncated=True`。

## 四、验证结果

- `ruff format --check` / `ruff check`（10 个 Python 文件）：0 问题
- `mypy`（9 个源码文件）：0 问题
- 定向 pytest（`test_stop_trailing`, `test_stop_heartbeat_wiring`, `test_stop_reduce_execution`, `test_stop_policy`, `test_dashboard_account_api`, `test_dashboard_openapi`）：`57 passed`
- 全量后端 pytest（arm64 git wrapper + scratch `--basetemp`）：`3809 passed, 0 failed`（1 warning，`436.10s`）
- 全量前端校验：`api:types:check` 通过；`typecheck` 通过；`biome check .`（93 个文件）零问题；`rstest` 24/24 文件共 `140/140` 通过（23 个文件并行 `131/131` + `DecisionPage.test.tsx` 单跑 `9/9`）；`build` 通过（2 个体积告警）；Playwright `test:e2e` `36/36` 通过（桌面 + 移动端，含 axe 与 GET-only 校验）
