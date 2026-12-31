# ML 观察模式：研究探针与风控过滤器样本账本

> 状态：已落地（2026-12-31）。适用前提：既有判别力门未通过（`top_quantile_lift` 均值 −0.00085）、
> `ml_probability_rank` 仍为 research-only。相关文档：[批次 41 机器学习](implementation-plan/end-to-end/15-batch-41-machine-learning.md)、
> [策略族目录·机器学习策略](strategy-family-catalog.md)。

## 一、定位（先读这段，避免歧义）

- 机器学习在本项目**不是收益引擎**。现有 8 个日线价量特征（rank 化后实质约 3 个独立
  维度）在 2022–2026 样本上没有可扣费的正超额：三折 OOS 头部 20% 的 lift 均值 −0.00085，
  `top_quantile_lift` 门未过（AUC 0.5628 过了门槛但不代表能赚钱）；同一信息集在信号层
  也已证伪（裸信号期望≈0，放量 1.2x 过滤、板块右侧过滤均负贡献）。模型容量与调参不是
  瓶颈——**信息集与 0.28% 往返成本才是**。
- ML 在现行系统中的角色只有一个：**研究探针 + 风控过滤器的样本收集（观察模式）**。
  它没有、也不会有决策权：
  - 不进入 `v2_decision` / `v2_pipeline` 的输入或输出；
  - 不改变结构门、风险帽、预算与执行口径；
  - 合同测试 `tests/test_ml_observation.py::test_decision_chain_never_imports_ml_or_references_shadow_ledger`
    钉死决策链模块不 import `panfeng.ml`、不引用 `ml_shadow_ledger`。
- 它的价值只可能有两种实现方式，且都要靠时间积累验证：
  1. **观察**：被拦下的候选与放行的候选，在前向收益上是否确实分化（若没有分化，风控
     过滤器无从谈起）；
  2. **样本账本**：为将来可能的元标签（meta-label）风控过滤器攒「候选 → 结果」的带
     标签样本。

## 二、运行机制（不新增定时任务）

- 每个 close 交易日，`panfeng/automation/heartbeat.py::run_heartbeat` 在 v2 决策完成之后
  调用 `panfeng/ml/observation.py::record_ml_observation`：同进程、辅助层、失败只记
  `ml_observation_failed` 降级，不影响决策状态与 `final_actions`（与
  `research_observation` / `minute_bars_ingest` 同一口径）。
- **不新增 WorkBuddy automation / launchd / cron**：随现有 close 轮（17:30）顺带执行。
- 每个 close 轮写入 `ml_shadow_ledger`（DuckDB，迁移 `026_ml_shadow_ledger.sql`）：
  - 当日 v2 决策 `strategy_candidates` 的全部候选（`candidate_id`、`symbol`、
    `strategy_id`、`setup_type`、`classification`、`action_type`、`executable`、
    `blocked_reason_codes`、`market_regime`）；
  - 冻结观察模型给该标的的当日打分（`model_probability`、`model_rank`、
    `model_percentile`、`model_risk`）；`model_rank` 为当日全市场横截面名次；
  - 同日摘要工件 `run_dir/ml-observation.json`，登记在 `heartbeat.json` 的 `steps`
    （`layer = ml_observation`）与 `artifacts.ml_observation`。
- 前向收益回填：每次 close 轮读取账本中尚未完全兑现的行，按**同标的后续 K 线根数**
  回填 `forward_return_1d/3d/5d/10d`（口径同 `features.make_labels`：close-to-close
  原始收益，**非净收益、不扣成本**）；已填值 `COALESCE` 永不覆盖。
- fail-closed：缺日线、特征不全或当日横截面不足 `MIN_CROSS_SECTION = 200` 时，打分行
  写 NULL，不猜、不补；`model_*` 为 NULL 的候选行仍保留元数据与收益回填。

## 三、冻结模型快照

`panfeng/ml/shadow_model.json`（随仓库版本化，`model_version` = 文件内容 sha256 前 16 位，
当前 `f62bd65bfe523f3a`）：`artifact_type = ml_shadow_model`、`feature_mode = rank`、
8 个特征、L2 logistic（不引 sklearn）、`trained_through = 2026-12-23`（标签 realized
≤ 2026-12-30）、训练行 5,684,689、正例率 0.263。换模型 = 换快照文件（版本随内容哈希
变化），账本旧行保留原版本号。

当前权重以 `atr_pct_20`（+0.226）独大，本质是**高波动/高 β 排序器**——这正是观察期
要盯的东西，不要把它当「选股能力」。

## 四、评测口径与晋升门槛（何时才谈「转拦截」）

在观察账本上同时满足以下条件，才重新评估是否值得训练元标签过滤器、以及是否进入影子
拦截（只记「若拦截会怎样」，仍不改动作）：

1. **样本量**：候选行 ≥ 200 条且覆盖 ≥ 60 个交易日（含被拦、可执行两类）；
2. **分化**：按日聚合后，被拦组与可执行组 T+5 净收益差异方向一致、统计上站得住
   （扣成本后仍成立）；
3. **跨 regime**：至少覆盖 2 个市场 regime；
4. **可审计**：能逐条解释拦截依据、能回滚；模型漂移与重训流程就位。

不满足 → 继续观察，不调参、不训练、不拦截。

## 五、明确不做

- 不把 ML 分数接进 `v2_decision` 的排序、仓位、预算或执行；不新增调度任务；不为此改
  `configs/automation.yaml` / `watchlist.yaml`。
- 在本套日线价量信息集内不继续追「更高的 AUC / 收益」；要提升只能换信息集（竞价快照、
  事件驱动、资金面，另立项目）或换角色（风控过滤器）。
- 本仓库只做研究，不连券商、不下单、不读客户端本地库。

## 六、界面（策略族研究 → ML 观察期）

研究页的 ML 页签已改为「ML 观察期」，口径与本节定位一致：

- 置顶声明固定为「ML 观察期 · 不参与任何决策」，说明模型每 close 轮给策略候选打分写入
  影子账本、v2 决策链不读取账本；判别力审查结论（AUC、头部分位提升、判定）作为研究
  事实陈列，不再渲染成红色报错。
- 「观察期进度」区读 `GET /api/v2/research/ml-observation`（只读聚合
  `ml_shadow_ledger`，缺库/缺表/空账本按空态返回，不推断）：候选样本 / 覆盖交易日 /
  覆盖市场状态相对晋升门槛的进度、已打分、待回填、可执行/被拦、观察区间、模型版本；
  并显式标注「达门槛不自动转拦截：需重新评估通过后才可能进入影子拦截」。
- 观察期进度接口返回 `mode = observation`、`participates_in_decisions = false`，
  门槛常量与本节 §四一致（200 候选 / 60 交易日 / 2 个 regime）。

## 七、代码清单

| 动作 | 路径 |
|---|---|
| Create | `panfeng/storage/migrations/026_ml_shadow_ledger.sql` |
| Edit | `panfeng/storage/duckdb_store.py`（迁移注册 + `record_ml_shadow_rows` / `read_pending_ml_shadow_rows` / `update_ml_shadow_outcomes` / `read_ml_shadow_rows`） |
| Create | `panfeng/ml/observation.py`（冻结快照加载、横截面打分、候选落账、收益回填） |
| Create | `panfeng/ml/shadow_model.json`（冻结观察模型快照） |
| Create | `tools/build_ml_observation.py`（人工重放/核账 CLI） |
| Edit | `panfeng/automation/heartbeat.py`（close 轮 v2 决策之后执行观察层，非致命） |
| Create | `tests/test_ml_observation.py`（迁移/打分/回填/接入/合同，共 14 例） |
| Edit | `panfeng/dashboard/research_schemas.py` / `research_api.py` / `api.py`（只读观察期聚合端点） |
| Edit | `web/src/pages/ResearchPage.tsx` / `api/*` / `display/labels.ts`（ML 观察期页签 + 进度区） |

## 八、账本怎么读（给复盘与后续研究）

- 表：`ml_shadow_ledger`，主键 `(trade_date, candidate_id)`；按 `model_version` 过滤模型版本。
- 最直接的观察问题（够样本后跑）：
  - `executable = false` 且 `blocked_reason_codes` 含 `condition_failed:market_tailwind`
    （或 `veto:*` / `budget_*`）的候选，T+5 前向收益是否显著差于 `executable = true` 的？
  - 按 `model_percentile` / `model_rank` 分组，前 20% 与后 20% 的 T+5 收益差是否稳定为正？
  - 按 `market_regime` 分层后结论是否仍成立？
- 人工重放/补写某日（只写账本，不产生动作）：

```bash
python tools/build_ml_observation.py --date 2026-12-30 \
  --report data/reports/v2/<run_id>/report.json --db data/panfeng.duckdb \
  --output-json /tmp/ml-observation.json
```
