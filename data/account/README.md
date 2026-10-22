# 账户快照数据目录（batch-6-real-account 输入）

本目录用于放置**脱敏后的真实账户快照与成交流水**，是关闭 `evidence/batch-6-real-account/`
这一未完成验收项的输入。

> **本目录已被 `.gitignore` 排除。真实账户数据不得提交进版本库。**

## 一、为什么需要这些数据

项目侧代码已经完成，但没有任何一个真实账户样本证明它能对着真实持仓跑通。
具体缺的是下面这条链路的真实输入：

```
账户快照 + 成交流水
  -> panfeng/portfolio/account.py: import_account_snapshot()
  -> LotLedger 重放 -> 批次账本 + 现金对账
  -> PortfolioSnapshot -> v2 pipeline 的组合层
  -> DecisionBundle -> 日报
```

`import_account_snapshot()` 已经存在且有测试覆盖，但 `tools/` 下原本**没有任何入口
调用它**，heartbeat 也还没有读取账户快照。

2026-09-18 已补齐两处接线：

- `tools/import_account.py` —— 导入入口（第六/七节），并且 `tools/convert_broker_statement.py`
  负责把交割单转成合同 JSON。
- `panfeng/portfolio/resolution.py` + `configs/automation.yaml` 的 `portfolio:` 段 ——
  heartbeat 决策时读取**已持久化的真实账户**（第八节）。

仍未完成的是：**真实快照本身**（需要你导出，见第四节）。

## 二、导入器实际要求的字段（源码合同）

字段定义在 `panfeng/portfolio/account.py`，逐字段照抄如下，**不要自创字段名**。

### 2.1 `account` 分区

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `account_id` | 字符串 | 非空。脱敏标识，如 `broker-account-001` |
| `starting_cash` | 十进制字符串 | ≥ 0。**账户期初本金现金**，见第三节重要约束 |
| `cash_available` | 十进制字符串 | ≥ 0。快照时点可用资金 |
| `cash_reserved` | 十进制字符串 | ≥ 0，且 **≤ `cash_available`** |
| `total_equity` | 十进制字符串 | ≥ 0。总资产 / 总权益 |
| `risk_budget` | 十进制字符串 | ≥ 0。本策略愿意承担的风险预算 |
| `used_risk_budget` | 十进制字符串 | ≥ 0，且 **≤ `risk_budget`** |
| `snapshot_at` | ISO 8601 | **必须带时区**，如 `2026-09-15T15:00:00+08:00` |
| `version` | 整数 | ≥ 1。同一账户每次新快照递增 |
| `reconciliation_status` | 枚举 | `pending` / `reconciled` / `mismatch` / `unknown` |

### 2.2 `transactions[]` 每笔

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `transaction_id` | 字符串 | 非空，**全局唯一且稳定**（重跑要一致） |
| `symbol` | 字符串 | 项目代码格式，如 `600000.SH` / `159652.SZ` |
| `side` | 枚举 | `buy` / `sell`（小写） |
| `quantity` | 正整数 | **必须是 100 的整数倍**（`ROUND_LOT_SIZE = 100`） |
| `price` | 十进制字符串 | **必须 > 0**，填 0 会被判为非法交易 |
| `executed_at` | ISO 8601 | **必须带时区**，且 **≤ `snapshot_at`** |
| `role` | 枚举 | `core` / `trading`（等价 `core_position` / `trading_position`）。**禁止 `cash_position`** |
| `strategy_id` | 字符串 | 非空。项目内部策略标识 |
| `reconciliation_source` | 字符串 | 非空。来源说明，如 `broker_statement_2026Q3` |
| `holding_horizon` | 枚举 | `cycle_position` / `swing_position` / `tactical_position`，缺省 `swing_position` |
| `source_action_id` | 字符串，可选 | 对应项目内的动作 ID，没有就留空 |
| `fee` | 十进制字符串，可选 | **手续费 + 印花税 + 过户费的合计**，必须 ≥ 0；缺省 0。见第三节第 1 条 |

## 三、四个必须提前知道的硬约束

这四条会直接决定你导出的口径，**不做对就会导入失败或数据失真**。

### 1) 现金对账含手续费（`fee` 已纳入契约）

现金递推是：

```
买入：cash −= 成交金额 + fee
卖出：cash += 成交金额 − fee
```

重放结束时会强制校验：

```
starting_cash + Σ(卖出金额 − 卖出费) − Σ(买入金额 + 买入费) == cash_available
```

不相等就抛 `cash reconciliation mismatch`。

所以**每一笔的费用必须填进 `fee`**，否则一定对不上；差额就是被你漏掉的费用。
买入时还会校验 `成交金额 + fee ≤ 当时现金`，超出会抛
`insufficient cash for buy transaction`。

> **已知边界（2026-10-12 口径决策后的明确分工）**：账本里 `fee` 只影响**现金**，
> `Position.cost_basis` 仍是**不含费的成交均价**（测试 `test_lot_cost_basis_stays_gross_of_fees`
> 钉住了这个口径）——这是**显式决策**，不是遗漏：费用估算归**预算/仓位层**
> （`BudgetPolicy` 费率表：`buy_fee_rate`/`buy_fee_minimum`/`sell_fee_rate`，
> 见 `panfeng/portfolio/budget.py` 的 `buy_cost`/`sell_proceeds`；券商客户端显示的
> 「成本价」含费，与账本成本价有差异，做收益核算时请用账本口径自行加回费用）。
> 如果你要的是账本含费成本，需要单独改 `Lot.cost_basis` 并定义部分卖出时的
> 费用摊销规则 —— 仍是一个独立决策项。

### 2) 必须有期初现金 + 从期初到快照的全部成交

导入器不是「读当前持仓」，而是**从 `starting_cash` 开始按时间重放全部成交，重建出批次**。
只给当前持仓和最近几笔，重建不出账本。

**实操口径**：选一个明确的「期初日」（建议用某个季度初或账户建仓日），
提供该日的现金余额 + 该日之后至今的**全部成交**，一笔不漏。

### 3) `role` / `strategy_id` / `holding_horizon` 券商给不了

券商对账单只有代码、方向、数量、价格、时间、费用。而合同要求每笔标注
它是**核心仓还是机动仓**、属于**哪个策略**、是**周期仓还是战术仓**。

这三个字段是项目内部语义，**必须人工标注**，无法从任何券商导出文件自动获得。
这是这项工作真正的人工成本所在。

### 4) `transaction_id` 必须唯一

同一 ID 内容相同 → 幂等重放；同一 ID 内容不同 → 报 `transaction_id conflict` 并记录审计。
建议直接用券商「委托编号 / 成交编号」，并在同一账户内保证唯一。

## 四、数据从哪里来（2026-09-18 实测修正）

**先说结论**：本机的 `同花顺.app` **没有导出功能**，不要再去找"导出"按钮。

对这个 `.app` 包做过穷尽检索（`Contents/` 全树）：

| 检索项 | 命中文件数 |
| --- | --- |
| `导出` / `Excel` / `xlsx` / `csv` | **0** |
| `交割单` / `对账单` / `历史成交` | 1（`BSxcsXieYiViewController.nib`，适当性协议，无关）|

版本 5.3.3（build 7.0.60，`cn.com.10jqka.macstockPro`），整个包 42MB。包里确实有交易
界面痕迹（`TradeStallsViewController`、`TradeLogViewController`、`bundle4Trade.bundle`），
且 `bundle4Trade.bundle` 只有 `CodeSignature` 而无实现，属于运行时下载的插件——
但**没有任何导出代码路径**。所以"同花顺右键导出成 Excel"这个操作在本机不存在，
不是你找不到，是它没有。

### 可用的路径（按可靠性排序）

1. **券商官方 App（手机端）**——最省事，成功率最高。
   一般路径：`我的` → `查询` / `历史成交` / `交割单` / `对账单`；有的在 `更多` 里。
   多数支持「导出 Excel」或「发送到邮箱」；导出后用微信/邮件发回电脑即可。
   注意：在线查询的成交记录通常只保留近 3 个月到 1 年，更早的要走下面第 3 条。

2. **券商官网「网上营业厅」**——浏览器里登录 → `个人中心` / `查询` → `历史成交` / `对账单`
   → 导出 Excel 或 PDF。适合笔数多、时间跨度长的情形。

3. **打券商客服要电子对账单**——直接要求把对账单发到你邮箱。跨度大时最省事。

4. **兜底：复制粘贴或截图**（**不需要任何导出按钮**）。
   在能显示成交明细的地方（券商 App、网页、同花顺交易页）把表格**直接选中复制**，
   发给我即可；或者截图，我来录入。这条路径绕过"找导出按钮"的全部问题，
   也是下面 `tools/convert_broker_statement.py` 支持粘贴格式的原因。

> **我会做的事**：把你自己导出的 CSV、或你粘贴的表格文本、或你给的截图，转成合同要求的
> JSON，并逐行报告哪些行被拒绝、哪些标的缺代码。
> **我不会做的事**：不会登录你的券商、不会驱动同花顺或交易客户端界面、不会读客户端本地
> 数据库、不会下单。交易账户涉及真实资金，这条线我不碰。
> 项目本身的硬边界也是「不连接券商、不创建真实订单」。

### 复制粘贴时要注意的三件事

1. **列必须对齐**。粘贴成列对齐文本时，某个单元格为空会让后面的列整体前移。
   转换器会以「列数与表头不一致」直接拒绝该行，而不是猜——所以先把空单元格补上。
2. **每笔的费用要带上**。交割单里费用常拆成 `佣金`/`印花税`/`过户费` 多列，
   转换器会把这些列**自动相加**成一笔 `fee`。少一列就一定对不上账。
3. **非成交行不要混进来**。`银行转帐`/`银证转账`/`红利`/`利息`/`送股`/`转增` 这些不是
   买卖，合同里没有对应类型；转换器会拒绝并提示你把它折进 `starting_cash`。
   资金中途转入转出过的话，这一步必须处理，否则现金永远对不平。

## 五、费用已纳入契约（2026-09-18 实现）

原先把费用隐含进期初现金的临时方案不再需要。现已落地：

- `PortfolioTransaction` 增加 `fee` 字段（默认 0，**默认值保证既有行为不变**）。
- 现金递推改为买入 `−(金额+费)`、卖出 `+(金额−费)`；买入现金校验也含费。
- 负数费用被拒绝：`fee must be non-negative`。
- 同一 `transaction_id` 只有 `fee` 不同，也会被判为 `transaction_id conflict`。
- 持久化落地：`portfolio_transactions.fee`（迁移 `004_portfolio_fee.sql`），
  重启后 `fee` 原样恢复。

验证命令：

```bash
/Users/huadi/opt/anaconda3/envs/panfeng/bin/python -m pytest -q \
  tests/test_portfolio_fees.py tests/test_import_account_cli.py
```

## 六、转换器：交割单 → 合同 JSON（2026-09-18 新增）

`tools/convert_broker_statement.py` 把**你粘贴或导出的表格**转成合同 JSON。
核心逻辑在 `panfeng/portfolio/statement.py`（纯函数、离线、无网络）。

```bash
# 从文件
/Users/huadi/opt/anaconda3/envs/panfeng/bin/python tools/convert_broker_statement.py \
  --input data/account/statement.txt \
  --account-id broker-account-001 \
  --snapshot-at 2026-09-15T15:00:00+08:00 \
  --cash-available 32770.26 \
  --starting-cash 50000 \
  --strategy-id trend_core \
  --reconciliation-source broker_statement_2026Q3

# 直接粘贴（不给 --input 就读 stdin）
pbpaste | /Users/huadi/opt/anaconda3/envs/panfeng/bin/python tools/convert_broker_statement.py \
  --account-id broker-account-001 ... --dry-run
```

**自动识别**：分隔符（制表符 / 逗号 / 分号 / 竖线 / 两空格以上列对齐），
编码（UTF-8 / UTF-8-BOM / GB18030），表头行（前面有标题行也能跳过），
列含义（中文或英文表头），以及 600183 / 600183.SH / SH600183 三种代码写法
（裸 6 位码按首位推断交易所：6/9→SH、4/8→BJ、其余→SZ）。

**已有的防护**（都是实测踩出来的，不是设想）：

| 情况 | 行为 |
| --- | --- |
| 带引号的千分位 `"9,300.00"` | 正确解析为一格，不会错列 |
| 日期与时间分列 | 合并保留到秒（否则同日多笔会塌成 00:00:00，破坏日内排序）|
| 某行列数与表头不一致 | **拒绝该行**并说明，不会静默错位 |
| 数量非 100 整数倍 | 拒绝，提示 lot |
| 价格为 0 或缺失且无金额可推 | 拒绝 |
| 只有名称没有代码 | 拒绝并列入"缺代码清单"，等你补 |
| 银行转帐/红利/利息/送股/转增 | 拒绝，提示折进 `starting_cash` |
| 全表没有任何费用列 | warning：现金必然对不平 |

**退出码**：`0` 干净通过；`1` 已转换但**有行被拒绝或缺代码，需要人工处理**；
`2` 硬失败（读不了、找不到表头、参数非法）。看到 `1` 不要当成功。

**期初现金可以不填**：不给 `--starting-cash` 时按
`期初 = 期末可用 + Σ(买入金额+费) − Σ(卖出金额−费)` 反推。
但**这会让对账检查变成恒真**——它就再也发现不了"交割单少了几笔"。
所以只在实在拿不到期初余额时用，且这种快照的 `reconciliation_status` 会是 `pending`
而不是 `reconciled`，导入摘要里也会带上 warning。**凭据强度不同，别混用。**

## 七、导入入口（2026-09-18 新增）

`tools/import_account.py` 是这条链的生产入口，此前 `tools/` 下没有任何代码调用过
`import_account_snapshot`，所以真实快照根本进不了账本。

```bash
/Users/huadi/opt/anaconda3/envs/panfeng/bin/python tools/import_account.py \
  --root . \
  --snapshot data/account/account-snapshot-2026-09-15.json \
  --output-json data/account/import-summary.json
```

行为约定：

- 只读本地 JSON 快照 + 本地 DuckDB 交易日历；**不联网、不接券商、不下单**。
- 快照路径必须落在项目根目录内，越权路径直接拒绝。
- 交易日历从 `daily_bars ∪ fund_daily_bars` 按 `[最早成交日, 快照日]` 区间构建；
  区间无本地数据时直接报错，不会用猜测的日历。
- 快照日晚于本地日历覆盖范围时输出 warning，并说明当日买入会保持锁定。
- 重复导入同一内容幂等（摘要 digest 不变）；同 `version` 不同内容被拒绝。
- 退出码：`0` 成功，`2` 输入或对账失败（错误写到 stderr）。

## 八、heartbeat 读取真实账户（2026-09-18 新增）

在此之前，heartbeat 的 v2 决策**完全不知道账户存在**：`heartbeat.py` 里
`portfolio` / `snapshot` / `budget` 零匹配，每个动作都挂着 `portfolio_resolution_pending`，
既不知道能卖多少，也不知道能买多少。

现在决策时会读一次真实账户，链路是：

```
configs/automation.yaml: portfolio: -> PortfolioBinding
  -> panfeng/portfolio/resolution.py: resolve_portfolio()
     -> load_account_payload()  读取持久化账户 + 全部成交
     -> TradingCalendar（daily_bars ∪ fund_daily_bars ∪ 运行日）
     -> import_account_snapshot() 对账校验
     -> LotLedger 在「决策时刻」重放 -> PortfolioSnapshot
  -> run_frozen_v2_pipeline(portfolio_snapshot, budget_context, budget_policy)
  -> DecisionBundle: account_constraints + 每个动作的 sellable/locked
```

### 8.1 怎么打开

`configs/automation.yaml` 末尾的 `portfolio:` 段**默认是注释掉的**，因为它一旦打开，
每次运行都必须能读到账户；读不到会**降级**（`status=degraded`，
`failed_layer=portfolio`，`errors` 里带 `portfolio_resolution_failed: ...`），
而不是悄悄退回"没有账户"。

所以顺序是：先 `tools/import_account.py` 导入账户 → 再取消注释。

```yaml
portfolio:
  account_id: broker-account-001
  budget_policy:
    symbol_cap: "30000"
    strategy_cap: "60000"
    sector_cap: "80000"
    correlation_cap: "30000"
    hard_risk_cash_reserve: "5000"
```

五个 cap 都会在加载配置时校验（必须是有限的十进制、非负）；写错键名、写少一个 cap
都会直接报错，不会静默取默认值。`hard_risk_cash_reserve` 可省略，缺省 0。

### 8.2 三个已定死的口径

1. **T+1 按「决策时刻」算，不按 `snapshot_at` 算。**
   快照日买入的股票在快照时点是锁定的，到下一个交易日就可卖。所以
   `resolve_portfolio()` 会用决策时刻重放一遍账本，而不是直接复用快照时点的结果。

2. **日历日期取 Asia/Shanghai。**
   `tools/heartbeat.py` 的 `generated_at` 是 **UTC**。盘前运行经常落在 UTC 的前一天，
   如果直接取 `as_of.date()`，会把当天该解禁的仓位多锁一个交易日。

3. **运行日一定算作交易日。**
   盘前运行时当天的 K 线还不存在。`resolve_portfolio()` 会把运行日并进日历，
   否则「快照日买入」的批次会找不到下一个交易日而永远锁定。
   （反之，如果本地 K 线没刷到运行日之前的那一天，较早的批次可能被**多锁**——
   这是保守方向，不会多卖。）

### 8.3 已发现的边界（不是 bug，但要你知道）

- **成本口径是「成交价 × 数量」，不含手续费**，与 `cost_basis` 一致。
  它是**敞口代理**，不是市值；`symbol_exposure` / `strategy_exposure` /
  `sector_exposure` 都由这个口径聚合而来。
- **`correlation_exposure` 已按真实相关性桶聚合（2026-10-12 口径决策）**：
  解析链是**显式 `correlation_groups` 配置分组 → 板块指数（`sector_by_symbol`）
  兜底 → `unknown`**，与候选请求侧（`build_v2_candidates_from_signal_input`
  的 `correlation_id` 投影）严格同链（`PortfolioBinding.correlation_bucket`
  是唯一解析点）。未声明分组时它等于板块敞口——correlation_cap 那时是
  板块级集中度的第二道闸；要按"实际联动"收紧，就在 binding 里声明分组。
- **`sector_exposure` 用的是 `sector_by_symbol` 的板块指数代码**，而候选侧目前一律发
  `unknown`。也就是说板块上限**暂时对既有持仓没有约束力**（同样等批次 7 接线）。
- **`role` / `strategy_id` 必须和候选侧一致，否则可卖数量读成 0。**
  候选侧目前不产出这两个字段，默认是 `role=trading`、`strategy_id=unassigned`。
  所以一笔标注为 `role=core`、`strategy_id=trend_core` 的持仓，对候选来说
  **可卖数量 = 0**（fail-closed，不会误卖，但会让你困惑）。
  这个行为有测试钉住（`test_a_lot_does_not_match_a_candidate_with_a_different_role`），
  等批次 7 让候选携带角色/策略后要重新决策。

### 8.5 快照陈旧度护栏（防过期误判）

真实账户快照是**一次性对账导入**，不是实时行情。系统不连券商，用户一买卖，
真实持仓就与快照脱节，而系统无从得知。若放任陈旧快照继续"接地"决策，会给出
**危险方向**的错：

- 你**已买入**系统不知道 → 快照现金虚高、暴露少算 → 误给**超买/超配**建议；
- 你**已卖出**系统不知道 → 把已清仓标的当**可卖** → 误给**卖飞单**建议。

因此加了**最大陈旧度护栏**（`panfeng/portfolio/resolution.py`）：决策时刻距
`snapshot_at` 超过 `max_staleness_sessions` 个交易日后，`resolve_portfolio()`
直接抛错，heartbeat 据此把账户层**降级为研究模式**（定仓/可卖量全部退回
`portfolio_resolution_pending`），而不是用陈旧数据假装接地。

- 配置项：`configs/automation.yaml` 的 `portfolio.max_staleness_sessions`（可选，
  默认 **5**，约一个交易周）。
- 校验：非正整数 / 非法字符串会在配置加载时直接报错，不会静默取默认值。
- 含义：**每日默认就是研究模式**（`portfolio:` 段默认注释掉）；启用绑定后，
  只有快照够新才接地，旧了自动降级。这也意味着——你不必为让系统"能跑"而
  频繁导入真实账户；快照的本职是**周期性复核**（周/月核暴露），不是每日输入。

### 8.4 覆盖测试

```bash
/Users/huadi/opt/anaconda3/envs/panfeng/bin/python -m pytest -q \
  tests/test_portfolio_resolution.py tests/test_heartbeat_portfolio.py
```

`tests/test_portfolio_resolution.py` 钉 T+1 时刻语义、上海日历、敞口口径和全部拒绝路径；
`tests/test_heartbeat_portfolio.py` 钉 heartbeat 端：有绑定 → 真实资金/持仓进入
`account_constraints` 且 T+1 可卖量进入已发布的动作；绑定但读不到账户 → 显式降级。

## 九、文件清单

| 文件 | 用途 |
| --- | --- |
| `account-snapshot.template.json` | 项目可直接消费的 JSON 骨架，按注释填 |
| `transactions.template.csv` | 成交明细填写表；比 JSON 好填，之后转成 JSON |
| `statement.template.txt` | 转换器自测样例（带 T+1 语义），可直接跑通全链 |
| `README.md` | 本文件 |

真实数据（`account-snapshot-<日期>.json`、你自己的交割单文本）会被 `.gitignore` 忽略，
只有上面四个模板/说明文件可以提交。

全链实测（2026-09-18，数据库副本）：把 `statement.template.txt` 转换后导入，输出

```
imported account broker-account-001 (version 1)
  reconciliation     : reconciled
  cash               : starting 50000 - fees 29.74 = 32770.26 (available 32770.26)
  transactions       : 4
  600183.SH: total 1400 sellable 1100 locked 300 core 1400 trading 0 cost 15
```

`sellable 1100 / locked 300` 正是 T+1 生效的证据：锁定的是**当日买入**的 300 股，
早先两笔买入（600 + 500）已解锁；`cost 15` = (600×10 + 500×18.6 + 300×19) / 1400。

另：`account-snapshot.template.json` 也已实测跑通，输出为
`600000.SH: total 1000 sellable 500 locked 500 core 500 trading 500 cost 10.5`。

把你的真实数据按同样结构替换即可。建议命名：`account-snapshot-<yyyy-mm-dd>.json`。
