# 批次 3 至批次 12 端到端执行计划

> **供执行代理使用：** 每批必须先使用 `superpowers:test-driven-development`，随后执行真实数据验收、全量门禁、独立规格审查和代码质量审查。步骤使用勾选框跟踪。

**目标：** 在批次 0-2 的唯一契约和最小纵向链上，逐层补齐 `TODO.md` 的全部 P0-P3 业务能力，最终达到 `v2 Full Ready`。

**架构：** 所有批次扩展同一个 `panfeng.automation.v2_pipeline`。领域计算留在现有 data、indicators、regime、strategies、risk、portfolio、reports、validation 和 dashboard 包；heartbeat、CLI、API、UI 不得维护第二套决策逻辑。

**技术栈：** Python 3.11、DuckDB、pytest、mypy、Ruff、FastAPI、React/Semi Design、Rspack、Rstest、Biome、Playwright。

---

## 通用步骤

每一批都执行以下动作：

- [ ] 新建本批验收记录 `docs/v2/implementation-plan/end-to-end/evidence/batch-<编号>-acceptance.md`，先记录分支、HEAD、工作树和规格引用。
- [ ] 写最小失败测试，运行指定红灯命令；预期是业务断言失败，不得是测试收集、语法或夹具错误。
- [ ] 只实现使本批红灯转绿的生产能力，并将其接入 `v2_pipeline`。
- [ ] 运行指定绿灯命令和全量 `conda run --no-capture-output -n panfeng python -m pytest -q`。
- [ ] 运行 Ruff、变更文件 mypy、`py_compile`、pre-commit 和 `git diff --check`。
- [ ] 生成冻结真实工件，记录输入路径和 SHA-256；使用临时目录离线重放并逐字比较。
- [ ] 完成独立规格复审和代码质量复审后，才更新 TODO 和验收记录。

## 批次 3：事实、来源、资产类型和历史时点输入

**文件：**

- 修改：`panfeng/data/facts.py`
- 修改：`panfeng/data/fact_provenance.py`
- 修改：`panfeng/data/source_status.py`
- 修改：`panfeng/data/time_context.py`
- 修改：`panfeng/symbols.py`
- 修改：`panfeng/automation/v2_pipeline.py`
- 修改：`panfeng/automation/signal_input.py`
- 修改：`panfeng/automation/heartbeat.py`
- 修改：`panfeng/storage/duckdb_store.py`
- 新建：`panfeng/storage/migrations/003_point_in_time_inputs.sql`
- 新建：`tools/backfill_source_history.py`
- 新建：`tests/test_v2_facts_integration.py`，负责资产类型、冻结输入和来源追溯端到端不变量。
- 扩充：`tests/test_facts.py`、`tests/test_source_status.py`、`tests/test_time_context.py`。

**红灯：**

- [x] 新增资产类型混淆、重复/缺失/停牌/零成交量、未来行、复权漂移、来源冲突、当前 watchlist 回放历史等测试。
- [x] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_v2_facts_integration.py tests/test_facts.py tests/test_source_status.py tests/test_time_context.py`；首轮 RED 为 `7 failed, 69 passed`，失败均为预期业务缺口。
- [x] 预期失败：v2 pipeline 不能直接消费冻结 facts，或历史重放仍可读到未来/当前状态。红灯及修复记录于 `evidence/batch-3-acceptance.md`。

**最小实现：**

- [x] 所有外部数据先绑定 raw 路径、SHA-256、接口、参数、来源身份、时区、数据日期、复权方式和最近成功时间。
- [x] 资产类型来自 symbol catalog/调用上下文，不从代码前缀猜测。
- [x] point-in-time universe 固定历史成分、退市标的和观察池版本；未参与自动映射的成员记录 excluded 原因。
- [x] `v2_pipeline` 只接受冻结事实清单和规范 `SourceGate`；兼容 hash-only 入口不再被 heartbeat 使用。

**绿灯和真实工件：**

- [x] 运行上述定向测试，最终批次 3 定向回归 `212 passed`。
- [x] 运行 `conda run --no-capture-output -n panfeng python tools/validate_facts.py --db data/panfeng.duckdb --date 2026-09-10 --format json`，返回 10 个股票/ETF事实且 `issues=[]`。
- [x] 将真实 JSON/Markdown、raw 和数据库切片摘要记录于 `evidence/batch-3-real-data/`；最终 T1230 临时目录重放 JSON/Markdown 逐字一致。

**完成门槛：** raw、标准化事实和最终来源状态双向可追溯；历史重放无法读取未来来源状态、当前 watchlist 或当前账户。

**批次 3 完成记录（2026-09-11）：** 最终全量回归 `1167 passed`，Ruff、changed-file mypy、核心 Pyright、`py_compile`、pre-commit、JSON 解析和 `git diff --check` 通过；独立规格审查为 `APPROVE`，代码质量审查发现的问题已逐项修复并经最终门禁验证。真实工件与限制见 `evidence/batch-3-acceptance.md` 和 `evidence/batch-3-real-data/README.md`。

## 批次 4：MA60/20/5、结构分类和核心交易设定

**文件：**

- 修改：`panfeng/indicators/structure_features.py`
- 修改：`panfeng/regime/structure.py`
- 修改：`panfeng/strategies/setup_evaluator.py`
- 修改：`panfeng/strategies/candidates.py`
- 修改：`panfeng/automation/v2_pipeline.py`
- 新建：`tests/test_v2_setup_integration.py`，负责结构、setup 和 pipeline 组合。
- 扩充：`tests/test_structure_features.py`、`tests/test_structure.py`、`tests/test_setup_evaluator.py`。

**红灯：**

- [ ] 写入下行 MA5、分时继续创新低、板块退潮时 `reversal_starter` 必须拒绝的测试。
- [ ] 写入 `structure_stage` 不被 VWAP、15/30 分钟路径或市场顺风改写的测试。
- [ ] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_structure_features.py tests/test_structure.py tests/test_setup_evaluator.py tests/test_v2_setup_integration.py`。
- [ ] 预期失败：evaluator 只验证字段存在，或生产 pipeline 未调用结构/setup。

**最小实现：**

- [ ] 计算 MA5/20/60、五日线性回归斜率、均线黏合和价格距离；预热不足为 unknown。
- [ ] 按 breakdown 优先的固定顺序生成唯一结构阶段。
- [ ] 为 reversal、MA 回踩、MA20 承接、趋势收复、突破跟随、暂时撤离和观察拒绝分别实现 required/supporting/veto。
- [ ] 候选只表达机会，不产生账户动作。

**绿灯和真实工件：**

- [ ] 定向测试全部通过。
- [ ] 运行 `conda run --no-capture-output -n panfeng python tools/heartbeat.py --date <最新完整交易日> --session close --refresh none --format json`。
- [ ] 在 `evidence/batch-4-real-data/` 保存至少一个真实结构/setup 候选和一个明确拒绝样本；记录输入切片及摘要。

**完成门槛：** 所有核心 setup 真实判断条件并接入生产链；辅助指标缺失不阻断核心结构。

## 批次 5：风险覆盖、证据族去重和冲突裁决

**文件：**

- 修改：`panfeng/risk/overlay.py`
- 修改：`panfeng/risk/conflicts.py`
- 修改：`panfeng/strategies/conflict_resolution.py`
- 修改：`panfeng/automation/v2_pipeline.py`
- 扩充：`tests/test_risk_overlay.py`、`tests/test_conflict_resolution.py`、`tests/test_task4_complete.py`。

**红灯：**

- [ ] 写 canonical `starter_only`、`watch_only`、`hold_manage` 的识别测试。
- [ ] 写同一证据族多指标只能降级一次、五个弱看多不能覆盖硬失效、正 T/反 T 互斥的测试。
- [ ] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_risk_overlay.py tests/test_conflict_resolution.py tests/test_task4_complete.py`；预期失败为自由字符串分类或重复证据影响。

**最小实现：**

- [ ] 风险只输出 `none/downgrade/veto`，包含风险类型、原因码、证据族/引用、来源闸门、覆盖前后动作和硬否决标志。
- [ ] 冲突裁决按数据完整性、硬失效、退出、风险否决、持仓维护、确认入场、试仓、观察排序。
- [ ] 同源/同义证据先归入证据族再裁决。

**绿灯和真实工件：**

- [ ] 定向测试全部通过。
- [ ] 将一个多策略同标的真实候选集合离线送入 pipeline，保存赢家、拒绝项和证据族于 `evidence/batch-5-real-data/`。
- [ ] 相同输入重放逐字一致。

## 批次 6：账户、批次账本、组合预算和 T+1

**文件：**

- 修改：`panfeng/portfolio/account.py`
- 修改：`panfeng/portfolio/ledger.py`
- 修改：`panfeng/portfolio/lot_ledger.py`
- 修改：`panfeng/portfolio/budget.py`
- 修改：`panfeng/portfolio/t1.py`
- 修改：`panfeng/storage/migrations/002_portfolio.sql`
- 修改：`panfeng/automation/v2_pipeline.py`
- 新建：`tests/test_account.py`，负责账户导入和对账。
- 新建：`tests/test_portfolio_persistence.py`，负责数据库重启恢复和幂等。
- 扩充：`tests/test_lot_ledger.py`、`tests/test_portfolio_budget.py`、`tests/test_t1_constraints.py`。

**红灯：**

- [ ] 写卖 trading 消费 core、指定 strategy 跨策略消费、同 transaction_id 异内容静默忽略、无可卖数量返回 proposed=0、当日买入可卖等攻击测试。
- [ ] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_account.py tests/test_lot_ledger.py tests/test_portfolio_budget.py tests/test_t1_constraints.py tests/test_portfolio_persistence.py`。
- [ ] 预期失败必须精确对应批次筛选、交易冲突或现金/暴露方向。

**最小实现：**

- [ ] lot 按 symbol、role、strategy_id、买入日和来源保存并精确消费。
- [ ] 同 ID 同内容幂等，不同内容拒绝并审计。
- [ ] 买入扣现金增暴露；reduce/exit 相反；无可卖数量直接 rejected。
- [ ] 当日买入锁定，下一交易日按交易日历解锁。

**绿灯和真实工件：**

- [ ] 定向测试全部通过。
- [ ] 使用一个脱敏真实账户快照运行导入 -> 动作 -> 账本 -> 重启恢复，保存于 `evidence/batch-6-real-account/`。
- [ ] 对同一 transaction 重放两次，数据库与工件摘要不变。

## 批次 7：正 T、反 T、执行计划和次日三场景

**文件：**

- 修改：`panfeng/portfolio/t1.py`
- 修改：`panfeng/reports/execution_plan.py`
- 修改：`panfeng/reports/action_plan.py`
- 修改：`panfeng/automation/v2_pipeline.py`
- 新建：`tests/test_t_execution_state_machine.py`，负责两腿顺序和失败补救。
- 新建：`tests/test_v2_execution_plan.py`，负责价位、禁追和三场景完整性。

**红灯：**

- [ ] 写 positive_t/inverse_t 被当单腿买入、第二腿失败无补救、exit 无 entry_band 不可执行、禁追仍 executable、三场景缺任一分支的测试。
- [ ] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_t_execution_state_machine.py tests/test_v2_execution_plan.py tests/test_execution_plan.py tests/test_t1_constraints.py`。
- [ ] 预期失败为执行腿、价位或场景契约缺失。

**最小实现：**

- [ ] 正 T 固定先买机动仓，买入腿当日锁定，后续只卖等量旧可卖仓；反 T 固定先卖旧可卖机动仓，回落并重新确认后才买回。
- [ ] 每腿保存 side、数量、价格条件、现金/暴露影响、状态、失败原因和补救动作。
- [ ] 买入满足 `invalidation < entry_low <= entry_high < pressure`；卖出不依赖 entry band。
- [ ] 高开、平开、低开三套计划均包含触发、等待、撤销和失效条件。

**绿灯和真实工件：**

- [ ] 定向测试全部通过。
- [ ] 使用冻结分钟数据和真实账户快照分别重放正 T“先买后卖旧仓”、反 T“先卖后确认买回”、exit 和禁追场景，保存于 `evidence/batch-7-real-execution/`。
- [ ] 第二腿未满足时不得伪造完成，现金和批次账本必须可对账。

## 批次 8：heartbeat 全量切换和 Core Ready 验收

**文件：**

- 修改：`panfeng/automation/heartbeat.py`
- 修改：`tools/heartbeat.py`
- 按需新建：`tools/v2_decision.py`，只调用统一应用服务，不复制逻辑。
- 新建：`tests/test_v2_production_chain.py`，负责真实 heartbeat 的调用顺序和 v1 隔离。
- 扩充：`tests/test_heartbeat_automation.py`、`tests/test_v2_minimal_pipeline.py`。

**红灯：**

- [ ] 监控/替换 `scan_records` 输出，证明当前 v1 动作仍可能控制最终结果。
- [ ] 写有动作、健康无动作、数据阻断三条真实生产形态测试。
- [ ] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_v2_production_chain.py tests/test_heartbeat_automation.py tests/test_v2_minimal_pipeline.py`；预期失败为 v2 未调用完整 setup/risk/account/budget/execution。

**最小实现：**

- [ ] v1 scan 只保留诊断，heartbeat `final_actions` 只来自 v2 pipeline。
- [ ] 任一 v2 层失败不得回退使用 v1 可执行动作。
- [ ] 所有阶段共享 run_id/report_id、输入摘要和来源引用。

**绿灯和真实工件：**

- [ ] 定向测试和全量门禁通过。
- [ ] 对三个冻结交易日分别运行 `conda run --no-capture-output -n panfeng python tools/heartbeat.py --date <日期> --session close --refresh none --format json`。
- [ ] 保存三个 v2 report、heartbeat、signal input、账户快照和 SHA 清单于 `evidence/batch-8-core-ready/`。

**完成门槛：** 独立审查明确批准 `v2 Core Ready`；否则不得关闭 P0/P1。

## 批次 9：扩展指标和筹码分布

**文件：**

- 修改：`panfeng/indicators/` 下现有模块。
- 新建：`panfeng/data/chip_distribution.py`，负责 source/raw 适配。
- 新建：`panfeng/indicators/chip_context.py`，负责同口径连续比较和上下文。
- 修改：`panfeng/automation/v2_pipeline.py`、报告投影。
- 新建：`tests/test_indicator_producers_integration.py`，负责所有扩展指标真实生产链。
- 新建：`tests/test_chip_distribution.py`，负责筹码安全语义。

**红灯：**

- [ ] 写 MACD/背离/布林/顶部结构无生产器、筹码伪造主力成本、跨来源/算法/复权比较、缺失筹码阻断 setup 和筹码改变硬动作的测试。
- [ ] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_indicator_producers_integration.py tests/test_chip_distribution.py tests/test_phase3_indicators.py`。
- [ ] 预期失败为真实 producer/context 缺失，而不是仅 DTO 字段缺失。

**最小实现：**

- [ ] 所有指标记录算法、版本、参数、窗口、输入摘要、复权、日期、时间、状态和置信度。
- [ ] 筹码贯通 source -> raw -> adapter/algorithm -> evidence/chip_context -> setup/risk -> action -> report。
- [ ] 筹码峰只称算法估算密集区；只有价格结构、成交量、VWAP 同时确认时才解释潜在支撑/压力。
- [ ] 可选指标缺失为 unknown，不单独生成硬动作。

**绿灯和真实工件：**

- [ ] 定向测试全部通过。
- [ ] 从持久化真实 raw 字节重放至少一个筹码样本和每类扩展指标样本，保存于 `evidence/batch-9-real-indicators/`。
- [ ] 只改变筹码/单一软指标时，结构、required、veto、风险价位、预算和账户动作摘要保持不变。

## 批次 10：验证、结算和生命周期闭环

**文件：**

- 修改：`panfeng/validation/`、`tools/backtest.py`、`tools/oos_validate.py`、`tools/review_signals.py`、`tools/paper_settlement.py`、`tools/lifecycle_report.py`、`tools/scoped_promotion.py`。
- 扩充：`tests/test_preregistration.py`、`tests/test_scoped_promotion.py`、`tests/test_lifecycle_evidence_bridge.py`、`tests/test_paper_tracking.py`、`tests/test_strategy_lifecycle.py` 和 backtest 测试。

**红灯：**

- [ ] 写单次读取/摘要竞态、并发覆盖、空日报覆盖、策略代码身份漂移、提前结算、未触及 entry 却盈利、零动作计 paper、跨 scope 聚合等攻击测试。
- [ ] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_preregistration.py tests/test_scoped_promotion.py tests/test_lifecycle_evidence_bridge.py tests/test_paper_tracking.py tests/test_strategy_lifecycle.py`。
- [ ] 预期失败必须对应绑定、不可变发布或生命周期门槛。

**最小实现：**

- [ ] decision -> review -> settlement -> paper -> OOS -> validation manifest -> lifecycle 使用同一预注册引用和代码身份。
- [ ] 每个工件只读一次，同字节完成摘要、解析和语义校验；发布采用锁或排他创建。
- [ ] 新策略链从各自预注册绑定读取冻结日；不得把“动态读取”解释为重算或改写旧冻结边界。
- [ ] `ma5_pullback_right_side@1.0.0` 固定使用 `ma5-preregistration.json`、冻结日 `2026-09-08`、forward 起点 `2026-09-09` 和既有 freeze manifest；禁止修改 canonical backtest、预注册或冻结清单。

**绿灯和真实工件：**

- [ ] 运行 scoped promotion 计划 Task 7 的完整专项命令，具体命令以 `../scoped-promotion/ma5-preregistration-implementation-plan.md` 的 Step 2-6 为准。
- [ ] 冻结工件重放必须写入 `mktemp -d` 目录并逐字比较，不得写回受保护目录。
- [ ] 新 forward 批次保存输入清单、OOS、paper、日报、validation manifest、lifecycle 和递归 SHA 清单。

## 批次 11：扩展策略族和运行运维

**文件：**

- 修改：`panfeng/strategies/registry.py`、`panfeng/strategies/definitions.py`、`panfeng/validation/lifecycle.py`、`panfeng/storage/write_coordinator.py`、heartbeat 自动任务和监控报告。
- 新建：`tests/test_extended_strategy_families.py`。
- 新建：`tests/test_v2_operations_monitoring.py`。

**红灯：**

- [ ] 写未预注册策略错误晋级、策略直接生成账户动作、写锁失败不释放、同报告 ID 不同内容覆盖、状态抖动未告警等测试。
- [ ] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_extended_strategy_families.py tests/test_v2_operations_monitoring.py tests/test_strategy_registry.py tests/test_storage_coordination.py`。

**最小实现：**

- [ ] 因子、轮动、反转、事件/日内和机器学习策略各自声明输入、范围、版本、输出和验证状态。
- [ ] 未独立预注册和晋级的策略保持 disabled/candidate/research_only。
- [ ] 监控来源成功率、日期偏差、冲突、信号频率、状态抖动、T+1 错误、错过和误报。

**绿灯和真实工件：**

- [ ] 定向测试全部通过。
- [ ] 连续多个真实交易日运行 heartbeat/forward 任务，保存锁恢复、不可变批次和异常指标于 `evidence/batch-11-operations/`。

## 批次 12：只读产品输出和系统最终复审

**文件：**

- 修改：`panfeng/dashboard/`、`web/src/`、Rspack/Rstest/Biome 配置、后端和 Playwright 测试。
- 扩充：`tests/test_dashboard_decision_api.py`、`tests/test_dashboard_api.py`。
- 新建：`web/src/**/__tests__/v2-decision.test.tsx` 或仓库现有等价测试文件。

**红灯：**

- [ ] 写 API 触发刷新/扫描、路径逃逸、摘要篡改、写请求、前端重算指标/动作和断档插值等测试。
- [ ] 后端运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_dashboard_decision_api.py tests/test_dashboard_api.py tests/test_dashboard_artifacts.py`。
- [ ] 前端运行 `pnpm typecheck && pnpm biome check . && pnpm test && pnpm build`；预期初始失败对应 v2 时序或安全契约缺失。

**最小实现：**

- [ ] API/UI 只读取 `data/reports/v2/<report_id>/report.json` 和不可变时序工件，不刷新、不扫描、不重算、不写账户。
- [ ] ECharts 显示真实断档，不在浏览器补点或推断动作。
- [ ] 页面完整展示来源、结构、setup、风险、冲突、账户、批次、预算、T+1、三场景、复盘和生命周期。

**绿灯和真实工件：**

- [ ] 后端测试、前端类型检查、Biome、Rstest、Rspack 构建全部通过。
- [ ] 使用 Playwright 完成桌面/移动端真实 v2 工件验证，保存截图和断言于 `evidence/batch-12-ui/`。
- [ ] 系统级独立复审逐项核对 `TODO.md`，明确回答是否 Full Ready、是否可用于本机真实盯盘和持仓决策。
