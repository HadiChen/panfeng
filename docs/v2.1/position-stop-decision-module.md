# 持仓止损决策模块

## 一、定位

本文定义 Panfeng v2.1 如何把日线结构、分时路径、持仓角色和 T+1 约束组合成可解释、可执行、可复盘的持仓止损决策。

该模块解决的问题不是“价格跌了几个点就卖”，而是：

```text
当前下跌属于正常波动、风险预警、疑似破位、假跌破、确认破位，还是灾难止损？
对应仓位现在能做什么，不能做什么，次日又应该怎么处理？
```

用户不应被要求自行阅读 MACD、背离、成交量、VWAP 和多条均线后再作判断。指标属于证据层，Panfeng 必须把证据转换为简单状态、明确动作和关键价格。

## 二、版本边界

本模块是 v2 的后续增强，不改写 v2 已有业务定义：

- [远近斜率交易架构](../v2/slope-regime-classifier.md) 继续负责判断长短周期结构和 setup。
- [持仓管理与跟踪框架](../v2/position-management-and-monitoring.md) 继续负责核心仓、机动仓、正T、反T和持仓批次。
- [执行与交易计划](../v2/execution-and-trading-plan.md) 继续负责把动作转换为考虑 T+1 的交易计划。
- [组合与资金配置业务规则](../v2/portfolio-and-capital-allocation.md) 继续负责账户风险预算和组合暴露。

本模块新增的是它们之间缺少的决策闭环：

```text
日线结构确定风险锚点
    -> 分时路径判断触线、失守和收回
        -> 持仓止损状态机裁决
            -> 按仓位角色生成动作
                -> 按可卖/锁定数量生成 T+1 计划
```

本文件是业务和产品规则，不代表代码已经实现。

### 2.1 与 v2 三维状态的合成关系

v2 已经定义的三个维度必须保留：

```text
structure_stage：标的本身所处的价格结构阶段
risk_overlay：背离、派发、加速等风险覆盖
action_state：综合结构和风险后给出的标的动作
```

v2.1 新增第四个独立状态维度和一个持仓执行结果：

```text
position_stop_state：某个持仓角色或持仓批次相对于其止损策略的状态
position_action：针对明确持仓批次的持有、减仓、退出或次日动作
```

它们不能互相替代：

- `structure_stage` 和 `risk_overlay` 属于标的级事实。
- `position_stop_state` 属于持仓级事实，同一标的的核心仓和机动仓可以不同。
- `action_state` 继续保留 v2 的标的级动作语义。
- `position_action` 才是本模块结合批次、可卖数量和 T+1 后的持仓执行结果。

兼容输出不得用 `position_action` 覆盖或删除原 `action_state`。例如，机动仓的 `position_action=exit_available` 可以映射为标的级 `action_state=temporary_exit_watch`，但原始两个字段都必须保留。

合成优先级：

```text
数据真实性门禁
    -> position_stop_state 的灾难/确认破位覆盖
        -> structure_stage
            -> risk_overlay
                -> position_role 与 T+1
                    -> position_action
```

例如，同一标的可以保持 `trend_extension`，但某次高位追入的机动仓已经是 `confirmed_breakdown`；系统可以要求退出该机动仓，但不能因此伪造整个标的已经进入长期 `breakdown`。

## 三、核心原则

### 3.1 止损保护的是交易逻辑

止损不是对一次浮亏的情绪反应，而是对原交易假设是否仍然成立的处理。

例如：

- 沿 MA5 做的短线仓，跌破 MA5 是预警，不必自动清仓。
- MA20、平台低点或 setup 失效位被有效跌破，说明波段逻辑开始失效。
- MA60 和产业逻辑仍成立时，短线减仓不等于长期方向被否定。
- 长周期事实被证伪时，不能用“等反弹”拖延退出。

### 3.2 触线不等于破位

系统必须分开表达：

```text
接近关键位
触及关键位
瞬时跌破
跌破后收回
跌破后反抽不过
收盘仍在关键位下方
```

只有价格触及 MA5、MA20 或固定百分比，不能直接生成卖出结论。

### 3.3 固定 2%-3% 不是统一答案

2%-3% 可以作为短线风险预算或价格保护上限之一，但不能忽略个股波动和结构位置。

同样是 3%：

- 对低波动趋势股可能已经构成结构破坏。
- 对高波动强势股可能只是一次正常回踩。
- 如果合理结构失效位距离入场价过远，应降低仓位或放弃交易，而不是把止损硬改到 3%。

### 3.4 先裁决状态，再输出动作

MACD、背离、布林线、成交量和板块联动不能各自直接发出互相冲突的买卖指令。

统一决策顺序为：

```text
价格与结构事实
    -> 分时路径确认
        -> 风险覆盖
            -> 持仓角色
                -> T+1 可执行动作
```

### 3.5 不建立全量 AND 系统

确认破位不要求所有负面指标同时出现，假跌破也不要求所有正面指标同时修复。

规则分为：

- `required`：状态成立不可缺少的事实。
- `confirming`：用于提高或降低置信度的证据。
- `veto`：直接禁止某种动作的硬条件。

只有少量规则属于 `required` 或 `veto`。其余指标只能解释和调整动作强度，不能让系统因为条件过多而永远不行动。

## 四、模块输入

### 4.1 日线结构数据

至少需要：

```text
symbol
trade_date
open / high / low / close
volume / amount
ma5 / ma20 / ma60
ma5_slope / ma20_slope / ma60_slope
atr14 或等价的近期真实波动单位
recent_low_20 / recent_low_60
setup_type
planned_invalidation
```

日线数据负责回答：

- 长周期和波段结构是否仍成立。
- MA5、MA20、MA60 的方向和层级。
- 原始 setup 的失效条件是什么。
- 当前合理波动范围有多大。

### 4.2 分时数据

第一阶段不强制依赖 Level-2，可靠的 1 分钟行情可以支撑基础判断。至少需要：

```text
timestamp
open / high / low / close
volume / amount
session_vwap
window_vwap
new_low_15m
new_low_30m
distance_from_intraday_low
source
validation
```

系统可从 1 分钟行情聚合 5 分钟窗口，用于判断：

- 跌破关键位持续了多久。
- 是否连续出现更低的低点。
- 跌破后是否站回关键位和 VWAP。
- 反抽是否失败。
- 下跌和收回过程是放量还是缩量。

单个实时快照不能证明“持续失守”或“已经收回”，因此不能替代分时时序数据。

### 4.3 板块与市场数据

至少需要：

- 所属板块当前阶段。
- 板块指数或 ETF 是否同步失守关键位。
- 至少一只板块核心股是否同步转弱或修复。
- 市场当前属于趋势、震荡还是弱势环境。

板块数据属于确认和风险覆盖，不应在个股结构仍完整时单独触发清仓；但板块确认退潮时，应提高个股疑似破位升级为确认破位的速度。

### 4.4 持仓账本

至少需要：

```text
total_quantity
available_quantity
locked_today_quantity
frozen_quantity
core_quantity
trading_quantity
average_cost
holding_horizon
position_role
buy_lots
planned_invalidation
```

系统必须按批次确定可卖数量，不能根据总持仓猜测当天可以卖多少。

每个持仓批次至少需要：

```text
lot_id
buy_date
buy_price
original_quantity
remaining_quantity
sellable_date
position_role
holding_horizon
source_action
stop_policy_id
```

其中 `stop_policy_id` 关联该批次适用的预警线、结构失效线、灾难止损线和长期假设。一次止损动作只能影响明确关联的批次或角色，不能因为机动仓失效就默认卖出全部核心仓。

账本聚合必须满足：

```text
所有批次 remaining_quantity 之和 = total_quantity
core_quantity + trading_quantity = total_quantity
available_quantity + locked_today_quantity + frozen_quantity = total_quantity
requested_exit_quantity <= 受该 stop_policy_id 约束的 remaining_quantity
```

仓位角色和可卖状态是两个维度：核心仓也可能今天可卖，机动仓也可能因为当天买入而锁定。系统不得把 `core_position` 等同于不可卖，也不得把 `trading_position` 等同于可卖。

### 4.5 数据来源与完整性

所有判断必须带：

```text
as_of
source
freshness
validation
missing_fields
```

当价格、关键位、VWAP 或持仓数量冲突时，状态必须降级为 `data_insufficient`，禁止输出伪精确卖点或T动作。

## 五、三级风险线

每个持仓计划至少维护三条不同职责的风险线。

风险线以独立策略记录保存：

```text
stop_policy_id
created_at
setup_type
holding_horizon
warning_price
structural_stop
disaster_stop
breach_atr_factor
reclaim_atr_factor
confirmation_window_minutes
affected_roles
thesis_invalidation
```

持仓后可以根据复权、拆分或预先定义的移动止损规则调整价格，但必须记录调整原因和前后值；不能因为浮亏而临时下移失效线。

### 5.1 `warning_price`：预警线

作用：提示短线节奏受损，停止新增风险，但不自动判定交易失败。

常见来源：

- 上行 MA5。
- 当日或锚定 VWAP。
- 短线突破位。
- 最近一次回踩低点。

触发后通常输出：

```text
停止加仓
观察有限确认窗口
评估是否减机动仓
```

### 5.2 `structural_stop`：结构失效线

作用：判断原本的短线或波段交易逻辑是否被破坏。

优先级：

1. 买入或接回前已经记录的 `planned_invalidation`。
2. 对应 setup 的平台低点、突破位或形态失效位。
3. 与持仓周期匹配的 MA20、MA60 或近期结构低点。

系统不能在持仓出现亏损后随意下移结构失效线。

### 5.3 `disaster_stop`：灾难止损线

作用：处理跳空、快速杀跌、流动性恶化或结构失效后继续扩大的风险。

对多头持仓可以采用：

```text
volatility_buffer = clamp(ATR14 * k, 最小价格缓冲, 最大价格缓冲)
disaster_stop = structural_stop - volatility_buffer
```

具体参数按股票波动、持仓周期和流动性配置，不能全市场共用一个固定比例。

若合理的 `disaster_stop` 距离入场价过远，则不是放宽止损，而是：

```text
降低仓位
改为小仓试错
或取消交易
```

## 六、持仓周期与风险线映射

### 6.1 短线机动仓 `tactical_position`

- 操作线：VWAP、MA5、短线平台。
- 预警：失守 VWAP/MA5，且分时承接变弱。
- 结构失效：setup 低点、MA20 或平台低点被有效跌破。
- 确认破位：退出可卖机动仓，不用长期逻辑掩盖短线错误。

### 6.2 波段仓 `swing_position`

- 操作线：MA5。
- 主要结构线：MA20、波段平台和趋势低点。
- 中期复核线：MA60。
- MA5 破坏后允许观察 MA20，但放量下跌且反抽不过 VWAP 时应先降低机动仓风险。

### 6.3 周期核心仓 `cycle_position`

- 短线风险线：MA5、VWAP，只决定是否滚动机动仓。
- 波段风险线：MA20、平台，决定是否降低整体暴露。
- 核心失效线：MA60、产业周期假设和基本事实证伪。

短线确认破位不能自动删除长期跟踪资格，但长期逻辑也不能阻止机动仓止损。

## 七、止损状态机

### 7.1 判定术语

为避免同一输入得出不同结论，第一阶段统一使用完成的 5 分钟窗口，并定义：

```text
breach_buffer = max(最小价格跳动单位 * 2, ATR14 * breach_atr_factor)
reclaim_buffer = max(最小价格跳动单位, ATR14 * reclaim_atr_factor)

touch_structural：价格进入 structural_stop 上下 breach_buffer 范围，但未形成有效跌破
break_structural：完成的 5 分钟收盘价 < structural_stop - breach_buffer
reclaim_structural：完成的 5 分钟收盘价 > structural_stop + reclaim_buffer
failed_reclaim：反抽最高价进入结构位缓冲区，但完成窗口仍收在 structural_stop 下方
continue_new_low：结构跌破后 new_low_15m 或 new_low_30m 为 true
price_disaster：通过数据门禁的可信当前价 <= disaster_stop
opening_disaster：通过数据门禁的集合竞价开盘价或开盘后首笔可信成交价 <= disaster_stop
```

参数必须在策略清单中预先配置并通过真实数据校准，持仓后不得为了避免止损临时放宽。

瞬时成交价刺穿结构位但完成窗口未满足 `break_structural`，只能进入预警，不能直接认定疑似破位。满足 `price_disaster` 或 `opening_disaster` 不等待普通 5 分钟窗口。

第一阶段不允许用“杀跌很快”“盘口很差”或“流动性恶化”等主观描述直接进入灾难止损：

- 连续快速下跌只能缩短 `suspected_breakdown` 的确认窗口，具体阈值写入 `stop_policy`。
- 跌停、停牌、买盘缺失或流动性不足只影响 `executable_quantity` 和 `blocked_reason`。
- 非价格型重大事件只能进入人工风险复核；在建立独立、可验证的事件数据契约前，不自动触发 `disaster_stop`。

### 7.2 状态定义

```text
normal
warning
suspected_breakdown
false_break_reclaimed
confirmed_breakdown
disaster_stop
data_insufficient
```

#### `normal`

结构未受损，价格仍在合理波动范围内。

动作：`hold_manage`，不因普通红绿波动频繁交易。

#### `warning`

触及或短暂跌破预警线，但尚未有效破坏结构失效线。

动作：停止加仓；结合持仓角色决定是否减少部分机动仓；启动有明确期限的分时确认。

#### `suspected_breakdown`

已经满足 `break_structural`，但确认窗口尚未结束，或仍存在快速收回可能。

动作：禁止补仓和正T接刀；可卖机动仓进入减仓准备；必须给出确认窗口和升级条件，不能只写“继续观察”。

#### `false_break_reclaimed`

价格跌破结构位后，在确认窗口内重新站回结构位，并连续两个完成的 5 分钟窗口满足 `reclaim_structural`，同时 15/30 分钟不再继续创新低。

重新站回 VWAP 属于增强证据，不是该状态的必要条件。若结构位已经收回但仍在 VWAP 下方，保持 `false_break_reclaimed` 的低置信度状态并禁止加仓，直到 VWAP 修复或状态再次恶化。

动作：取消紧急退出；恢复为持有管理。是否重新增加机动仓仍需新的 setup，不因一次收回自动加仓。

#### `confirmed_breakdown`

结构位已经被有效跌破，且路径证据表明并非瞬时噪声。

动作：退出或显著降低对应周期仓位；保留更长周期核心仓必须有独立、尚未失效的长期依据。

#### `disaster_stop`

通过数据门禁的可信价格已经满足 `price_disaster` 或 `opening_disaster`。这是第一阶段进入该状态的唯一自动条件。

动作：对当日可卖部分生成最高优先级退出建议；锁定仓生成次日优先风险处理计划。

#### `data_insufficient`

关键价格、时序、持仓批次或数据源冲突，无法可靠裁决。

动作：禁止新增、补仓和T交易；只输出已有硬风险线、可卖数量和数据缺口。

### 7.3 基本转移

```text
normal
  -> 触及预警线或 touch_structural -> warning
  -> 满足 break_structural -> suspected_breakdown
  -> 满足 price_disaster 或 opening_disaster -> disaster_stop

warning
  -> 收回预警线且承接恢复 -> normal
  -> 满足 break_structural -> suspected_breakdown
  -> 满足 price_disaster -> disaster_stop

suspected_breakdown
  -> 确认窗口内连续两个窗口 reclaim_structural 且不再新低 -> false_break_reclaimed
  -> 持续失守或反抽失败 -> confirmed_breakdown
  -> 满足 price_disaster -> disaster_stop

false_break_reclaimed
  -> 保持收回 -> normal
  -> 再次跌破并创新低 -> confirmed_breakdown

confirmed_breakdown
  -> 受影响批次全部退出 -> 本次 stop_policy 决策实例结束
  -> 存在锁定仓或成交受阻 -> 保持 confirmed_breakdown 并持续输出 residual_risk
  -> 后续重新参与 -> 必须建立新的 setup 和新的 stop_policy_id

disaster_stop
  -> 可卖部分完成退出且无剩余仓 -> 本次 stop_policy 决策实例结束
  -> 存在锁定仓或成交受阻 -> 保持 disaster_stop 并生成最高优先级次日计划

data_insufficient
  -> 数据恢复且分时时序完整 -> 从最后可信状态重放到当前时点
  -> 数据恢复但中间时序缺失 -> 保留最后可信风险状态并要求人工核验，不猜测假跌破
```

状态必须记录首次触发时间、最后更新时间和触发证据，不能每次 heartbeat 都把历史状态遗忘后重新猜测。

## 八、真假破位的裁决规则

### 8.1 疑似破位的必要事实

`suspected_breakdown` 的 `required` 条件只有：

```text
已经满足 break_structural
```

成交量、MACD、板块和背离不是进入疑似破位状态的必要条件。

### 8.2 确认破位

在已经满足 `break_structural` 的前提下，出现以下任意一种主要路径即可升级，不要求全部同时发生：

- 超过配置的确认窗口仍未收回结构位。
- 反抽结构位或 VWAP 失败后再次走低。
- 15/30 分钟继续创新低。
- 收盘仍在结构位下方。
- 跳空跌破结构位并持续无法收回。

以下证据用于提高置信度或加快减仓，但不能单独定义破位：

- 下跌显著放量。
- 个股相对板块持续走弱。
- 板块核心股同步破位。
- 顶背离、派发日或资金逃逸代理同时出现。

### 8.3 假跌破收回

假跌破的必要条件统一为：

```text
连续两个完成的 5 分钟窗口满足 reclaim_structural
并且 new_low_15m = false
并且 new_low_30m = false
```

以下证据提高可信度：

- 重新站回当日或窗口 VWAP。
- 收回过程放量，回踩过程缩量。
- 板块和核心股同步修复。

假跌破是对退出信号的撤销，不等于新的追涨买点。

### 8.4 确认窗口

确认窗口必须有限且可配置，不能无限等待。建议第一阶段采用：

- 盘中以 5 分钟聚合窗口观察持续性。
- 强趋势、高波动标的允许较宽的时间和价格缓冲。
- 弱势市场、板块退潮或流动性差时缩短确认窗口。
- 临近收盘仍未收回结构位时，直接生成次日风险计划。

参数必须通过历史和实时数据验证，不能仅凭主观经验固化。

## 九、动作裁决

状态只描述事实，动作还要结合仓位角色和可卖数量。

### 9.1 动作集合

以下集合属于 `position_action`，不替代 v2 原有的标的级 `action_state`：

```text
hold_manage
stop_adding
reduce_trading_position
temporary_exit_watch
exit_available
exit_next_available
no_t_action
```

每个退出类动作必须同时输出：

```text
requested_exit_quantity
executable_quantity
blocked_quantity
blocked_reason
residual_risk
execution_window
```

- `requested_exit_quantity`：按照止损策略希望退出的数量。
- `executable_quantity`：在 T+1、停牌、涨跌停和流动性约束下当前可执行的数量。
- `blocked_quantity`：当前无法执行的剩余数量。
- `blocked_reason`：当日锁定、停牌、跌停无成交、数据冲突或其他原因。
- `residual_risk`：未退出数量继续暴露在哪条风险线以下。
- `execution_window`：集合竞价、连续竞价、尾盘或次日的计划窗口；它是建议，不假定成交。

### 9.2 状态到动作

- `normal`：持有管理；只在独立T策略成立时考虑正T或反T。
- `warning`：停止加仓；风险覆盖明显恶化时减少部分可卖机动仓。
- `suspected_breakdown`：禁止正T接刀；准备减少机动仓，并等待有限确认窗口。
- `false_break_reclaimed`：撤销紧急退出，恢复持有管理；不自动加仓。
- `confirmed_breakdown`：退出对应周期的可卖仓，或转为暂时撤离观察。
- `disaster_stop`：优先退出全部受该失效逻辑约束的可卖仓。
- `data_insufficient`：禁止新增和T动作，不输出猜测性买卖结论。

“退出”表示最高优先级的退出建议，不表示已经成交。若停牌、跌停无成交、集合竞价未成交或流动性不足，状态保持不变并持续报告 `blocked_quantity` 和 `residual_risk`。

当灾难风险与数据冲突同时出现时：

- 持仓批次和可卖数量可信，但行情源冲突：输出“灾难风险待人工核验”，禁止伪造精确委托价，并提示使用券商行情核验。
- 行情可信，但持仓账本冲突：输出风险状态和希望退出的仓位角色，`executable_quantity` 设为 `unknown`，不得猜测数量。
- 券商或可信主源确认已经触及灾难线：灾难止损优先，仍按实际可成交数量执行，不因辅助数据缺失降级为普通观察。

### 9.3 核心仓与机动仓不能混卖

同一只股票可以同时输出：

```text
机动仓：确认破位，退出可卖部分
核心仓：MA60/长期逻辑尚未失效，降低暴露后继续跟踪
```

也可以输出：

```text
机动仓：灾难止损
核心仓：核心失效线同步触发，全部可卖仓退出
```

系统必须说明动作针对哪一类仓位，禁止只有一个含糊的“卖出”。

## 十、正T、反T与止损的关系

### 10.1 正T不能代替止损

进入 `suspected_breakdown` 后，禁止以“摊低成本”名义继续正T。只有假跌破收回并形成新的 setup，才可以重新评估接回。

### 10.2 反T不能拖延退出

结构尚未失效、但高位出现风险组合时，可以先卖可卖机动仓并计划低位买回。

进入 `confirmed_breakdown` 后，卖出属于风险退出，不应继续承诺一定买回；重新买入必须等待新的结构确认。

### 10.3 T+1 执行

每次止损动作必须拆分：

```text
available_quantity：今天可执行
locked_today_quantity：今天不可卖
```

当日锁定仓不能被写成“立即止损”，必须生成次日情景：

- 高开：是否利用反抽退出，还是站回结构位后重新评估。
- 平开：确认窗口、VWAP 和结构位如何处理。
- 低开：是否已触及灾难止损，何时优先退出。

## 十一、仓位与风险预算

系统应先确定结构止损距离，再决定仓位，而不是先决定买多少后再寻找止损理由。

基础关系：

```text
每笔允许账户风险 = 账户权益 * 单笔风险比例
每股风险 = 入场价 - disaster_stop
计划数量 = 每笔允许账户风险 / 每股风险
```

还需受到以下约束：

- 单标的最大仓位。
- 单板块最大暴露。
- 今日锁定仓上限。
- 流动性和最小交易单位。
- 已有核心仓和相关持仓风险。

因此，止损距离扩大时应降低仓位；如果计算出的仓位小到没有交易价值，则放弃交易。

## 十二、指标冲突优先级

当指标打架时，按以下顺序裁决：

```text
灾难风险和数据真实性
    > 已确认的价格结构破坏
        > 分时路径和 VWAP
            > 板块同步性
                > 成交量与相对强度
                    > MACD、RSI、布林线、筹码等辅助解释
```

典型处理：

- K线好看但放量跌破结构位且反抽不过：按破位处理。
- MACD背离难看但价格、VWAP和结构未坏：预警或减机动仓，不自动清仓。
- 跌破 MA5 但缩量并在 MA20 收回：短线预警解除，不按确认破位处理。
- 价格触及灾难止损：不使用底背离延迟风险处理。

## 十三、用户输出契约

Panfeng 不要求用户理解指标细节。标准输出至少包含：

```text
【持仓止损】
标的：002185 华天科技
持仓角色：核心仓 / 机动仓
标的结构：structure_stage、risk_overlay、action_state
止损状态：正常 / 预警 / 疑似破位 / 假跌破收回 / 确认破位 / 灾难止损 / 数据不足
动作：持有 / 停止加仓 / 减机动仓 / 暂时撤离 / 退出可卖仓 / 次日优先退出
风险线：预警价、结构失效价、灾难止损价
当前证据：最多三条最重要事实
可执行：今日可卖数量、今日锁定数量
确认期限：明确时间或收盘条件
T+1：高开、平开、低开处理
数据完整性：来源、时间、冲突和缺失
```

输出必须先给状态和动作，再解释指标；不能只输出一 MACD 数值、均线价格和成交量，让用户自己组合结论。

## 十四、数据异常和失败策略

以下情况必须 fail closed：

- 分时数据中断或时间戳明显过期。
- 不同来源的当前价格或 VWAP 明显冲突。
- 日线复权口径与分时价格口径不一致。
- 持仓批次、可卖数量或今日锁定数量缺失。
- `planned_invalidation` 被持仓后的新低不断向下移动。
- 关键状态缺少首次触发时间，无法判断持续失守。

失败时可以保留静态风险线和已有持仓事实，但不得生成正T、反T、加仓或伪精确退出指令。

## 十五、实现阶段建议

### 阶段 1：离线风险线和标签

完成：

- 日线 MA5/MA20/MA60、ATR 和结构低点。
- 预警线、结构失效线和灾难止损线。
- 基于历史日线的状态标签。

结果：可以验证固定 2%-3% 与结构/波动止损的差异，但还不能判断盘中假跌破。

### 阶段 2：分时状态机

完成：

- 1 分钟行情存储和 5 分钟聚合。
- VWAP、15/30 分钟新低、跌破持续时间和收回判断。
- 状态跨 heartbeat 持久化。

结果：可以自动区分“触线、疑似破位、假跌破收回、确认破位”。

### 阶段 3：持仓与 T+1 动作

完成：

- 核心仓、机动仓和持仓批次接入。
- 可卖数量、锁定数量和次日计划。
- 正T、反T与止损动作互斥裁决。

结果：可以输出真正针对用户持仓、当天可以执行的动作。

### 阶段 4：实盘前向验证

完成：

- 使用真实历史日线和真实分时数据回放。
- 记录每次状态转移和当时可见的数据，禁止未来函数。
- 比较继续持有、预警减仓和确认退出的后续结果。
- 按股票波动、市场模式、板块和持仓周期校准参数。

结果：确认系统是否减少无效止损、是否放大单次亏损、是否频繁卖飞，以及不同市场环境下是否需要不同确认窗口。

## 十六、验证指标

模块不能只用单元测试证明有效，必须先建立可复现回放清单：

```text
experiment_id
symbols
date_range
market_regime
data_sources
adjustment_mode
decision_interval
confirmation_parameters
transaction_cost_model
slippage_model
limit_up_down_rules
suspension_rules
label_horizon
baseline_strategies
acceptance_thresholds
```

回放只能使用决策时点之前已经可见的数据；状态首次触发时间、后续每次转移和实际可成交时间必须保留。成交模型应采用下一可交易时点的可成交价格，并计入佣金、印花税、滑点、停牌和涨跌停无法成交的情况。

至少比较以下基准：

- 固定 2% 止损。
- 固定 3% 止损。
- 收盘跌破 MA5 退出。
- 收盘跌破 MA20 退出。
- 不使用分时确认，只使用日线结构失效。

标签口径必须在实验前确定。例如：

- `false_break_label`：触发结构跌破后，在设定观察期内重新站回结构位，并且未先触及灾难止损。
- `confirmed_break_label`：触发结构跌破后，在设定观察期内未收回，或继续达到预设不利波动阈值。
- `execution_failure_label`：系统要求退出，但因 T+1、停牌、跌停或流动性约束未能在计划窗口成交。

具体观察期和阈值按持仓周期写入实验清单，不能看到结果后再修改。

在上述口径下统计：

- 预警后恢复正常的比例。
- 疑似破位中最终收回和最终确认破位的比例。
- 假跌破识别准确率及后续最大回撤。
- 确认破位后继续下跌的比例。
- 使用分时确认相对固定 2%-3% 止损减少的错误卖出次数。
- 确认窗口造成的额外亏损。
- 机动仓减仓对组合最大回撤的改善。
- 核心仓保留带来的收益和额外回撤。
- 锁定仓触发止损后次日不同开盘情景的结果。
- 数据不足状态是否正确阻止了错误动作。

验证结果必须按市场模式、板块状态、股票波动和持仓周期分组，不能只看总胜率。

第一阶段不预设一个脱离样本的固定通过率。每次实验必须在运行前登记验收阈值，至少同时约束：错误卖出、确认延迟造成的额外亏损、最大回撤、卖飞成本和无法成交风险，禁止只优化其中一个指标。

状态机最少覆盖以下真实回放用例：

- 仅触及结构位后快速收回，不能升级为疑似破位。
- 完成窗口跌破后连续两个窗口收回，判定假跌破。
- 收回结构位但仍在 VWAP 下方，判定低置信度假跌破并禁止加仓。
- 跌破后反抽失败并继续创新低，判定确认破位。
- 可信开盘价或首笔可信成交价直接越过灾难线，不等待普通确认窗口。
- 快速杀跌但尚未触及灾难线，只缩短确认窗口，不能直接进入灾难止损。
- 触发退出但持仓当天锁定，生成次日计划和剩余风险。
- 触发退出但跌停无成交，保持风险状态而不宣称已经退出。
- 分时源冲突，进入数据不足且禁止正T、反T和加仓。

## 十七、非目标

本模块第一阶段不负责：

- 自动下单。
- 用 Level-2 托单判断替代价格结构。
- 保证每次识别都能区分洗盘和出货。
- 预测最低点或最高点。
- 用平均成本决定是否继续持有。
- 用多个指标总分机械触发清仓。
- 为了降低止损次数而不断下移失效位。

Panfeng 的目标不是消除不确定性，而是在信息有限时给出一致、可解释、可执行的风险处理，并记录错误以便校准。

## 十八、最终业务闭环

```text
看长：产业周期、MA60、板块方向
    -> 做短：VWAP、MA5、MA20、setup
        -> 定风险：预警线、结构失效线、灾难止损线
            -> 看路径：跌破、持续、反抽、收回、新低
                -> 分状态：正常、预警、疑似、假跌破、确认、灾难
                    -> 分仓位：核心仓、机动仓、可卖仓、锁定仓
                        -> 给动作：持有、停加、减仓、撤离、退出、次日处理
                            -> 用真实数据复盘并校准
```

这个闭环的验收标准不是“系统展示了多少指标”，而是用户无需理解复杂指标，也能清楚知道：现在处于什么风险状态、为什么、今天能做什么、最迟何时必须处理。
