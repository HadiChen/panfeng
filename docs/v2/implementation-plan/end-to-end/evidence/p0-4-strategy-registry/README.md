# P0-4 统一策略注册、版本和启停状态

规格：`TODO.md` 的 P0-4（第 148-163 行）。

## 起点：存在一张从未被使用的注册表

开工前核对发现，项目里有两套互相不认识的"策略清单"：

| | 内容 | 是否参与决策 |
|---|---|---|
| `strategies/registry.py` + `definitions.py` | 5 个声明式条目（V1 三个 + V2 两个） | **否** |
| `strategies/setup_evaluator.py::SETUP_SPECS` | 7 个 setup 的 required/supporting/veto | **是** |

生产链的表达很直白，`v2_pipeline.py` 原注释写道：

> strategy_id names the strategy this signal came from - the setup *is* the strategy
> family (ma_pullback_confirm and friends), so **no registry is needed to say it**.

也就是说 `strategy_id` 直接取 `setup.value`，注册表只是被四个工具"按 id 查定义"用
（`lifecycle_report:1354`、`backtesting/engine.py:841`、`validation/preregistration.py:148`），
**没有一处读它的启停状态**。当时 `registry.enabled()` 在生产代码里零消费点 —— 把一个策略
改成 `paused`，挡不住任何东西。

所以 P0-4 不是"给注册表补几个字段"，而是**消除漂移，让注册成为唯一真源**。

## 做了什么

### 1. 契约层（`strategies/registry.py`）

- 生命周期从 `enabled|paused` 两态扩为 **`candidate|active|downgraded|paused|retired` 五态**，
  并定义合法迁移图（`retired` 为终态，不可回退）。
- `StrategyDefinition` 补齐 P0-4 要求的声明：适用板块、适用结构、候选规则、失效条件、
  动作上限、资金角色、验证状态（`unvalidated|backtested|paper_trading|validated`）。
- 输入需求保留 `required / supporting / veto` 三角色。
- **默认 `candidate` 而非 `active`**（第 163 条）：没声称过准备好的策略不得默认开始出信号。
- 身份 = `(strategy_id, strategy_version)`，版本变即身份变（第 155 条）。

### 2. 消除漂移（`strategies/setup_evaluator.py`、`v2_pipeline.py`、`definitions.py`）

- `SETUP_STRUCTURE_MAP`：structure stage → setup 的路由表**下沉到 setup_evaluator**，
  pipeline 的 `_setup_for_stage` 与注册表的 `applicable_structures` **读同一份表**。
- `SETUP_DEFINITIONS` 由 `SETUP_SPECS` **派生**：required/supporting/veto 不复制一遍，
  有测试反向比对两者必须一致。

### 3. 门禁（`v2_pipeline._apply_strategy_gate`）

非 `active` 的策略在**候选生成处**被降级为 `watch_or_reject`：

- `strategy_id` 变成 `watch_or_reject`，被禁策略的 id 不出现在任何归属字段；
- `suppressed_setup` 与 `strategy_not_eligible:<id>` reason code 保留**审计线索**；
- 用 `WATCH_OR_REJECT` 的 spec 重新评估，因此**不会产生信号**。

选源头而不是六个末端分别拦截：风险、冲突、预算、报告、执行计划全都读候选列表，
 refuse 掉构造就等于全部挡住，也不会出现"某条路径忘了加门禁"的漏网。

### 4. 最后一处：样本外验证（`validation/preregistration.py`）

原实现只校验策略存在且版本匹配，**完全没看生命周期**：一个 `retired` 的策略照样能登记新的
样本外窗口（那会读成"支持它的新证据"）。已补 `retired` 拒绝。
`candidate/downgraded/paused` **保持开放** —— 前瞻验证正是它们回到 `active` 的路径，
这里收紧反而会堵死晋级通道。

### 5. CLI（第 161 条）：`tools/list_strategies.py`

```
$ python tools/list_strategies.py
strategy_id@version             family           lifecycle  validation     scope
breakout_follow@1.0.0           breakout         active     backtested     trend_extension|any
reversal_starter@1.0.0          mean_reversion   active     paper_trading  compression_turn,prelaunch_turn|any
trend_reclaim_vwap@1.0.0        trend_structure  active     backtested     trend_reclaim|any
watch_or_reject@1.0.0           watch_only       active     validated      base_building,downtrend,breakdown|any
ma_pullback_confirm@1.0.0       trend_structure  candidate  unvalidated    -|any
...
12 shown / 4 eligible / 12 registered
```

支持 `--eligible-only`、`--format json`、`--strategy-id <id>`（展开完整输入契约）。
完整输出见 `strategy-list.txt` / `strategy-list.json`。

## 一个副产品：三个"看起来活着"的策略

挂砍 `applicable_structures` 时发现 `ma_pullback_confirm`、`ma20_support_reclaim`、
`temporary_exit_watch` 有**完整的 spec 和评估分支**，但 `_setup_for_stage` 的路由表
**从未指向它们** —— 它们是孤儿，没有任何 stage 会选中。

注册契约让这件事显式了：这三者自动落在 `candidate`（非 `active`），因为真值就是
"不可达"。若照抄成 `active`，注册表就会宣称一个路由永远不会选的策略在跑。

## P0-4 九项验收对照

| TODO | 条目 | 落地 |
|---|---|---|
| 152 | 声明全部字段 | `StrategyDefinition` 全字段 + 派生自 `SETUP_SPECS` |
| 153 | 五态生命周期 | `LifecycleStatus` + 迁移图（`retired` 终态） |
| 154 | 禁用后不得进入候选/风险/冲突/预算/报告/模拟交易/样本外验证 | 候选源头降级 + 端到端断言 + preregistration `retired` 拒绝 |
| 155 | 版本变产生新身份 | key 为 `(id, version)` |
| 156 | 多族通过同一契约接入 | 7 个 setup 全部走同一 `StrategyDefinition` |
| 157 | 允许无信号 | `watch_or_reject` 本身 eligible，有测试钉住 |
| 161 | CLI 可列举 | `tools/list_strategies.py` |
| 162 | 同版本冻结输入可重放、顺序无关 | `test_registry_replays_identically_regardless_of_registration_order` |
| 163 | 未验证默认 disabled/research-only | 默认 `candidate` + `unvalidated` |

## 验证

- 新增/更新测试：`tests/test_strategy_registry.py`（10）、`tests/test_p0_4_registry_gate.py`（10）、
  `tests/test_preregistration.py`（+2）。
- 关键回归护栏 `test_eligible_setup_still_produces_its_own_candidate`：
  防止门禁把本该放行的策略也吞掉（否则所有策略静默变 watch-only，0 动作会以错误的理由复现）。
- **变异测试 4/4 被捕获**：`is_eligible` 恒真 / 门禁不降级 / 默认态改 `active` / 孤儿也标 `active`。
- 全量 **1725 passed**；mypy（含测试文件）干净；ruff check/format 干净。

## 过程中两个自我纠正

1. 第一版测试用 `"reversal_starter" not in repr(payload)` 断言"报告里不许出现被禁策略"，
   与我自己设计的审计线索（`suppressed_setup`、reason code）**自相矛盾**。第 154 条禁止的是
   **归属**，不是提及。改为逐个检查 `strategy_id`/`setup_type`/预算行等归属字段。
2. 变异测试还原时漏恢复 `definitions.py`（改了它却还原了 `registry.py`）。已全工程扫描
   `MUTANT` 残留确认清零，并回归验证孤儿仍为 `candidate`。
