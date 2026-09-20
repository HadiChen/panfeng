# 批次 7c-5 v1 日报停产验收记录

日期：2026-09-18

## 范围

本记录只证明"心跳生产链不再生产 v1 日报"这一件事，以及停产前置必须补上的
probe 门禁。它不冒充 `v2 Core Ready`。

## 停产前必须先补的口子（这是本次最关键的发现）

`tools/daily_report.py` 曾经是 probe 证据的唯一校验点：
`panfeng/reports/snapshot.py` 会拒绝 `quote_time` 落在交易时段之外的 probe
（真实的触发案例是腾讯收盘后的 15:15 标记）。

但这道门**从来没有护住 v2**：

- v2 管线读的是 `signal-input-final.json`；
- 该文件由 `tools/build_signal_input.py` 用 `--probe-json` 组装，而这个脚本
  对 probe **不做任何校验**；
- 因此即使 v1 日报拒绝了某个 probe，它早已被写进 `signal-input-final.json`
  并被 v2 照单全收。

也就是说，直接删掉 v1 日报会把一个"看起来有门"的状态变成"明确无门"。
所以停产前先把这道门搬到 heartbeat 的 probe 落盘环节：
探针不通过生产加载器 `load_probe_artifact` 就不落盘、不进 final input，
并记 `probe_artifact_rejected`。

文件：`panfeng/automation/heartbeat.py`（`_validate_probe_artifact`）
测试：`tests/test_heartbeat_probe_gate.py`（3 项，先红后绿）

红灯证据：修之前，15:15 的 probe 和错日期的 probe 都能进入 final input。

## 停产做了什么

`panfeng/automation/heartbeat.py`：

- `build_command_plan()` 不再追加 `tools/daily_report.py`；
- 同时删除 `final_scan`（`signal_scan.py` 对 `signal-input-final.json`）。
  它的唯一消费者就是 v1 日报的 `--signal-json`，留着只是假装 v1 扫描链还在；
- 删除 `output_root` 参数 —— 它的值就是 `reports_directory / "daily"`，
  即 v1 日报输出根目录，停产后不存在"输出位置"这个概念；
- 删掉 `daily_report_failed` / `daily_report_missing` /
  `daily_report_invalid_artifact` 三个错误码，以及 v1 日报的 probe 重试分支；
- `status` 不再依赖 v1 日报的返回码：v2 bundle 不可用即 `failed`
  （不再有"v1 兜底所以算 degraded"的中间态）。

保留 `pre_scan`：探针候选选择仍然依赖 `signal_scan.py`（v1 `scan_records`）。
它不参与最终决策 —— 最终的 `decision_status` / `final_actions` /
`data_integrity` 全部来自 v2 管线。

## 真实工件证据

对真实库跑两次 heartbeat（`--refresh none`，完全离线）：

- `data/reports/daily` **零新增**（2026-09-15 目录 12 个不变，最新修改停在
  2026-09-15 12:50，即停产前）；
- 只产出 `data/reports/v2` 与 `data/reports/automation` 下的 v2 工件。

跑完后的重放中间产物已清理，`data/reports/v2` 回到 40 个。

## 门禁

- 新增 `tests/test_heartbeat_probe_gate.py` 3 项
- 重写 `tests/test_heartbeat_automation.py` 中依赖 v1 日报的断言：
  - `test_pre_scan_failure_skips_the_final_input_builder`
  - `test_out_of_session_probe_is_dropped_and_still_yields_a_decision`
  - `test_final_input_failure_and_v2_conflict_return_fail_closed_heartbeat`
- 全量 pytest：`1385 passed`
  （上轮 1383 + 3 新增 − 1 删除，算术吻合）

## TODO 勾选与未勾选的确切缺口

已勾选（第 28、39 行）：心跳入口已调用统一 v2 生产链，v1 `scan_records`
不再作为最终扫描和动作来源。

**未勾选第 30、40 行**，原因不是代码没改，而是这两行描述的是
"最新真实生产日报"，需要一次停产后的成功运行来落地，而这次没能跑成功：

v2 现在对 8 个候选举出 8 个 `position_actions`（全部 `no_action`、
`executable=false`），而 heartbeat 信封的 `MAX_ACTIONS` 是 3，
`validate_heartbeat_result` 直接拒绝发布 —— 心跳以
`heartbeat final_actions exceed bounded limit` 失败。

已确认这不是本轮引入的回归：

- 用历史冻结输入 `2026-09-15-intraday-20260915T043656488840Z` 的
  `signal-input-final.json` 跑当前代码 → 8 个动作；
- 用同一份输入跑 HEAD worktree（`4f56a0e`）的代码 → 也是 8 个动作。
- 而 22 个历史 v2 工件记录的是"8 候选 → 1 动作"。

即 v2 的动作收敛行为在 HEAD 之前就已经变化，与 7c-5 无因果关系。
但它确实是"停产后系统实际跑不通"的直接阻塞，归批次 7（候选裁剪与执行计划）
决策：是放宽信封容量，还是让 v2 重新收敛动作数。

## 其他已知遗留（本轮未动）

- `tools/lifecycle_report.py` 的 paper 输入清单仍校验
  `data/reports/daily/{trade_date}/{report_id}/report.json`。历史 manifest 依然
  有效（v1 工件还在磁盘上），但停产后无法再纳入新的交易日。
- v2 决策列表没有 cursor/limit 分页。
- `DecisionPage` 仍读 `market_state.regime`，而 v2 真实没有这个字段。
- `/reports`、`/reviews` 仍读 v1 数据库索引（历史数据不会丢，但不再增长）。

## 7c-6：final_actions 语义修正与停产后首次成功运行

日期：2026-09-20

### 阻塞的真实性质：不是容量太小，是字段语义错配

上一节把阻塞记为"v2 对 8 个候选举出 8 个动作，超过 `MAX_ACTIONS=3`"。
这个说法不完整。查清后的性质是：

- `heartbeat.py` 曾把 v2 的 `position_actions` 原样当作信封的
  `final_actions`（`report_actions = position_actions`）；
- 而 `v2_pipeline.py` 是**对每个 resolved 候选各产出一条**
  `build_action_plan(...)`，不管该行的 `action_type` 是不是 `no_action`；
- 所以 `position_actions` 是**逐标的的报告行**，不是"本次运行想干什么"。

把不可执行的观察行塞进一个受 `MAX_ACTIONS=3` 约束、语义为"最终动作"的
字段，会让"今天什么也不做"的日子看起来像"今天要干 8 件事"，并恰好在
最安静的日子触发安全阀。

`render_heartbeat_text` 的既有文案（"【最终动作】/ 无可执行动作"）和
`MAX_ACTIONS` 的存在本身都说明：设计意图就是"只放意图"。

### 改了什么

`panfeng/automation/heartbeat.py`：

- 新增 `_final_actions(position_actions)`：只放行 `action_type != no_action`
  的行；行不是对象、或没有 `action_type` 时直接抛错（fail-closed，不猜）；
- 信封组装处改用 `_final_actions(position_actions)`；
- 持久化信封与 v2 工件的镜像一致性校验同步改用同一函数，否则两者会对不上。

放宽的是"观察行"，不是"意图行"：4 个真实交易意图依然会被
`MAX_ACTIONS=3` 拒绝发布。

测试：`tests/test_heartbeat_final_action_projection.py`（4 项，先红后绿）。
另外改了 3 处依赖旧语义的断言。其中一处暴露了一个值得记录的事实：

- `test_t1_sellability_reaches_the_published_action` 原断言"发布出来的动作
  要带 `sellable_quantity=500`"。该行其实是 `no_action`，所以改语义后不再
  进入信封 —— T+1 可卖数量现在只存在于 v2 工件里。信息没有丢失，信封本来
  就该是"摘要 + 工件引用"，不是完整报告的复制品。测试改从工件读并改名。

### 真实工件证据

离线重放（`--refresh none`，trade_date=2026-09-15，session=intraday）：

| 项 | 结果 |
| --- | --- |
| v2 `position_actions` | 8 条，`action_type` 全为 `no_action` |
| 信封 `final_actions` | 0 条 —— 不再触发 `MAX_ACTIONS=3` |
| `decision_status` | `ready` |
| v2 工件 | `schema_version=2`，落在 `data/reports/v2` |

即：停产后生产入口第一次跑出可发布的 v2 决策信封，而不是被安全阀拒发。

### Caveat（必须记住，不要当成已验证）

这次运行是 `status=degraded`、`failed_layer=probe`：**8 个 probe 全部被
7c-5 加的门禁拒绝**。

原因不是门禁有 bug，而是离线重放的固有局限：probe 脚本取的是实时行情
（运行当天 2026-09-20），而重放的 `trade_date` 是 2026-09-15，日期对不上，
门禁正确地拒绝了。真实交易日运行时不存在这个矛盾。

但这个 caveat 意味着一件事仍未验证：**probe 门禁在真实交易日是否会误伤
合法 probe**。运行当天是周日，无法验证。若误伤，每次心跳都会 degraded。
需要在下一个交易日跑一次确认。

### 门禁

- 新增 4 项，改 3 处既有断言
- 全量 pytest：`1389 passed`（上一节 1385 + 4 新增）
- `ruff check` / `ruff format --check` / `mypy` 对改动文件均通过
