# 批次 24 — 执行计划单一生产者与逐标的执行计划（P1-5）

关闭两条：

- `TODO.md` 行 423/424：每个新买入或锁定仓同时输出高/平/低三套次日方案并写明何时转可卖。
- `TODO.md` 行 417 的一部分：计划要有**订单方向**。

顺带修掉一个**自相矛盾的报告字段**。

## 1. 执行计划被建了两次

`project_execution_plan`（`panfeng/reports/execution_plan.py`）是钉住的契约：校验
`next_day_plan` 合法性、`size` 非负、可卖数量够不够、买入必须有区间和压力/失效位、
需要次日方案时缺了就拒绝 —— **但只有测试调用它**。

生产链上，`_execution_blocks`（`v2_pipeline.py`）从**已序列化的 action dict** 里手工
重建同一个块。这是一个**有损的第二生产者**：

- 无任何校验；
- 丢掉了契约定义的 `pressure`、`invalidation`、`size`、`sellable_quantity`、
  `locked_quantity`、`intraday_evidence_status`、`next_day_plan` 字段；
- `ActionPlan` 对象在 1390 行被 `plan.to_dict()` 立即序列化丢弃，类型信息就此消失。

两个生产者建同一个计划，就是它们互相漂移的方式。

## 2. 修复：单一生产者 + 逐标的计划

- 风险裁决步骤里，`build_action_plan` 产出的**同一个** `ActionPlan` 现在立刻被投影成
  类型化 `ExecutionPlan`（经 `project_execution_plan`），随符号一起收集。
- 报告新增 `execution_plans` 区块：**每个持仓动作对应一份完整计划**，含订单方向、
  数量、可卖/锁定、全部价位与三套次日方案。此前只有"运行头条"一个信封，逐标的细节
  要读者自己从 action dict 推断。
- 信封块改为**从这些类型化计划中选取**（可执行的优先，否则第一个非 no_action），
  不再手工重建。三套次日方案的 t1 块直接读类型化对象的 `as_tuple()`，不再重复推导。

`next_day_plan="flat_open"` 是三套方案的**基准情形标签**（中间情形），不是预测；
报告无论如何都带全部三套，可执行性从不依赖这个标签。

## 3. 顺带修掉的自相矛盾

旧信封的 `executable` 只看运行状态：

```python
execution["executable"] = status is DecisionStatus.READY
```

后果是同一个块里 **reason code 与 executable 互相矛盾**。批次 10 的冻结工件就记录了
这个状态：

```
execution_plan.executable = True   reason_codes = ['portfolio_resolution_pending']
position_actions[0].executable = False
```

一个动作被 `portfolio_resolution_pending` 阻断，信封却说它可执行 —— 这正是项目一直在
防的"伪成功"。现在信封的 `executable` = 运行 READY **且** 契约判定可执行，reason codes
随信封一起走，拒绝理由可审计。

没有测试钉死旧矛盾（全部既有断言要么是 `is False`，要么是条件式），语义收紧不破坏
任何既有测试。

## 4. 订单方向

`ExecutionPlan.order_side` 由动作派生：`open/add/positive_t → buy`，
`reduce/exit/inverse_t → sell`，`hold/no_action/temporary_exit_watch → none`。

显式写出来而不是让每个读者重新推导，因为两处容易看错：**T 动作含买入腿**，虽然它的
分类读起来像"管理持仓"；`temporary_exit_watch` 是卖出姿态但本身不再下单。

## 5. 测试（`tests/test_execution_plans_in_chain.py`，13 条）

- 订单方向覆盖全部九种动作；分类按动作匹配（`positive_t` 需 `hold_manage`，
  `exit` 需 `temporary_exit_watch` —— 契约的 `_ALLOWED_ACTIONS` 决定的）
- 缺价位的计划即使动作本身可执行也不可执行（契约自己的守卫）
- **链上**：买入计划带完整价位集（pressure/invalidation/entry_band/size/可卖/锁定/
  分时状态），`size` 来自预算决策的 `proposed_quantity`
- 信封与逐标的计划一致；三套次日方案仍完整到达 t1 块
- **被阻断的动作不得在信封里说可执行**（旧矛盾的回归测试）
- 卖出计划报 sell 侧、可卖 500
- 预算拒绝 → size 0 且不可执行
- 每个持仓动作都有对应投影计划
- 参数化：open/reduce/hold 三种动作的报告侧别

既有 135 条 v2/execution_plan/decision_bundle/heartbeat 测试全部通过、未改动。

## 6. 门禁

- `pytest` 全量 **2024 passed**、零失败
- `ruff` / `mypy` 全清

## 7. 保留缺口（诚实标注）

- **加仓条件、仓位比例、成交限制仍未实现**（行 417 的剩余三项）。这三项都需要真实
  来源，不该编字符串充数：仓位比例需要一个明确的分母决定（可用现金还是总权益）、
  加仓条件属于策略语义、成交限制需要把 `execution_constraints`（目前只报告不改仓位）
  真正接进计划。行 417 因此保持未勾。
- **三套方案仍以计划的价位为前提**：没有完整价位的计划诚实地说 `None` 并记
  `next_day_scenarios_missing`，不编造方案。
