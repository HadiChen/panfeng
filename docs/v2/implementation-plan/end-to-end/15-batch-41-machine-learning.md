# 批次 41：机器学习策略族（P3-1e，TODO:738–739）

> 开工日期：2026-10-18。纪律红线（TODO:738）：**只在稳定特征、清晰标签、严格时间切分
> 和足够样本后启用**；TODO:739：检查未来函数、过拟合、特征漂移、风格变化和极端输出，
> **不能绕过结构失效、预算、持仓和执行约束**。

## 一、现状与数据现实（10-18 盘点）

- **无 ML 代码、无 sklearn/scipy/torch 依赖**（conda 环境，requirements 只有
  akshare/duckdb/backtrader/pandas 等）。与批次 37「自实现 spearman 不引 scipy」同款
  克制：本批**不引入新依赖**，模型与统计量全部自实现、可审计。
- **样本**：`daily_bars adjust='forward'` 21 只 × 2022-01-04 ~ 2026-10-16 = 12770 行。
- **持久化指标面板不可用**：`indicator_snapshots` 仅 56 行（8 只 × 10-08~10-16），
  覆盖太薄 → 特征必须从冻结日线**现算**（point-in-time，`shift` 保证无前视）。
- 现有策略族（37/38/39/40）全部是 research-only 观察层；ML 族同层，永不直接进决策链。

## 二、实现要点

### 1. `panfeng/ml/features.py`

从冻结日线现算稳定特征面板（全部 `shift` 对齐，只用 t 及之前信息）：
`ret_5d`/`ret_20d`、`ma5`/`ma20`/`ma60` 距离、`vol_20d`、`atr_pct_20`、
`volume_ratio_20`、`distance_ma20_pct`。标签 = **未来 5 日收益 > +3%**（`forward_return_5d`
只在训练时从 t+5 计算，且必须落在同一标的同一时间轴内；purge 处理重叠窗口）。

### 2. `panfeng/ml/readiness.py`（TODO:738 启用门槛，fail-closed）

`evaluate_ml_readiness(panel, *, min_samples, min_positives)` → 四项门槛：

- **特征稳定性**：按时间切片的 PSI（自实现）+ 缺失率；不稳定特征点名。
- **标签清晰度**：正例率区间、标签时间对齐（as_of + horizon ≤ 标签实现日）、
  无全正/全负折。
- **时间切分**：walk-forward 折 + **purge（标签 horizon 重叠窗口剔除）**
  + **embargo（折间隔离带）**，切分边界显式落工件。
- **样本量**：每折有效样本 ≥ 阈值、正例 ≥ 阈值。
- 任一不达标 → `ready=false` + 未达标项清单，**不启用模型**（保持 candidate）。

### 3. `panfeng/ml/baseline.py`（不引依赖的可审计基线）

无 sklearn：自实现 **L2 逻辑回归（梯度下降）**，标准化参数**只从训练折计算**
（全样本标准化 = 前视，禁止）。输出：概率（裁剪到 [0.01, 0.99]）、横截面排名、
风险估计（|z| 偏离度 / 特征缺失数代理的不确定性）。

### 4. `panfeng/ml/validation.py`（TODO:739 四类检查）

- **未来函数**：训练样本必须满足 as_of + horizon ≤ 标签实现日；特征面禁止
  `future_*`/`forward_*` 列（注入即拒，测试钉死）。
- **过拟合**：in-sample vs OOS 指标 gap（阈值）+ **标签置换对照**（置换后性能不得
  持平，否则说明在记噪声）。
- **特征漂移**：按时间切片 PSI，超阈值点名特征。
- **风格变化**：按 `market_regime`（trend/range/weak）分解性能。
- **极端输出**：概率裁剪 + 极端概率占比披露。
- **约束不绕过**：输出只含 probability/rank/risk_estimate；工件含
  `constraint_boundaries`（结构失效/预算/持仓/执行全部 downstream）；
  observation-only 守卫，动作字段注入即拒。

### 5. 注册与入口

- registry：`ml_probability_rank`（family=`machine_learning`，candidate 永不 eligible，
  research_only OutputContract）。
- 工具入口 `tools/run_ml_readiness.py`（`--db`，真实日线跑门槛 + 验证，落 evidence）。

## 三、文件清单

| 动作 | 文件 |
|---|---|
| Create | `panfeng/ml/__init__.py`、`features.py`、`readiness.py`、`baseline.py`、`validation.py` |
| Edit | `panfeng/strategies/definitions.py`（registry candidate 定义） |
| Create | `tools/run_ml_readiness.py` |
| Create | `tests/test_ml_readiness.py`（红灯先行） |
| Evidence | `docs/v2/implementation-plan/evidence/batch-41-ml-2026-10-18/` |

## 四、验收门

- [x] 特征面板 point-in-time：`shift` 对齐，无 `future_*`/`forward_*` 特征列（注入即拒）
- [x] 启用门槛四项（稳定性/标签/切分 purge+embargo/样本量），任一不达标 → ready=false 不启用
- [x] 未来函数检查：训练样本时间对齐违规被点名；标签置换对照生效
- [x] 过拟合 gap、特征漂移 PSI、风格分解、极端概率裁剪均有真实输出
- [x] 不绕过约束：工件只含 probability/rank/risk_estimate + constraint_boundaries；动作字段注入即拒
- [x] 不引入 sklearn/scipy 等新依赖；模型自实现可审计
- [x] 真实数据冒烟（21 只 × 2022~2026）+ 诚实结论；工件 observation-only 幂等
- [x] registry candidate 永不 eligible；全量 pytest + 变更文件 mypy/ruff

## 五、观察模式（2026-12-31 起）——定位定稿

判别力门 `top_quantile_lift` 未过（三折 OOS 头部 lift 均值 −0.00085），同信息集信号层
已证伪；ML 在本项目的角色**定稿为「研究探针 + 风控过滤器观察模式」**，不追收益引擎：

- 不进入决策链（合同测试钉死：决策链模块不 import `panfeng.ml`、不引用账本表）；
- 不新增定时任务：close 轮 heartbeat 在 v2 决策之后顺带执行 `ml_observation` 辅助层；
- 冻结模型快照 `panfeng/ml/shadow_model.json` 每日给当日 v2 候选打分，写入
  `ml_shadow_ledger`（迁移 026），并逐日回填 T+1/3/5/10 前向收益，攒「候选 → 结果」样本；
- 晋升门槛（≥200 候选 / ≥60 交易日 / 被拦组与可执行组按日聚合收益分化 / 跨 ≥2 个
  regime）写入定位文档，不达标不训练、不拦截。

完整定位、机制、晋升门槛与账本读法见 [ML 观察模式](../../ml-observation-mode.md)。
