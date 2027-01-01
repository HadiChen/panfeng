# 模拟盘限价委托与触达撮合方案(交易价格改造)

> 日期:2027-01-02
> 性质:**方案 + 实施路线**(本文只定义口径与改造设计,不修改业务代码、不动账本)。
> 纪律:遵循 `research-only` / `fail-closed`(未触达即未成交,不猜价、不补价)。文中机制描述与数字均为 2027-01-02 本地实测(引用源码位置)。

---

## 0. 要解决的问题(一句话)

当前虚拟盘的成交价 = **决策窗口的基准价(次日开盘 / 当日收盘)± 固定 0.1% 滑点**。它回答「方向对不对」,但**回答不了「这个价格真实市场给不给」**:没有委托价、没有触达判定、没有流单。口径必须先改,实盘指导才有意义。

---

## 1. 一页总览:现状 vs 目标

| 维度 | 现状(2027-01-02) | 目标(本方案) |
|---|---|---|
| 成交价来源 | 基准价(`open`/`close`)× (1±滑点 0.001) | **限价委托价触达**:开盘优于限价按开盘,否则 high/low 触达按委托价 |
| 有没有委托价 | 只有 band 检查(基准价超出 `limit_high/limit_low` 即**拒单**),不是挂单 | 计划带 `order_price`(限价),订单带同一委托价,撮合按触达判定 |
| 未触达怎么办 | 不存在(基准价永远「成交」) | **流单**:记 `limit_not_touched`,不成交、不扣钱、不改仓 |
| 滑点 | 固定 0.1%,两条腿都叠 | 限价腿**不叠滑点**(成交价=委托价或更优);固定滑点只留给市价腿 |
| 撤单/改单 | 无 | 当日有效单天然过期 + 会话级撤改(盘中下一轮 session);分钟级后置 |
| 已落账 4 笔 | 旧口径(基准价) | 一次性重放迁移(第 4 节),差异如实留档 |

---

## 2. 现状盘点(2027-01-02 实测)

### 2.1 撮合链路(四层)

1. **计划层** `panfeng/portfolio/t1.py::build_t_action_plan` → `execution_plans[].plan`:
   带 `entry_band{low,high}`、`pressure`、`invalidation`、`no_chase`、`order_side`、`executable`。
2. **订单层** `panfeng/execution/orders.py`(`PaperOrder` 461 行起):
   `limit_low/limit_high` 取自 entry_band 两沿;`reference_price`、`invalidation`。
3. **撮合层** `panfeng/execution/broker.py::match_orders`(390 行起):
   - `market_price = bar.price_for(fill_basis)` —— `next_open` 取开盘、`close` 取收盘、`probe` 取分钟快照价;
   - **买**:`price = market_price × (1 + 0.001)`;**卖**:`price = market_price × (1 − 0.001)`;
   - band 检查是**拒单**不是挂单:买入 `market_price > limit_high` → `price_above_band`;卖出 `market_price < limit_low` → `price_below_band`;
   - 另有 `tradability` 门(停牌/封板 `refuse_untradable`)、T+1 `sellable` 检查、现金检查。
4. **轮次层** `panfeng/execution/round.py`(盘后一轮):三批匹配——昨日 close 单→今日 `next_open`;carryover 单→各自日期 `close`;当日 preopen/intraday 单→当日 `close`(要求 close bar 新鲜)。写 lot 账本,费用按 `BudgetPolicy`:买入佣金 0.00026(最低 5 元)、卖出费率 0.0005(卖出侧印花税+佣金合计口径)。

### 2.2 价格语义的四个缺陷

1. **见证价成交**:基准价到就成交,不看当日 high/low —— 「盘中到底摸没摸到这个价」完全没判定。
2. **滑点是拍脑袋常数**:0.001 与真实盘口深度无关;限价腿也照样叠。
3. **band 只做拒单**:`entry_band` 是「可接受区间」,不是「挂单位」——价格超带就拒,带内就按基准价成全吃。
4. **没有未成交与撤改**:不存在「挂了没成」和「不想等了撤掉」两个真实交易里天天发生的状态。

### 2.3 已落账 4 笔(迁移对象)

| 买入日 | 代码 | 数量 | 成本价(当前账本) |
|---|---|---|---|
| 2026-12-17 | 601000.SH 唐山港 | 500 | 5.125120 |
| 2026-12-17 | 600018.SH 上港集团 | 2800 | 5.895890 |
| 2026-12-17 | 601225.SH 陕西黑猫 | 100 | 29.229200 |
| 2026-12-21 | 601919.SH 中远海控 | 1100 | 17.627610 |

全部为 `range_pullback` 买入、0 卖出。账本有成交日、成交价、当时冻结工件 → **可重放反推**(第 4 节)。
在途单:12-31 close 的 601225 `profit_reduce_dynamic_lots` 卖 100 股(压力 29.98),按现口径 1-04 开盘 `next_open` 撮合 —— 若新口径先落地,这笔将成为第一笔走新撮合的单。

---

## 3. 设计:委托价 + 触达判定

### 3.1 委托价模型

计划新增三个字段(与既有字段并列,不改原语义):

| 字段 | 含义 | 取值规则 |
|---|---|---|
| `order_style` | 委托类型 | `limit`(默认)/ `market`(保留给特殊腿)/ `stop`(止损近似) |
| `order_price` | 限价委托价(Decimal,两位小数) | 见下表,取整到 0.01:tick=0.01,买向下、卖向上取整 |
| `order_validity` | 有效期 | `day`:当日有效,未触达即过期作废(下一轮 session 重出新单) |

`order_price` 定价表(全部来自既有价位字段,不新造语义):

| 腿 | 委托价 | 说明 |
|---|---|---|
| 买入开仓 open/add(`entry_band` 存在) | `min(reference_price, band_high)` 且 ≥ `band_low`;带内无解则不出单 | 挂当前参考价、不高于带顶;高于带顶的追高单直接不生成 |
| 兑现减仓 profit_reduce | `pressure`(压力位价) | 触压兑现;触压已发生(收盘触压)→ 挂 `current_price` 或 `pressure` 中不可低于当日可成交价者(由 round 时点决定) |
| 止损 / 失效 exit | `invalidation` | `stop` 语义:日线 low ≤ invalidation → 按 `min(invalidation, open)` 成交(跳空更差按开盘) |
| G3 正 T 买腿 / 反 T 卖腿 | 同 open/sell 规则;反 T 带 `buyback_commitment` | 未启用(观察期),接口预留 |

**硬校验**:`order_price` 必须落在当日涨跌停区间内(以昨收 ±10%/20%/30%/ST 5% 判定,复用 `execution_constraints.py` 的板块涨停幅度表);跌停卖单、涨停买单不生成(由 tradability 门兜底)。

### 3.2 触达判定规则(核心)

撮合时点不变(盘后 round,一日一批),**判定从「取基准价」换成「判 bar 是否触达委托价」**。设 `bar` 为对应交易日的日线(open/high/low/close):

**买入(限价 = P)**

| 条件(按序判定) | 结果 |
|---|---|
| `bar.open ≤ P` | **成交,成交价 = bar.open**(开盘跳空让利,优于限价) |
| `bar.open > P` 且 `bar.low ≤ P` | **成交,成交价 = P**(盘中触达) |
| `bar.low > P` | **流单**,`limit_not_touched`,不成交 |

**卖出(限价 = P)**

| 条件 | 结果 |
|---|---|
| `bar.open ≥ P` | **成交,成交价 = bar.open**(跳空高开更优) |
| `bar.open < P` 且 `bar.high ≥ P` | **成交,成交价 = P** |
| `bar.high < P` | **流单**,`limit_not_touched` |

补充:
- **止损单(stop)**:反向语义——买入止损?本系统止损全是持仓卖出:`low ≤ P` 触发,成交价 `min(P, open)`(跳空低开按开盘,承认更差);未触发不成交。
- **probe 批次不变**:probe 只有单点快照价(`probe@HH:MM`),无 high/low 可判,沿用现样(快照价 ± 滑点),文档中标注 `fill_model=probe`。
- **T+1 与非当日单**:触达判定与现有 `trade_date` 校验一致(`next_open` 批:order.trade_date < trade_date);carryover 批次同现有。
- **同一根 bar 多单**:先买后卖仍按 order 顺序现金/可卖量逐笔判(沿用 match_orders 顺序消费逻辑)。

### 3.3 成交价与成本口径

- 限价腿:`fill.price = 委托价或开盘更优价`,**不再叠 0.001 滑点**。
- `market` 腿(保留):沿用 `基准价 × (1±0.001)`。
- 费用不变:买佣金 0.00026(最低 5 元)+过户;卖佣金 + 印花税 0.0005。
- lot 成本 `cost_per_share` = `(成交额 + 买入费用) / 数量`(与现账本一致的口径,不新造)。
- fill 记录新增:`order_price`(挂单价)、`fill_model`(limit / market / probe);保留 `market_price`(基准价)作对照字段。

### 3.4 拒绝/未成交记账

新增 `FillRejection.reason_code` 取值(与既有 `price_above_band` 等并列,不改旧码):
- `limit_not_touched` —— 当日 bar 未触达委托价(流单,正常结果,不是错误);
- `order_price_out_of_limits` —— 委托价越涨跌停;
- `order_expired` —— 过期单被重放(防御)。

流单 = `FillRejection`(沿用既有通道,round 报告自动带出),**不产生 fill、不改账本、不改现金**。

### 3.5 撤单 / 改单

分两级,先做 1 再做 2:

**L1 会话级撤改(与现有多轮 session 架构契合,落地成本低)**
系统每交易日有多个 session(9:20 preopen、9:26 竞价、9:35/10:30/13:30/14:30 intraday、17:30 close)。当日有效单在**下一轮 session 重评时**可被:
- **撤单**:新会话判定该标的已不满足条件(如 invalidation 跌破、风险否决、预算撤回)→ 产出 `cancel` 意图,round 撮合时该 order 跳过(记 `cancelled_by_session`);
- **改价**:新会话重出同 order_id 的 `amended` 单,以最新委托价为准(仅当日、同 session 之前未成交)。
实现:round 在建 orders 批次时按 session 序生效「后一轮覆盖前一轮」的撤改事件(需要 round 读取当日全部 session 的 report,现结构已按日期聚合,改动集中)。

**L2 分钟级撤单回放(后置,research 口径)**
盘后用分钟线判「先触达成交、还是先触发撤单条件」——仅回测研究用,不进实盘链路。前提是先有 L1 的撤单条件定义。

**天然过期**:`order_validity=day` 下,未触达单当轮结束即作废,次日必须由新 session 重新出单——这正是 A 股「限价单当日有效、每天重挂」的真实语义,**不需要额外撤单动作也能保证不出现「陈年挂单」**。

---

## 4. 存量迁移:旧 4 笔重放

不黑改历史,流程分三步、产物留档:

1. **取原件**:4 笔各自的信号日冻结工件(plan 的 `entry_band`/`pressure`/`invalidation`/`reference_price`)+ 买入日 `daily_bars` 的 open/high/low。
2. **重放**:按 3.2 判触达——若买入日 `low ≤ order_price` 则能成交,算新成交价与成本;若 `open ≤ order_price` 按开盘价。
3. **对账与落档**:
   - 能成交且价差小 → 写 `cost_per_share` 新值,同步更新 lot 注释(迁移批次号);
   - 能成交但价差大、或**不能成交**(当日没触达)→ 不强行改成「不成交」(4 笔已是实账、且真实市场当时如何挂单不可考),而是**记差异表**并由人确认口径:推荐「重放价覆盖成本价,不能成交的笔保留原账本价并标记 `migrated_source=legacy_benchmark`」;
   - 差异表输出到 `data/reports/analysis/paper-price-migration-YYYYMMDD.md`(每笔:旧价/新价/是否触达/处理方式)。

原则:**迁移只动 `cost_per_share` 与备注,不重写成交日期/数量;过程全量留痕,可复核。**

---

## 5. 分期与验收

| 期 | 内容 | 验收 |
|---|---|---|
| **P1 触达撮合** | `order_price/order_style` 进计划与订单;match_orders 换触达判定;`fill_model` 落 fill;`limit_not_touched` 拒绝码;新口径单测矩阵 | ①买入三态(开盘优/盘中触/未触达)与卖出三态 + 止损跳空 + tick/涨跌停边界全过;②round 回归全绿;③对 12-31 601225 在途单演练 |
| **P2 存量迁移** | 重放 4 笔 + 差异表 + 人确认后落成本价 | 差异表逐笔可复核;`cost_per_share` 迁移后 = 重放算得值(或确认保留项) |
| **P3 会话级撤改** | 撤单/改价事件进 round;`cancelled_by_session` 记账 | 撤改场景单测;不改历史单 |
| **P4 分钟级撤单回放** | 分钟线回放触达 vs 撤单时序 | research-only 工件,不进账本 |

**并行对照**:P1 起每笔 fill 带 `fill_model`,老口径基准价撮合保留为 `baseline` 对照(只记不落账操作?不,P1 直接切新口径;对照由历史 4 笔+月度抽检脚本做)。切口径会在 round 报告里留 `min_cutover_date`。

---

## 6. 开放问题与风险

1. **成交率下降**:触达判定会让部分单子流掉(样本更真但更少),策略的样本期会被拉长——接受。
2. **复权口径**:`daily_bars` 为前复权(`adjust=forward`),委托价与 high/low 同口径比较(自洽);但**真实行情是未复权价**,除权日附近委托价的「档位」语义有偏差——一阶近似可接受,文档标注;除权日委托价建议按除权因子折算提示(暂不做)。
3. **probe 单点价**:分钟级 probe 只有单价快照,不参与触达判定(维持现状),是否升级为分钟 high/low 判定留 P4。
4. **G3/G4**:观察期未启用;接口按 3.1 预留,不单独做。
5. **止损近似**:A 股无限价止损单(实盘多为条件单/盯盘),`stop` 语义是模型近似;文档如实标注 `fill_model=stop_approx`。
6. **DB 与账本改动**:P2 迁移只改 `cost_per_share` 字段,需一次全量备份(`data/backups/`)后再写。

---

## 7. 代码落点(实施时按此改)

| 改造点 | 文件 | 备注 |
|---|---|---|
| 计划加 `order_price/order_style/order_validity` | `panfeng/portfolio/t1.py`(build_t_action_plan) | DTO 同步 `contracts`/schema |
| 订单带委托价 | `panfeng/execution/orders.py`(PaperOrder) | 新增字段,`limit_high/low` 保留兼容 |
| 触达判定 + 流单 + fill_model | `panfeng/execution/broker.py::match_orders` | 核心改动;+ 拒绝码常量 |
| 会话撤改事件 | `panfeng/execution/round.py` | P3 才做 |
| 迁移工具 | 新增 `tools/migrate_paper_costs.py`(P2) | 只读工件→差异表→确认后写账本 |
| 回归测试 | `tests/test_execution_broker.py`(新增触达矩阵)、round 测试 | P1 全绿为门 |
