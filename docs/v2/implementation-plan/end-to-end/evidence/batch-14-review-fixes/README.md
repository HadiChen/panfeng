# 批次 14 — 对批次 10-13 的复查与修复

对批次 10-13 自己写下的代码做一次对抗式复查。复查范围：
`position_state.py`（11）、`position_gate.py`（12）、`pnl.py`（13）及其回归测试。

结果是 **9 个真实问题**，其中 2 个必修、6 个应修、1 个是诚实性记录。下面按严重度列出。

---

## 必修

### 1. `compute_pnl_by_strategy` 重复计算（P&L 翻倍）

`compute_pnl` 只按 symbol 过滤，`compute_pnl_by_strategy` 却为每个 strategy 都
调用它 —— 于是一个 symbol 被两个 strategy 持有时，**整份持仓被归到每个 strategy
名下**。

实测：两个 strategy 各持 300 股（成本 10，现价 11），合计应涨 600，实际各报 600，
总和 **1200**。

**为什么没被发现**：原测试只断言 key 存在：

```python
assert set(result) == {f"alpha:{SYMBOL}", f"beta:{SYMBOL}"}   # 没验数值
```

这正是本仓库反复出现的那类问题 —— 测试验证了自己构造的期望（"有这些键"），而
不是生产组件真正的输出（"各是多少"）。

**修复**：`compute_pnl` 增加 `strategy_id` 过滤，且**同时过滤 lots**（未实现盈亏
若仍读全量 `Position` 会二次翻倍）。

**新增测试**（都验数值）：
- `test_two_strategies_in_one_symbol_do_not_double_count`：各 300，且**两者之和
  等于整仓**（证明切分既不重复也不遗漏）
- `test_a_strategy_only_pays_for_its_own_fills`
- `test_selling_one_strategy_leaves_the_other_unaffected`

### 2. `position_gate` 模块 docstring 与代码矛盾

docstring 仍写着 *"``structure_invalidated`` comes from ... or a risk hard veto"*，
而代码在批次 12 已改为 **hard veto 不算结构失效**（落到 `risk_combination`）。

文档与代码互相矛盾，且错的那一侧恰好是"会导致数据源冲突时卖出持仓"的危险语义。
**修复**：docstring 改写为实际行为，并补上两条不可达说明。

---

## 应修

### 3. `held_role` / `held_horizon` 取"第一个 lot"，保护依赖批次顺序

混合持仓（core + trading 同一 symbol）时，取第一个 lot 决定 role。若 trading 批次
排序在前，**核心仓保护直接失效** —— 而"依赖顺序的保护不是保护"。

**修复**：改为**取最受保护的值**。有 core 就按 core，有长周期就按长周期。
方向上是保守的：保护过度只损失一次机会，保护不足会丢掉研究论点真正想保的暴露。

顺带修掉我修复时引入的一个新问题：初版用 `roles.pop()`，而 set 无序 ——
**不确定的返回值**。改为显式优先级 + `sorted()` 兜底。

**新增测试**：`test_a_mixed_position_is_guarded_as_the_most_protected_role`、
`test_a_position_with_only_trading_lots_is_still_trading`（防止矫枉过正）。

### 4. `sell_off_cost` 在往返交易下会算出不可能的持仓

"sold and bought back" 场景下，`sold_quantity` 是各次卖出之和，但那些股票**从未被
同时持有**。用它乘后续最高价，等于凭一个不存在的仓位计收益。

**修复**：检测"最后一笔卖出之后还有买入"（`_was_rebought`），此时返回 `None` 并标注
`sell_off_cost_unknown:repeated_round_trips`。

**新增测试**：`test_sell_off_cost_is_unmeasured_after_a_round_trip`。

### 5. 两处"禁入状态"集合不一致

`position_state._NO_NEW_ENTRY_STATES` 不含 `ma5_break_watch` /
`ma20_platform_support`，于是 `allows_new_entry()` 说"可以开仓"；而
`position_gate` 自己维护的集合包含它们，会拦下 open。

**同一个规则有两份手写定义**，就是两个组件将来各自漂移的起点。

**修复**：把这两个状态并入状态机的集合，并让 gate **直接复用**该集合（删掉 gate 里
的第二份定义）。

**新增测试**：`test_the_gate_never_allows_an_entry_the_machine_forbids` —— 遍历全部
十个状态做**单向蕴含**校验（机器说禁止 ⇒ gate 必须收紧）。这正是能抓住本次分歧的
那条断言。

### 6. 前态被写死为 `established`，却以记录的形式呈现

`gate_position_action` 每次都从 `ESTABLISHED` 起步，于是
`StateTransition.previous` 恒等于 `"established"`。它进了报告，看起来像历史，实际是
假设。更实质的是：`REENTRY` 分支要求前态是 `temporary_exit`/`reentry`，**从
`established` 起步就永远到不了**。

**修复**：增加显式 `previous_state` 参数与 `previous_state_known` 标记；未提供时
如实标记为未知。

### 7. `positive_t` / `inverse_t` 的收紧不完整

- `positive_t` 的**第一腿是买入**，属于新增暴露；在禁入状态下此前未被收紧。
- `temporary_exit` 下 `inverse_t`（含买回腿）未被收紧 —— 而在"交出机动仓"的状态里
  计划买回是矛盾行为。

**修复**：引入 `_ENTRY_ACTIONS = (OPEN, ADD, POSITIVE_T)`（`inverse_t` 不在其中，
因为它先卖、是减仓手段）；`temporary_exit` 下两种 T 都收敛为 `reduce`。

**parametrize 扩到 27 组**，覆盖两个 T 类别在各状态下的行为。

---

## 诚实性记录

### 8. `REENTRY` 当前不可达，有两个独立原因

1. 无前态持久化（见第 6 条）；
2. **即使有前态也到不了**：状态机需要 `intraday_confirmed`，而 signal input 只有
   *负面* 盘中证据（`vwap_lost`、`intraday_weakness`、`confirmed_intraday_escape`），
   没有任何正向"盘中确认"字段。

我没有臆造这个字段。取而代之：
- 在模块 docstring 里把它与 `ma5_broken` 并列写成**已知不可达**；
- 测试 `test_reentry_is_not_reachable_from_the_chain_today` 明确断言这一限制，
  同时证明**状态机本身支持 re-entry**（缺的是输入，不是能力）。

### 9. `ma5_broken` 未映射（沿用批次 12 的结论）

`temporary_exit` / `ma5_break_watch` 因此不可从链上到达。同第 8 条，记录而不臆造。

---

## 复查后的状态

| 组件 | 可达状态（生产链） | 不可达（已记录原因） |
|---|---|---|
| `position_gate` | `holding`、`ma20_platform_support`、`risk_combination`、`exited` | `temporary_exit`、`ma5_break_watch`（无 MA5 破位字段）、`reentry`（无前态 + 无正向盘中确认）、`repaired`/`reduce_mobile`（无对应证据映射） |

## 门禁

- `pytest` 全量 **1767 passed**（本批次新增 17 条回归）
- `ruff` 全清、`mypy` 全清
- 专项：`test_v2_position_state_gate.py` 45 条、`test_portfolio_pnl.py` 27 条、
  `test_position_state.py` 13 条、`test_p1_position_and_t_chain.py` 12 条

## 复查的元结论

9 个问题里有 **3 个属于同一模式：测试验证了自己写的字符串，而不是生产组件真正
持有的值**（第 1、3、5 条）。批次 11 修的 `long_position` 是第 0 个。这不是巧合，
而是本项目最容易反复踩的坑，因此在批次 13/14 的新测试里，凡是涉及 role / horizon /
strategy 归属的断言，都改为**从生产对象取值再比较**。
