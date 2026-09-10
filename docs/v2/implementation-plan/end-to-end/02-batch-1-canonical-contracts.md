# 批次 1：唯一规范领域契约实施计划

> **供执行代理使用：** 必须使用 `superpowers:test-driven-development`，逐个让批次 0 的契约红灯转绿。

**目标：** 消除 `ActionDirective`、风险 `ActionPlan`、自由字符串 `RiskResult` 和预算请求之间的契约漂移，让所有 v2 下游模块直接消费同一强类型对象。

**架构：** `panfeng/contracts.py` 是唯一规范契约入口；领域模块可以返回领域结果，但不得重新定义同名动作、风险和状态 DTO。旧调用通过显式兼容构造器迁移，持久化 JSON 保持版本化、可验证。

**技术栈：** Python frozen dataclass、StrEnum、MappingProxyType、稳定 JSON、pytest、mypy。

---

### 任务 1.1：扩充唯一规范枚举和对象

**文件：**

- 修改：`panfeng/contracts.py`
- 修改：`tests/test_contracts.py`
- 修改：`tests/test_v2_end_to_end_baseline.py`

- [x] 将风险状态枚举与规范 `RiskOverlay` 对象分离，禁止同名枚举/DTO 混淆。
- [x] 建立唯一 `ActionPlan`，包含标识、动作、分类、状态、结构、setup、风险、来源闸门、价位、仓位前提、T+1 数量、原因码、证据、日期、置信度和可执行标志。
- [x] 将 `BudgetRequest` 的动作方向影响显式化，区分现金流入、现金流出和暴露增减。
- [x] 对 blocked、risk veto、来源不可用、互斥动作、非法价位和不可执行 no_action 失败即拒绝。
- [x] 为对象增加不可变、JSON 往返、稳定摘要和非法组合测试。

规范类型表：

| 类型 | 规范内容 | 兼容规则 |
| --- | --- | --- |
| `CandidateClassification` | `today_actionable`、`tomorrow_confirm`、`watch_only`、`reject` | 只描述候选时效，不得传入账户动作分类 |
| `Classification` | `starter_only`、`confirmed_entry`、`hold_manage`、`temporary_exit_watch`、`reject`、`watch_only` | 只描述账户动作角色 |
| `RiskDecisionStatus` | `none`、`downgrade`、`veto` | 与风险类型分离 |
| `RiskOverlay` | 风险类型枚举：`none`、`acceleration_risk`、`divergence_warning`、`distribution_warning`、`risk_veto`、`unknown` | 旧字符串 `downgrade` 不能写入风险类型字段 |
| `RiskAssessment` | 序列化对象类型为 `risk_overlay`；包含状态、风险类型、原因码、证据族/引用、生成时间、来源闸门、硬否决、覆盖前动作和覆盖后动作 | 这是文档所称的规范 RiskOverlay 对象；旧 `RiskResult` 只能单向适配为它，不得并列持久化 |
| `SourceGate` | `gate_id`、`status`、`reason_codes`、`evidence_refs`、`source_identity`、`last_success_at`、`data_date`、`adjustment_mode`、`error_refs` | 旧简化构造仅允许兼容读取，生产写入必须完整 |
| `ActionPlan` | `action_plan_id`、候选/账户关联、动作、账户分类、决策状态、结构、setup、风险、来源状态、价位、仓位前提、可卖/锁定数量、原因码、证据、日期、时间、置信度、可执行和安全标志 | `ActionDirective` 只能作为该类型的弃用别名，不得形成第二个类 |

### 任务 1.2：迁移风险与动作计划

**文件：**

- 修改：`panfeng/risk/action_plan.py`
- 修改：`panfeng/reports/action_plan.py`
- 修改：`panfeng/risk/overlay.py`
- 修改：`panfeng/risk/conflicts.py`
- 修改：相关测试

- [x] `build_action_plan()` 返回规范 `ActionPlan`，不再定义第二个 DTO。
- [x] 风险覆盖返回规范风险对象或能无损构造规范风险对象的强类型结果。
- [x] 保留旧参数兼容入口，但所有值在边界处转为规范枚举。
- [x] 买入校验完整价格顺序；卖出不要求买入区间。

### 任务 1.3：迁移预算和执行消费者

**文件：**

- 修改：`panfeng/portfolio/budget.py`
- 修改：`panfeng/reports/execution_plan.py`
- 修改：`panfeng/reports/decision_bundle.py`
- 修改：相关测试

- [x] `BudgetRequest` 直接持有规范 `ActionPlan`。
- [x] `open/add` 才扣现金和增加暴露；`reduce/exit/positive_t/inverse_t` 按执行腿方向计算。
- [x] DecisionBundle 的动作分区由规范对象序列化，不接受冲突的自由 Mapping。
- [x] `hold_manage`、`starter_only`、`watch_only` 在风险、预算、执行和报告中保持同一枚举身份。

动作预算矩阵：

| 动作 | 本批允许的预算语义 | 现金变化 | 暴露变化 |
| --- | --- | --- | --- |
| `open`、`add` | 买入腿 | 负 | 正 |
| `reduce`、`exit` | 卖出腿，受可卖数量限制，不要求入场区间 | 正 | 负 |
| `hold`、`no_action`、`temporary_exit_watch` | 无执行腿 | 0 | 0，预算请求拒绝 |
| `positive_t`、`inverse_t` | 必须显式提供两条执行腿 | 未提供腿时为 0 并失败即拒绝 | 未提供腿时为 0 并失败即拒绝 |

本批不实现正 T/反 T 状态机，只保证它们不会被默认当作买入；完整两腿语义由批次 7 完成。

### 任务 1.4：批次 1 验收

- [x] 批次 0 的统一契约、价位、禁追和买卖预算测试全部转绿。
- [x] `rg` 证明生产代码只剩一个 `ActionPlan` 类定义。
- [x] 变更文件 mypy 和 Ruff 通过。
- [x] 现有 v1 报告和回测合同测试保持通过。
- [x] 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_contracts.py tests/test_action_plan.py tests/test_risk_overlay.py tests/test_portfolio_budget.py tests/test_execution_plan.py tests/test_decision_bundle.py tests/test_v2_end_to_end_baseline.py`。
- [x] 运行 `mypy` 和 Ruff 检查所有本批修改的生产文件。
