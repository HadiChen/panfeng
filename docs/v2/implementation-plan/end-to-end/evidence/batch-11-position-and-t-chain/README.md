# 批次 11 — P1-3 持仓状态机 / P1-4 正 T 反 T：真实批次账本闭环

本批次覆盖 `TODO.md` §P1-3（完整持仓动作和状态机）与 §P1-4（正 T / 反 T）中
**代码已具备、但从未与真实批次账本对过账**的那部分。

## 1. 起因：一个真实的 sileng defect

`panfeng/portfolio/position_state.py` 里有一条保护，用来守住"核心仓在只有短期
被破坏时不应被砍掉"这条语义：

```python
core_long = (
    evidence_input.role == "core"
    and evidence_input.holding_horizon == "long_position"
)
```

它有**两个串行失效点**，任意一个都足以让保护永不生效：

| 比较 | 代码期望 | 批次账本真实值 | 结果 |
|---|---|---|---|
| `holding_horizon` | `"long_position"` | `cycle_position` / `swing_position` / `tactical_position` | `"long_position"` **根本不是合法 horizon**，保护永不命中 |
| `role` | `"core"` | canonical 后为 `core_position` | 若调用方直接传 lot 的值，`== "core"` 也不匹配 |

`_HOLDING_HORIZONS = frozenset({"cycle_position", "swing_position", "tactical_position"})`
（`panfeng/portfolio/account.py:26`）里没有 `long_position`。也就是说：

> 真实持仓里的 core 周期仓在 MA5 破坏时，会被当成机动仓判 `TEMPORARY_EXIT`
> —— 恰好砍掉研究论点真正想留住的那部分暴露。

而它是**被 UNIT TEST 掩盖的**：
`tests/test_position_state.py::test_a_core_long_horizon_lot_is_kept_when_only_the_short_term_breaks`
自己手写 `holding_horizon="long_position"`，于是测试自洽、绿灯，生产失效。

这正是批次 10 想抓的那类问题：**U 单测自己写下它被期待的字符串，而不是读生产
组件真正持有的值。** 所以本批次的测试文件里，**所有 role / horizon 都从真实
LotLedger 批次上取值**，绝不手写字面量。

## 2. 修复

`panfeng/portfolio/position_state.py`：

```python
from .ledger import canonical_position_role

_LONG_HORIZONS = frozenset({"cycle_position", "long_position"})

role = canonical_position_role(evidence_input.role)
core_long = (
    role == canonical_position_role("core")
    and evidence_input.holding_horizon in _LONG_HORIZONS
)
```

- 两侧都过 `canonical_position_role`，因此 `"core"`、`"core_position"`、
  `"trading"`、`"trading_position"` 都能被正确识别；
- `_LONG_HORIZONS` 同时认 `cycle_position`（账本规范值）和 `long_position`
  （历史别名），既修好生产又不破坏旧调用与既有测试。

修复前后对照：

| 场景 | 修复前 | 修复后 |
|---|---|---|
| `core_position` + `cycle_position` + MA5 破坏 | `temporary_exit`（误砍） | `ma5_break_watch`（正确） |
| `core` 别名 + `cycle_position` + MA5 破坏 | `temporary_exit` | `ma5_break_watch` |
| `trading_position` + `swing_position` + MA5 破坏 | `temporary_exit` | `temporary_exit`（不变） |

既有 13 条 `test_position_state.py` 全部保持通过。

## 3. 端到端回归

新文件 `tests/test_p1_position_and_t_chain.py`（12 条，全绿）。它的每个
`role` / `horizon` 都取自 `lot_of(ledger, tx_id)` 返回的真实批次：

```python
def evidence_for(lot, **overrides):
    fields = {"role": lot.role, "holding_horizon": lot.holding_horizon}
    fields.update(overrides)
    return PositionStateInput(**fields)
```

### P1-3（状态机 + 账本）

| 测试 | 钉住的不变量 |
|---|---|
| `test_p1_3_core_long_lot_survives_a_short_term_break` | 核心周期仓 MA5 破坏只 `ma5_break_watch`（本批次的核心回归） |
| `test_p1_3_trading_lot_on_the_same_break_gives_up_the_mobile_part` | 同证据下 trading/swing 仓走 `temporary_exit`，且不可再开新仓 |
| `test_p1_3_structure_failure_outranks_the_role_protection` | 结构失效时角色保护不能变成"死扛坏仓"的借口 → `exited` |
| `test_p1_3_auxiliary_reading_alone_never_moves_a_real_lot` | 仅有盘中确认 + 平台承接、无损伤时保持 `holding` |
| `test_p1_3_replay_across_sessions_is_restartable` | 连续交易日重放逐字幂等，且携带批次引用 |
| `test_p1_3_exit_consumes_only_sellable_lots_and_leaves_locked_alone` | 退出只卖可卖部分，当日买入锁定仓留到次日 |

### P1-4（两腿 T + 账本）

| 测试 | 钉住的不变量 |
|---|---|
| `test_p1_4_positive_t_buys_first_then_sells_an_existing_lot` | 正 T 先买后卖，卖出腿不超过既有可卖 |
| `test_p1_4_positive_t_buy_lot_is_locked_until_the_next_session` | 正 T 买入批次当日锁定，次一交易日转可卖（T+1） |
| `test_p1_4_inverse_t_sells_first_and_buys_back` | 反 T 先卖后买，卖出腿受真实可卖上限约束 |
| `test_p1_4_a_t_never_consumes_the_core_lot` | T 只在 trading 批次内进行，核心仓 (`core_position`) 不被触碰 |
| `test_p1_4_no_sellable_base_refuses_to_fabricate_a_t` | 只有锁定仓时返回 `TRejection(missing_sellable_base)`，不伪造 T |

### 组合

`test_p1_3_and_p1_4_agree_on_one_real_position`：同一份真实持仓，两个组件对账 ——
健康时可卖 300 且能规划可执行 T；同样的标的在 MA5 破坏后进入 `temporary_exit`
并禁止新开仓（含 T 的买入腿）。若两个组件对"什么是可卖"理解不一致，这里会红。

## 4. 门禁

```bash
conda run -n panfeng python -m pytest tests/test_p1_position_and_t_chain.py -v   # 12 passed
conda run -n panfeng python -m pytest                                            # 全量通过
conda run -n panfeng python -m ruff check tests/test_p1_position_and_t_chain.py panfeng/portfolio/position_state.py
conda run -n panfeng python -m mypy tests/test_p1_position_and_t_chain.py panfeng/portfolio/position_state.py
```

## 5. 保留缺口（诚实标注，不夸大）

本批次**没有**把状态机接进 v2 生产链调用点。`next_position_state` /
`replay_states` / `allows_new_entry` 目前仍只被自己的测试引用 —— 全仓库源码的
引用点只有 `tests/test_position_state.py`、`panfeng/portfolio/position_state.py`
本身，以及 `docs/v2/slope-regime-classifier.md`。

也就是说：这条通道现在是"算法正确 + 与账本对过账"，但 v2 决策链还没调用它。
接入 v2 生产链（`panfeng/automation/v2_pipeline.py`）是独立的后续任务，需要
与持仓侧的ebindings 一起设计，本批次不做。
