# 批次 13 — 滚动收益与未实现盈亏独立核算

关闭 `TODO.md` §P1-4 的最后一项验收标准：

> 已实现滚动收益、未实现盈亏、手续费、滑点、卖飞成本和踏空结果分开计算

## 1. 为什么"分开"是重点

合成一个"总收益"数字，恰恰会掩盖"策略把大部分 edge 交给了手续费和滑点"这件
事。所以新模块 `panfeng/portfolio/pnl.py` 里每个成分都是独立字段，不做任何静默
合并：

| 字段 | 含义 | 来源 |
|---|---|---|
| `realized_pnl` | 已实现盈亏（卖出收入 − 已卖出部分的成本） | 账本，**毛**，不扣费 |
| `unrealized_pnl` | 未实现盈亏（市值 − 剩余持仓成本） | 需外部给现价 |
| `fees_paid` | 手续费合计 | 账本 |
| `slippage_cost` | 滑点成本 | 需每笔成交的决策参考价 |
| `sell_off_cost` | 卖飞成本（卖出后继续上涨少赚的部分） | 需卖出后的价格路径 |
| `missed_gain` | 踏空（信号未成交错过的收益） | 需信号条目 + 后续路径 |
| `rolling_return` | 滚动收益 = 已实现 + 未实现 − 费用 − 滑点 | 派生 |

`gross_before_costs` 与 `rolling_return` 并列提供 —— 两者之差就是费用和滑点真正
吃掉的部分。

## 2. 诚实边界：不可测就是 None，不是 0

账本只存成交，没有现价、没有未来路径。因此：

- **未实现盈亏**缺 `current_price` → `None`（不是 0；报 0 等于宣称"持仓正好持平"）
- **滑点**缺参考价 → `None`（账本只有成交价，没有决策价可比）
- **卖飞成本** 缺卖出后路径 → `None`
- **踏空** 缺信号路径 → `None`

每一项为 None 都会在 `notes` / `unknowns` 里写下原因（如
`unrealized_pnl_unknown:no_current_price`），让消费方能区分"测得为 0"和"没测"。
序列化时 null 保留，不会被填成 `0`。

## 3. 过程中发现并修掉的两个真实陷阱

### 3.1 全平仓后已实现成本丢失（会导致把全部收入当利润）

`LotLedger.snapshot_at` 里：

```python
positions = tuple(
    Position(symbol, tuple(items), at, realized.get(symbol, Decimal("0")))
    for symbol, items in lots.items()
    if items          # ← 持仓清空后该 symbol 不生成 Position
)
```

持仓一旦卖光就没有 `Position`，`Position.realized_cost_basis` 也就无从读取。若
据此计算，已实现盈亏会等于**全部卖出收入**（买入 300@10、卖出 300@13 会被算成
3900，正确答案为 900）。

修法：已实现成本改从 `snapshot.consumptions` 读取（`cost_basis × quantity`），
那是"哪一批次被卖掉"的权威记录，与持仓是否还在无关。
测试 `test_a_fully_closed_position_still_costs_what_it_cost` 专门钉住：先断言
`snap.position(SYMBOL) is None`（把陷阱摆出来），再断言结果仍是 900。

### 3.2 `Position.cost_basis` 是每股成本，不是总成本

```python
@property
def cost_basis(self) -> Decimal:
    total = sum((lot.cost for lot in self.lots), Decimal("0"))
    return (total / self.total_quantity).quantize(Decimal("0.01")) if ... 
```

名字像总成本，实际是**每股**平均成本（且已被 quantize 到分）。初版误用导致
未实现盈亏算成 3590（正确 600）。改为 `sum(lot.cost)`，既避开命名陷阱也避免量化
损失。

### 3.3 滑点不能用同一个参考价

初版按 symbol 给一个参考价，于是"买入 @10 对照 13"会算出 −900，被 clamp 成 0，
把真实的卖出滑点 +60 也一起抹掉。买与卖的决策时点不同，参考价必须按
`transaction_id` 分别提供。现在任一笔成交缺参考价，整项滑点即为 `None`。

## 4. 回归

`tests/test_portfolio_pnl.py`（23 条，全绿）：

- 已实现 = 收入 − 已卖出部分成本；部分卖出只实现卖出部分
- 费用单列且不并入已实现（900 vs 40，滚动 860，毛 900）
- 未实现按剩余批次 mark；缺现价为 None；全平为 0（事实而非猜测）
- 滑点按成交各自的决策价；优于参考价不算"负滑点"；缺参考价为 None
- 卖飞成本 = 持有到后续最高价能多赚的部分；无路径为 None；未卖出则为 0
- 踏空只计错过的上行（会亏的不算）
- 按策略归集、同输入幂等、序列化保留 null

门禁：`pytest` 全量 **1750 passed**、`ruff` 全清、`mypy` 全清。

## 4.1 后续复查（批次 14）

批次 14 对本模块做了对抗式复查，修掉一个**必修缺陷**：

`compute_pnl_by_strategy` 只按 symbol 过滤，导致同一 symbol 被两个 strategy 持有时，
整份持仓被归到每个 strategy 名下。实测两个 strategy 各持 300 股（成本 10、现价 11），
合计应涨 600，实际各报 600、总和 1200。

**原测试只断言 key 存在、没验数值**，所以它在一个 P&L 翻倍的实现上保持绿灯 ——
又一次"测试验证了自己构造的期望，而不是生产组件的输出"。

修复：`compute_pnl` 增加 `strategy_id` 过滤，并**同时过滤 lots**（否则未实现盈亏会从
全量 `Position` 二次翻倍）。

另修：`sell_off_cost` 在往返交易（卖掉又买回）下会用一个从未同时持有的数量计算收益，
现改为返回 `None` 并标注 `sell_off_cost_unknown:repeated_round_trips`。

详情见 `../batch-14-review-fixes/README.md`。

## 5. 保留缺口

- **滑点的实际记录**：账本不存决策参考价，滑点只能靠调用方事后提供 `reference_prices`
  才能算。生产链若要自动产出，需要在成交时把决策价一并持久化（涉及 `LotLedger` /
  `PortfolioTransaction` 契约，本批次不动）。
- **卖飞 / 踏空**依赖未来价格路径，属复盘侧输入（`P2-7`），本批次只提供计算口径，
  不臆造数据。
- 本模块尚未接入决策报告 / 仪表盘展示，属 `P3-3` 的产品输出任务。
