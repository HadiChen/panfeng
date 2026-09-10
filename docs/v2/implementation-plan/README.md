# Panfeng v2 实施计划目录

本目录是 `docs/v2` 业务与产品技术规格对应的独立实施计划，不表示 v2 已经实现。计划按“先冻结事实和契约，再扩展策略，最后接到账户和验证”的顺序组织，实施时必须保留 v1 的 research-only、离线优先、无券商和 fail-closed 边界。

## 文件

- [v2 总体实施计划](00-v2-implementation-plan.md)：唯一的实施主计划，包含当前状态、架构映射、任务分解、精确文件边界、测试命令、验收标准、风险和不做事项。
- [v2 端到端实施批次](end-to-end/README.md)：按照真实生产依赖重新编排的批次索引；先锁定基线与对抗场景，再统一契约，随后建立失败即拒绝的最小 v2 纵向生产链。

## 规格来源

主计划逐条吸收以下 18 份规格文档：

- `docs/v2/README.md`
- `docs/v2/00-business-architecture.md`
- `docs/v2/business-decision-framework.md`
- `docs/v2/execution-and-trading-plan.md`
- `docs/v2/macro-research-foundation.md`
- `docs/v2/strategy-family-catalog.md`
- `docs/v2/signal-conflict-and-divergence.md`
- `docs/v2/slope-regime-classifier.md`
- `docs/v2/portfolio-and-capital-allocation.md`
- `docs/v2/position-management-and-monitoring.md`
- `docs/v2/validation-and-learning.md`
- `docs/v2/product-technical/README.md`
- `docs/v2/product-technical/00-product-technical-blueprint.md`
- `docs/v2/product-technical/01-system-architecture.md`
- `docs/v2/product-technical/02-domain-model-and-data-contracts.md`
- `docs/v2/product-technical/03-decision-engine-and-strategy-runtime.md`
- `docs/v2/product-technical/04-portfolio-execution-and-monitoring.md`
- `docs/v2/product-technical/05-validation-operations-and-roadmap.md`

## 关键决策

1. v2 的 canonical pipeline 是：研究上下文 -> 市场/板块上下文 -> 个股结构阶段 -> setup 候选 -> 风险覆盖 -> 组合/持仓账户动作 -> 执行计划 -> 复盘与策略生命周期。四层决策树和七层业务链都是这个 pipeline 的视图，不再各自维护一套状态机。
2. v2 是产品能力版本，不是新的运行时代码根目录。代码按职责进入现有 `panfeng/data/`、`panfeng/indicators/`、`panfeng/regime/`、`panfeng/strategies/`、`panfeng/risk/`、`panfeng/reports/` 和 `panfeng/dashboard/`，测试继续放在 `tests/`；未完成契约迁移前，不直接改写 v1 的 `classification`、`action_strength` 和回测结果合同。
3. `unknown`、`stale`、`single_source`、`diverged`、`conflict` 是证据状态，不得转换成看多/看空分数。分时 `diverged`、硬失效和账户 T+1 违规必须 fail-closed。
4. 任何 `executable=true` 只代表满足研究系统内部的执行计划门槛，不代表已下单；系统永远不连接券商、不创建订单、不自动交易。

## 使用顺序

实现者按主计划的 Task 0 至 Task 8 顺序执行。每个 Task 只有在其“进入下一阶段门槛”通过后才能开始；阶段内部遵循“先写失败测试 -> 运行确认失败 -> 最小实现 -> 定向测试 -> 全量回归”的 TDD 顺序。实现计划引用的 `@superpowers:subagent-driven-development` 或 `@superpowers:executing-plans` 只适用于真正执行计划时。

## 当前基线

- 基线提交：`aef6960`（如实现前分支已前进，以实际提交为准）。
- 工作树中已有用户对 `docs/v2/product-technical/00-product-technical-blueprint.md` 的未提交修改；实施者不得覆盖、回退或纳入 v2 计划提交。
- v1 当前测试和类型检查是历史底座，不等价于 v2 完成；整树 mypy 的历史遗留问题必须单独记录，不能作为放宽 v2 契约的理由。
