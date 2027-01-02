# 模拟盘限价委托与触达撮合方案(交易价格改造)v2

> 日期:2027-01-02(初版);同日 v2 修订
> 修订原因:按独立评审(Gemini)逐条对照代码核实后修订——**4 项阻塞级(P0)、3 项重要缺口(P1)、若干勘误全部成立**,照单重写关键设计;每条核实的证据清单见附录 A。
> 性质:**方案 + 实施路线**(本文只定义口径与改造设计,不修改业务代码、不动账本)。
> 纪律:`research-only` / `fail-closed`(未触达即未成交,不猜价、不补价)。引用的源码位置与数字均为 2027-01-02 本地实测。

---

## 0. 要解决的问题(一句话)

当前虚拟盘的成交价 = **决策窗口的基准价(次日开盘 / 当日收盘)± 固定 0.1% 滑点**。它回答「方向对不对」,但**回答不了「这个价格真实市场给不给」**:没有委托价、没有触达判定、没有流单。口径必须先改,实盘指导才有意义。

---

## 1. 一页总览:现状 vs 目标

| 维度 | 现状(2027-01-02) | 目标(本方案) |
|---|---|---|
| 成交价来源 | 基准价(`open`/`close`)× (1±滑点 0.001) | **限价委托价触达**:开盘优于限价按开盘,否则 high/low 触达按委托价 |
| 有没有委托价 | 只有 band 检查(基准价超出 `limit_high/limit_low` 即**拒单**),不是挂单 | 计划带 `order_price`(限价),订单带同一委托价,撮合按触达判定 |
| 未触达怎么办 | 不存在(基准价永远「成交」) | **流单**:记 `limit_not_touched`,不成交、不扣钱、不改仓;**且终态化防重扫** |
| 滑点 | 固定 0.1%,两条腿都叠 | 限价腿**不叠滑点**(成交价=委托价或更优);`legacy_close`/`probe` 腿维持原口径 |
| 撤单/改单 | 无 | 当日有效单天然过期;**仅开盘前撤改**(无分钟线时严格无歧义);盘中撤改并入分钟线期 |
| 已落账 4 笔 | 旧口径(12-24 carryover 补结算) | **不动历史账本**;只读重放出对照报告 + `min_cutover_date` 硬切新口径(第 4 节) |

**v2 最重要的范围收窄**:限价触达 P1 **只对 `previous_close` 批次**(T-1 17:30 决策 → T 日全天有效)启用;当日 `preopen`/`intraday` 单维持现有「收盘价基准」(`fill_model=legacy_close`),等分钟线期(P4)才升级——理由见 3.2 的 session 分层(防未来函数)。

---

## 2. 现状盘点(2027-01-02 实测)

### 2.1 撮合链路(修正主链路归属)

1. **计划层**(主链路,非 `t1.py`):
   `panfeng/risk/action_plan.py`(build_action_plan)→ `panfeng/reports/execution_plan.py`(project_execution_plan) → `panfeng/automation/v2_pipeline.py`;
   另有 `panfeng/automation/stop_exit.py`(stop_exit / position_stop_reduce)与 `panfeng/automation/profit_reduce.py`;
   `panfeng/portfolio/t1.py::build_t_action_plan` **只负责 G3 正 T / 反 T 两腿**。
   字段:`entry_band{low,high}`、`pressure`、`invalidation`、`no_chase`、`trigger_price`、`order_side`、`executable`。
   **注意**:`ExecutionPlan.trigger_price = action_plan.current_price if entry_band is None else entry_band[0]`(execution_plan.py:230-232)——有 band 时**恒等于 band_low**;`ExecutionPlan` **没有** `current_price` 字段。
2. **订单层** `panfeng/execution/orders.py`(`PaperOrder`):`limit_low/limit_high` 取自 `entry_band` 两沿;`reference_price = plan.trigger_price`(orders.py:903);订单号 `_order_id` 为内容哈希(含 report_id / session / trade_date / symbol / side / intent / quantity / limit_low / limit_high)。
3. **撮合层** `panfeng/execution/broker.py::match_orders`:
   - `market_price = bar.price_for(fill_basis)`;买 `price = market_price × (1+0.001)`,卖 `× (1−0.001)`;
   - band 检查是**拒单**不是挂单:买 `market_price > limit_high` → `price_above_entry_band`(broker.py:95;不是 `price_above_band`),卖 `market_price < limit_low` → `price_below_exit_band`;
   - 既有门:`tradability`(停牌/封板 refuse_untradable)、T+1 `sellable`、现金。
4. **轮次层** `panfeng/execution/round.py`(盘后一轮):匹配批序 **carryover → previous_close → same_day**;每批 `build_paper_orders` 后 `_state_after_reservations` 按 orders **预占**现金/风险/槽位(匹配在预留之后,见 3.2-6);`next_open` 批次当前传 `bars=close_bars`(非 `fresh_bars`)。
5. **结算对账** `panfeng/execution/settlement.py::CashReconciliation`:broker 的 `Fill.cash_impact` 必须与账本重放现金一致,容差按每笔分钱级;`settled` 的现金算式 = `−(fill.price×qty + fee)`——**限价腿改价后这条链必须跟着动**(见 3.3)。

### 2.2 价格语义的四个缺陷(同 v1)

1. **见证价成交**:基准价到就成交,不看当日 high/low;
2. **滑点是拍脑袋常数**:0.001 与真实盘口无关,限价腿也照样叠;
3. **band 只做拒单**:`entry_band` 是「可接受区间」,不是「挂单位」;
4. **没有未成交与撤改**:无「挂了没成」和「不想等了撤掉」两个状态。

### 2.3 已落账 4 笔(修正:全部 intraday 决策,12-24 才补结算)

| 买入日 | 代码 | 数量 | 成本(cost_basis,不含费) | 来源会话 |
|---|---|---|---|---|
| 2026-12-17 | 601000.SH 唐山港 | 500 | 5.125120 (=5.12×1.001) | 12-17 intraday(09:48 决策) |
| 2026-12-17 | 600018.SH 上港集团 | 2800 | 5.895890 | 同上一会话 |
| 2026-12-17 | 601225.SH 陕西黑猫 | 100 | 29.229200 | 同上一会话 |
| 2026-12-21 | 601919.SH 中远海控 | 1100 | 17.627610 | 12-21 intraday(14:42 决策) |

- 4 笔 `fill_basis = close`(当日收盘价成交,`executed_at` 14:57 收盘集合竞价),**全部在 2026-12-24 的 paper round 里由 carryover 补结算**(12-17/12-21 当时的 round 因故未结算)。这条实证两件事:(a) carryover 承担「补漏结算日」的真实职责,不能一刀切掉;(b) 全部来自盘中决策 → 印证 3.2 的 session 分层是硬约束。
- 在途单:12-31 close 的 601225 `profit_reduce_dynamic_lots` 卖 100 股(pressure=29.98,current_price=30.06)。**该报告已带 .sha256 冻结、不含新字段**——按 3.1 的回退规则处理。

---

## 3. 设计:委托价 + 触达判定

### 3.1 委托价模型(v2:每个腿的确定性公式)

计划新增三个字段:

| 字段 | 含义 | 取值 |
|---|---|---|
| `order_price` | 限价委托价(Decimal,两位小数) | 见下表;最终必须满足 `ceil_tick(band_low) ≤ order_price ≤ floor_tick(band_high)`(buy 时),取不到合法 tick 则**不出单**(fail-closed) |
| `order_style` | 委托类型 | `limit`(默认)/ `market`(止损已触发清仓等)/ `probe` |
| `order_validity` | 有效期 | `day`:当日有效,未触达即过期作废 |

**前置数据修补**(v2 新增,不做则定价公式取不到值):

- `ExecutionPlan` **显式补 `current_price`**(来源 `action_plan.current_price`;`trigger_price` 保持原义不动)——否则「参考价」拿到的恒是 `band_low`,按此挂单 600018/601919 等会未触达(评审 P0-4 实证)。

**每个腿的确定性定价表**(v2 补全,不留空白):

| 腿 | 委托价/委托语义 | 说明 |
|---|---|---|
| 买入 open / add(有 `entry_band`) | `limit` = `clamp(round_tick(current_price), ceil_tick(band_low), floor_tick(band_high))` | 挂当前参考价、不高于带顶;`current_price` 在带外则贴带边;`current_price` 缺 → fail-closed 不出单 |
| 兑现减仓 `profit_reduce` | `limit` = `pressure`;**`pressure is None` 时 → `current_price`** | `profit_reduce` 在 pressure 缺失(top_structure+high_position)也可触发(profit_reduce.py:157 `if pressure is not None and pressure > 0`),必须有 fallback。12-31 的 601225 公式写死:**挂 `pressure=29.98`** |
| 止损 `stop_exit` / `position_stop_reduce` | **已触发破位裁决的单 = `market` 语义**(T 日开盘/收盘基准,现口径),**不进限价触达** | 它们出的时机就是「已经跌破了」(`exit_available`);若还要求 T 日 `low ≤ invalidation` 才成,高开反抽就流单不清仓——语义颠倒。`stop_exit.py` 的 `invalidation: None`(173/393 行)也印证这腿没有可挂的失效价 |
| G3 正 T / 反 T 两腿 | 同 open/sell 规则;反 T 带 `buyback_commitment` | 观察期未启用,接口预留 |
| **`position_stop_reduce`** | 同 stop_exit -> `market` | v1 定价表漏了这个腿(v2 补上) |

**止损新挂(`stop` 条件单)不做进 P1**:本系统止损都是「已触发后出清仓计划」模式,不存在事先挂好的止损单;`order_style=stop` 只留枚举位,不实现条件单语义(避免又是近似)。

**冻结工件回退**:`build_paper_orders` 遇到**缺 `order_price/order_style` 的旧报告**(如 12-31 已冻结的 601225) → **按现口径 `legacy_close/next_open` 成交并标 `fill_model=legacy_benchmark`**。不回填、不重写冻结工件(sha256 已锁)。

### 3.2 触达判定(v2 核心修订:session 分层 + 终态化)

**session 分层(防未来函数,评审 P0-1)**

| 批次 | 决策时点 | 新口径 | 理由 |
|---|---|---|---|
| `previous_close`(T-1 17:30 单) | T 日前夜 | **限价触达**:T 日全天 (open, high, low) | 因果成立(决策在 T 日开盘前),全天有效 |
| 当日 `preopen`(09:20 跑,09:26 后下单) | 当日开盘前但已在 09:25 集合竞价之后 | **维持现口径 `legacy_close`** | 竞价已结束,「开盘价」不可用(不能用 bar.open);日线 high/low 含开盘前时段会前视 |
| 当日 `intraday`(09:35/10:30/13:30/14:30) | 盘中 | **维持现口径 `legacy_close`** | 用全天日线的 open/high/low 判触达 = 用尾盘决策吃早盘价,**未来函数**;要升级必须用 `minute_bars` 截 `timestamp ≥ decision_at` 的子窗口(并入 P4) |

`next_open` 批次(**= previous_close 批次**)现在 `bars=close_bars`(require_fresh_close=False),改触达判定后**必须改用 15:05 后新鲜日线 `fresh_bars`**(评审 P0-1 配套)——否则拿的是盘中旧快照的 high/low。缺新鲜日均线 → 该标的按既有 `bar_missing` 拒单(fail-closed),不降级 guesses。

**触达规则(只适用于 `limit` 腿 + `previous_close` 批)**

买入(限价 = P):

| 条件(按序) | 结果 |
|---|---|
| `bar.open ≤ P` | 成交,价 = `bar.open`(跳空让利) |
| `bar.open > P` 且 `bar.low ≤ P` | 成交,价 = `P`(盘中触达) |
| `bar.low > P` | **流单** `limit_not_touched` |

卖出(限价 = P):

| 条件 | 结果 |
|---|---|
| `bar.open ≥ P` | 成交,价 = `bar.open`(跳空更优) |
| `bar.open < P` 且 `bar.high ≥ P` | 成交,价 = `P` |
| `bar.high < P` | **流单** `limit_not_touched` |

**流单终态化(评审 P0-2,必须先做)**

- 现状漏洞:`_collect_carryover`(paper_round.py:139)回扫过去 `CARRYOVER_LOOKBACK_DAYS`(5)天带 fillable plan 的报告;`_has_fillable_plan` 只看报告冻结的 plan 是否可执行;去重靠 `known_order_ids`(只认 `portfolio_transactions.source_action_id`,**流单不入账本**)→ 一笔流单会被 T+1…T+5 **反复抓出**,每轮 `build_paper_orders` + `_state_after_reservations` 又占现金/风险预算/槽位,把当日真该下的新单拒掉(`insufficient_cash` 等)。
- 修法(二选一,推荐 A):
  - **A. 日级终态门**:carryover 只在「该 entry_date 还没有成功结算的 round」时抓(检查 `data/reports/v2/<entry_date>-paper/paper_round.json` 是否已完成 + 该报告批次已出现在对应 round)。有完整 round 的日期,其报告**永不重扫**。
  - **B. 订单级终态**:新增「终态记录」(流单/成交/拒单均落终态,不依赖 transactions);carryover 排除已有终态的 order_id。
- 同日内同理:`previous_close` 批的流单**必须在当日 round 结算后释放预占**——现结构是「先全量 build+reserve 再 match」,流单资金当天仍被占,会挤掉 preopen/intraday 批;需匹配后按实际成交重算预留(或把预留挪到 match 之后按成交记账)。
- 「流单」的 `FillRejection` 落在 round 工件里,`reason_code=limit_not_touched`;**不产生 fill、不改账本、不改现金**;当日 round 结束即终态。

**顺序修正(评审 P2)**:预算优先级是**卖先买后**(`budget.py::_budget_priority`:EXIT/REDUCE=0),不是「先买后卖」——round 批序 carryover → previous_close → same_day,卖单回款释放现金给后续买单。

**tick 边界**(评审 P2):`band_low` 向上取整到 tick、`band_high` 向下取整到 tick,再求交;无解不出单。`current_price` 引用 `action_plan.current_price`(未复权前复权同口径,见 6-2)。

### 3.3 成交价、成本与对账(v2 修正)

- 限价腿:`fill.price` = 委托价或开盘更优价,**不叠 0.001 滑点**;`legacy_close`/`probe` 腿维持现口径。
- **fee 基数 = 实际成交价**,不是 `market_price`;`cash_impact` 用零滑点口径(不能把带滑点的 `policy` 直接传给 `buy_cost/sell_proceeds`)——否则 `CashReconciliation`(settlement.py:144,drift > 容差即抛 `SettlementError`)直接炸。**P1 必须同步改 broker 的 `notional/price/fee/cash_impact` 一组算式并过对账测试**。
- `orders.py` 买入校验补 `invalidation < order_price`(现只查 `invalidation < band[1]`)。
- 下单预留资金/风险按 **`order_price`(零滑点)** 口径做 `cash_impact`(与成交一致,保证预留=实际花费)。
- **成本字段名与口径更正**:`position_lots.cost_basis`(不是 `cost_per_share`)——值是 **lot.price,即不含费的成交价**(`601000 5.125120 = 5.12×1.001`,不含 5 元佣金)。v1 写「(成交额+费用)/数量」是错的,以本条为准。

### 3.4 记账、拒绝码、订单号

- `Fill` 新增 `order_price`、`fill_model`(统一枚举:`limit` / `legacy_benchmark` / `probe`;`stop_exit` 的 market 语义 = `legacy_benchmark` 内的 market 批,不新造枚举);`market_price` 保留作对照列。
- 拒绝码(全新,复用现有通道):`limit_not_touched`、`order_price_out_of_limits`、`order_expired`;**不改**现有 `price_above_entry_band` / `price_below_exit_band` / `session_bar_missing` 等。
- **`_order_id` 纳入 `order_price`**（该单内容已变,哈希必须跟着变;旧单 id 不复用)→ `PaperOrder.from_dict`/`Fill.from_dict` 对旧行缺省 `order_price=None` 向后兼容。

### 3.5 撤单 / 改单(v2 重设计:不是「同 order_id 重出」)

v1 的「新会话重出同 order_id 的 amended 单」**不可行**:`_order_id` 是内容哈希含 report_id/session(orders.py:1132),reconcile 还禁止同一 order_id 跨 batch。改为:

- **契约**:撤单/改价是**显式事件**,不是重发单——新会话产出 `order_amend{parent_order_id, action: cancel|amend, new_order_price}`;amend 生成新 order_id 并挂 `parent_order_id`;reconcile 白名单识别「父单被 amends 替换」,不报 violation。
- **时序边界(重要)**:没有分钟线时,**严格无歧义的撤改只有「开盘前」**:T-1 close 出的 `previous_close` 单 → T 日 `preopen`(09:20)会话可以撤/改(开盘前,单未进市)。**盘中撤改(09:35 后)无法用日线判「先成交还是先撤」→ 并入 P4 分钟线期**。
- **天然过期保留**:`order_validity=day`,流单当轮作废、次日新 session 重出新单——这就是 A 股「限价单当日有效每日重挂」的真实语义。

---

## 4. 存量迁移(v2 修正:不动历史账本)

**v1 的「改 cost_basis」作废**——三条硬约束(评审 P0-3,全部核实):

1. `position_lots` 是**派生表**:`PortfolioRepository.save()` 每次 `DELETE FROM position_lots` 再按 `portfolio_transactions` 重放 INSERT(account.py:249)→ 改了会被下一次 save 冲掉;
2. `portfolio_transactions` **不可变**:事实字段(price/fee 等)有哈希冲突拦截,`revise_annotations` 明确拒绝改价(account.py);
3. 改 `price` 会连锁改 `fee`、现金重放一致性(account.py:86 校验)、`total_equity`/`peak_equity`/`used_risk_budget` 以及按 price 哈希的 `transaction_id`。

**新 P2 方案**:

1. **只读重放对照报告**(工具脚本 → `data/reports/analysis/paper-price-migration-20270102.md`):用 4 笔各自的冻结工件(entry_band/trigger_price/invalidation)+ 买入日日线,按 3.2 判「若当时是限价单会不会成交、什么价」;输出 旧价 vs 重放价、是否触达、差额;
2. **历史 4 笔保留原账,不重写**(`cost_basis` 5.125120 等原值不动),报告中逐笔注明「旧口径成交,migrated_source=legacy」;
3. **口径硬切**:账本按 `min_cutover_date`(首笔走新口径的成交日,建议 P1 上线后首个新成交)划断——此前的成交全是旧口径、此后的全是新口径,不做新旧混算的「假精确」。

---

## 5. 分期与验收(v2 调整)

| 期 | 内容 | 验收 |
|---|---|---|
| **P0 前置(并入 P1 开工) | ① `ExecutionPlan` 补 `current_price`;② 流单终态化 + carryover 只补未结算日;③ `next_open` 批切 `fresh_bars`;④ `ExecutionPlan` 定价表落地(3.1 每腿公式) | 每条都有回归用例:缺 current_price fail-closed、流单不重扫、fresh bar 缺失拒单 |
| **P1 限价触达(只 previous_close)** | `order_price/order_style` 进计划订单;match_orders 触达判定(仅 limit 腿);`fill_model`/拒绝码;fee/cash_impact 零滑点联动;tick/涨跌停边界 | 买入三态 + 卖出三态 + 流单终态 + tick 取整边界 + 对账 `CashReconciliation` 过;round 回归全绿;`test_paper_broker.py` / `test_paper_orders.py` / `test_paper_round.py` / `test_paper_settlement.py` 新增用例 |
| **P2 存量对照** | 只读重放对照报告(不动账本) + 差异表 | 4 笔逐笔可复核,报告落档 |
| **P3 开盘前撤改** | `order_amend{cancel/amend}` 事件 + reconcile 白名单;仅 preopen 撤销/改 previous_close 单 | 撤单/改价场景用例;reconcile 不报 violation |
| **P4 分钟线与盘中** | intraday/preopen 触达改用 `minute_bars`(decision_at 后子窗口);盘中撤改;分钟级回放 | research-only 工件,不进账本 |

---

## 6. 开放问题与风险(v2 更新)

1. **成交率下降**、样本变稀——接受。
2. **复权口径**:`daily_bars` 前复权;委托价/触达同口径自洽,但交易所涨跌停按**未复权昨收**算,除权日有偏差——一阶近似,文档标注,不承诺精确。
3. **涨跌停校验缺数据前提(评审 P1-6)**:`load_session_bars` 不查 `prev_close`(SessionBar.prev_close 恒 None)、`board_of` 依赖外部 `is_st`(PaperOrder/SessionBar 无 ST 标记)、ETF/新股涨跌停规则未建模——**P1 不做「计划层涨跌停硬校验」**,依赖现成 `tradability` 门(收盘涨停池拦截);`order_price_out_of_limits` 只对「明确有 prev_close 的快照」生效,缺数据 → 不校验也不造假(记录 unknown)。
4. **probe 单点价**:维持现样(快照价,不参与触达判定)。
5. **G3/G4**:不单独做,接口预留。
6. **止损**:本系统止损只有「已触发后清仓计划」(market 语义),不实现条件单——避免又一个近似。

---

## 7. 代码落点(v2 修正)

| 改造点 | 文件(实测确认) |
|---|---|
| 计划补 `current_price`/`order_price`/`order_style`/`order_validity` | `panfeng/reports/execution_plan.py`(project_execution_plan)、`panfeng/risk/action_plan.py`、`panfeng/automation/v2_pipeline.py`、`stop_exit.py`、`profit_reduce.py` |
| 订单层委托价字段 + `_order_id` 纳入 order_price | `panfeng/execution/orders.py`(PaperOrder、build_paper_orders、_order_id) |
| 触达判定 + 流单码 + fee/cash_impact 零滑点 | `panfeng/execution/broker.py::match_orders` |
| 终态化 + carryover 门 + fresh_bars | `tools/paper_round.py`(_collect_carryover)、`panfeng/execution/round.py` |
| 撤改事件 | `round.py` + `reconcile.py`(P3) |
| 迁移对照工具 | 新增 `tools/paper_price_replay_report.py`(只读,P2) |
| 回归测试 | `tests/test_paper_broker.py`、`test_paper_orders.py`、`test_paper_round.py`、`test_paper_round_carryover.py`、`test_paper_settlement.py`、`test_paper_reconcile.py` |

---

## 附录 A:独立评审逐条核实记录(2027-01-02)

| 编号 | 评审意见 | 核实 | 证据 |
|---|---|---|---|
| P0-1 | 盘中单用全天日线判触达=未来函数;next_open 应换 fresh_bars | **成立** | 4 笔实账全来自 intraday 会話(12-17 09:48 / 12-21 14:42);preopen 09:26:53 在集合竞价后;round.py:1014 next_open 传 `bars=close_bars` |
| P0-2 | 流单 + carryover 5 日重扫 → 重复占额挤掉新单 | **成立** | paper_round.py:139 `_collect_carryover` 扫 `CARRYOVER_LOOKBACK_DAYS` 天 fillable plan;known_order_ids 只认已成交 source_action_id;`_state_after_reservations` 在 match 前预占 |
| P0-3 | 改 cost_basis 冲突账本不变量 | **成立** | 列名 `cost_basis`(002_portfolio.sql:44);save DELETE+重建(account.py:249);`revise_annotations` 拒改价;改价连锁 fee/cash/transaction_id |
| P0-4 | 定价来源脱节:trigger_price=band_low;stop_exit invalidation=None;漏 position_stop_reduce;pressure=None 可触发;12-31 冻结无新字段 | **成立** | execution_plan.py:230-232;orders.py:903;stop_exit.py:173/393(grep `"invalidation": None`);profit_reduce.py:157;12-31 report 有 .sha256 |
| P1-5 | 限价去滑点需与 CashReconciliation 联动;fee 基数改实际价;补 invalidation<order_price | **成立** | settlement.py:144 CashReconciliation(drift>tolerance 抛);broker.py:546-567 cash_impact 用带滑点 policy |
| P1-6 | 涨跌停校验缺 prev_close/is_st/复权口径 | **成立** | round.py 全文无 prev_close;board_of 需外部 is_st;daily_bars 前复权 |
| P1-7 | P3 撤改低估:每 session 只取候选[-1];_order_id 含 session;reconcile 禁同 order_id 跨批 | **成立** | paper_round.py:94 `candidates[-1]`;orders.py:1132 _order_id 哈希;3.5 已重设计 |
| P2 | 主链路是 action_plan→execution_plan→v2_pipeline;测试名 test_paper_*;拒单码名;fill_model 枚举统一;先卖后买;tick 边界 | **成立,已改** | 见 2.1/3.1/3.2/3.4/5/7 |

**评审未提、本次核实新发现**:4 笔实账是 12-24 的 round 用 carryover 补结算的(12-17/12-21 当时的 round 没落账)——carryover 的「补漏结算日」职责必须在终态化方案里保留(只堵「已结算日的流单重扫」,不堵「未结算日的补扫」),已写入 3.2。

---

## 附录 B:P0/P1/P2 实施纪要(2027-01-02,分支 limit-order-pricing)

**落地范围**:P0 前置 + P1 限价触达(仅 previous_close/next_open 批)+ P2 只读重放对照。P3/P4 未动。

**改动的文件**:
- `panfeng/reports/execution_plan.py`:ExecutionPlan 加 `current_price/order_price/order_style/order_validity`(`to_dict` 仅非 None 输出);新增 `_limit_order_terms`(§3.1 定价表,tick 取整 ceil/floor)。
- `panfeng/execution/orders.py`:PaperOrder 加 `order_price/order_style`;build 对 limit 腿按 order_price 预留(零滑点 cost/risk,校验 `invalidation < order_price`)、缺价拒 `order_price_missing`;`_order_id` 仅在 limit 腿纳入 `order_price`(legacy 单 id 逐字节不变)。
- `panfeng/execution/broker.py`:match_orders 增 limit 触达判定(仅 `fill_basis=next_open` 且 `order_style=limit`),买/卖三态 + `limit_not_touched` 终态拒绝;limit 腿成交不叠滑点;Fill 加 `order_price/fill_model`。
- `panfeng/execution/round.py`:build/match 交错(建一批→批一批),新增 `_state_after_fills`(只按成交扣现金/风险/槽位,流单释放预留);`next_open` 批 `bars` 由 `close_bars` 换 `fresh_bars`。
- `tools/paper_round.py`:`_collect_carryover` 加终态化 — `_terminal_report_ids` 读出含 `limit_not_touched` 的报告并跳过重扫;其它拒绝(如 session_bar_missing)保持可重试。
- `tools/paper_price_replay_report.py`(新增,P2 只读):对已落账 4 笔做反事实重放,输出 `data/reports/analysis/paper-price-migration-<date>.md`。
- 测试:`tests/test_paper_limit_touch.py`(20 例)、`tests/test_paper_price_replay.py`(2 例)。

**实施中的口径落地 / 与正文的细微差别**:
1. `order_style` 落地枚举 = `limit` / `market` / None(legacy);`probe` 只是 `fill_model` 取值。`fill_model` = `limit` / `legacy_benchmark` / `probe`。
2. G3 正/反 T 两腿保持 legacy(§3.1 写了「同规则」;观察期未启用,单 plan 只有一个 order_price 表达不了两腿,先留 None 不猜)。
3. `order_price_out_of_limits` 未实现——`load_session_bars` 仍无 `prev_close`(§6-3 已列);涨跌停仍由 tradability 门兜底。
4. 流单终态化的判定 = `limit_not_touched` 拒绝(reading round artifacts),不是「日级 round 完成」——因为 12-17/12-21 的 round 当时跑过但全拒(session_bar_missing),12-24 的 carryover 才把 4 笔补成;只有 limit_not_touched 才是永久终态。
5. `_state_after_reservations` 保留(测试仍引用),round 内不再调用。
6. 反事实对照结果(4 笔,均 intraday→close basis,按 v2 公式):601000 委托 5.21/开盘成 5.18(账面 5.13);600018 5.95/5.90(账面 5.90);601225 29.30/29.30(账面 29.23);601919 17.66/17.66(账面 17.63)——全部触达,账面价均低于反事实价(旧口径的 0.1% 滑点 + 收盘价偶然性)。

---

## 附录 C:P3 实施纪要(2027-01-02,开盘前撤改)

**落地范围**:P3 全部 —— 事件模型 + round 集成 + reconcile 闭合 + carryover 终态化扩展 + 指令出口(CLI)。P4(分钟线、盘中撤改)未动。

**改动的文件**:
- `panfeng/execution/orders.py`:PaperOrder 加 `parent_order_id`(to_dict/from_dict 往返);新增 `build_amended_order`(新 order_id 把 parent id 纳入哈希;预留现金/风险按新价重算,reserve==booked 仍成立)与 `apply_order_amendments`(按 `(symbol, intent)` 寻址,cancel → 订单移除 + `order_cancelled` 订单层拒绝,amend → 订单原位替换为 successor);新增拒绝码 `order_cancelled`。
- `panfeng/execution/round.py`:run_paper_round 加 `amendments` 参数;`_screen_amendments` 先筛(trade_date 匹配、created_at 带时区且在当日 09:30 Asia/Shanghai 之前),过筛指令只应用在 previous_close 批;PaperRoundResult/工件加 `amendments{applied,ignored}`。
- `tools/paper_round.py`:读指令文件 `data/paper/amendments/<date>.json`(缺失=无操作,坏 JSON=报错);`_terminal_report_ids` 升级为 **plan 级全终态**判定(订单层拒绝含 `order_cancelled`、成交、`limit_not_touched` 均终态;`session_bar_missing` 保留重试机会)——比 P0/P2 版的「报告含一张终态单即跳过」更精确,混合报告不再被误杀。
- `tools/paper_amend.py`(新增,CLI):`list` 列 T-1 close 报告中可撤改的 plan;`cancel`/`amend` 写指令文件(窗口守卫:交易日 + 09:30 市场时间前;amend 校验 tick 对齐、band 内、方向;文件已存在即拒绝,绝不静默覆盖)。
- `reconcile.py` **零改动**:cancel 的 `order_cancelled` 走订单层 OrderRejection 通道,「一个 plan 一个结局」天然闭合。
- 测试:`tests/test_paper_amend.py`(19 例:successor 构造/方向与 band 轨/roundtrip、cancel/amend 应用与五类 ignored、时窗四拒绝、round 级 cancel 不成交且 reconcile 干净/amend 按新价零滑点成交/筛除指令留痕、终态化三场景)。

**实施中的口径落地 / 与正文的差别**:
1. **寻址用 `(symbol, intent)`,不是 `parent_order_id`**:订单在当日 17:30 round 才 build,盘前指令发出时订单 id 尚不存在,用户无法预知内容哈希;plan 级地址(T-1 close 报告里可见)是唯一稳定标识。同一 plan 第二条指令一律拒绝(歧义不执行)。
2. **amend 方向限定**(正文未限定,实施时加的保守轨):buy 只许改低、sell 只许改高——追价(buy 改高/sell 改低)是新的进攻决策,应走当日会话的新报告,不进改单通道;方向保守化同时保证 `risk_amount` 单调不增,round 预算状态无需重验。
3. **screening 双保险**:CLI 写入时守卫 09:30;round 消费时 `_screen_amendments` 再验一次(文件可能被手工改过)。after_market_open / 无时区 / 日期不符 / 不可读时间戳全部拒,留痕在工件 `amendments.ignored`。
4. **only previous_close**:carryover 批(各日自己的 close 已决)与当日批(盘中决策)的指令寻址不到订单,自然落 `order_not_found`;文档 3.5 的「仅开盘前撤 previous_close 单」语义成立。
5. 顺带修复既有缺口:`PaperOrder.from_dict` 丢失 `buyback_commitment`(to_dict 写、from_dict 不读)已补。
