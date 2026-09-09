# v2 领域模型与数据契约

## 1. 领域对象关系

```mermaid
erDiagram
  RESEARCH_THESIS ||--o{ SECTOR_VIEW : supports
  SECTOR_VIEW ||--o{ STRATEGY_CANDIDATE : narrows
  STRATEGY_CANDIDATE ||--o{ SIGNAL_EVIDENCE : explains
  STRATEGY_CANDIDATE ||--o{ ACTION_PLAN : proposes
  HOLDING_ACCOUNT ||--o{ POSITION_LOT : owns
  POSITION_LOT ||--o{ POSITION_ACTION : receives
  ACTION_PLAN }o--|| POSITION_ACTION : may_create
  ACTION_PLAN ||--o{ REVIEW_RECORD : reviewed_by
  STRATEGY_CANDIDATE ||--o{ REVIEW_RECORD : evaluated_by
```

## 2. 核心对象

### 2.1 `research_thesis`

描述产业、宏观、行业和公司背景形成的研究假设。

关键字段：

```text
thesis_id, title, scope, horizon, evidence_refs,
assumptions, invalidation_conditions, status, created_at, version
```

它决定“看什么、看多长”，不直接赋予个股可执行买点。

### 2.2 `sector_view`

描述板块/行业的当前状态。

关键字段：

```text
sector_id, trade_date, market_regime, sector_stage,
relative_strength, breadth_evidence, core_symbols,
source_gate, evidence_refs, status
```

`research_thesis` 可以解释方向，`sector_view` 必须用当前价格和板块数据确认方向是否仍在交易窗口。

### 2.3 `strategy_candidate`

描述一只股票在一个策略族下的候选状态。

关键字段：

```text
candidate_id, symbol, strategy_id, strategy_version,
signal_stage, classification, action_strength,
structure_snapshot, setup, risk_snapshot,
source_gate, evidence_refs, generated_at
```

一个标的可以同时有多个策略候选，但不能不经冲突处理就生成多个互斥账户动作。

### 2.4 `signal_evidence`

统一保存证据，而不是只保存解释后的结论。

证据类型包括：

- `market`: 大盘和交易环境。
- `sector`: 板块、ETF、核心股和涨停梯队。
- `structure`: MA60/20/5、价格、平台和前高前低。
- `momentum`: MACD、RSI、成交量和相对强弱。
- `divergence`: 顶/底背离及观察窗口。
- `chip`: 基于公开成交数据和特定算法得到的筹码分布估算，只用于标记潜在密集区、集中度和迁移趋势；不是实际账户成本，也不直接代表抛压或承接。
- `volatility`: 布林带、波动收敛和扩张。
- `intraday`: VWAP、不创新低、换手和分时来源状态。

每条证据必须带 `as_of`、`source`、`data_date`、`confidence` 和 `is_hard_constraint`。

`chip` 证据还必须带 `algorithm_or_endpoint`、`algorithm_version`、`adjustment_mode` 和 `calculated_at`。其 `is_hard_constraint` 必须为 `false`，只允许进入 `confirming` 或 `explanatory` 证据族；不得直接生成买点、硬否决、结构失效位、止损线或账户动作。只有来源、算法和复权口径一致的连续结果可以比较迁移变化。

### 2.5 `holding_account` 与 `position_lot`

账户对象保存现金、风险预算和可用资金；批次对象保存每一笔仓位的来源和可卖性。

最小字段：

```text
account_id, cash_available, risk_budget, snapshot_at
lot_id, symbol, quantity, available_quantity, locked_quantity,
cost_basis, opened_at, role, horizon, strategy_id, status
```

`cost_basis` 仅用于盈亏和管理，不得成为机械补仓理由。

### 2.6 `action_plan`

统一表达新仓和持仓动作：

```text
action_type: open | add | hold | reduce | temporary_exit_watch
             | positive_t | inverse_t | exit | no_action
classification: today_actionable | tomorrow_confirm | watch_only | reject
entry_band, no_chase, pressure, invalidation,
position_precondition, sellable_quantity, locked_quantity,
t1_plan, reason_codes, executable
```

`executable=true` 必须同时满足来源、策略、风险、组合和执行门槛。

### 2.7 `review_record`

记录判断与实际路径的差异：

```text
review_id, candidate_id, action_plan_id, review_date,
expected_path, actual_path, outcome, miss_reason,
data_issue, strategy_issue, execution_issue, lessons
```

## 3. 来源和数据契约

### 3.1 日线/指数/板块

- 股票使用股票行情接口和 `daily_bars`。
- ETF/LOF 使用基金接口和 `fund_daily_bars`。
- 指数/行业/概念使用指数接口和 `index_daily_bars` 或板块快照。
- 资产类型必须由标的目录或调用上下文明确提供，不能仅凭代码前缀推断。

### 3.2 盘中分时

盘中探针只提供路径事实：

```text
15m 是否创新低
30m 是否创新低
是否离开日内低点
是否站上窗口 VWAP
尾盘是否回流
```

腾讯和东方财富的验证状态必须区分 `ok`、`single_source`、`diverged` 和 `unavailable`。`diverged` 禁止据此生成买点。

### 3.3 来源闸门

```text
available       -> 可进入对应下游计算
stale           -> 只能观察或阻断
single_source   -> 只能在业务允许的辅助范围使用
conflict        -> 阻断升级动作
unavailable     -> 阻断依赖该来源的动作
```

来源状态必须同时检查来源身份、最近成功时间、数据日期、复权口径和错误记录。

## 4. 事实、解释和动作的不可混淆规则

- 数据缺失不是“偏弱”或“偏强”。
- 指标未计算不是指标为 0。
- MA5 触线不是止跌确认。
- 短均上穿不是自动买点。
- 长期研究成立不是短线必须持有。
- T+1 是约束；有底仓时老仓可卖，但当日新买仍锁定。
- 回测收益不是实盘绩效证明。

## 5. 不变量

系统必须始终满足：

1. 报告日期、行情日期和来源日期可追溯。
2. 一个 `action_plan` 不能同时是互斥的买入和退出动作。
3. 当日买入数量不能被计入当日可卖数量。
4. `executable=true` 不能出现在阻断来源或硬否决风险下。
5. 同一报告 ID 的事实工件不可被后续运行覆盖。
6. 同一标的不同策略的冲突必须显式记录。
