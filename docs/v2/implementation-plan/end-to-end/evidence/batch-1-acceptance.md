# 批次 1：唯一规范领域契约验收记录

## 范围和身份

- 分支：`codex/v2-implementation`
- 实施基线 HEAD：`1a73789abcf15fbdcca3ee2145e3ce5a8f775a42`
- 状态：本批变更尚未提交。
- 目标：消除动作、风险、候选时效和冲突分类的 DTO/字符串漂移。

## 已完成能力

- `panfeng.contracts.ActionPlan` 是唯一 `ActionPlan` 类定义；旧名 `ActionDirective` 只是同一类型的兼容别名。
- `risk.action_plan.build_action_plan()`、`BudgetRequest`、执行投影和 `DecisionBundle` 直接消费同一个规范 ActionPlan。
- 规范动作包含身份、候选/账户关联、枚举状态、结构、setup、风险、来源状态、价位、禁追、可卖/锁定数量、证据、原因码和 research-only 安全标志。
- 买入执行价位强制满足 `invalidation < entry_low <= entry_high < pressure`；禁追区内失败即拒绝；reduce/exit 不要求 entry band。
- open/add 扣现金并增加暴露；reduce/exit 增加现金并减少暴露；positive_t/inverse_t 在没有显式两腿时拒绝预算，不再默认当作买入。
- 新增独立 `CandidateClassification`、`ConflictClassification` 和 `RiskDecisionStatus`，规范账户分类可被冲突裁决识别。
- `RiskAssessment` 是序列化类型 `risk_overlay` 的规范对象，保存风险状态、风险类型、原因码、证据族/引用、来源闸门、生成时间、硬否决和覆盖前后动作。
- `SourceGate` 可以保存原因码、来源身份、最近成功时间、数据日期、复权方式和错误引用。
- ActionPlan 支持稳定 `to_dict()/from_dict()` 往返、SHA-256 摘要和 JSON Schema。
- 可执行 ActionPlan 必须有非空 ID；open/add 必须具备完整且顺序合法的入场、失效和压力价位，decision status 必须为 ready。
- 兼容参数缺少生成时间、事实时间、来源、数据日期或置信度时，`build_action_plan()` 明确加入 `action_plan_provenance_missing` 并禁止执行，不再用 1970 占位值冒充可执行来源。
- reduce/exit 预算在提供 live position 时校验标的一致性及实时可卖数量，拒绝过期计划数量覆盖 T+1 账本事实。
- `RiskAssessment` 拒绝 `downgrade + risk_veto` 等矛盾状态；automation 包保留原有与新增公共导出。

## 红绿证据

- 初始 `tests/test_v2_end_to_end_baseline.py`：4 个失败，原因是规范 ActionPlan 和完整构建字段缺失。
- 新增风险/来源/冲突/JSON 往返测试均在实现前出现对应失败。
- 转绿定向结果：契约、风险、动作、预算、执行、DecisionBundle 和最小链相关测试均通过。
- `rg -n '^class ActionPlan' panfeng` 只返回 `panfeng/contracts.py`；没有第二个 `class ActionDirective`。

## 明确未完成

- 正 T/反 T 两腿状态机将在批次 7 实现；当前只保证缺少执行腿时失败即拒绝。
- 完整 setup、账户批次消费和真实可执行动作尚未接入；本批不能据此宣称 `v2 Core Ready`。
- v1 JSON 仍作为兼容输出存在，但不能成为 v2 最终动作事实源。

## 独立复审

- 端到端计划复审：`APPROVED`。
- 批次 0-2 代码复审：P0/P1/P2 均为 0，结论 `APPROVE`。
- 本轮追加代码复审：修复 7 项契约、来源、缓存、预算和兼容问题后再次 `APPROVE`。
