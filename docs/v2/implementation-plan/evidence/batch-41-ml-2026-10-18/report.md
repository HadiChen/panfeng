# 批次 41 证据：机器学习策略族（P3-1e，TODO:738–739）

- 日期：2026-10-18
- 数据时点：`daily_bars adjust='forward'` 21 只 × 2022-01-04 ~ 2026-10-16 = 12770 行
- 工件：`ml-readiness-20261016.json`（research-only）
- 重放：固定 `--generated-at` 两次生成，逐字节一致（模型与统计量全部确定性，
  置换对照用确定性轮转而非随机数，保证可重放）

## 一、真实结果：**未启用（fail-closed）**

`ready=false`，未达标门 = `feature_stability`。这是 TODO:738「足够样本 + 稳定特征后
**启用**」的预期落地：样本够了、标签清楚了、切分合规了，但**特征分布不稳定 → 不启用**。

| 门 | 真实结果 |
|---|---|
| 特征稳定性 | ❌ `atr_pct_20` PSI=0.588、`vol_20d` PSI=0.589（阈值 0.25）；其余特征 PSI 0.016~0.238 通过；缺失率全部 ≤9.7% |
| 标签清晰度 | ✅ 12665 个标签样本，正例率 34.2%（区间 1%~90%），时间对齐违规 0 |
| 时间切分 | ✅ 3 折 walk-forward，purge=5 天（标签 horizon）+ embargo=1 天，train_end 严格早于 test_start；train/test 样本 2264/2307、4571/2313、6875/5733 |
| 样本量 | ✅ 每折 train ≥ 2264、正例 ≥ 627（默认阈值 200/20） |
| 未来函数 | ✅ 零违规（特征面无 `future_*`/`forward_*`；`forward_return_5d` 是标签白名单列） |

**解读**：漂移是**局部的**——只有两个波动率类特征（`vol_20d`、`atr_pct_20`）跨期分布
PSI ~0.59，反映 2022–2026 波动率 regime 的切换（真实市场事实，非代码缺陷）。
诊断层（工件 `stability_recheck`，**明确标注"不构成启用依据"**）：剔除这两个特征后
二次判定 `ready=true`、零未达标门 —— 说明漂移不是全局的。但**主门槛未过 = 不启用**，
模型保持 candidate、不进决策链、不生成账户动作。

## 二、TODO:739 四类检查（实现齐全，真实跑通）

- **未来函数**：`check_future_leakage` —— 前缀黑名单 + 标签实现日 ≤ as_of 的行计数，
  真实面板零违规；注入 `future_peak` 的用例必被点名（测试钉死）。
- **过拟合**：`overfit_gap`（in/OOS 准确率 gap vs 容差）+ **`label_permutation_control`**
  （真实标签 in-sample 准确率 vs 确定性轮转置换标签的均值，真实不高于置换 = suspect）。
- **特征漂移**：`feature_drift_report`（自实现 PSI，分箱取自训练切片的十分位）。
- **风格变化**：`regime_breakdown`（按 `market_regime` 分解 in/OOS；本次因门槛未过
  未进入建模阶段，基准 regime 可用性判定已实现，缺失时记 `unavailable` 不伪造）。
- **极端输出**：`extreme_output_report`（概率裁剪到 [0.01, 0.99] + 极端占比披露）。

## 三、不绕过约束 / 不引依赖

- 工件只含 probability / rank / risk_estimate，`constraint_boundaries` 明确
  结构失效 / 预算 / 持仓 / 执行 **全部 downstream**；注入 `buy` 等动作字段 → 守卫拒绝
  （共享 `panfeng/screening/guards.py`，测试钉死）。
- **未引入 sklearn / scipy / torch**：模型 = 自实现 L2 逻辑回归（numpy 向量化批量梯度
  下降，numpy 已是 pandas 依赖）；标准化参数**只从训练折计算**（全样本标准化 = 前视，
  明确禁止）；PSI、置换对照等统计量全部自实现（与批次 37 自实现 spearman 同款克制）。
- registry：`ml_probability_rank`，family=`machine_learning`，candidate 永不 eligible。

## 四、回归

`tests/test_ml_readiness.py` 13 项，红灯先行：point-in-time 特征面（首行全 NaN、末行
有值）、标签对齐、三道门禁各有正/反用例（健康平稳面板过闸、样本不足/标签退化/趋势漂移
不过闸）、基线可分性、标准化只用训练折、四类检查、工件守卫、registry 门禁。
全量 pytest / mypy / ruff 见当日提交说明。

## 五、遗留（显式划出）

1. 波动率类特征的跨期漂移（regime 切换）—— 要么做波动率标准化/分位化再重判，要么
   接受"波动率 regime 变化时该特征不可用"；**未解决前不启用**；
2. 建模阶段（overfit/drift/regime/extreme 的真实数值）要等主门槛通过才有输出——
   本次刻意不绕过门禁去"提前跑一个看看"；
3. 特征面目前只有 8 个价格/成交量特征：无基本面、无行业、无筹码（库内无源，不伪造）；
4. 真实 OOS/paper 跟踪待启用后按轮次累积。

## 六、Review pass 补充（2026-10-19，独立复查发现并已修）

1. **ATR 跨标的污染（真缺陷）**：`build_feature_panel` 的 true_range 用全局
   `shift(1)` 取"前一根收盘"，未按 symbol 分组——每只股票第一根 bar 的 TR 混入了
   上一只股票的收盘价。修复：`groupby("thscode").shift(1)`；红灯测试
   `test_atr_true_range_does_not_cross_symbols`（把前一只价格放大 100 倍，后一只的
   `atr_pct_20` 必须逐值不变）。
   **真实数据复测**：8 特征 PSI 变化均在第 4 位小数（`atr_pct_20` 0.58773→0.58808），
   `ready=false` / 卡 `feature_stability`（vol_20d 0.5890、atr_pct_20 0.5881）/
   诊断 recheck ready=true 全部不变——**ML 不启用的结论不受影响**。
2. **拟合子集错位（真缺陷，工具层）**：`run_ml_readiness.py` 的置换对照把
   「特征侧 dropna」和「标签侧 dropna」两个不同行集按位置喂给 `fit_logistic`，
   特征/标签会错行对齐（真实运行因 ready=false 未触发该路径）。修复：新增
   `complete_labelled_rows()`（标签+全部特征全齐的对齐子集，唯一入口）+ 测试；
   末轮排名拟合同改。另：漂移对比从"行序号对半切"改为"交易日中点切"（行对半切
   会把不同标的不同时期混进同一半）。
3. **`fit_logistic` 特征 NaN 不设防（真缺陷）**：mask 只看标签 notna，特征列 NaN
   直接进矩阵把权重污染成 NaN（静默垃圾模型）。修复：行完整性 mask（标签存在且
   全部特征存在），测试钉住权重必须有限。
   原始工件按不可变纪律保留；本节为文字补充，不改写任何已冻结 JSON。
