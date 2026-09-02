# v2 决策引擎与策略运行时

## 1. 决策顺序

决策引擎必须保持由远及近的研究顺序和由近及远的执行顺序：

```text
研究/选股：产业周期 -> 市场 -> 板块 -> MA60 -> MA20 -> MA5 -> 分时
交易/执行：分时/VWAP -> MA5 -> MA20 -> MA60 -> 长周期 thesis
```

这不是要求所有环节都变成硬门槛，而是规定信息进入决策的优先级。

## 2. 最小决策内核

为了避免“指标越来越多导致永远不能交易”，v2 采用最小内核加覆盖层：

### 最小内核

```text
market_regime
sector_stage
MA60/MA20/MA5 slope and relation
setup type
price invalidation
position and capital state
```

最小内核决定候选是否进入交易讨论。

### 覆盖层

```text
MACD/RSI
divergence
volume
chip distribution
Bollinger bands
top structure
intraday VWAP and path
```

覆盖层用于增强、降级或否决，不采用简单多数投票。背离和资金逃逸在“价格结构好但动能变坏”的情形下具有较高优先级。

## 3. 远近斜率策略的技术表达

### 3.1 状态特征

```text
ma5_slope, ma20_slope, ma60_slope
ma5_ma20_spread, ma20_ma60_spread
ma_cluster_width
short_cross_long
price_vs_ma5/20/60
new_low_status
```

### 3.2 结构状态

```text
downtrend
compression_observation
turn_candidate
repair
trend_continuation
acceleration_climax
failed_breakout
retreat
```

`60/20/5` 黏合且短均线上穿属于 `turn_candidate` 的候选生成条件。只有当价格、成交、板块和风险覆盖进一步满足 setup，才可以进入 `starter_only` 或更高动作。

### 3.3 交易 setup

- `ma5_pullback`: 上行或走平 MA5 附近回踩并止跌。
- `ma20_support_reclaim`: 破 MA5 后在 MA20 附近承接并重新站回。
- `breakout_retest`: 突破后回踩不破。
- `compression_turn`: 均线压缩后的方向选择。
- `temporary_exit_reclaim`: 短线撤离后重新确认接回。

触及 MA5/MA20 只是观察区；setup 必须记录确认条件和硬失效位。

## 4. 策略族适配

| 策略族 | 主要输入 | 输出 | 不负责 |
| --- | --- | --- | --- |
| 趋势/结构 | MA 斜率、平台、价格路径 | 启动、回踩、延续候选 | 账户最终仓位 |
| 横截面因子 | 动量、质量、成长、估值、流动性 | 排名和优先级 | 绕过结构失效 |
| 行业轮动 | ETF/指数相对强弱、板块状态 | 方向权重和行业候选 | 直接指定个股买点 |
| 反转/均值回归 | 超跌、支撑、底背离、波动收敛 | 小仓修复候选 | 弱势接刀的合理化 |
| 事件/竞价/日内 | 事件、竞价、VWAP、分时路径 | 窗口和执行条件 | 替代日线长周期判断 |
| 机器学习 | 经时间切分的特征和标签 | 概率、排名、风险估计 | 绕过解释和验证门槛 |

策略运行时通过 `strategy_id` 和 `strategy_version` 注册这些策略族。策略可以没有信号，但不能因为产品期望每天有动作而放宽规则。

## 5. 指标冲突处理

### 证据优先级

```text
数据真实性/来源状态
  > 价格结构与硬失效
  > 顶部结构、资金逃逸和明显背离
  > 市场/板块共振
  > MACD、RSI、成交量、筹码和布林的软确认
  > 宏观叙事与主观预期
```

这不是固定打分，而是冲突时的处理顺序。

### 典型冲突

- K 线好、价格创新高，但 MACD/RSI 顶背离且资金逃逸：禁止新增追高，持仓优先管理机动仓。
- 均线黏合、底背离，但分时仍创新低、板块退潮：只能观察，不能把底背离当止跌。
- 价格跌破 MA5、MA20 仍走平，分时重新站回 VWAP：可进入 MA20 修复观察，不等于自动加仓。
- 突破平台但快速跌回突破位，且板块同步弱：标记 `failed_breakout`，新仓拒绝。

## 6. 动作生成

决策引擎先生成候选动作，再交给风险和组合层：

```text
candidate -> setup_confirmed -> risk_covered -> capital_available
-> execution_ready
```

动作等级建议：

```text
watch_only -> starter_only -> today_actionable
hold_manage / reduce / temporary_exit_watch / exit
```

`starter_only` 用于不完美但有赔率的早期机会，必须有小仓上限和失效位；不能把它强行等待成完美信号，也不能把单票拉升后倒推成事前确认。

## 7. 数据不完整时的行为

- 只缺辅助指标：保留结构结论，但降低动作强度并标明缺失。
- 缺日线：不计算 MA，不沿用旧均线。
- 缺分时：候选可保留为 `tomorrow_confirm` 或 `watch_only`，不能标 `today_actionable`。
- 分时源冲突：禁止根据分时给买点。
- 市场或板块核心来源冲突：阻断相应市场状态或升级动作。

