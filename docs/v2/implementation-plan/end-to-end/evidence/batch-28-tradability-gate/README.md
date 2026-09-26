# 批次 28 — 可交易性门禁：停牌与涨跌停真正拒绝（P1-5）

针对 `TODO.md` 行 422 的一半：**涨停不可买、跌停不可卖、停牌**纳入计划本身，
而不是摆在计划旁边。

## 1. 之前：数据在库里，链上从不咨询

三样证据都在数据库里：

- `limit_up_pool`：1128 行（`trade_date`, `thscode`, `last_price`, …）
- `suspension_events`：24 行（`symbol`, `start_date`, `end_date`, …）
- `panfeng/portfolio/execution_constraints.py::assess_execution_risk` 会算
  `stop_inside_a_limit_move` 与 `limit_moves_to_consume_budget`

但候选身上**没有任何** `suspended` / `price_limit` / `limit_up` 字段 ——
`_attach_execution_risk` 只把结果挂到候选上（只报告），风险评估算出的最坏情况
**从不拒绝动作**。结论：**一个停牌的标的可以被判定为可执行。**

## 2. 修复

新增 `panfeng/portfolio/tradability.py`（与 `position_gate.py` 同构：纯模块，
证据映射归它所有）：

- `refuse_untradable(action, evidence)` — 按动作方向拒绝：
  - 停牌 → **任何**下单动作都拒（买卖两侧都成交不了，这是绝对的）
  - 涨停 → 买入类（open/add/positive_t）拒
  - 跌停 → 卖出类（reduce/exit/inverse_t）拒
  - `hold` / `no_action` 不下单，无可交易性可言
- `load_tradability(connection, trade_date)` — 从真实表加载，供心跳注入

接入点在 **position gate 之后**：可交易性是比"对持仓能做什么"更靠前的问题——
先问市场接不接单，再问风控允不允许。

## 3. 两个设计决定，都值得写下来

**三值语义，未知不拒绝。** `True` 拒绝、`False` 放行、`None` = 未知。
未知既不拒绝也不声称已核查：因为没人看过就说一个标的是可交易的，和因为没理由
就拒绝它，是同一种失败。`_text_set` 在表缺失时返回空集（证据缺失 ≠ 涨停缺失）。

**`limit_down` 永不由涨停池反推。** 摄取层只存涨停池。把涨停池反过来用，会让
一个涨停的标的被当成跌停，从而**在没有任何证据的情况下拒绝卖出**。
`TradabilityEvidence` 没有任何路径从 loader 设置 `limit_down`，测试钉住了这一点。

## 4. 为什么放在 position gate 之后而不是之前

`position_gate` 回答"对已有持仓能做什么"，`tradability` 回答一个更靠前的问题：
"这个标的今天能不能交易"。顺序是——市场接不接单 → 对持仓能做什么 → 风控允不允许。
任何一步拒绝，后面都不必问。

## 5. 测试（`tests/test_tradability_gate.py`，12 条）

- 停牌拒绝全部六种下单动作；`hold`/`no_action` 不拒绝
- 涨停只拒买入侧、不拒卖出侧（方向性）
- 未知证据拒绝零条目；无证据（`None`）同样
- `limit_down` 在 loader 里没有任何被置为 True 的路径
- **真实表加载**：`limit_up_pool` 与 `suspension_events` 各自命中；
  无证据的标的不出现在结果里（= 未知，不是"明确可交易"）；
  空日期返回空映射；**表缺失拒绝零条目**
- **端到端**：停牌候选在链上被拒且 `executable=False`；可交易的候选原样通过，
  且证据**原样进报告**（包括未知项——报告说"没查过"，不冒充"没问题"）

## 6. 门禁

- `pytest` 全量 **2084 passed**、零失败（本批次 +12）
- `ruff` / `mypy` 全清

## 7. 保留缺口（诚实标注）

- **跌停不可卖仍无证据可用**：摄取层没有跌停池。在它出现之前，卖出侧只受停牌
  约束，TODO 行 422 因此保持未勾。
- **流动性（`max_liquidity_shares`）仍未接线**：`MarketSession` 有该字段，生产链
  没有流动性证据来源。
- **费用/滑点**：全系统未配置（行 344「费用口径待定」），两腿 T 与执行风险都在
  零费率下计算。
- **心跳注入只覆盖停牌与涨停**：`_load_tradability` 读库失败时返回 `None`
  （拒绝零条目）——证据读不到不冒充"没有停牌"。
