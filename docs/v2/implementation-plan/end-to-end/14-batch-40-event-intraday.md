# 批次 40：事件、竞价和日内策略（P3-1d，TODO:736–737）

> 开工日期：2026-10-18。纪律红线（TODO:736）：**只用决策时点已可得的信息**，输出执行
> 窗口、盘中条件和成交计划；TODO:737：**独立验证**分钟数据、成交假设、滑点和 T+1，
> 不沿用日线策略验证结论。

## 一、现状与数据现实（10-18 盘点）

- **涨停池在库**：`limit_up_pool` 1594 行（2026-08-24 ~ 10-16），含 `limit_up_time`
  （封板时间，如 09:31）、`seal_money`（封单额）、`continue_day_cnt`（连板数）、
  `last_price`（= 涨停价）；`limit_down_pool` 82 行（10-12 ~ 10-16）。
- **分钟线在库**：`minute_bars` 双源（akshare + tencent）× 12 标的（9 股 + 3 ETF）×
  5 个交易日（10-12 ~ 10-16），每日约 240 分钟/标的/源。
- **库内无集合竞价快照**：竞价维度 **data-gated 显式缺口**（与批次 37 质量/成长/估值
  因子同款处理），不伪造竞价输入。
- **关键交集事实**：涨停池 ∩ 分钟线标的 = **空**（12 个分钟标的 10-12~10-16 零涨停，
  与板块退潮实况一致）。因此事件计划对涨停池全量生成，分钟级验证作为**独立模块**用
  12 标的 × 5 日真实数据跑（不依赖交集）；无分钟数据的事件计划
  `minute_validation: unavailable`，不猜。
- 现有 probe/intraday 确认门禁是**日线策略的盘中确认**，不是独立的事件/日内策略族；
  其验证结论（成交假设、滑点）全部是日线口径——TODO:737 明令不沿用。

## 二、实现要点

### 1. `panfeng/screening/event_intraday.py`（事件计划构建，observation-only）

`build_event_intraday_plan(*, trade_date, events, generated_at, run_id, minute_bars=None)`
→ 工件 `event-intraday-plan-YYYYMMDD.json`：

- **决策时点纪律（fail-closed）**：事件行 `ingested_at > generated_at` → 拒绝该事件
  （未来信息）；分钟数据只接受完整交易日（当日 15:00 后），半日数据不进计划。
- 每事件输出三件套：
  - `event_evidence`：封板时间 / 封单额 / 连板数 / 涨停价（全部 T 日已定格事实）；
  - `execution_window`：T+1 执行窗口（开盘观察窗 09:30–10:00；回封确认窗；竞价窗
    09:15–09:25 仅标注"竞价结果待 T+1 9:25 确认"——data-gated，不做竞价预测）；
  - `intraday_conditions`：T+1 盘中可测谓词（分钟级：不破开盘 VWAP、量能萎缩/放大、
    开板回封），谓词在 T 日分钟数据上做**可执行性试算**（syntax check，非预测）；
  - `fill_plan`：价格基准 = T 日收盘、价格带上限 = 涨停价（**不许追**，超带拒绝）、
    成交口径 = next_open、不可交易走 `refuse_untradable`（三值，不自算涨跌停）。
- `auction_data_gap` 字段落每个工件（竞价缺口显式化）；事件无分钟数据 →
  `minute_validation: "unavailable"`。
- observation-only 守卫（`panfeng/screening/guards.py`）+ 逐字节幂等 + 冲突拒绝 +
  render/load fail-closed（同批次 37/38 工件纪律）。

### 2. `panfeng/screening/intraday_validation.py`（TODO:737 独立验证）

`validate_intraday_assumptions(minute_bars, *, as_of, run_id, holdout_days=1)` →
`intraday-validation-YYYYMMDD.json`：

- **分钟数据完整性**：每标的每日 bar 数 vs 240 分钟口径；午休 11:30–13:00 无 bar 校验；
  缺口检测（连续缺失时段列表）。
- **双源一致性**：akshare vs tencent 同 (thscode, timestamp) OHLC 价差，超容差 →
  inconsistency 清单（不静默取一边）。
- **成交假设独立验证**：次根 bar 开盘价 vs 信号根收盘价价差分布（p50/p90/max）——
  分钟级重测日线 next-open 假设，**不引用任何日线回测结论**。
- **滑点带独立估计**：bar 内 (high−low)/close 分布分位 → 分钟级滑点带，与日线口径
  分开报告。
- **T+1 独立检查**：构造日内买→当日卖序列，检查器必须拒绝（独立用例，非日线回测
  引擎的 T+1 逻辑）。
- **时间切分**：最后一交易日留出 holdout；上述统计只在训练日计算，holdout 只做
  覆盖核对（样本极小要诚实标注，5 日样本不宣称统计显著）。

### 3. 注册与入口

- registry：`event_intraday_plan`（family=`event_intraday`，candidate 永不 eligible，
  OutputContract research_only，input_requirements = limit_up_pool + minute_bars）。
- 工具入口 `tools/build_event_intraday_plan.py`（`--db --date`，从库读真实数据，
  写 evidence 目录）。

## 三、文件清单

| 动作 | 文件 |
|---|---|
| Create | `panfeng/screening/event_intraday.py`、`panfeng/screening/intraday_validation.py` |
| Edit | `panfeng/screening/__init__.py`（导出）、`panfeng/strategies/definitions.py`（candidate 定义） |
| Create | `tools/build_event_intraday_plan.py` |
| Create | `tests/test_event_intraday.py`、`tests/test_intraday_validation.py`（红灯先行） |
| Evidence | `docs/v2/implementation-plan/evidence/batch-40-event-intraday-2026-10-18/` |

## 四、验收门

- [x] 决策时点纪律：事件行 ingested_at 晚于 generated_at 被拒（红灯测试钉死）
- [x] 执行窗口/盘中条件/成交计划三件套齐全；价格带上限 = 涨停价不追
- [x] 竞价 data-gated：工件含 auction_data_gap，无伪造竞价字段
- [x] 无分钟数据事件 `minute_validation: unavailable`，不猜
- [x] 独立验证四件（完整性/双源/成交假设/滑点）+ T+1 独立拒绝用例，均不引用日线结论
- [x] holdout 时间切分；5 日样本局限诚实标注
- [x] 工件 observation-only / 逐字节幂等 / 冲突拒绝 / render-load fail-closed
- [x] registry：candidate 永不 eligible；真实冒烟落 evidence
- [x] 全量 pytest + 变更文件 mypy/ruff（3122 passed，mypy/ruff 干净）
