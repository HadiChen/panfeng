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

### 离线重放的局限（已由真实交易日运行解除）

这次运行是 `status=degraded`、`failed_layer=probe`：**8 个 probe 全部被
7c-5 加的门禁拒绝**。

原因不是门禁有 bug，而是离线重放的固有局限：probe 脚本取的是实时行情
（运行当天 2026-09-20），而重放的 `trade_date` 是 2026-09-15，日期对不上，
门禁正确地拒绝了。真实交易日运行时不存在这个矛盾。

这曾留下一个未验证项：probe 门禁在真实交易日是否会误伤合法 probe。
**该未验证项已于 2026-09-21（真实交易日）跑通解除**，见下一节。

### 门禁

- 新增 4 项，改 3 处既有断言
- 全量 pytest：`1389 passed`（上一节 1385 + 4 新增）
- `ruff check` / `ruff format --check` / `mypy` 对改动文件均通过

## 7c-7：probe 门禁真实交易日验证（caveat 解除）

日期：2026-09-21（周一，A 股交易日）

### 为什么要跑

7c-6 的 caveat 是"probe 门禁在真实交易日是否误伤合法 probe 尚未验证"。
只有一次**盘中**的真实心跳能回答它：早于 9:30 或晚于 15:00，probe 的行情标记
会落在交易时段之外而被门禁（正确地）拒绝，那次结果没有验证价值。

### 交易日与时段判定

- 交易日：`akshare.tool_trade_date_hist_sina()` 确认 2026-09-21 在交易日历内；
  相邻的 09-19 / 09-20 为周末、09-25 为中秋休市（均不在日历内）。
  这是外部日历源的判定，不是从本地库推断 —— 本地 `daily_bars` 最新只到
  2026-09-15（`--refresh` 之后才补），单靠本地库无法回答"今天是不是交易日"。
- 时段：启动时刻 10:31 CST，落在 `intraday`；门禁的时段窗口是
  `09:25–11:30` / `13:00–15:00`（`panfeng/reports/snapshot.py` 的
  `MORNING_OPEN … AFTERNOON_CLOSE`，经 `_probe_time` → `_is_trading_session_time` 施加）。

### 运行

```
cd /Users/huadi/Desktop/panfeng && \
/Users/huadi/opt/anaconda3/envs/panfeng/bin/python tools/heartbeat.py --refresh primary --format text
```

- 启动 2026-09-21 10:31:08 CST，完成 10:33:34 CST（历时约 2 分 26 秒）
- **运行标识：`2026-09-21-intraday-20260921T023110061011Z`**
- run_dir：`data/reports/automation/2026-09-21/2026-09-21-intraday-20260921T023110061011Z`

### 结果

| 项 | 值 |
| --- | --- |
| `status` | `completed` |
| `decision_status` | `ready` |
| `failed_layer` | `none` |
| `errors` | `[]`（0 条） |
| `probe_artifact_rejected` 出现次数 | **0** |
| `steps` 中 probe 层 | 8 个，`returncode` 全为 `0`，无 `stderr` |
| 信封 `final_actions` | 0 条 |
| v2 工件 `position_actions` | 8 条，`action_type` 全为 `no_action`，`executable` 全为 `false` |

v2 工件：`data/reports/v2/2026-09-21-intraday-20260921T023110061011Z/report.json`
（`schema_version=2`，`status=ready`）。

探针候选来源：`pre_scan` 产出 5 条记录（`max_probe_candidates: 5`），经
sector proxy 扩展后共 8 个探针。

### probe 明细（全部落在交易时段内）

8 个探针全部落盘，`trade_date=20260921`，两个来源（tencent / akshare）齐全；
事后用生产加载器逐个复验，全部通过：

| 标的 | 来源 | `date` | `quote_time` | `high_time` | `low_time` | `load_probe_artifact` |
| --- | --- | --- | --- | --- | --- | --- |
| 000426.SZ | tencent / akshare | 20260921 | 103400 | 093300 / 093400 | 102600 / 102600 | OK（schema=2, audit=complete） |
| 000603.SZ | tencent / akshare | 20260921 | 103400 | 094700 / 094600 | 093200 / 093200 | OK（schema=2, audit=complete） |
| 002156.SZ | tencent / akshare | 20260921 | 103400 | 093000 / 093100 | 094800 / 094800 | OK（schema=2, audit=complete） |
| 002185.SZ | tencent / akshare | 20260921 | 103400 | 093100 / 093100 | 095800 / 094800 | OK（schema=2, audit=complete） |
| 159516.SZ | tencent / akshare | 20260921 | 103400 | 093400 / 093100 | 095800 / 100000 | OK（schema=2, audit=complete） |
| 159652.SZ | tencent / akshare | 20260921 | 103400 | 093300 / 093400 | 101900 / 101900 | OK（schema=2, audit=complete） |
| 600183.SH | tencent / akshare | 20260921 | 103400 | 094300 / 094300 | 093000 / 093100 | OK（schema=2, audit=complete） |
| 600584.SH | tencent / akshare | 20260921 | 103400 | 093000 / 093100 | 095900 / 095900 | OK（schema=2, audit=complete） |

### 结论

**probe 门禁在真实交易日没有误伤合法 probe。** 8/8 通过，
`probe_artifact_rejected` 为 0，`failed_layer=none`，心跳 `completed`。

7c-6 的 caveat 销掉：门禁此前"全部拒绝"是离线重放日期错配造成的，不是门禁缺陷；
真实交易日运行时门禁正确地放行了全部盘中 probe。**不需要动生产代码。**

判据可复核：被放行的 probe 的 `quote_time=103400` 与 `high_time`/`low_time`
全部落在 `09:25–11:30` 内，即门禁不是"没检查"而是"检查后放行"。

### 复现方式

```
/Users/huadi/opt/anaconda3/envs/panfeng/bin/python - <<'PY'
import json, glob
from pathlib import Path
from datetime import date
from panfeng.reports.snapshot import load_probe_artifact
run = "data/reports/automation/2026-09-21/2026-09-21-intraday-20260921T023110061011Z"
for f in sorted(glob.glob(f"{run}/probes/*.json")):
    load_probe_artifact(Path(f), trade_date=date(2026, 9, 21))  # 不抛错即通过
PY
```

### 附带发现（非门禁问题，未改代码）

`render_heartbeat_text` 的 `【工件】` 段经 `_compact_json` → `_bounded_text`
渲染，而 `_bounded_text` 会把路径形态子串（正则 `[/\\][^\s:]+`）替换成
`<path>` 并按字节截断。结果是 `--format text` 输出的 `【工件】` 行既不可读、
也不是合法 JSON（实测为 `{"run_dir":"data<path>:"data<path>`），
`artifacts.run_dir` / `artifacts.v2_decision` 无法从文本里复原。
本次是从 run 目录列表取到 run_dir 的。这是文本投影的显示问题，
与 probe 门禁、与决策语义均无关；是否需要修由老大定。

---

## 7c-8：probe 门禁收盘后负向对照（前提不成立，门禁本身有效）

日期：2026-09-21（周一，A 股交易日，与 7c-7 同一天）

### 为什么要跑

7c-7 证明的是"门禁不误伤"（盘中 8/8 放行）。但**只跑正向不足以证明门禁不是摆设**：
一味放行和"检查后放行"在观测上是一样的。所以需要一次收盘后的对照，
预期 probe 因行情标记落在交易时段之外而被拒（`probe_artifact_rejected`）。

历史上真实的触发案例是腾讯返回 15:15 的标记（收盘后）。

### 前置确认

- 交易日：与 7c-7 同一天，且本次 `--refresh primary` 正常写入
  （snapshot 覆盖、history 5873 行、532 行写入），probe 两个数据源均返回
  `date=20260921` 的真实分钟线 —— 确认是交易日。
- 上午那次确实留下了 run_dir：
  `data/reports/automation/2026-09-21/2026-09-21-intraday-20260921T023110061011Z`
  （`status=completed`、`errors=[]`、`decision_status=ready`、8 个 probe 全部落盘）。
- 启动时刻 15:32:40 CST，晚于 15:00，`session=close`。

### 运行

```
cd /Users/huadi/Desktop/panfeng && \
/Users/huadi/opt/anaconda3/envs/panfeng/bin/python tools/heartbeat.py --refresh primary --format text
```

- 启动 2026-09-21 15:32:40 CST，完成 15:35:00 CST（历时 2 分 20 秒）
- **运行标识：`2026-09-21-close-20260921T073242532891Z`**
- run_dir：`data/reports/automation/2026-09-21/2026-09-21-close-20260921T073242532891Z`

### 结果

| 项 | 值 |
| --- | --- |
| `status` | `completed` |
| `decision_status` | `ready` |
| `failed_layer` | `none` |
| `errors` | `[]` |
| `probe_artifact_rejected` 次数 | **0** |
| probe 落盘数 | **8 / 8** |
| `final_actions` | 0 |

v2 工件 `data/reports/v2/2026-09-21-close-20260921T073242532891Z/report.json`：
`status=ready`、`mode=close`、`pipeline_stage=review_pending`、
`position_actions` **8 条，`action_type` 全为 `no_action`**，
`classification` 全为 `watch_only`，`executable` 全为 `false`。

### probe 明细（quote_time 全部 = 150000）

| 标的 | 数据源 | date | quote_time | points | last | signal_ready |
| --- | --- | --- | --- | --- | --- | --- |
| 000426.SZ | tencent / akshare | 20260921 | 150000 | 239 / 238 | 34.93 | false（conflict） |
| 000603.SZ | tencent / akshare | 20260921 | 150000 | 239 / 238 | 34.18 | true |
| 002156.SZ | tencent / akshare | 20260921 | 150000 | 239 / 238 | 61.18 | true |
| 002185.SZ | tencent / akshare | 20260921 | 150000 | 239 / 238 | 18.55 | false（conflict） |
| 159516.SZ | tencent / akshare | 20260921 | 150000 | 239 / 238 | 0.724 | true |
| 159652.SZ | tencent / akshare | 20260921 | 150000 | 236 / 235 | 1.558 | true |
| 600183.SH | tencent / akshare | 20260921 | 150000 | 239 / 238 | 146.27 | false（conflict） |
| 600584.SH | tencent / akshare | 20260921 | 150000 | 239 / 238 | 72.22 | false（conflict） |

### 判定：负向对照未成立，但不是门禁漏洞

**预期被拒，实际 8/8 放行。但按约定的判定标准，这不算门禁有漏洞 ——
漏洞的定义是"probe 全部通过放行，且 `quote_time` 明确晚于 15:00"。
本次 `quote_time` 恰好是 `150000`，没有晚于 15:00。**

根因：15:32 查询时，腾讯与 akshare 返回的最后一根分钟线都是 **15:00:00 收盘 bar**
（239 根 ≈ 全天的 240 分钟，缺第 1 分钟）。而门禁窗口是
`09:25–11:30` / `13:00–15:00`，**两端都取闭区间**
（`AFTERNOON_CLOSE = time(15, 0, 0)`，`<=` 比较）。所以 15:00:00 是合法时段内的
收盘价，门禁放行是**正确行为**，不是漏判。

**结论：本次没有触发门禁的条件，门禁未被真正检验 —— 负向对照的前提
（"收盘后必然产生非交易时段行情标记"）对这两个数据源不成立。**
它们把分钟线截在 15:00，不会自然产生 15:15 那种越界标记。

### 门禁确实有牙齿（变异测试，未改生产代码）

直接判定"放行"无法区分"门禁没检查"和"检查后放行"，所以对真实工件做
`quote_time` 变异，用**生产加载器** `load_probe_artifact` 复核：

| 变异后 quote_time | 生产加载器结果 |
| --- | --- |
| 150000（原值） | **ACCEPTED** |
| 150001 | REJECTED：`quote_time must be within a trading session time` |
| 151500（历史触发案例） | REJECTED：同上 |
| 153200（本次实际钟点） | REJECTED：同上 |
| 090000 / 120000 | REJECTED：同上 |

复现：

```python
from panfeng.reports.snapshot import load_probe_artifact
# 复制 000603.SZ.json，把 sources[*].quote_time 与 windows[*].end_time
# 改成上表各值，逐个调用 load_probe_artifact(..., trade_date=date(2026,9,21))
```

即：**过了 15:00:00 一秒就被拒**。7c-7 的"放行"是检查后放行，不是没检查。

### 与上午那次的正反对照

| | 盘中（7c-7，10:31） | 收盘后（7c-8，15:32） |
| --- | --- | --- |
| `session` | `intraday` | `close` |
| probe `quote_time` | `103400` | `150000` |
| 时段判定 | 落在 `09:25–11:30` 内 | 落在 `13:00–15:00` 内（右端点） |
| `probe_artifact_rejected` | 0 | **0** |
| probe 落盘 | 8 / 8 | 8 / 8 |
| `status` / `decision_status` | `completed` / `ready` | `completed` / `ready` |
| `position_actions` | 8 条，全 `no_action` | 8 条，全 `no_action` |

**"盘中放行 vs 收盘后拦截"这组对照没有出现。** 两次都在合法时段内，
所以两次都放行。门禁的拦截能力只能由上面的变异测试证明（15:00:01 即拒）。

### 需要老大定的两件事（未改代码）

1. **15:00:00 右端点闭区间是否仍要放行。** 收盘 bar 是真实成交数据，放行是对的；
   但如果认为 `close` 会话本就不该拿收盘价去做"盘中"信号，那是**策略/会话政策**问题，
   不是门禁缺陷，得单独定。本次未动。
2. **负向对照要不要换个方式补。** 靠数据源自然产生越界标记看来不可行
   （两家都截在 15:00）。要真正跑通一次"落盘前被拒 + unlink + 不进 final input"的完整链路，
   需要用构造的 probe 走一次真实心跳，而不是等数据源犯错。要不要做由老大定。

### 附带确认（与门禁无关）

两次运行的 `position_actions` 都是 8 条 `no_action`、`watch_only`、`executable=false`、
`account_id=null`：真实账户快照仍未导入 → 无现金、无风险预算 → 算不出 `desired_quantity`。
这是已知状态，不是本次回归。

---

## 7c-9：负向对照补齐 —— 构造越界 probe 走真实心跳（门禁全链路验证通过）

### 为什么补这一轮

7c-8 的结论是"负向对照前提不成立"：15:32 时腾讯与 akshare 返回的最后一根分钟线
都是 15:00:00 收盘 bar，落在门禁窗口右端点内，8/8 合法放行。**靠数据源自然犯错
跑不出拦截**，所以门禁的"拦截"能力当时只有变异测试（离线调 `load_probe_artifact`）证明，
没有走完"落盘前校验 → unlink → 不进 final input → 记账"的完整链路。

本轮按推荐补上：模拟历史真实触发案例（腾讯返回 15:15 标记），构造越界 `quote_time`，
但**其余全部走真实路径**。

### 怎么构造的（只改一处，其余全真）

- 入口用 `tools.heartbeat.main(..., runner=...)` —— `runner` 是 `run_heartbeat`
  自带的注入点，不是后门。
- probe 子进程**真的执行**（`tools/a_share_intraday_probe.py`），因此 raw 报文真实
  落盘、`raw_provenance` 的 sha256 校验能通过；runner 只把返回 stdout 里的
  `sources[*].quote_time` 与 `windows[*].end_time` 改成 `151500`，其余字节不动。
- 真实配置 / 真实 DuckDB / 真实 watchlist / 真实 pre_scan / 真实 final input 构建 /
  真实 v2 pipeline。`--refresh none`（当天已刷过，避免重复写库）。
- **未修改任何生产代码。**

脚本：`gate_check_out_of_session.py`（本目录），可重跑。

### 结果

| 项 | 值 |
| --- | --- |
| 运行标识 | `2026-09-21-close-20260921T075922171923Z` |
| `status` | **`degraded`** |
| `failed_layer` | **`probe`** |
| `errors` | **8 × `probe_artifact_rejected`** |
| `decision_status` | **`ready`**（v2 决策仍可用） |
| `final_actions` | `[]` |
| `data_integrity.status` | `ready` |

v2 工件：`status=ready`、`mode=close`、`pipeline_stage=review_pending`、
`position_actions` 8 条全 `no_action` / `watch_only` / `executable=false`。

### 四条保证逐条验证

| 保证 | 观测 | 结论 |
| --- | --- | --- |
| probe 落盘前被拒 | `errors` = 8 × `probe_artifact_rejected`，probe 步骤 `artifact_paths=[]` | ✅ |
| 磁盘上不留被拒 probe | `probes/*.json` **残留 0 个**（只剩 `raw/`，那是被拒前的真实报文） | ✅ |
| 不进 final input | final input 构建命令**不含 `--probe-json`**、不含任何 `probes/` 路径；8 行 `probe_validation` 全为 `unknown`（对比 7c-8 放行时 4 行为 `available`） | ✅ |
| v2 决策不被拖死 | `status=degraded` 但 `decision_status=ready`，8 条 `no_action` 照常产出 | ✅ |

附带：`final input` 的 `sector_sync_reason_codes` 出现
`sector_intraday_probe_missing` —— probe 缺失是被**显式记账**的，不是静默忽略。

### 拒绝原因隔离（证明不是"raw 文件缺失"这类假阳性）

同一份 payload、同一位置、只改时间戳：

| quote_time | 生产加载器 |
| --- | --- |
| `151500`（注入值） | **REJECTED**：`quote_time must be within a trading session time` |
| `150000`（仅还原时间戳，其余不变） | **ACCEPTED** |

还原即通过 → raw provenance、窗口一致性、双源交叉校验都是好的，
**拒绝 100% 来自时段门禁**。

### 与三次运行的完整对照

| | 盘中 10:31（7c-7） | 收盘后 15:32（7c-8） | 构造越界（7c-9） |
| --- | --- | --- | --- |
| `quote_time` | `103400` | `150000` | **`151500`** |
| 时段判定 | 窗口内 | 窗口内（右端点） | **窗口外** |
| `probe_artifact_rejected` | 0 | 0 | **8** |
| probe 落盘 | 8 / 8 | 8 / 8 | **0 / 8** |
| `status` | `completed` | `completed` | **`degraded`** |
| `failed_layer` | `none` | `none` | **`probe`** |
| `decision_status` | `ready` | `ready` | **`ready`** |

**门禁行为正确**：窗口内放行、窗口外拦截且不留盘、拦截不拖死决策。
"盘中放行 vs 收盘后拦截"的真正对照是 7c-7 vs 7c-9（7c-8 因数据源截断不构成对照）。

### 结论

**门禁按设计工作，负向对照成立。不需要动生产代码。**

### 工件位置（已移出生产目录）

为避免把这次**合成**运行混进真实运行目录，已从生产目录移出：

- `gate-check-run/automation/2026-09-21-close-20260921T075922171923Z/`
  （原 `data/reports/automation/2026-09-21/...`）
- `gate-check-run/v2/2026-09-21-close-20260921T075922171923Z/`
  （原 `data/reports/v2/...`）

`data/reports/automation/2026-09-21/` 与 `data/reports/v2/` 现在只剩
intraday 与 close 两次**真实**运行。注意：移出后 `heartbeat.json` 里
`artifacts.run_dir` / `artifacts.v2_decision` 指向的是原始路径，读时需按上表换算。

同目录另有：`injected-probes.json`（注入的 8 份 payload）、
`subprocess-calls.json`（子进程调用记录）、`heartbeat-gate-check.json`（结果快照）、
`gate_check_out_of_session.py`（可重跑脚本）。
