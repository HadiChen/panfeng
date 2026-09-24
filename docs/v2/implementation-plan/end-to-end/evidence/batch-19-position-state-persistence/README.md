# 批次 19 — 持仓状态持久化与可达性（P1-3）

关闭批次 14 复查时记录的两个 P1-3 保留缺口：

> - 状态机虽已算法正确并与真实批次账本对过账，但 `next_position_state` /
>   `replay_states` / `allows_new_entry` 尚未接入 v2 生产链
> - 状态机尚未接入，且 `temporary_exit` / `ma5_break_watch` / `reentry` 在链上不可达

（接入本身由批次 12 完成；本批次处理"前态是假设"与"状态不可达"。）

## 1. 问题一：前态是假设，不是记录

状态机是**纯函数**：`(previous state, evidence) -> next state`。而没有任何东西持久化
前半个入参，于是每次运行都从 `established` 起步：

- `StateTransition.previous` 在报告里**看起来像历史**，实际是常量；
- 依赖历史的迁移根本无法表达 —— `reentry` 的分支要求当前已在 `temporary_exit` 或
  `reentry`，而这两个状态从来没有被写下来过。

## 2. 问题二：两个证据字段没有生产者

即使有了前态，`temporary_exit` / `ma5_break_watch` / `reentry` 仍然不可达，因为
`ma5_broken` 与 `intraday_confirmed` 从未被映射 —— 而 signal input **确实**携带
这两个信息：

| 状态机输入 | 生产来源 | 语义 |
|---|---|---|
| `ma5_broken` | `close < ma5` | 价格收在 MA5 下方 |
| `intraday_confirmed` | `last_above_vwap is True` | 价格回到当日 VWAP 上方 |

关键细节：`ma5_broken` 被定义为**状态**而不是事件（"收在 MA5 下方"），因为候选不携带
前一日收盘，把它当事件就需要一次前一日比较 —— 那是**编造**。定义写得诚实比术语好听
重要。

另一个细节：`intraday_confirmed` 只认字面 `True`。缺失不是确认；把缺失当确认会让接回
分支在没有证据的情况下触发。

## 3. 实现

### 3.1 表（`007_position_states.sql`）

```sql
CREATE TABLE position_state_history (
    record_id, account_id, symbol, state, previous_state, trade_date,
    trigger_facts, evidence_refs, lot_references, recorded_at
);
```

Append-only：一个持仓的历史**就是**这串行，生效状态是最新一行。记录而非更新，意味着
"这个批次什么时候开始被当作受损"永远可答。

`account_id` 是键的一部分：状态只存在于**持仓**，而持仓只存在于账户。没有绑定账户的
运行没有持仓，因此什么都不记。

### 3.2 读写（`position_state.py`）

```python
latest_state(connection, *, account_id, symbol) -> str | None
record_state(connection, *, account_id, symbol, transition, recorded_at=None) -> str
state_history(connection, *, account_id, symbol) -> tuple[dict, ...]
```

`None` 表示**没有历史**，与"我们知道它是 `established`"不同。把两者合并就会重新引入
持久化本要移除的那个假设。

### 3.3 接入（`v2_pipeline` / `v2_decision` / `heartbeat`）

- pipeline 接受 `previous_position_states`，用它作为 gate 的 `previous_state`；
- 报告的 `position_states` 携带 `state` / `previous_state` /
  `previous_state_known` / `trigger_facts` / `lot_references`；
- **heartbeat 负责读写**：运行前从库读各标的状态，运行后写回。

两个刻意的顺序与过滤规则：

1. **先决策、后持久化**。一次运行得出的状态是"这次运行**得出**的结论"；为一次随后
   失败的运行写状态，会让下一轮从不曾发生的结果出发推理。
2. **`previous_state_known=False` 的迁移不写**。把它写进去就是把假设变成历史，下一轮
   会把它当记录读。因此一个持仓**第一次**运行什么都不记，第二次才有真实的前态可用。

## 4. 可达性：前后对比

| 状态 | 批次 12（接入后） | 批次 19（本批） |
|---|---|---|
| `holding` | ✓ | ✓ |
| `ma20_platform_support` | ✓ | ✓ |
| `risk_combination` | ✓ | ✓ |
| `exited` | ✓ | ✓ |
| `temporary_exit` | ✗ 无 MA5 证据 | **✓** |
| `ma5_break_watch` | ✗ 无 MA5 证据 | **✓** |
| `reentry` | ✗ 无前态 + 无正面盘中证据 | **✓** |
| `repaired` / `reduce_mobile` | ✗ | ✗（无对应证据字段，见 §6） |

`test_reentry_is_reachable_once_the_previous_state_is_supplied` 是这条链的验收：
前态 + 不破位 + 盘中确认三者齐备时，位置真的进入 `reentry`。

## 5. 一个必须说清的语义：接回需要"不再破位"

写测试时才发现的一条：`ma5_broken` 在状态机里**排在接回分支之前**。所以：

| 前态 | 短期状态 | 盘中确认 | 结果 |
|---|---|---|---|
| `temporary_exit` | 仍破位 | 有 | `temporary_exit`（继续交出机动仓） |
| `temporary_exit` | 不再破位 | 有 | **`reentry`** |
| `temporary_exit` | 不再破位 | 无/缺失 | `holding`（损伤已修复，回到正常） |

第一行是刻意的：一个**仍在漏水**的仓位不该被"接回"，接回是针对已经停止受损的位置。
第三行也不是缺陷 —— 不再破位就是不再破位，`reentry` 是更窄的断言（"正在回来"），
需要确认才能这么说。

初版测试把第三行写成 `temporary_exit`，被实现纠正后改为 `holding`，并把这条语义写进
测试名。

## 6. 测试（`tests/test_position_state_persistence.py`，23 条）

- **存储**：写入读回；无历史为 `None`；最新生效而历史全留；同输入幂等不重复追加；
  触发事实/批次引用/交易日都被记录；状态按账户隔离；账户/符号/时区守卫
- **重放**：持久化的前态能复现下一次迁移
- **可达性（端到端）**：无历史时 `previous_state_known=False`；价格在 MA5 下方 →
  `temporary_exit`；核心长周期仓同证据 → `ma5_break_watch`；前态 + 不破位 + 确认 →
  `reentry`；缺确认 → `holding`；仍破位 → `temporary_exit`；MA5 缺失 → 不当作破位；
  历史里有别的标的 → 不借用；`position_states` 与候选上的前态字段都出现在报告里
- **幂等**：同输入两次运行产出相同 `position_states`

**测试 fixture 的一个修正**：初版 candidate 用 `confirmed_entry` + `hold`，被契约
（`classification confirmed_entry cannot emit action hold`）拒绝，整段以
`risk_resolution_failed` 收场。生产链不会产生这种组合（classification 与 action
同源），所以这是 fixture 的问题而非实现的 —— 但它**再次演示**了该错误信息有多容易
被误读成"风控拦住了"。fixture 现在按 action 自动选 classification。

## 7. 门禁

- `pytest` 全量 **1919 passed**（新增 23 条）
- `ruff` 全清、`mypy` 全清

## 8. 保留缺口

- **`repaired` 与 `reduce_mobile` 仍不可达**：它们分别需要"结构已修复"和"请求减少机动
   仓"两种证据，signal input 没有对应字段。没有映射就没有状态，不臆造。
- **状态持久化只在绑定了账户时生效**：`_persist_position_states` 需要 `account_id`。
   未绑定账户的运行没有持仓，逻辑上不记录，但这也意味着"接入前的历史"永远补不回来 ——
   迁移不存在，历史从启用那天开始。
- **`record_state` 未校验状态名**：它接受任意字符串作为 `state`/`previous_state`。
   调用方（pipeline）只传状态机产出的值，但直接调用可以写入任意值。加白名单校验是
   一个小改动，本次未做。
- **历史未设保留策略**：每次运行给每个持仓追加一行，长期看会线性增长。本机单用户规模下
   可接受，未做清理。
