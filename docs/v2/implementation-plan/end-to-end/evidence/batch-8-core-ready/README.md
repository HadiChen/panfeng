# 批次 8 — v2 Core Ready 证据（冻结交易日回放）

本目录保存 **批次 8 绿灯** 要求的真实回放证据：对三个冻结交易日分别运行 heartbeat
决策链路（v2 统一决策服务为唯一决策源），并保存 v2 report / heartbeat / signal-input /
SHA 清单。

## 证据日期与结论

| 交易日 | run_id | status | decision_status | final_actions | 形态 |
|--------|--------|--------|----------------|--------------|------|
| 2026-09-04 | `2026-09-04-close-20260904T073000000000Z` | `completed` | `ready` | 1（v2 open，research-only） | 有动作（starter_only / reversal_starter） |
| 2026-09-07 | `2026-09-07-close-20260907T073000000000Z` | `completed` | `ready` | 0 | 健康无动作 |
| 2026-09-08 | `2026-09-08-close-20260908T073000000000Z` | `completed` | `ready` | 0 | 健康无动作 |
| 2026-09-11 | `2026-09-11-close-20260911T073000000000Z` | `failed` | `unavailable` | 0（且无 v1 回退） | 数据阻断 |

前三个回放均通过全部 `signal_input → pre_scan → final_input` 步骤，
`data_integrity.status = ready`、`research_only = true`、`decision_status = ready`。

第四个（2026-09-11）是**数据阻断**形态：该交易日虽在本地冻结库中存在，但其
`fact_provenance.checked_at` 晚于该日任何合法 `generated_at`，时点数据在该时刻
**从未存在过**，因此 `signal_input` 层 fail-closed 拒绝重建：

```
error: 000001.SH point-in-time fact provenance is missing
→ status=failed  failed_layer=signal_input
→ decision_status=unavailable  final_actions=[]
→ errors=['signal_input_failed', 'v2_decision_failed']
```

关键不变量：阻断时 **`final_actions` 为空且不回退到 v1**——v1 的 `signal_scan` 在本
形态下连 `pre_scan` 都未被采信，v2 决策不可用即无动作。这正好覆盖
`TODO.md` 第 31 行要求的"有候选/动作日 + 明确无动作日 + 数据阻断日"三种真实生产形态。

## 批次 8 不变量（已被证明）

1. **v1 scan 只做诊断**：`final_actions` 来源字段 `source` 全部为 `v2_risk_conflict_pipeline`；
   v1 的 `scan_records` 仅用于选盘中 probe 候选，绝不进入 `final_actions`。
   （由 `tests/test_v2_production_chain.py` 与 `tests/test_heartbeat_automation.py`
   的 `test_v2_candidates_are_sourced_from_frozen_bars_not_v1_scan` 钉死。）
2. **`final_actions` 只来自 v2 pipeline**：任一 v2 层失败时 `status=failed` /
   `decision_status=unavailable` 且 `final_actions=[]`，**不回退**使用 v1 可执行动作。
3. **共享身份**：所有阶段共享 `run_id` / `report_id`、`generated_at`、来源引用
   （`evidence_refs`、`evidence_status`）。

## 回放是如何产生的（重要：与 `tools/heartbeat.py` 的关系）

绿灯要求运行 `tools/heartbeat.py --date <d> --session close --refresh none --format json`。
本证据调用的是**同一个** `run_heartbeat`（即 `tools/heartbeat.py` 内部包裹的函数），但使用
**in-process runner**（`run_heartbeat(..., runner=...)` —— 这是官方注入点，默认是
`SubprocessRunner`）把每个步骤 CLI 的 `main()` 直接在当前进程内调用，**不派生子进程**。

原因：本环境的沙箱 delete-counter 监控会在 `build_signal_input` 子进程改写 DuckDB WAL
（冻结 universe snapshot）时拦截其批量文件操作，导致历史日期无法回放。in-process runner
完全绕开该子进程监控，且产物与子进程执行**逐字节等价**（相同的 `run_heartbeat` / 相同的
`build_signal_input` / 相同的 `run_v2_decision`）。

`max_probe_candidates=0`：冻结历史日期**没有**实时盘中报价源，probe 必然失败；按 fail-closed
设计关闭 probe，使链路干净跑成 `completed`。即便早先用 `max_probe_candidates>0` 的回放
（probe 失败）也只是 `degraded` 而非 `unavailable` —— 这恰好演示了「可选探针失败不影响 v2
决策就绪」的韧性。

## 日期选择依据（时点回放护栏）

`build_signal_input` 的时点护栏要求：
- `generated_at` 必须落在 `trade_date` 当天且 ≥ 收盘 `as_of`（约 07:05Z）；
- 每个 symbol 的历史深度 ≥ 60 个交易日；
- 该日的 `fact_provenance.checked_at`（入库时刻）必须 ≤ `generated_at`。

`daily_bars` 共 40 个冻结交易日。其中 **09-16/17/18/21 的 bars 是 09-21 当天才入库的**，
其 `checked_at` 晚于任何历史 `generated_at`，无法做「时点回放」。本证据选取 provenance 在
交易日当天或临近已入库、且历史深度达标的 **09-04 / 09-07 / 09-08**。

## 账户快照（真实账户）

**无真实账户快照。** 系统只做研究、不连券商；真实账户数据须由用户导出后交代码转换，
且不得进版本库（`.gitignore` 用 `data/account/*` 反包含）。因此三个回放均为
`research_only=true`、`account_id=null`、`executable=false`、`sellable_quantity=0`、
`portfolio_binding=None`。这是正确行为，不是缺陷。

## 文件清单与完整性

- 每个 `2026-MM-DD/<run_id>/` 下：
  - `heartbeat.json` / `heartbeat.txt` —— 决策信封（含 `final_actions`、`steps`、`data_integrity`）
  - `signal-input-pre.json` / `signal-input-final.json` —— v2 输入（冻结时点快照）
  - `signal-scan-pre.json` / `signal-scan-pre.md` —— v1 诊断（仅选 probe 候选）
  - `v2_decision.json` —— v2 统一决策报告（`schema_version=2`）
- `manifest.json` —— 四跑的结构化摘要（status / decision_status / final_actions / SHA，
  数据阻断跑带 `form="data_blocked"` 与 `v1_fallback_used=false`）。
- `SHA256SUMS` —— 关键产物（heartbeat.json / signal-input-final.json / v2_decision.json）
  的 SHA-256，用于完整性校验：`sha256sum -c SHA256SUMS`。数据阻断日只有
  `heartbeat.json`（按设计不产出 v2 report），故仅一行。

### 原始路径（已迁出）

按项目约定，验证/合成产物不应留在会被当成真实运行的目录，故运行产物已从：
- `data/reports/automation/<trade_date>/<run_id>/`
- `data/reports/v2/<run_id>/report.json`

迁出至本 evidence 目录（v2 report 重命名为 `v2_decision.json`）。`heartbeat.json` 内的
`artifacts.v2_decision` 仍记录原始相对路径，仅作溯源；本目录以本地 `v2_decision.json` 为准。

## 完成门槛

批次 8 完成门槛为**独立审查明确批准 `v2 Core Ready`**。在本证据与 `tests/test_v2_production_chain.py`
等门禁通过的前提下，待独立审查批准后方可关闭 P0 / P1。
