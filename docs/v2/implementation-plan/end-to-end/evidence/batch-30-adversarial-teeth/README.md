# 批次 30 — 对抗测试有牙齿：破坏实现、看套件变红（第一节最后一条）

关闭 `TODO.md` 第一节最后一条未勾项：

> 全部交易语义对抗测试通过，且**真实工件证明测试不是只复述当前实现**。

前半句容易，后半句才是这道门的本意。一个只会复述实现的测试套件，无论实现做什么
都会通过——那样的"全部通过"不携带任何信息。

证明的方法只有一个：**故意破坏实现，要求套件变红**。而且要求同一个文件在破坏前
是绿的，否则红了也说明不了破坏被抓住（可能文件本来就是坏的）。

## 1. 方法

每个案例对同一个测试文件跑两遍（同一进程）：

1. **control**（无破坏）——必须通过。不通过则该案例什么也证明不了，meta 测试会
   大声失败。
2. **sabotage**——实现被补丁替换，必须以 `ExitCode.TESTS_FAILED` 结束。**断言要
   失败，而不是收集要崩溃**：让 import 挂掉证明的是文件跑不起来，不是它的测试
   会注意。

补丁打在**消费者实际使用的每一个绑定**上。做了 `from X import name` 的模块持有
自己的引用，只补源模块等于破坏了一个没人调用的副本——那什么都证明不了。

## 2. 六个破坏，每一个都是本项目真实撞过或害怕的 bug

| 破坏 | 对应的真实教训 | 抓住它的测试文件 |
|---|---|---|
| `role_canonicalisation_noop` | 批次 11：账本 canonical 后是 `core_position`，比较却用裸字符串 `core`——核心仓保护测试自洽、生产失效 | `test_p1_position_and_t_chain.py` |
| `band_clamped_to_price` | 批次 22 记录过的失败模式：禁追位被夹到现价 = 扩大入场区间 | `test_entry_levels_in_chain.py` |
| `market_risk_level_dropped` | 批次 23：阶梯顶端的总风险层不存在时，「先确定总风险」只是句话 | `test_budget_ladder_order.py` |
| `tradability_gate_noop` | 批次 28：停牌数据在库里、评估也算出最坏情况，却没人拒绝 | `test_tradability_gate.py` |
| `t_exposure_double_counted` | 批次 25：T 净暴露为零，按买入腿记账会把持仓记两次 | `test_t_legs_in_chain.py` |
| `suspension_ignored_on_unlock` | 批次 11/26：停牌批次不得仅因交易日推进而解锁 | `test_suspension_unlock.py` |

结果（冻结在 `sabotage-results.json`，SHA-256 见 `.sha256`）：
**六项全部 `control=0 / sabotage=1 / caught=True`，`all_proven: true`。**

## 3. 过程中两次"没变红"，都比变红更有价值

**第一次：`role_canonicalisation_noop` 在 `test_position_state.py` 上没红。**
原因正是批次 11 的教训重演——那个文件的测试**手写 `role="core"`**，而 identity
归一化恰好产生同样的字符串，所以测试照常通过。能抓住它的只有从**真实批次**取
role 的 `test_p1_position_and_t_chain.py`。这条已经在案例里写成注释：单元测试
手写期望字符串的地方，正是牙齿长不出来的地方。

**第二次：`t_exposure_double_counted` 的补丁没落到测试用的引用上。** `tests/`
不是包（无 `__init__.py`），pytest 以顶层名导入测试模块，`tests.test_portfolio_budget`
与它是**两个不同的模块对象**——补丁打在了 pytest 从不导入的那份上。改为走链路
（pipeline → `allocate_budget` → 模块全局的 `propose_budget`），破坏就 reach 得到了。

两次失败都改进了表里的注释与目标文件——这正是这套 harness 的用途：它不仅证明
测试有牙齿，还顺手指出了哪些测试是复述。

## 4. 工件

- `sabotage-results.json` — 六项结果 + 方法说明 + `all_proven`
- `sabotage-results.sha256` — `7adc726de6f7ef96dda7ad9e7294da1adee5135e15778f1ed0efaf3e1274fa92`
- `generate.py` — 生成器，可随时重放（重放会得到新的时间戳，但同一套破坏应对同一套测试）

## 5. 门禁

- `pytest` 全量 **2098 passed**、零失败（本批次 +7：6 个案例 + 1 条表完整性检查）
- `ruff` / `mypy` 全清

## 6. 保留缺口（诚实标注）

- 六个破坏覆盖的是**第二节二十项里风险语义最重的六类**，不是全部二十项。扩展到
  每一项都有对应破坏是长期任务；本批次的产出是**机制 + 表**，加一项是一个
  `Sabotage` 条目的事。
- meta 测试在单进程内跑 `pytest.main`，因此它验证的是同一进程内的补丁可见性。
  跨进程的破坏（如环境变量驱动的特性开关）不在覆盖范围内。
