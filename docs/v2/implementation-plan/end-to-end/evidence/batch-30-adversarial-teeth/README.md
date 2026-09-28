# 批次 30（扩展）—— 对抗测试有牙齿：破坏实现、看套件变红（第一节最后一条）

关闭 `TODO.md` 第一节最后一条未勾项：

> 全部交易语义对抗测试通过，且**真实工件证明测试不是只复述当前实现**。

前半句容易，后半句才是这道门的本意。一个只会复述实现的测试套件，无论实现做什么
都会通过——那样的"全部通过"不携带任何信息。证明的方法只有一个：**故意破坏实现，
要求套件变红**；并要求同一个文件在破坏前是绿的，否则红了也说明不了破坏被抓住
（可能文件本来就是坏的）。

## 1. 方法

每个案例对同一个测试文件跑两遍（同一进程）：

1. **control**（无破坏）——必须通过。不通过则该案例什么也证明不了，meta 测试会
   大声失败。
2. **sabotage**——实现被补丁替换，必须以 `ExitCode.TESTS_FAILED` 结束。**断言要
   失败，而不是收集要崩溃**：让 import 挂掉证明的是文件跑不起来，不是它的测试
   会注意。

### 为什么补丁要"打遍所有已加载模块"

只补源模块往往会破坏一个没人调用的副本，于是**什么都证明不了**。两种 import 形状
会造成这件事：

- 做了 `from X import name` 的模块持有自己的引用；
- `tests/` 不是包（无 `__init__.py`），pytest 以裸名导入测试文件
  （`test_setup_evaluator`），而本表也能以 `tests.test_setup_evaluator` 取到它
  —— **两个不同的模块对象**。

所以 `_patch_all` 在本项目所有已加载模块中替换同名属性。故意做得钝：过于精准的
破坏是静默失效的破坏，而静默失效正是这个文件要检测的那一种失败。

## 2. 覆盖：第二节二十项，逐项一个破坏

结果（冻结在 `sabotage-results.json`，SHA-256 见 `.sha256`）：
**十五项全部 `control=0 / sabotage=1 / caught=True`，`all_proven: true`。**

| 破坏 | 第二节 | 见证文件 |
|---|---|---|
| `schema_version_downgraded` | 2 | `test_decision_bundle.py` |
| `setup_conditions_all_pass` | 4 | `test_setup_evaluator.py` |
| `classification_flattened` | 6/7 | `test_v2_setup_integration.py` |
| `risk_overlay_cleared` | 8 | `test_risk_overlay.py` |
| `role_canonicalisation_noop` | 9 | `test_p1_position_and_t_chain.py` |
| `strategy_filter_dropped` | 10 | `test_lot_ledger.py` |
| `t_exposure_double_counted` | 11 | `test_t_legs_in_chain.py` |
| `sells_require_entry_band` | 12 | `test_v2_execution_plan.py` |
| `band_clamped_to_price` | 13 | `test_entry_levels_in_chain.py` |
| `level_order_unchecked` | 14 | `test_v2_execution_plan.py` |
| `scenarios_truncated` | 15 | `test_execution_plans_in_chain.py` |
| `structure_rewritten_by_intraday` | 16 | `test_structure.py` |
| `empty_sell_proposed` | 17 | `test_portfolio_budget.py` |
| `transaction_conflicts_ignored` | 18 | `test_portfolio_persistence.py` |
| `indicator_reports_available_without_value` | 19 | `test_atr_indicator.py` |

第一节 1 与 3（v1 已退休、v2 工件真实存在）是**工件事实**而非代码行为，无法用
破坏代码的方式证伪；它们由批次 29 的真实工件扫描证明。第二十项（`decision_report`
真实跑链）的破坏无处可打——该 CLI 没有可替换的中间层——已在表中如实不列。

## 3. harness 抓到的四个"没变红"，每一个都比变红有价值

**① `role_noop` 在 `test_position_state.py` 上没红。** 那个文件的测试**手写
`role="core"`**，identity 归一化恰好产生同样字符串。这正是批次 11 教训的重演：
单元测试写下它期待的字符串的地方，正是牙齿长不出来的地方。能抓住的只有从**真实
批次**取 role 的文件。

**② `strategy_filter_dropped` 在任何现有测试上都没红。** 追下去发现：策略隔离的
守卫在 `LotLedger.record` 的 `matching_sellable` 校验上，而既有测试只卖 200 股
（恰好等于该策略持仓）——**守不守结果都一样**。守卫真实存在，但**没有任何测试
走过它真正起作用的那种情形**。已补一条见证测试：卖出 300 股（超过本策略持仓）
必须拒绝，且另一策略的 100 股必须原封不动。这是 harness 直接产出的一条新测试。

**③ `level_order_unchecked` 打在 `ExecutionPlan` 上没红。** 见证断言的是
`ActionPlan` 契约层的理由码，而契约的 `__post_init__` 无法从外部局部替换。改为
破坏投影的裁决（一律 executable），由断言可执行性的文件抓住。

**④ `scenarios_truncated` 最初写错字段。** `NextDayScenarios` 是三个具名字段
（`gap_up` / `flat_open` / `gap_down`），不是列表；最初按列表截断等于没改。

四者都已修好并写进表里的注释——这套 harness 不仅证明测试有牙齿，还顺手指出了
哪些测试是复述、哪些不变量根本没人走过它起作用的情形。

## 4. 工件

- `sabotage-results.json` — 十五项结果 + 方法说明 + `all_proven`
- `sabotage-results.sha256` — `4df95509e6644c8cc7e970e34423c53518ca7f9abe68d38f730bc3b14c877fa0`
- `generate.py` — 生成器，可重放

## 5. 门禁

- `pytest` 全量 **2108 passed**、零失败（本批次 +16，含 1 条新见证测试）
- `ruff` / `mypy` 全清（破坏处的类型违规已就地标注——破坏本来就要违反类型）

## 6. 保留缺口（诚实标注）

- 第二节 1、3 是工件事实，由批次 29 的扫描证明，不适用破坏法。
- 第二节 20 无可替换中间层，未列入破坏表。
- meta 测试在单进程内跑 `pytest.main`，验证的是同一进程内的补丁可见性；跨进程
  的破坏（如环境变量驱动的特性开关）不在覆盖范围。
- 第二项新发现的"守卫存在但无人走过"可能不止这一处——每加一个破坏项就可能再
  发现一处，扩展破坏表是持续任务。
