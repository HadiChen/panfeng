# 批次 31：P2-7 复盘统计、异常检测与失败腿补偿

日期：2026-10-14

## 这份记录为什么存在

P2-7（TODO 674-689 行）此前没有任何批次实施文档，口径散在三处：TODO 业务定义、
`docs/v2/validation-and-learning.md` 高层规格、以及 `panfeng/reports/review.py` 已有
实现。本记录定义批次 31 的实施切分与文件清单。业务定义的权威仍是 TODO 本身；本文
不重复定义业务语义，只回答：**已有多少、缺什么、文件叫什么、口径怎么定、哪些验收
天然时间门控。**

## 现有底子（避免重复造轮子）

| 能力 | 状态 | 位置 |
|---|---|---|
| 信号级复盘（原始判断 vs 实际路径 vs 失效原因） | 已建成 | `panfeng/reports/review.py`（压力/失效位窗口判定、双源 probe 消歧、provenance 校验、7 种结果分类） |
| 策略生命周期与"复盘只能基于证据调整"护栏 | 已建成 | P2-6 批次（21+ 项测试钉死） |
| 跨日工件持久化 | 已在产 | `data/reports/v2/<trade_date>-close-<ts>/report.json`（candidate 自带 `structure_stage`/`signal_stage`/`transition_history`/`setup_status`） |
| 账本与持仓状态 | 已建成 | `panfeng/portfolio/`（ledger/lot_ledger/pnl/position_state） |

## 批次 31 切片与文件清单

全部为**新增文件**，不改既有模块（与并行线程零冲突）。

### 31a 异常检测引擎（TODO 第 6 条，8 条规则）

纯函数，消费跨日 `report.json` 序列，输出结构化异常事件（不阻断决策链）。

- `panfeng/reports/anomaly.py`
- `tests/test_anomaly_detection.py`

规则 → 数据依据：

1. 同一标的重复开平仓 → 跨日 `position_actions`（action_type 序列）+ lot ledger
2. 相邻日期状态抖动 → candidate 级 `structure_stage`/`signal_stage`/`setup_status` 逐日序列
3. 同日互斥动作 → 单日 `position_actions` 中同一 code 的买入类+卖出类并存
4. 当日买入误作可卖 → `position_actions.sellable_quantity` vs lot ledger 当日买入批次
5. 缺失数据被解释为利多/利空 → `data_integrity` + `evidence_status`/reason_codes 交叉
6. 相关指标重复计入 → candidate `evidence` 族内同源指标重复引用
7. 条件过多导致长期无信号 → 同 strategy_id 连续 N 日 `condition_failed:*` 计数与活跃前置条件数
8. 价格失效但叙事维持旧阶段 → `current_price` 相对 `invalidation`/压力位 与 `structure_stage` 不一致跨日持续

### 31b 统计聚合层（TODO 第 2-5 条）

- `panfeng/reports/review_stats.py`
- `tests/test_review_stats.py`

口径定义（fail-closed）：

- **MFE/MAE**：基准 = 信号次日 open；窗口 = 1/3/5 交易日；MFE = max(high)−基准，
  MAE = 基准−min(low)，均除以基准得百分比。缺任一窗口 bar → `pending`，不外推。
- **次日三场景实现率**：次日 open 相对执行计划高开/平开/低开带 → 归类命中场景，
  与计划触发条件比对。
- **胜率/盈亏比/回撤/失败率**：分 setup_type 与结构阶段聚合 review 结果 + 账本已结算 pnl。
- **样本下限**：任一分组样本 < 20 时输出 `insufficient_sample` 状态，禁止输出结论
  （TODO 859 行禁令：禁止从小样本选参数）。
- **卖飞成本/踏空率**：review 结果 `missed`/`not_missed` 聚合 + counterfactual 字段。

### 31c 失败腿补偿核算（TODO 338 行）

- `panfeng/portfolio/leg_compensation.py`
- `tests/test_leg_compensation.py`

fail-closed 默认语义（第二腿 `SECOND_LEG_UNFILLED` 时）：

- 已成交腿持仓**照常入账**，T+1 可卖规则不豁免；
- 现金以已成交腿实际结算为准，**不虚拟补偿**；
- 未对冲暴露记为 `unhedged_exposure` 事件进复盘工件，供次日风险覆盖读取；
- 禁止把失败腿"当作已完成"或"当作未发生"。

## 验收与时间门控

- 代码验收落 `evidence/batch-31-p2-7-review-learning/`。
- TODO 验收标准 1（连续多个真实交易日发现抖动/互斥/T+1 错误/误报/漏报/踏空/长期无信号）
  **天然时间门控**：代码完成后随每日 close automation 只读输出侧自然累积，样本不足期间
  不得勾选、不得宣称完成。
- setup/指标增量评估（TODO 第 3-4 条）由 31b 引擎承载；**评估结论是数据问题**，样本
  不足只产出 `insufficient_sample`，不产出"该策略无效/有效"的结论。
