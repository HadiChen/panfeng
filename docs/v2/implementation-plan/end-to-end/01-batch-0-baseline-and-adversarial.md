# 批次 0：基线和对抗测试实施计划

> **供执行代理使用：** 必须先使用 `superpowers:test-driven-development`。本批只锁定行为和证据，不把尚未实现的能力伪装为完成。

**目标：** 用可重复测试和冻结工件记录现有 v2 的真实能力、错误行为及生产链缺口。

**架构：** 模块级基线继续使用现有测试；新增黑盒对抗测试直接表达业务不变量。尚需批次 1 或批次 2 才能通过的测试先保存为明确红灯证据，并在对应批次转绿。

**技术栈：** pytest、临时目录、现有 dataclass/ledger/budget/report 模块、真实持久化日报只读检查。

---

### 任务 0.1：记录仓库和测试基线

**文件：**

- 新建：`docs/v2/implementation-plan/end-to-end/evidence/batch-0-baseline.md`
- 不修改：`docs/v2/implementation-plan/evidence/**`

- [x] 记录分支、HEAD、`git status --short`、Python/Conda 环境。
- [x] 运行契约、setup、风险、预算、账本、heartbeat 和 DecisionBundle 现有测试。
- [x] 检查最新 `data/reports/daily` 工件的 schema、决策状态和来源日期。
- [x] 明确说明“现有测试通过”不等于 heartbeat 已接入 v2。

### 任务 0.2：增加统一契约对抗测试

**文件：**

- 新建：`tests/test_v2_end_to_end_baseline.py`
- 测试：`panfeng/contracts.py`
- 测试：`panfeng/risk/action_plan.py`
- 测试：`panfeng/portfolio/budget.py`
- 测试：`panfeng/reports/decision_bundle.py`

- [x] 先写测试，要求风险、预算和报告消费同一个规范 `ActionPlan` 对象。
- [x] 先写测试，要求买入价位满足 `invalidation < entry_low <= entry_high < pressure`。
- [x] 先写测试，要求 `no_chase=true` 且价格进入禁追区时不可执行。
- [x] 先写测试，要求 `reduce`/`exit` 不依赖 `entry_band`，且不得扣现金或增加暴露。
- [x] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_v2_end_to_end_baseline.py`；预期初始失败包含 `canonical ActionPlan is missing`、构建器不接受规范字段、价位/禁追断言失败或预算方向错误。失败摘要记录到 `evidence/batch-0-baseline.md`。

### 任务 0.3：增加最小纵向链黑盒测试

**文件：**

- 新建：`tests/test_v2_minimal_pipeline.py`
- 后续新建：`panfeng/automation/v2_pipeline.py`

- [x] 定义期望入口 `run_minimal_v2_pipeline()`。
- [x] blocked 输入必须持久化 `schema_version=2`、`no_action`、`executable=false`，并停止在正确阶段。
- [x] 完整输入但无候选必须发布健康 `no_action`，不得与 blocked 混淆。
- [x] partial/blocked 工件若包含 executable 动作，写盘前必须拒绝。
- [x] 相同输入和标识重复运行逐字幂等，不同内容不得覆盖。
- [x] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_v2_minimal_pipeline.py`；预期初始失败为 `minimal v2 pipeline entrypoint is missing`，不得表现为测试收集失败、拼写错误或夹具错误。失败摘要记录到 `evidence/batch-0-baseline.md`。

### 任务 0.4：批次 0 验收

- [x] 现有模块基线测试保持通过。
- [x] 新增红灯测试逐项对应 `TODO.md` 的契约和生产链缺口。
- [x] 红灯由测试体内的明确业务断言产生，不得中断 pytest 收集；批次 0 的已确认红灯不加入本批全量绿灯门禁，在批次 1、2 转绿后再纳入全量 pytest。
- [x] 基线文档记录下一批必须转绿的测试清单。
