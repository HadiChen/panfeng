# 批次 12 — 状态机接入 v2 生产链

关闭 `TODO.md` §P1-3 的保留缺口：

> 状态机虽已算法正确并与真实批次账本对过账，但 `next_position_state` /
> `replay_states` / `allows_new_entry` **尚未接入 v2 生产链**。

## 1. 接入方式

新增 `panfeng/portfolio/position_gate.py`，作为状态机与 v2 链之间的**唯一**接面。

`v2_pipeline.py` 只在 `_cover_and_resolve_candidates` 里加了一处调用（有持仓时才跑）：

```python
position_state: str | None = None
if position is not None:
    gated = gate_position_action(
        action=action, position=position,
        candidate=winner_candidate, assessment=assessment,
        trade_date=trade_date, fallback_role=role,
    )
    position_state = gated.state
    action = gated.action
    if gated.classification is not None:
        classification = Classification(gated.classification)
    winner_candidate["position_state"] = gated.state
```

为什么单独一个模块：状态机是**对已有持仓的约束**，不是决策来源。放在独立模块里
让这条边界难以被无意跨越；同时证据映射（最容易漂移的部分）也归它所有。

## 2. 核心不变量：只收紧，不放松

每个分支要么原样返回，要么把动作往"做得更少"的方向推。映射缺口因此降级为
**维持现状**，而不是意外交易。

| 状态 | 收紧结果 | 理由 |
|---|---|---|
| `exited` | 非 exit/no_action → `exit`（+ `reject`） | 结构失效压过一切，叙事和 setup 结论都不能留住坏仓 |
| `temporary_exit` | hold/open/add/positive_t → `reduce`（+ `temporary_exit_watch`） | 交出机动仓，而不是继续持有或加仓 |
| `ma5_break_watch` | reduce/exit/open/add → `hold`（+ `hold_manage`） | 核心长周期仓在短期损伤中保留（批次 11 修好的那条） |
| `ma20_platform_support` / `risk_combination` / `reduce_mobile` | open/add → `hold`（+ `hold_manage`） | 破损但被承接 = 管理，不是新机会 |
| `holding` | open/add → `hold`（+ `hold_manage`） | hold_manage 不等于允许追入 |
| 未知状态 | 原样返回 | 不认识的状态不能变成决策 |

### 一个必须成对收紧的约束

`ActionPlan` 契约强制 action 与 classification 一致：

```
ValueError: classification confirmed_entry cannot emit action hold
```

`_ALLOWED_ACTIONS` 里 `confirmed_entry` 只允许 `open`/`add`，`hold_manage` 才允许
`hold`/`reduce`。所以 gate 若只改 action 不改 classification，整条链会以
`risk_resolution_failed` 收场 —— 看起来像"风控拦住了"，实际是契约报错。

因此 `constrain_action_by_state` 返回**三元组** `(action, classification, reasons)`，
并有专门测试 `test_a_tightened_action_carries_a_classification_that_allows_it`
直接用 `_ALLOWED_ACTIONS` 校验每一对都合法。

## 3. 证据映射的两次修正

### 3.1 不要把数据问题当成结构失效

初版把 `assessment.hard_veto` 直接映射成 `structure_invalidated`。这是错的：
硬否决的原因**包含数据问题** —— `source_conflict`（来源冲突）、`intraday_diverged`
（盘中双源不一致）。那意味着"证据不可信"，而不是"价格结构破了"。

按初版，两个数据源打架会导致**卖出持仓**。修正后：

- `structure_invalidated` ← `stage == "breakdown"`、`structure_damage`、`invalidation_breached`
- `risk_combination_active` ← `hard_veto`

于是来源冲突落到 `risk_combination`（停止加仓），真实结构损伤才强制退出。
测试 `test_a_data_problem_veto_stops_adding_without_forcing_an_exit` 钉住这点。

### 3.2 风险层否决过的动作不得被状态机抬回来

`source_conflict` 场景下风险层已把 `open` 降为 `no_action`，状态机**不能**把它
变回 `hold` —— 那是放松。测试里明确断言结果仍是 `no_action`。

## 4. 报告可见性

`position_state` 写在 candidate 上（进入 `strategy_candidates`），不写进 `ActionPlan`
—— 后者是钉住的契约，本批次不扩展它。收紧本身通过 `reason_codes` 可审计：
`position_state_exited`、`position_state_temporary_exit`、
`position_state_core_ma5_watch`、`position_state_no_new_entry`、
`position_state_holding_no_new_entry`。

## 5. 已知限制（诚实标注）

**`ma5_broken` 未映射**。生产链没有任何字段承载"MA5 破位"，从斜率推导属于臆造。
后果是 `TEMPORARY_EXIT` 与 `MA5_BREAK_WATCH` 这两个状态**当前不可从链上到达**；
可达状态为 `exited`、`ma20_platform_support`、`risk_combination`、`holding`。

单元测试仍覆盖全部十个状态（含这两个），等生产链有了 MA5 破位证据再补映射 ——
补上即可生效，不需要改 gate 结构。

## 6. 回归

`tests/test_v2_position_state_gate.py`（32 条，全绿）：

- 有持仓时 `position_state` 出现在候选上；无持仓时不存在
- `breakdown` / `structure_damage` 强制 `exit`
- 来源冲突 → `risk_combination` 且不强制退出
- `ma20_break` → `ma20_platform_support` 且禁止加仓
- `holding` 下 open 被降为 hold（不追入）
- 19 组参数化覆盖"只收紧"的方向性
- gate 读的是**持仓自己的 role**（不是候选声明的 role），否则核心仓保护无从触发

门禁：`pytest` 全量 **1725 passed**、`ruff` 全清、`mypy` 全清。

## 7. 与其他批次的边界

本批次提交时 P0-4（策略注册）仍在工作区进行中，两者都触及 `v2_pipeline.py`。
为不混淆归属，本提交用 `git apply --cached` **只把本批次的 hunk 放进 index**，
P0-4 的改动原封不动留在工作区。

## 8. 后续复查（批次 14）

批次 14 对本模块做了对抗式复查，发现并修复：

- 模块 docstring 与代码矛盾（仍称 hard veto 计入结构失效）—— 已改写为实际行为；
- `held_role` / `held_horizon` 取"第一个 lot"，混合持仓时核心仓保护依赖批次顺序 ——
  已改为取最受保护的值；
- `positive_t`（含买入腿）在禁入状态下未收紧、`temporary_exit` 下 `inverse_t` 未收紧 ——
  已补齐；
- 前态被写死为 `established` 却以记录形式呈现 —— 已增加 `previous_state` /
  `previous_state_known` 显式区分；
- 禁入状态集合与 `position_state._NO_NEW_ENTRY_STATES` 不一致 —— 已统一为单一来源。

详情见 `../batch-14-review-fixes/README.md`。
