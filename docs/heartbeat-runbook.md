# Panfeng Heartbeat 运行排障 runbook

本文件记录 `scripts/panfeng-heartbeat.sh`（现行唯一生产入口）运行失败时的快速排查路径。每次失败都带 `status=failed` 与 `failed_layer`，先读对应 `data/reports/automation/<trade-date>/<run-id>/heartbeat.json` 的 `failed_layer` 与 `errors`。

## 症状：`failed_layer=signal_input`，`errors=["signal_input_failed","v2_decision_failed"]`

绝大多数 `signal_input` 失败由下面两类原因之一引起，均非代码回归：

### 原因 1：未先刷新数据（长假/断更后首次运行）
- 表现：`signal_input` 步骤 `returncode=2`，stderr 类似 `error: <标的> point-in-time fact provenance is missing`。
- 根因：本机本地库缺少该交易日的事实或来源追溯（如国庆/周末后首个交易日未抓取）。
- 修复：先刷新数据再重跑。
  ```bash
  scripts/panfeng-heartbeat.sh --session intraday --refresh all --format json
  ```
  - `--refresh primary`：只刷 Hithink 主源 + AKShare 补 ETF（不刷股票），适合盘中。
  - `--refresh all`：再刷股票与 ETF，并抓停牌日历（`fetch_suspension.py`）。断更后首跑建议用 `all`。
  - `--refresh none`：纯离线 smoke，不联网。

### 原因 2：在收盘前运行 `--session close`（point-in-time 时间护栏）
- 表现：`signal_input` 步骤 `returncode=2`，stderr 为 `error: checked_at cannot be earlier than as_of`。
- 根因：`panfeng/data/time_context.py` 的时间闸门要求收盘数据在 `Asia/Shanghai 15:00` 之后才形成；在此之前跑 `close` 会被按规格拒绝（证据见 `docs/v2/implementation-plan/end-to-end/evidence/batch-4-intraday-2026-09-15/README.md`：2026-09-15 12:50 提前跑 close 被同样阻断）。
- 修复（二选一）：
  - 交易时段内改用盘中模式：`--session intraday`；
  - 或等到北京时间 15:00 之后再用 `--session close`。

### 注意
- 上述两类失败都属于**失败即拒绝（fail-closed）**的正确行为，不应为了"让报告变 ready"而放宽 source gate 或时间闸门。
- 刷新成功后即便 `decision_status=ready` 且 `final_actions=0`，也是正常结果：当前 watchlist 尚未出现通过完整 source gate + 交易设定必需条件的真实买点，系统不会伪造信号。

## 验证生产链健康的最小步骤
1. 跑一次盘中 run：`scripts/panfeng-heartbeat.sh --session intraday --refresh primary --format json`。
2. 期望：`status=completed`、`failed_layer=null`、`errors=[]`、`data/reports/v2/<run-id>/report.json` 存在且 `schema_version=2`、`research_only=true`。
3. 全量测试回归：`conda run -n panfeng python -m pytest -q`（最近记录 2198 passed，2026-10-09）。

## 实测记录
- 2026-10-09 盘中（北京时间 ~10:25，交易时段内）：`--refresh all` 后 `--session intraday` 跑通，`completed/ready`，8 候选、0 可执行动作、v2 报告落盘。同日 `--session close` 因早于 15:00 被时间护栏拒绝（符合规格）。
