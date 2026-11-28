# 批次 50 证据：机器学习遗留项收口（P3-1e，TODO:738–739）

- 日期：2026-10-22
- 数据时点：`daily_bars adjust='forward'` 22 只 × 2022-01-04 ~ 2026-10-22 = 13063 行，
  截断到 `--date 2026-10-16` 后进入特征/标签构建
- 工件：`ml-readiness-20261016.json`（research-only，`rows=[]`）
- 重放：固定 `--generated-at 2026-10-22T00:00:00+00:00` 两次生成逐字节一致
- 工件体积修正（收口时发现并修复）：`extreme_output_report` 原把全部
  437 万个裁剪后概率**逐值**写进工件（124MB），已改为只落摘要统计
  （`clipped_summary`：计数/触边数/极值/均值）——检查语义不变，工件其余
  分区逐字节不变。本目录提交的 `ml-readiness-20261016.json`（5.6KB）即按
  新口径瘦身后的同一运行；原 124MB 运行 SHA-256
  `7d9f30a809e558092b38c63554dfbdf660ac4833e50f0d59dcaed6c839b8a689`，
  瘦身后 SHA-256
  `6eae9f09fa205ea018029754f843442921ccd09d9b533fb03e85d9e415177a6a`。
  回归 `test_extreme_output_report_never_dumps_raw_values` 钉死工件不得
  再逐值落概率。
- 入口：`tools/run_ml_readiness.py --feature-mode rank`（真实 CLI，非测试夹具）

## ⚠️ 口径更正（2026-11-14 复核；上文历史读数一律不改）

本报告 §二/§三/§四 的实测数字（3 折 OOS AUC `0.5285 / 0.4927 / 0.5252`、
均值 `0.5155 < 0.52`、`failed_checks=["auc"]`、置换 `real_auc=0.5343`、
folds 2千~7千样本）描述的是 **22 只标的 × 13063 行的那一次运行**。

**但同一 commit（`196b065`）提交的 `ml-readiness-20261016.json` 不是同一次运行
的产出**：工件 folds 为百万级样本、`clipped_summary.count=4377317`，且
`top_quantile_lift=[0.0002, 0.0006, -0.0012]` 与 `panfeng/ml/validation.py`
`discrimination_gate` 注释所记「真实全市场跑」逐值一致。工件冻结读数：

| 字段 | 工件实际值 |
|---|---|
| `readiness.ready` / `failed_gates` | `true` / `[]` |
| `feature_mode` | `rank` |
| `discrimination.aucs` / `auc_mean` / `auc_min` | `[0.5646, 0.5545, 0.57]` / `0.563` / `0.52` |
| `permutation_verdict` | `ok` |
| `top_quantile_lift` / `lift_mean` | `[0.0002, 0.0006, -0.0012]` / `-0.000129` |
| `failed_checks` / `passed` / `verdict` | `["top_quantile_lift"]` / `false` / `insufficient_signal` |
| `model_status` | `enabled but insufficient signal: research-only` |
| folds `n_train` / `n_test` | 127万~419万 / 143万~150万 |

端点 `GET /api/v2/research/ml-readiness` 按 `(as_of_date, generated_at)` 取最新
工件（两份 `as_of` 都是 2026-10-16，取 `generated_at=2026-10-22` 的 batch-50 这份），
UI 一律以**工件**为准。因此：

- OOS AUC 门在这份工件里**是过的**（`0.563 ≥ 0.52`），置换对照也 `ok`；
- 未过的是 `discrimination_gate` 的**顶部分位 lift**（`lift_mean=-0.000129 ≤ 0`），
  `failed_checks=["top_quantile_lift"]`、`passed=false`、`verdict=insufficient_signal`；
- 结论「信号不足 → `model_status=enabled but insufficient signal: research-only`、
  `rows=[]`、不进决策链」**不变**；但「模型未过 OOS 门（0.5155<0.52）」是旧运行
  的表述，不能用来描述当前工件。
- 2026-11-14 起 `web/src/pages/ResearchPage.tsx` 的置顶声明改为由响应字段
  （`ready` / `failed_gates` / `discrimination.*`）驱动，不再硬编码；缺字段
  fail-closed 走 unknown，且过门也不自动宣称 eligible（由注册表生命周期决定）。

## 一、遗留项 1：波动率特征跨期漂移 —— **已解决（特征口径）**

### 问题

批次 41 主门 `feature_stability` fail-closed：`vol_20d` PSI=0.6131、
`atr_pct_20` PSI=0.6064 > 阈值 0.25。根因是 2022–2026 波动率 regime 切换整体
抬高/压低特征**水平**，属真实市场事实；但把 regime 变化当成特征缺陷，会让模型
永久不可用。

### 解法：逐日横截面排名

`rank_features_by_day()`（`panfeng/ml/features.py`）对**每个交易日、每个特征**在该日
截面上做平均名次排名，输出 `(0, 1]` 有界值。

- 只用当日及之前的数据，不引入未来信息（测试钉住：排名首名必须等于当日原值最大者）。
- 对整体水平漂移不变；不做全样本标准化（那才是前视）。
- **拒掉的备选**：相对基准 σ 的 z-score。真实复算 PSI≈0.68，比原始口径更差——
  波动率水平被除掉后，剩余幅度仍随 regime 缩放。

### 真实结果（同一数据、同一门限）

| 特征 | raw PSI | rank PSI | 阈值 | rank 判定 |
|---|---|---|---|---|
| `vol_20d` | 0.6064 | 0.1670 | 0.25 | ✅ |
| `atr_pct_20` | 0.6131 | 0.1675 | 0.25 | ✅ |
| `distance_ma5_pct` | 0.0985 | 0.1781 | 0.25 | ✅ |
| `distance_ma20_pct` | 0.1094 | 0.1675 | 0.25 | ✅ |
| `distance_ma60_pct` | 0.2281 | 0.1492 | 0.25 | ✅ |
| `ret_5d` | 0.1157 | 0.1618 | 0.25 | ✅ |
| `ret_20d` | 0.1488 | 0.1670 | 0.25 | ✅ |
| `volume_ratio_20` | 0.0152 | 0.1675 | 0.25 | ✅ |

主门 `ready=true`、`failed_gates=[]`；缺失率全部 ≤9.98%，无高缺失特征。
`--feature-mode raw` 复跑仍为 `ready=false`、卡 `feature_stability`——**原口径行为未被改写**，
两种口径是两个显式工件，不互相覆盖。

### 顺带修掉的毁灭性缺陷：readiness 只看全局常量

`_feature_stability` 原先回读 `FEATURE_NAMES` 全局常量，调用方注入的替代特征面
（如 `rank_*` 列）根本不会被评估——门会对着不存在的列算稳定性并"通过"。
现改为从面板实际数值列推导，排除 identity 列（`thscode`/`trade_date`/OHLCV/标签列），
测试 `test_readiness_gate_uses_effective_feature_names` 钉住。

## 二、遗留项 1b：启用后有信号吗？—— **没有，research-only**

四道启用门只证明"可以安全地试"，不证明有判别力。新增 **discrimination gate**
（`discrimination_gate`），启用后强制审查三项：OOS AUC、置换对照、顶部分位 lift。
任一不过 → `model_status="enabled but insufficient signal: research-only"` 且 `rows=[]`。

真实 OOS 结果（3 折 walk-forward，purge=5 + embargo=1）：

| 折 | 训练期 | 测试期 | n_train / n_test | OOS AUC |
|---|---|---|---|---|
| 1 | 2022-01-04 ~ 2023-03-08 | 2023-03-17 ~ 2024-05-29 | 2272 / 2315 | 0.5285 |
| 2 | 2022-01-04 ~ 2024-05-21 | 2024-05-30 ~ 2025-08-06 | 4587 / 2348 | 0.4927 |
| 3 | 2022-01-04 ~ 2025-07-29 | 2025-08-07 ~ 2026-10-21 | 6899 / 5971 | 0.5252 |

- **AUC 均值 0.5155 < 0.52** → 不达标（`failed_checks=["auc"]`）。
- 顶部五分位 forward-return lift：`[+0.0024, -0.0016, +0.0053]`。gate 口径是
  "有任一折为正即过"，因此此项**通过**；但数值极小且第二折为负，只能说明
  "没有稳定超额"，本身不构成有效证据。真正拒绝模型的是 OOS AUC 均值。
- 标签：12954 个样本，正例率 34.14%，对齐违规 0。

**结论**：rank 化解决了漂移门，但**没有制造出信号**。8 个价量特征上的线性基线
在真实 OOS 上接近随机。模型保持 research-only、不进决策链、不产出账户动作。

## 三、review 发现并修复的两个"门禁失明"缺陷

### 1. `NaN` 概率冒充有效 AUC（真实运行已中招）

首版真实工件中 fold 2/3 的 AUC 是 `NaN`：`_run_folds` 只对标签做 `dropna`，
测试集里的特征缺失行进入 `predict_proba` 产生 NaN；`_auc` 返回 NaN，而
`NaN < 0.52` 为 `False`，于是 **AUC 检查被静默放过**。

修复：训练与预测都吃「标签 + 全部特征」完整行；`_auc` 对非有限概率返回 `None`；
`discrimination_gate` 要求**每一折都有有限 AUC 且均值达阈值**，并把 `auc_mean` 写入工件。
测试 `test_auc_rejects_non_finite_probabilities`、
`test_discrimination_gate_requires_all_folds_and_mean_auc` 钉住。

### 2. 置换对照按 `p>=0.5` 算 accuracy，对不平衡标签失明

批次 41 的置换对照口径：真实标签 vs 确定性轮转置换标签，比 in-sample accuracy。
真实数据上正例率 34%，**全猜负类就有 65.86% accuracy**；且原实现先把标签逐日
去均值再套 0.5 阈值，去均值后标签是连续值、大部分为正，阈值彻底失去语义。
真实读数 `real_accuracy=0.1777` 低于全猜负类，旧对照 `suspect` 是"读错了"，不是"抓到了"。

修复为标准做法：对比 **in-sample rank AUC**，置换改为**逐日轮转**（每日样本数与类别
分布不变，只打断特征-标签对应）。修复后真实读数：

- `real_auc=0.5343`、`permuted_mean_auc=0.5198`、`margin=+0.0144` → `verdict=ok`
- 5 个置换 AUC：`[0.5185, 0.5235, 0.5281, 0.5157, 0.5134]`

也就是说：置换对照现在**通过**了，但 OOS AUC 仍不够——两条证据相互独立，结论
比批次 41 更精确：不是"模型记住了噪声"，而是"模型学到的那一点点东西不足以跨期成立"。

## 四、TODO:739 五类检查真实结果

- **未来函数**：`violations=[]`，标签列 `forward_return_5d` 在白名单内，未混入特征。
- **过拟合**：in-sample 0.7031 / OOS 0.6711，gap 0.032 < 容差 0.10 → 不 suspect。
  注意：这里的 in/OOS 是 accuracy 口径；在正例率 34% 下 accuracy 本身偏乐观，
  **不能单独作为"模型有效"的证据**，本次结论以 AUC/lift 为准。
- **特征漂移**：诊断层 `feature_drift_report` 用 0.10 阈值（比启用门 0.25 更严），
  因此 0.149~0.178 的 rank PSI 全部被标为 `drifted`。这是**诊断口径不同**，不是
  主门失败；主门 0.25 判定全部通过。报告显式披露，避免把两个阈值混为一谈。
- **风格变化**：基准 regime 不可用 → `{"unavailable": ...}`，不伪造分解结果。
- **极端输出**：clip 到 [0.01, 0.99]，`extreme_share=0.0`。

## 五、遗留项 2：特征面数据债 —— **明确不解决，不伪造**

真实库内证据（`data/panfeng.duckdb` 只读查询）：

- `chip_source_observations`：**0 行**（无筹码源观测）。
- `sector_snapshots`：1551 行，覆盖 **2026-08-25 ~ 2026-10-22**（约 2 个月），
  相对 2022 起的建模窗口是极短历史，无法提供合格 point-in-time 行业特征。
- `daily_bars adjust='forward'`：13063 行、22 只。

因此特征面仍为 8 个价量特征：`ret_5d`、`ret_20d`、三条均线距离、`vol_20d`、
`atr_pct_20`、`volume_ratio_20`。**无基本面、无行业、无筹码**，且不填补、
不猜测、不用未来快照回填历史。要转正必须先有长历史的真实数据源，这是数据债，
不是建模参数能解决的。

## 六、遗留项 3：真实 OOS / paper 跟踪 —— **时间门控，未解决**

本批次只做到"研究工件 + 逐次重放"；paper 轮次要等模型**真正启用**后按交易日累积。
当前 `rows=[]`、registry `ml_probability_rank` 仍为 candidate 且永不 eligible，
因此没有可跟踪的实盘候选输出。此项不由代码完成度决定。

## 七、约束与回归

- 不引入 sklearn / scipy / torch；模型为自实现 L2 逻辑回归，标准化参数只取训练折。
- 无随机源：置换用确定性轮转，工件可逐字节重放。
- `constraint_boundaries`：结构失效 / 预算 / 持仓 / 执行全部 `downstream`；
  工件仅含 probability / rank / risk_estimate，`rows=[]`。
- 回归：`tests/test_ml_readiness.py` **28 项全绿**（原 13 → 新增 15）；
  `mypy panfeng/ml tools/run_ml_readiness.py` 无问题；`ruff check` 全过。
- 全量 pytest 现状：14 个 dashboard 测试因环境缺 `fastapi`/`pydantic`/`uvicorn`
  在**收集阶段**失败，与本次改动无关（stash 掉本批改动后同样 14 个错误）；
  其余可收集用例 3237 passed，16 failed / 7 errors 亦为既有基线失败
  （`chip_source_persistence`、`operations_metrics`、`p2_4_frozen_sample`、
  `p2_5_research`、`research_observation`、`dashboard_service`），已用 stash 对照确认。

## 八、遗留（更新后）

1. ~~波动率特征跨期漂移~~ → **已解决**（逐日 rank，主门通过）。
2. ~~置换对照对不平衡标签失明~~ → **已解决**（AUC + 逐日轮转）。
3. ~~`NaN` AUC 被门禁放过~~ → **已解决**（有限性检查 + 全折均值）。
4. 信号不足：OOS AUC 均值 0.5155 < 0.52，模型 research-only —— **真实结论，不修**；
   要提升需要更强特征（依赖第 5 项数据债）或非线性模型（本批明确不引入依赖）。
   ⚠️ 数字口径见开头「口径更正」：当前端点读取的冻结工件未过项是
   `top_quantile_lift`（AUC 门已过），结论「信号不足 → research-only」不变。
5. 特征面只有 8 个价量特征，无基本面/行业/筹码 —— **数据债，未解决**。
6. 真实 OOS/paper 跟踪 —— **时间门控，未解决**。
