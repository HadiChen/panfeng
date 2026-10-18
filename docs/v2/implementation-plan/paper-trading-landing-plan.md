# Paper Trading 落地清单（模拟盘自动闭环）

> 业务视角：把"会看盘、会写计划的研究系统"变成"能对模拟账户虚拟下单、撮合成交、算真实盈亏"的闭环系统。
> 目标用户：老大（验证策略真实性，再谈真金白银）。
> 编写：狗蛋，2026-10-16。所有现状描述均为当日代码/数据库实测，非推测。

---

## 0. 目标与边界

**Paper trading 的业务本质**（一句话）：

> 系统根据决策信号，对模拟账户 `paper-account-001` 虚拟下单 → 撮合成交 → 更新持仓/现金 → 产生可统计的盈亏与胜率 → 与信号、回测三方对账。

**明确不做**（硬边界，不变）：

- 不连券商、不接同花顺委托（老大既定决策"只研究不接"）。
- 不改 `configs/automation.yaml`（发布配置不得带活账户绑定，有测试钉着）。
- 不改 `configs/watchlist.yaml`（**发布基线**）。⚠️ 澄清：这**不是"标的池锁死"**——lifecycle 锁定的是"每份验收/回测证据**自带的** watchlist manifest 的 hash"（证据目录下独立 `watchlist.yaml`，且明确不得指向 `configs/watchlist.yaml`），改发布基线不影响已冻结证据复现（`task7-forward/input-slice-manifest.json` 原文：*"watchlist is now an independent local manifest... Expanding or editing the default pool no longer invalidates this frozen evaluation"*）。运行时/模拟盘应使用**独立 watchlist manifest**，见 PT-0 双模式。
- 不跑 `hithink-finance data sync/init`。

**验证阶梯定位**：本文档的 Paper trading 是"验证阶梯"第 4 级（沙盒撮合），
介于第 2 级 walk-forward 回测与第 5 级小资金实盘之间。**它不是为赚钱，是为证明"系统说的"和"账上发生的"一致。**

---

## 1. 现状盘点（2026-10-16 实测）

| 层 | 现状 | 判定 |
|---|---|---|
| 数据 | 日线 2022-01-04~2026-10-16（8 只 watchlist 股票各约 1450 根，连续无缺口）；指数/ETF/涨跌停池齐全 | ✅ 完整 |
| 策略 | 3 个真实策略 + 回测引擎，walk-forward 样本外已支持 | ✅ 可跑 |
| 决策 | 盘中/收盘 heartbeat 链路健康，多次 ready | ⚠️ 但 **`today_actionable` 历史 0 次**（signals 分类：reject 293 / watch_only 115 / tomorrow_confirm 62 / today_actionable 0） |
| 模拟账户 | `paper-account-001` 已建（cash 100000 / available 100000 / risk_budget 2000） | ⚠️ **空仓，从未动过** |
| 模拟交易脚手架 | `paper.py`（记录委托/报告）、`paper_evidence.py`（证据链/结算）、`portfolio/t1.py`（正T/反T腿状态机）、`tools/paper_settlement.py` 均已实现 | ⚠️ **未接进自动化流程**，仅是事后证据层/工具 |
| 执行计划 | 批次 24 已修"单一生产者"，报告 `execution_plans` 区块可逐标的产出含订单方向的计划 | ⚠️ 只有计划数据结构，**无"计划→委托单"的模块** |
| 真实持仓数据 | 库里 8 条 lot / 43 笔成交**全部来自真实账户导入对账**（`real-ths-account-001`），模拟账户名下零持仓 | — |

**关键事实**：模拟盘目前是"空壳账户 + 写好的记账工具"，缺的是把"信号→委托→撮合→持仓"这根线接起来的那一环，以及线上根本还没有可执行信号。

---

## 2. 缺口任务清单

按业务顺序排列。**PT-0 是"交易什么"的前提，PT-1 是"能不能成交"的前提**；两者不解决，PT-2~PT-5 全部空转。每项含现状、任务、验收标准、依赖。

### PT-0 标的池双模式（先定"交易什么"）

> 老大定调：模拟盘除不经过券商下单外，**其余规则应与真实交易完全一致**；且标的来源应有两个可切换模式，不被发布基线锁死。

**模式 1「我希望的持仓」**：老大手写一份自定义 watchlist（指定标的池），运行时指向它。
- 现状：底层 `build_signal_input.py` 已支持 `--watchlist` 传外部路径；但 **`tools/heartbeat.py` 硬编码读 `configs/watchlist.yaml`（第 112 行，无该参数）**，生产链换不了池。
- 任务：给 `heartbeat.py` 增加 `--watchlist` 参数（默认仍为 `configs/watchlist.yaml`，保持发布行为不变），贯通到 `load_watchlist` / universe manifest。
- 验收标准：传一份外部 watchlist，生产链产出的 universe manifest / 候选 universe 与所传文件一致；不传时行为与现状逐字节一致（回归）。

**模式 2「AI 选 / 大盘选股的最优持仓」**：选股器产出标的池，喂给同一管线。
- 现状：**系统无选股层**（生产代码 `screen/select/pick/rank` 零命中），现有 watchlist 是手写死的 8 只；信号/决策都只能在给定池内筛选，不能从全市场发现标的。
- 任务：新建 universe selection 层——按可复现规则（如板块代理 + 流动性/结构过滤）从 `daily_bars`/`index_daily_bars`/涨跌停池中筛出候选池，产出**带 version/path/SHA256 的独立 watchlist manifest**，经 point-in-time universe 快照落库后进入同一决策管线。
- 验收标准：选股器输出可复现（同输入同输出，含 digest）；产物 manifest 不指向 `configs/watchlist.yaml`；选股结果可通过 walk-forward 独立验证。

**共同原则**：两种模式都走"独立 manifest + 自帶 hash + universe 快照"，与冻结验收证据解耦；`configs/watchlist.yaml` 作为发布基线/默认池保持不动。

- **依赖**：无（最先做）。

### PT-1 让生产链能产出可执行信号（`today_actionable`）

- **现状**：分类逻辑要求日线 gate + 盘中 gate 双过才 `today_actionable`；历史 0 次达成，且当前 4 个板块全 `retreat`、market_state=weak。
- **任务**：诊断"从不出可执行信号"是**规则本身严格**还是**市场环境**所致。用 walk-forward 已验证正期望的 `ma5_pullback_right_side` 规则，对照生产链 gate，找出差异；必要时按批次文档口径调整 gate 或参数（不得为凑信号而放宽 fail-closed）。
- **验收标准**：在历史某段可复现数据上，生产链能产出至少 1 个 `today_actionable` 候选（有 entry_band / pressure / invalidation / executable=true），且该产出可被测试复现。
- **依赖**：无（根上前提）。**PT-1 不解决，PT-2~PT-5 全部空转。**

### PT-2 执行计划 → 委托单的桥

- **现状**：报告已有逐标的 `execution_plans`（含订单方向、size、entry 区间），但没有把计划转成一张标准化委托单（PaperOrder）的模块接入自动化。
- **任务**：新增"execution → paper order"投影：对每个可执行/需建仓动作，生成带方向、数量（100 股整数手向下取整）、价位带、时间戳的委托单对象，挂到 paper 账户。
- **验收标准**：给定一个可执行信号，能确定性地生成委托单；数量取整、预算约束（risk_budget）在生成时即被校验，超限拒单并记录 reason。
- **依赖**：PT-1。
- **状态**：✅ 已完成（2026-10-17）。新增 `panfeng/execution/orders.py`（包 `panfeng/execution/`），
  投影输入是**序列化的 v2 决策包**（`execution_plans` + `account_constraints` + `strategy_candidates`），
  输出 `PaperOrderBatch(orders, rejections)`；测试 `tests/test_paper_orders.py`（44 条，5 组变异验证）。
  要点：
  - 委托单 id 是**内容寻址**且**排除 `created_at`**——同一次决策重跑必须是同一张单，否则账面被静默翻倍。
  - 现金与 risk_budget 在**批次内累计消耗**：两笔各自买得起的单，放在一起不一定买得起。
  - 数量取 `min(budget.proposed_quantity, plan.size)`（账户层与计划层都同意的量），再按 100 股**向下**取整。
  - `research_only` 在 `PaperOrder.__post_init__` 里被钉死为 `True`：这是"不会通往真实下单"的唯一护栏。
  - T 动作（`positive_t`/`inverse_t`）**显式拒单**（`t_legs_require_leg_expansion`）而不是拆成半张单——拆腿是批次 7 的活。
  - 费率/滑点**不在此处重造**：复用 `panfeng/portfolio/budget.py` 的 `BudgetPolicy`（`buy_cost`/`sell_proceeds`），
    与预算层、t1 卖腿同口径。真值来源是账户绑定的 `budget_policy`
    （`configs/automation.local.yaml`：买 0.00026 / 最低 5 元，卖 0.0005，滑点 0.001）。
  - v1 `rows` 形状**不接受**：它不带 band/invalidation，无法陈述这笔单的现金风险，接受它就等于替它编。
    存量 `tools/paper_execute.py` 仍走 v1 形状，PT-5 接线时统一收敛到本模块。

### PT-3 撮合引擎（paper broker）接入行情

- **现状**：`backtesting/brokers.py` 的回测撮合是按历史 bar 的，非实时/收盘撮合。
- **任务**：实现收盘后按当日收盘价撮合的 paper 执行层（**最稳路径**，不依赖实时 tick，同同花顺 T+1 路数）。撮合规则复用回测 broker 已有约束：T+1 当日买不可卖、一字涨停拒买、一字跌停拒卖、费用与滑点可配。

> ⚠️ 费率口径更正（2026-10-17）：原计划写的"佣金万3 / 印花税千1"是旧口径。
> **以账户绑定的 `budget_policy` 为准**（`configs/automation.local.yaml`，与 `import_account` 对账所用的同花顺费率一致）：
> 买入 `0.00026`（佣金万 2.5 + 过户费 0.001%）、佣金最低 5 元、卖出 `0.0005`（印花税 0.05%）、
> 滑点 `0.001`。撮合层通过 `BudgetPolicy`（`buy_cost` / `sell_proceeds`）取用，**不得另设一套常量**。

撮合假设与拒单原因必须落盘，不可把无法成交算成成功交易。
- **验收标准**：委托单按收盘价撮合，产出成交记录（含费用）；涨跌停/T+1 触发时正确拒单并记账；同一委托重复撮合幂等。
- **依赖**：PT-2。
- **状态**：✅ 已完成（2026-10-17）。新增 `panfeng/execution/broker.py`，测试 `tests/test_paper_broker.py`
  （41 条，6 组变异验证）。
  要点：
  - **成交价是"什么时候知道的"问题，不是"哪个价方便"的问题**：
    - `close` 基准 = 当日收盘（14:57 收盘集合竞价），**只允许 `preopen` / `intraday` 轮的单用**——
      14:30 那轮的决策还赶得上尾盘集合竞价。
    - `next_open` 基准 = 次日开盘，**收盘轮（17:30）的单只能走这条**。
      收盘后 3 小时才产出的决策拿当天收盘价成交 = 拿到了当时不可能拿到的收益，
      这条门禁写在代码里（`decision_after_close`），不靠调度的人自觉。
  - 没有 bar 就没有成交（`session_bar_missing`）——无法成交绝不能记成已成交。
  - 价位带是"**不许追**"而不是"不许更便宜"：买在带下沿以下照常成交，买在上沿以上拒单
    （`price_above_entry_band`）；卖反过来。
  - T+1 按账本 `sellable_quantity` 校验（`t1_not_sellable`）；涨跌停/停牌**不自己算**，
    走生产口径 `panfeng/portfolio/tradability.refuse_untradable`（三值：未知既不拒也不放行）。
  - 幂等两道：`already_filled` 传已成交 order_id + `fill_id` 内容寻址（不含时钟）→
    重跑同一轮产出**同一个** fill_id，账本才能判重而不是静默翻倍。
  - **钱的口径**：`cash_impact` 直接用 `buy_cost` / `sell_proceeds`（与 PT-2 预留、预算层、
    t1 卖腿同一个函数），**在总额上取整一次**；`price` 是含滑点的建模价、刻意不取整——
    先对每股取整再乘 500 股会把不到一厘的误差放大成两毛五，表现为"预留的钱"和"记的账"对不上。
    有专门的边界测试钉住这点（`turnover 305.305 + fee 0.0793`：分项相加得 305.39，总额取整得 305.38）。
  - 成交**永远不会比委托单预留的更贵**（PT-2 按价格带上沿预留 = 最坏价），这个性质有测试。

### PT-4 模拟账户写回 + 风控联动

- **现状**：`paper-account-001` 只被"读"（现金/预算作约束），没有任何写持仓/现金/流水的路径。
- **任务**：接通账户写回：成交后更新现金、生成 `position_lots`（account_id=paper-account-001）、记录 `lot_consumptions`（卖出摊销）。下单前风控闸门联动：`risk_budget=2000`（单笔最大亏损额）进 sizing、`cash_reserved` 预留、最大持仓数、`position_cash_pct`。
- **验收标准**：一次完整"买→持有→卖"后，模拟账户 cash/持仓/成交流水与撮合结果逐笔一致；超预算/超持仓上限的委托被风控层拒单。真实账户（`real-ths-account-001`）数据**不受影响、不被写入**。
- **依赖**：PT-3。
- **状态**：✅ 已完成（2026-10-17）。新增 `panfeng/execution/settlement.py`，测试
  `tests/test_paper_settlement.py`（35 条，16 组变异全部被杀、0 存活）。
  要点：
  - **不新造记账**：`LotLedger` 是 lots / T+1 / 消耗 / 现金的唯一权威，本模块只负责把成交交给它、
    再把它说的落盘。`cash_available` 取账本自己的 `cash_balance`（importer 会拿这一列对账，
    从别处取值就是对不上账）。
  - **真实账户零污染是证明出来的，不是"应该"的**：`apply_settlement` 在写前/写后各数一次
    `holding_accounts` 里**所有其他账户**在四张表（`holding_accounts`、`portfolio_transactions`、
    `position_lots`、`lot_consumptions`）的行数，不等即抛错；`holding_accounts` 也在内，
    因为"账户行消失了"和"多出一个 lot"一样是污染。另有一条测试**故意**让写库碰到真实账户
    （monkeypatch `PortfolioRepository.save` 删掉一行），确认这道闸真的会响——
    没见过它响的闸门不能信。
  - **钱是两边算、对过才写的**：`fill.cash_impact`（`buy_cost` / `sell_proceeds`，总额取整一次）
    和账本的 `price×quantity ± 单独取整的 fee` 是两条取整路径，允许**每笔一分**的差；
    超出即 `cash does not reconcile`，一分钱都不写。差额 `cash_drift` 落在回执上，不藏着。
    有专门的用例让这个差额**不为零**（10.37×500×1.001 = 5190.185），否则夹具两条路径碰巧相等、
    对账形同虚设。
  - **重放不重复收钱**：已入账的成交（`fill_id` 已在历史中）不计进现金对账——否则重跑一轮
    就把同一笔买记两次，表现为"对不上账"。这是变异测试抓出的第一个真 bug。
  - **卖单不冒领开仓动作**：账本把 `source_action_id` 读成"**开这个 lot 的动作**"
    （T 的卖腿要消费自己买腿开的 lot）。卖单若盖上自己的 `order_id` 就永远匹配不到 lot，
    每笔卖出都会被拒，而且拒的理由是错的。故买单携带 `order_id`、卖单留 `None`，
    按 role + strategy 先进先出消耗；卖单自身的来路留在 fill 上，PT-5 从那里读。
    这是变异测试抓出的第二个真 bug。
  - **已承担的风险不许猜**：`used_risk_budget = Σ 持仓量 × risk_per_share`，`risk_per_share`
    是入参（止损距离），持仓缺它就 `SettlementError`——读成 0 等于把整份预算白送给下一轮；
    持仓平掉后归零。缺市值价同理拒绝。
  - **快照不许倒退**：`snapshot_at` 早于库里的账户快照即拒（重述会把现金/版本改回旧状态，
    下一轮再覆盖也不自知）。重复落同一批成交在**钱和 lot**上幂等（账本按 `transaction_id` 判重，
    `new_transactions` 为 0）；`version` 是"重述次数"计数器、每次 +1，这是刻意声明的语义。
  - 回执 `SettlementReceipt` 带 `new_transactions`（本次真正入账几笔，取写前/写后行数差）、
    `untouched_accounts`（其他账户的行数证据）与 `cash_drift`，可直接 JSON 落盘。
  - 入口 `settle_into_store()`：历史从库里读（`PortfolioRepository.save` 拒绝不完整历史，
    唯一完整的历史就是库里那份），调用方只给成交 + 市值价 + 每股止损距离 + 快照时刻。

### PT-5 调度执行轮 + 盈亏对账

- **现状**：盘中/收盘 heartbeat 只跑决策，无执行步骤。
- **任务**：决策后接执行轮（建议并入收盘轮：收盘重抓完整日线 → 决策 → 若有可执行信号 → 撮合 → 写回）。产出模拟账的**真实胜率/盈亏/最大回撤**，并与当日信号、walk-forward 回测三方对账。
- **验收标准**：连续 N 个交易日后，模拟账盈亏可由成交记录复算；信号中标记的可执行动作与模拟账实际成交一一对应（无"说了没做"或"做了没说"）；输出 paper 报告（复用 `paper_evidence.py` 证据链）。
- **依赖**：PT-4。
- **状态**：✅ 代码完成（2026-10-18），持续运行验收（"连续 N 个交易日"）待真实轮次累积。新增
  `panfeng/execution/pnl.py`（成交独立复算）、`panfeng/execution/reconcile.py`（三方对账）、
  `panfeng/execution/round.py`（收盘执行轮编排）、`tools/paper_round.py`（CLI）。要点：
  - **复算是自己算的，不是读账本的数**：`replay_pnl` 从交易流水重建每笔平仓交易（FIFO、
    按量分摊费用、份额锚定原始手数——同一 lot 无论卖出怎么拆分，每股分摊的费用恒定，
    最后一口吃掉精确残差，份额总和恒等于整笔费用）、已实现盈亏曲线、胜率与最大回撤。
    卖出超过持仓 = 流水断裂，直接报错而不是静默截断。
  - **对账把每个计划判成三类之一**：`executed`（计划→委托→成交）、`refused`（下单被拒或
    撮合被拒，带 reason——市场安静时拒绝是常态，不是违规）、`violation`。violation 四种形状
    全部点名：`signal_without_order`（说了没做）、`fill_without_signal`（做了没说）、
    `order_without_fill_outcome`（委托没了下文）、`order_without_signal`（无主委托）。
    `consistent` 就是"violation 为零"，不是"没亏钱"。
  - **时点纪律**：昨日 close 轮的决策只能以今日**开盘价**（`next_open`）撮合；今日
    preopen/intraday 的决策以今日**收盘价**（`close`）撮合，且 bar 的 `ingested_at` 必须
    ≥ 15:05（午间抓的半成品 bar 不许冒充收盘价）；**当日 close 报告绝不当日消费**——它的
    计划明天才轮到撮合，今天参与对账只会误报。价位带是"不许追"：close 冲出带上沿照样拒。
  - **账户状态以账本为真**：报告的 `cash_available` 与账本差超过一分即记
    `account_state_mismatch`，该报告的委托一个都不建（fail-closed）；成交与持有风险预算由
    `risk_per_share`（买入=成交价−计划失效价；老仓=档案 planned_invalidation 对当日 mark）
    重算，跌破失效价记 warning 并归零距离——报告必须浮出"已在止损下方"这一事实。
  - **入口**：`run_paper_round(store, calendar, trade_date, reports, previous_close, policy,
    max_positions, now, ...)`；CLI `tools/paper_round.py` 负责 run_dir 定位、sha256 sidecar
    校验、从 `automation.local.yaml` 读费率绑定、结果 JSON+MD 落盘
    （`data/reports/v2/<date>-paper/`）。收盘 automation 在 heartbeat 后追加调用即可接入。
  - **previous_close 报告不做账户状态核对（变异测试逼出来的设计修正）**：隔日重放时账本
    必然已前进（昨天的成交在里面），照 same-day 口径核对必然 mismatch，会把重放误判成
    `signal_without_order`。其计划仍由委托/成交结果正常对账——重放轮的委托在撮合层以
    `already_filled` 拒绝，幂等由内容寻址 id + 拒单保证，而不是靠跳过建单。
  - 测试 31+1 条（pnl 10 / reconcile 13 / round 9），变异 18/18 全杀、0 存活（含：FIFO→LIFO、
    费用分摊漂移、卖费漏计、桶泄漏、超卖截断、胜率虚高、四类 violation 弱化、容差放宽、
    consistent 硬编码、next_open→close、陈旧 bar 放行、mismatch 不拦截、买单风险归零、
    跌破止损静默、重放保护禁用）。
- **独立 review 修复（2026-10-18，共 7 项 Major + 1 Critical + 若干 minor）**：
  - **C：同日双批次风险/仓位双计**——preopen 与 intraday 两批委托各自以"全额剩余风险预算/
    空仓位"建单，两笔一起可静默花掉 2×risk_budget、开满 2×max_positions，全程无拒单。
    修复：建单按撮合顺序（previous→preopen→intraday）滚动预留（`_state_after_reservations`），
    后一批以"前一批已预留"的视图建单；账户状态核对仍用未滚动快照（所有同日报告描述同一
    快照，滚动视图会制造假 mismatch）。
  - **M：T+1 可卖数按快照时点粒度**——账本快照停留在上次结算时点，昨日买入的 lot 在今日
    建单时仍显示锁定。修复：`_paper_state_from_ledger` 按**本轮交易日**重算
    `sellable/locked`（T+1 是交易日属性）；broker/settlement 的权威 T+1 检查不变。
  - **M：`load_tradability` 外层 `except Exception` 静默吞错**——涨跌停/停牌闸门可能被
    无声关闭。修复：异常记入 `warnings`（"gate disabled"），不再无声。
  - **M：`load_session_bars` 多源行定价不确定**——同一 (symbol, date) 多行时哪行定价取决于
    数据库返回顺序，会破坏 fill_id 稳定性。修复：`ORDER BY thscode, ingested_at` 显式决胜
    （最新入库赢）；`ingested_at IS NULL` 视为坏行丢弃；单根坏 bar 逐标的跳过并记 warning，
    不再炸整轮。
  - **M：重放时已入账的卖单成交被重复计入 executed**——卖单 order_id 不进账本（账本把
    `source_action_id` 读作开仓动作），重放产生同 fill_id 的"幽灵成交"。修复：round 把账本
    已有的 transaction_id 集合传给 reconcile，账本已吸收的 fill 记入新 `replayed` 桶
    （可见、不重复执行、非 violation）；结算与滚动状态同步排除。
  - **M：结算 mark 用未过新鲜度检查的 bar**——修复：fresh bar 优先，无 fresh bar 的持仓
    仍结算但记 "settlement marks ... not ingested after 15:05" warning。
  - **M：reconcile 白名单缺 `hold`/`temporary_exit_watch`**——contracts 认可的动作会让整轮
    崩溃。修复：加入白名单（不 claim 交易），executable 的此类计划仍按 violation 点名。
  - **M：sha256 sidecar 缺失静默放行**——修复：缺 sidecar 的报告接受但在 warnings 明示
    "accepted unverified"；violations>0 时 CLI 退出码 2（automation 可感知）。
  - minor：卖出费末块吃精确残差（多块拆单份额和恒等于整费）、pnl 排序用解析后的 datetime、
    `Fill.from_dict` 缺 quantity/垃圾金额报带字段名的 ValueError、`Fill` 现金方向与 side 一致
    性校验、`PaperAccountState` 非负校验、`account_row_counts` 取证失败即拒绝（空洞证据不算
    证据）、CLI except 补 `SettlementError`、report symbol strip 归一、`_risk_per_share` 按
    `fill.report_id` 精确定位报告（两 session 不同失效价不再猜）。
  - 测试 31→42 条；修复变异 8/8 全杀（预留滚动禁用、bar 决胜退化、ledger-known 忽略、
    replayed 桶禁用、买卖现金方向校验删除、卖费残差删除、sidecar 静默）。
- **接线（2026-10-18）**：收盘 automation「模拟交易每日推进 17:30」prompt 追加第 4 步
  `tools/paper_round.py --date <当天>`（heartbeat 决策完成后串行执行），报告要求
  violations>0 必须原样列出。
- **真实演练首秀（2026-10-16 报告，8 个 no_action、0 成交）**：对账机制抓到第一个真实发现——
  `paper-account-001` 账户行还是 09-22 旧口径 `cash_reserved=0`，而决策口径已收口为
  `hard_risk_cash_reserve=10000`，intraday 报告被 state_mismatch 正确拦截。
  **待老大拍板**：把账本行的 cash_reserved 重述到 10000（一次性口径修正，走 repository.save
  全量重述，不动其他字段），之后该 mismatch 自然消失。

---

## 3. 建议实施顺序（三阶段）

| 阶段 | 内容 | 产出 | 业务意义 |
|---|---|---|---|
| **阶段 0** | PT-0 | 标的池可切换（模式1）/ 选股器（模式2） | 先定"交易什么" |
| **阶段 A** | PT-1 | 生产链产出可执行信号 | 有"该买哪个"才谈得上交易 |
| **阶段 B** | PT-2 + PT-3 + PT-4 | 信号→委托→收盘撮合→账户写回闭环 | 模拟盘能真的"买卖" |
| **阶段 C** | PT-5 + 持续运行 | 模拟账盈亏 + 三方对账 | 证明"系统说的=账上发生的" |

**节奏建议**：阶段 0/A 未跑通前，不投入 B/C。阶段 C 至少跑满 **3~6 个月模拟**，且与回测口径一致，才进入"小资金实盘"（验证阶梯第 5 级，1%~5% 仓位）。

**模拟盘铁律（老大定调）**：paper trading 除"不经过券商下单"外，**其余规则与真实交易完全一致**——T+1、涨跌停拒单、整百股整手、佣金/印花税/滑点、风控预算（risk_budget=单笔最大亏损额）、最大持仓数，一律不得为跑通而放宽。

---

## 4. Paper trading 跑通的总验收标准

满足以下全部，才算 Paper trading 闭环成立：

1. 标的池来源明确且可切换（模式1 自定义持仓 / 模式2 选股器），独立 manifest 自带 hash，与冻结验收解耦（PT-0）。
2. 生产链能周期性产出 `today_actionable` 信号（PT-1）。
3. 每个可执行信号都有对应委托单，撮合规则（T+1/涨跌停/费用/整手）正确执行（PT-2/3）。
4. 模拟账户 `paper-account-001` 的现金、持仓、成交与撮合结果逐笔一致，风控预算生效（PT-4）。
5. 模拟账胜率/盈亏可由成交记录独立复算，且与信号、回测三方对账无"说了没做/做了没说"（PT-5）。
6. 除"不接券商"外，其余交易规则与真实交易一致（模拟盘铁律）。
7. 真实账户数据零污染；`automation.yaml` 零改动；`configs/watchlist.yaml` 发布基线不动；无券商连接路径。

---

## 5. 附：walk-forward 回测结论（支撑"值得接 Paper"）

- 口径：`ma5_pullback_right_side`，2022-01-04~2026-10-16，train=504/test=126 天滚动，8 只 watchlist 股票组。
- 结果：87 笔样本外交易，总胜率 **34.5%**，5 个测试窗口收益**全正**（+13.5/+1.8/+22.9/+25.4/+5.9%），单段最大回撤 5.0~14.2%，复利累计约 **+88.5%**。
- 画像：**低胜率、正期望**（趋势策略典型：亏小赚大）。
- 局限（回测自认）：日线撮合是代理，不能证明盘中信号/成交质量；无 ST 过滤；10% 涨跌停为保守代理；research-only 无实盘路径。
- 业务解读：**支持"继续往下接 Paper 验证"，不支持"直接上真钱"**——低胜率意味着实盘心理压力大，必须靠模拟账先证明生产链路与回测口径一致。
- 产物：`docs/v2/implementation-plan/evidence/walk-forward-2026-10-16/report.json` / `report.md`。
