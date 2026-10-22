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

- [x] 写入下行 MA5、分时继续创新低、板块退潮时 `reversal_starter` 必须拒绝的测试。
- [x] 写入 `structure_stage` 不被 VWAP、15/30 分钟路径或市场顺风改写的测试。
- [x] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_structure_features.py tests/test_structure.py tests/test_setup_evaluator.py tests/test_v2_setup_integration.py`，定向回归 `19 passed`。
- [x] 预期缺口已通过条件级 evaluator 和生产 pipeline 接入修复。

**最小实现：**

- [x] 计算 MA5/20/60、五日线性回归斜率、均线黏合和价格距离；预热不足为 unknown。
- [x] 按 breakdown 优先的固定顺序生成唯一结构阶段；分时事实和市场顺风不改写日线阶段。
- [x] 为 reversal、MA 回踩、MA20 承接、趋势收复、突破跟随、暂时撤离和观察拒绝分别实现 required/supporting/veto 与条件状态。
- [x] 候选只表达机会，不产生账户动作。

**绿灯和真实工件：**

- [x] 定向测试全部通过，全量回归 `1172 passed`。
- [x] 运行 `conda run --no-capture-output -n panfeng python tools/heartbeat.py --date 2026-09-10 --session close --refresh none --generated-at 2026-09-10T20:03:00+08:00 --run-id 2026-09-10-close-20260910T120300000000Z`。
- [x] 在 `evidence/batch-4-real-data/` 保存真实结构/setup 候选、拒绝结果、输入工件及 SHA-256 摘要。

**完成门槛：** 所有核心 setup 真实判断条件并接入生产链；辅助指标缺失不阻断核心结构。

**批次 4 阶段性记录（2026-09-14）：** 结构特征、唯一阶段分类、七类 setup 和配置化 `sector_sync` 已接入冻结 signal input 与 v2 heartbeat；核心必需条件未知时降为观察，盘中资料缺失不会生成可执行动作。生产盘中双源已统一为腾讯 + AKShare，真实运行保存 raw/provenance、VWAP、15/30 分钟路径并通过拒绝结果验收；东方财富不再参与新采集或信号放行，旧东方财富工件仅保留历史审计兼容。当前板块退潮，板块代理 ETF/核心股尚无真实 `synchronized` 与 setup 成立正例。工程门禁需以当前代码重新计算，详见 `evidence/batch-4-acceptance.md` 和 `evidence/batch-4-intraday-2026-09-14/README.md`。

**批次 4 收口记录（2026-09-15）：** 已恢复官方 Hithink CLI 的稳定启动路径，并以真实 Hithink 日线、腾讯 + AKShare 盘中双源重新运行 `intraday` primary/no-refresh heartbeat；两次运行均 `status=completed`、`decision_status=ready`、无失败层，最终 `no_action / executable=false`。复核发现 `159652.SZ` 两源虽共同结束于 11:30，但原始窗口起点不同；已修复为按共同时间戳裁剪，并将窗口身份校验扩展为点数、起点、终点三者一致。修复后 8 个盘中 probe 的 15m/30m 窗口边界全部一致，其中 4 个通过双源校验、4 个因高低点差异进入 `conflict` 且未放行；板块代理 ETF/核心股已进入 `sector_sync_evidence_refs`，确认标的未进入交易候选。全量测试 `1202 passed`，Ruff、mypy、compileall、`git diff --check` 均通过，批次 4 的工程门禁已关闭。当天没有满足完整 required 条件的真实 setup 正例，该经验验收项保持未勾选并继续追加，不得将其表述为已验证；下一阶段进入批次 5。证据见 `evidence/batch-4-intraday-2026-09-15/README.md`。

## 批次 5：风险覆盖、证据族去重和冲突裁决

**当前状态（2026-09-17）：** 批次 5 的风险覆盖、证据族去重、确定性冲突裁决和生产 pipeline 接入已完成；批次 4 的真实 setup 正例仍作为持续追加的独立经验验收项，不得用当前拒绝样本替代。

**文件：**

- 修改：`panfeng/risk/overlay.py`
- 修改：`panfeng/risk/conflicts.py`
- 修改：`panfeng/strategies/conflict_resolution.py`
- 修改：`panfeng/automation/v2_pipeline.py`
- 扩充：`tests/test_risk_overlay.py`、`tests/test_conflict_resolution.py`、`tests/test_task4_complete.py`。

**红灯：**

- [x] 写 canonical `starter_only`、`watch_only`、`hold_manage` 的识别测试。
- [x] 写同一证据族多指标只能降级一次、五个弱看多不能覆盖硬失效、正 T/反 T 互斥的测试。
- [x] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_risk_overlay.py tests/test_conflict_resolution.py tests/test_task4_complete.py`；红灯精确暴露硬失效、同义 VWAP、持仓态动作、优先级和审计字段缺口。

**最小实现：**

- [x] 风险只输出 `none/downgrade/veto`，包含风险类型、原因码、证据族/引用、来源闸门、覆盖前后动作和硬否决标志。
- [x] 冲突裁决按数据完整性、硬失效、退出、风险否决、持仓维护、确认入场、试仓、观察排序。
- [x] 同源/同义证据先归入证据族再裁决。

**绿灯和真实工件：**

- [x] 定向测试全部通过；风险、冲突和 v2 pipeline 定向集合 `59 passed`。
- [x] 将一个多策略同标的真实候选集合离线送入 pipeline，保存赢家、拒绝项和证据族于 `evidence/batch-5-real-data/`。
- [x] 相同输入重放逐字一致。

**批次 5 收口记录（2026-09-17）：** 风险层按六个证据族每族最多影响一次，先处理来源冲突和价格硬失效，再处理跨族软降级；`confirmed_intraday` 必须由至少两个不同证据族转弱且尾盘未修复确认，`confirmed_swing` 必须延伸到日线结构破坏。冲突层按规范优先级稳定排序，正 T/反 T 同时出现时失败即关闭，其余同级动作按更保守执行腿确定性裁决。v2 pipeline 为每个候选保存规范风险对象、赢家、被压制项、裁决规则、重新确认条件和不可执行的批次 6 组合门禁。真实重放使用 2026-09-15 冻结输入和 `600183.SH` 两个真实观察，结论保持 `watch_only / no_action / executable=false`，二次运行逐字幂等；证据见 `evidence/batch-5-real-data/README.md`。

**批次 5 工程门禁（2026-09-17）：** 计划指定的三文件专项测试 `38 passed`，风险/冲突/v2 pipeline 扩展定向测试 `59 passed`，全量回归 `1227 passed, 1 warning`；全仓 Ruff、compileall、`git diff --check` 和本批 3 个生产文件 mypy 均通过。仓库级 mypy 仍有 52 个既有错误，全部位于本批未修改的 `reports/render.py`、`reports/artifacts.py` 和 `backtesting/*`，因此未将“全仓 mypy 通过”记为本批验收事实。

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

- [x] 写卖 trading 消费 core、指定 strategy 跨策略消费、同 transaction_id 异内容静默忽略、无可卖数量返回 proposed=0、当日买入可卖等攻击测试。
- [x] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_account.py tests/test_lot_ledger.py tests/test_portfolio_budget.py tests/test_t1_constraints.py tests/test_portfolio_persistence.py`。
- [x] 预期失败必须精确对应批次筛选、交易冲突或现金/暴露方向。

**最小实现：**

- [x] lot 按 symbol、role、strategy_id、买入日和来源保存并精确消费。
- [x] 同 ID 同内容幂等，不同内容拒绝并审计。
- [x] 买入扣现金增暴露；reduce/exit 相反；无可卖数量直接 rejected。
- [x] 当日买入锁定，下一交易日按交易日历解锁。

**绿灯和真实工件：**

- [x] 定向测试全部通过。
- [ ] 使用一个脱敏真实账户快照运行导入 -> 动作 -> 账本 -> 重启恢复，保存于 `evidence/batch-6-real-account/`。
- [x] 对同一 transaction 重放两次，数据库与工件摘要不变。

**批次 6 工程收口记录（2026-09-18）：** 已完成账户导入和现金对账、canonical `core_position / trading_position` 角色、持仓周期、显式可卖性、T+1 可卖日、按角色/策略/来源动作精确消费、消费审计、同 transaction_id 同内容幂等/异内容冲突审计、账户版本冲突、旧表摘要回填、完整交易历史保护、DuckDB 重启恢复、买入现金校验、现金与暴露方向、硬风险优先、共享组合预算和稳定批量顺序，以及 v2 pipeline 的账户/预算解析。攻击测试精确复现并修复 core/机动仓误消费、跨策略/来源动作消费、零可卖伪成功、自然日错误解锁、重复 ID 冲突吞掉、现金透支、负暴露虚增预算、多个候选重复使用同一现金、旧迁移误报冲突和高版本遗漏旧交易等问题；批次 6 相关测试 58 项通过。当前仍缺用户提供或项目内已有的脱敏真实账户快照，因此 `evidence/batch-6-real-account/`、逐标的停牌解锁和真实 heartbeat 账户读取不得勾选；构造测试数据不作为真实验收替代。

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

- [x] 监控/替换 `scan_records` 输出，证明当前 v1 动作仍可能控制最终结果（`test_v2_production_chain_v1_scan_output_has_no_influence_on_final_actions` 钉死）。
- [x] 写有动作、健康无动作、数据阻断三条真实生产形态测试（`tests/test_v2_production_chain.py` 四条测试：v1 隔离 / 健康无动作 / 有动作 / 数据阻断不回退）。
- [x] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_v2_production_chain.py tests/test_heartbeat_automation.py tests/test_v2_minimal_pipeline.py`；**已通过（34 passed）**。

**最小实现：**

- [x] v1 scan 只保留诊断，heartbeat `final_actions` 只来自 v2 pipeline（`run_v2_decision` 为唯一决策源；v1 `scan_records` 仅选 probe 候选）。
- [x] 任一 v2 层失败不得回退使用 v1 可执行动作（`v2_decision_failed` → `decision_status=blocked` + 空动作）。
- [x] 所有阶段共享 run_id/report_id、输入摘要和来源引用（`run_id` 贯穿 signal_input → v2_decision → heartbeat）。

**绿灯和真实工件：**

- [x] 定向测试和全量门禁通过（定向 `tests/test_v2_production_chain.py` + `tests/test_heartbeat_automation.py` 34 passed；**全量 `pytest` 1543 passed**，2026-09-22）。
- [x] 对三个冻结交易日（2026-09-04 / 09-07 / 09-08）运行 heartbeat 决策链路（`run_heartbeat`，in-process runner，`--session close --refresh none`），三个均 `status=completed` / `decision_status=ready`；另补**数据阻断**日 2026-09-11（`status=failed` / `decision_status=unavailable` / `final_actions=[]`，不回退 v1）。
- [x] 保存 v2 report、heartbeat、signal input、账户快照（无真实账户，research_only）和 SHA 清单于 `evidence/batch-8-core-ready/`（见该目录 README.md 与 SHA256SUMS）。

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

- [x] 写 MACD/背离/布林/顶部结构无生产器、筹码伪造主力成本、跨来源/算法/复权比较、缺失筹码阻断 setup 和筹码改变硬动作的测试。
- [x] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_indicator_producers_integration.py tests/test_chip_distribution.py tests/test_phase3_indicators.py`。
- [x] 预期失败为真实 producer/context 缺失，而不是仅 DTO 字段缺失。

**最小实现：**

- [x] 所有指标记录算法、版本、参数、窗口、输入摘要、复权、日期、时间、状态和置信度。
- [x] 筹码贯通 source -> raw -> adapter/algorithm -> evidence/chip_context -> setup/risk -> action -> report。
- [x] 筹码峰只称算法估算密集区；只有价格结构、成交量、VWAP 同时确认时才解释潜在支撑/压力。
- [x] 可选指标缺失为 unknown，不单独生成硬动作。

**绿灯和真实工件：**

- [x] 定向测试全部通过。
- [x] 从持久化真实 raw 字节重放至少一个筹码样本和每类扩展指标样本，保存于 `evidence/batch-9-real-indicators/`。
- [x] 只改变筹码/单一软指标时，结构、required、veto、风险价位、预算和账户动作摘要保持不变。

**交付记录（2026-09-23 完成，提交 `9810f0d`）：**

- producer：`macd` / `bollinger` / `vwap`（已有，本批次接通）、`macd_divergence`（并入
  `momentum.py`）、`top_structure`、`chip_distribution`（data 层）、`chip_context`。
- 接入点：`panfeng/automation/signal_input.py::_extended_indicator_fields`，产出 28 个
  row 字段。消费侧 `v2_pipeline._RISK_INPUT_FIELDS` / `risk/overlay.py` /
  `portfolio/t1.py` 早就在读 `bearish_divergence`、`divergence_grade`、
  `high_volume_stalling` —— 本批次之前这三个字段**没有任何生产者**。
- 真实工件：`evidence/batch-9-real-indicators/`（002185.SZ、hithink/forward、
  120 个交易日），七类指标全部 `ok`，含 `manifest.json` 与 `SHA256SUMS`。
- 端到端验证（同日两次运行对比，`2026-09-23-close-20260923T074208000000Z` 接入前
  vs `...T100557000000Z` 接入后）：8 个标的的结构 stage/rule、触发价与失效价、
  classification 与 resolved_action_type **全部一致（0 差异）**；`pipeline_stage`、
  `research_only`、账户约束（cash 100000 / risk_budget 2000）、`execution_plan.executable`
  全部不变。唯一变化是 `002156.SZ` 的 `risk_overlay` 从 `none` 变为
  `divergence_warning` —— 风险层第一次读到了背离证据并给出降级建议，而动作保持
  `no_action`，正是"软指标不产生硬动作"的预期形态。
- 门禁：定向 166 passed；全量 **1644 passed**（基线 1604）；mypy（含测试文件）与
  ruff 干净。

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
