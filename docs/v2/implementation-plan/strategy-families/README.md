# 策略族扩展实施计划目录

本目录是 `docs/v2/strategy-family-catalog.md` 中第二、三、五策略族（横截面因子、行业轮动、事件/日内）的独立实施计划。三族互相独立：每族都是「数据摄取 → 策略模块 → 回测」自包含栈，可分别实施、分别验收、分别合并。

## 触发背景

- 2026-10-22 业务评估（`docs/business-review/2026-10-22-business-evaluation-and-verification-standard.md` P2-1）确认：当前系统数据宽度不足（截面因子样本 21 只、行业指数 13 个、无 ETF/竞价数据），三族均无实施前提。
- 用户决策：不再冻结，按 **因子族 → 轮动族 → 事件日内族** 顺序实施（按工作量从小到大排序）。
- 分支：`codex/strategy-family-expansion`，自 `main@c6d8fb4` 切出。

## 文件

- [因子族实施计划](factor-family-plan.md)：全市场日线 + 财务因子摄取，横截面排名策略，组合权重转换器。
- [轮动族实施计划](rotation-family-plan.md)：行业指数（13 → 320）+ ETF 数据与可交易性，行业相对强弱排序，「强行业 → 行业内个股」下钻（复用趋势族）。
- [事件日内族实施计划](event-intraday-family-plan.md)：竞价快照/分钟线/涨停队列数据前提确认（含历史可回补性调研），事件检测策略族，分钟级回测器。
- [因子截面与事件日内更新方案](factor-and-event-update-plan.md)：2026-12-31 实测数据水位、脚本分工、手动与定时更新步骤及事件日内两阶段打通路线。

## 共享接缝（多族共存时才触碰）

以下两处目前只有趋势族在使用，**单族开发期间一律不修改**；当第二族进入「接进生产链」阶段时才需要扩展，且扩展必须单独提交并说明裁决规则变更：

1. 跨族冲突裁决：`panfeng/strategies/conflict_resolution.py`（原则见 `docs/v2/signal-conflict-and-divergence.md`）。
2. 组合层族间权重分配：总仓位在各族之间的切分属于「拍结构权重」决策，需回到业务评估文档走知情决策登记。

## 三族通用约束

1. **research-only 边界不变**：任何族产出的 `executable=true` 只代表研究系统内部门槛，系统永远不连接券商、不创建订单、不自动交易。
2. **fail-closed 不变**：`unknown`、`stale`、`single_source`、`diverged`、`conflict` 证据状态不得转换为看多/看空分数。
3. **不破坏现有契约**：未完成契约迁移前，不改写趋势族的 `classification`、`action_strength` 和回测结果合同；趋势族测试必须保持全绿。
4. **代码落位**：按职责进现有 `panfeng/data/`、`panfeng/strategies/`、`panfeng/backtesting/`、`panfeng/symbols.py` 等，不开新根目录；测试放 `tests/`。
5. **数据口径**：新摄取沿用 hithink 主源 + 双源校验惯例；DuckDB 新表必须先定义 schema 与 `source`/`adjust` 维度，再灌历史数据。
6. **时间门诚实**：历史数据补不了的族（事件日内族的竞价快照大概率如此）不得伪造回测能力，只能声明「自摄取日起积累样本」。

## 显式风险声明（三族共用）

- **首笔真实交易前，本系统全部能力均为观察层**：三族产出的任何信号、排名、回测收益都不构成已验证的交易能力。止损基线回放（`evidence/stop-baseline-replay-2026-10-22/`）只是日线级假设验证，分钟级确认回放仍未做。
- **族间资源竞争**：全市场每日增量摄取（约 5000 只）会显著拉长每日数据刷新时间，实施因子族时必须测量并披露对现有每日链路的影响。
- **顺序承诺**：因子族未验收合并前，不开始轮动族实施；轮动族未验收合并前，不开始事件日内族实施。文档先行允许（本目录三份计划已一次落齐），代码串行。

## 状态跟踪

| 族 | 计划文档 | 状态 | 验收证据 |
|---|---|---|---|
| 因子族 | factor-family-plan.md | 已实施（观察层，2026-10-23 验收） | `evidence/factor-family/`（2 年分层回测 + 耗时影响）；回归 `tests/test_factor_*.py` 67 项；全量回归零新增失败 |
| 轮动族 | rotation-family-plan.md | 实施中（观察层）：Task 0/1/3/4/6/7 已落并真实运行；Task 2 ETF 数据门未过；Task 5 非空候选待集成 | `evidence/rotation-family/` |
| 事件日内族 | event-intraday-family-plan.md | Task 0 硬门已判定（降级「前向样本积累」）；Task 1-6 按降级口径重划，未启动（含 ≥20 交易日时间门） | `evidence/event-family/data-feasibility/` |
