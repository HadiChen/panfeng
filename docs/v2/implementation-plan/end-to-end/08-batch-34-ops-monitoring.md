# 批次 34：P3-2 运行运维和监控

> 对应 TODO.md:751–772（实现 19 条 + 验收 8 条）；tracker `07-hard-work-progress-tracker.md` 批次 34。
> 开工日期：2026-10-18。前置：批次 32/33 已完成（`c3ba7ce`、`084bf4a`）。
> 侦察结论：冻结输入/唯一 ID/工件不可覆盖/主源先于补充源**已实现**（heartbeat 编排 + raw_cache +
> report_id/input_digest + immutable bundle lock）；本批只做真缺口。

## 一、范围（34a–34d）

### 34a 工件公共头（TODO:761）
- 新建 `panfeng/reports/artifact_header.py`：
  `build_artifact_header()` 产出统一公共头 `{schema_version, run_id, upstream[],
  algorithm_version, created_at, status, errors[]}` + `validate_artifact_header()` fail-closed 校验。
- 集成点：
  - `panfeng/reports/daily.py build_daily_report()` 新增可选 `run_id` 参数，嵌入 `artifact_header`
    （既有冻结工件不动；新工件 additive 字段）。
  - `tools/daily_report.py` 新增 `--run-id`（默认从 `PANFENG_RUN_ID` 环境变量读，heartbeat 可注入）。
  - 批次 34c 的 OOS 工件自带公共头。
- 既有事实核对：v2 DecisionBundle 已含 `run_id`/`schema_version`/`research_only`/`offline`
  （v2_pipeline.py:2599），不重复注入。

### 34b 监控指标持久化（TODO:754, :767）
- migration `017_operations_metrics.sql`：`operations_metrics` 表
  `(trade_date, session, metric_key, metric_value, detail, run_id, created_at)`，
  主键 `(trade_date, session, metric_key, run_id)`；重放幂等（同键同值放行、异值拒绝）。
- 新建 `panfeng/ops/metrics.py`：`collect_operations_metrics()` 从**已持久化工件**推导
  （不新增联网）：
  - `source_success_rate` / `source_date_drift_days` / `source_status_flaps`（source_status + history）
  - `report_layer_latency_seconds`（heartbeat step started/finished 逐层）
  - `candidate_count` / `executable_count` / `strategy_signal_frequency`（signals 表）
  - `missed` / `false_positive` / `pending_review` / `ambiguous` / `blocked`（daily_reviews 表）
  - `mutually_exclusive_action_conflicts` / `t1_errors`（复盘 outcome/anomaly 工件，缺失记 0 + detail 注明来源缺席，不猜）
- CLI `tools/persist_operations_metrics.py`（writer_lease 内写入）。

### 34c `panfeng-oos` 自动任务（TODO:755–759, :765, :768–772）
- 新建 `panfeng/ops/oos_runner.py` + CLI `tools/panfeng_oos.py`：
  - 合格性闸门（全部满足才建批次）：A 股交易日（`panfeng/data/trading_calendar.py` 唯一真源）、
    `date >= 2026-09-09`、完整收盘（close 报告存在且来源完整）、无既有 `forward-append-<date>` 目录。
  - 不合格 → 只写跳过记录 `data/reports/oos/skips/skip-<date>.json`（幂等：同内容放行、异内容冲突拒绝），
    **零 forward-append 目录**。
  - 合格 → `docs/v2/implementation-plan/evidence/forward-append-<date>/`（复用 `tools/oos_validate.py`
    内核 `build_oos_report`），并更新验收索引 `forward-append-index.json`（只追加该日期条目）。
  - 预注册绑定固定：MA5 预注册文件缺失即拒绝；`allowed_market_regimes=trend,range`；
    前复权；`000001.SH` 基准；**禁止按已观察结果改参**（参数只读自预注册文件）。
  - 受保护历史证据目录守卫：运行前后重算递归 SHA-256 清单，逐字不变，任何变化即失败。
  - 幂等：同日期重跑逐字一致放行；不一致 `immutable bundle conflict` 拒绝。
  - 不做 git 操作、不连券商、不改预注册/冻结清单/既有批次。
- 2026-09-08 基线豁免：永不计入向前验证（日期下限 2026-09-09 硬编码拒绝）。

### 34d 写入锁与并发（TODO:760, :765）
- `panfeng/storage/write_coordinator.py`：
  - `writer_lease()` 新增 `target_task` 参数，lock JSON 增加 `target_task` 字段（owner 兼职语义解除）。
  - 陈旧锁恢复：抢占失败时读 payload，若持有者 pid 已死（同主机）→ 安全接管（对齐
    `panfeng/reports/artifacts.py` `_clear_stale_lock` 既有模式）；接管计数与原持有者信息写入
    `WriterLease`。
- 验收：并发写入被串行化或拒绝；持锁进程崩溃后锁可恢复。

## 二、文件清单

| 动作 | 文件 |
|---|---|
| Create | `panfeng/ops/__init__.py`、`panfeng/ops/metrics.py`、`panfeng/ops/oos_runner.py` |
| Create | `panfeng/reports/artifact_header.py` |
| Create | `panfeng/storage/migrations/017_operations_metrics.sql` |
| Create | `tools/persist_operations_metrics.py`、`tools/panfeng_oos.py` |
| Modify | `panfeng/reports/daily.py`（可选 run_id + artifact_header）、`tools/daily_report.py`（--run-id） |
| Modify | `panfeng/storage/write_coordinator.py`（target_task + 陈旧锁恢复） |
| Modify | `panfeng/storage/duckdb_store.py`（migration 接线 + metrics 读写 API） |
| Create | `tests/test_artifact_header.py`、`tests/test_operations_metrics.py`、`tests/test_oos_runner.py`、`tests/test_write_coordinator.py` |
| Evidence | `docs/v2/implementation-plan/evidence/batch-34-ops-2026-10-18/`（验收记录） |

## 三、验收（对照 TODO:765–772）

- [ ] DuckDB 并发写入确定性串行或拒绝，失败后锁可恢复（stale 接管测试）
- [ ] 同 ID 重跑内容一致放行、内容不同不能覆盖（oos runner 幂等测试 + 既有 bundle lock 测试）
- [ ] metrics 表写入/幂等/来源缺席 fail-closed 记录
- [ ] 无合格日真实运行：明确跳过、零新增 forward 目录、零历史工件变化、零 git 写操作（真实场景：2026-10-18 周日）
- [ ] 合格完整收盘日真实运行：只新增对应日期目录 + 更新验收索引（真实场景：下一交易日 16:30 后，automation 已接线，验收记录随真实运行补档）
- [ ] 逐字幂等：同日期重复运行不建第二批、不覆盖首批
- [ ] 受保护历史证据目录递归 SHA 清单重算逐字未变
- [ ] 全量 pytest + 改动文件 ruff/mypy + pre-commit

## 四、边界

- 不改 `configs/automation.yaml`、`configs/watchlist.yaml`。
- heartbeat 编排不改（metrics 由 close automation prompt 追加调用，另行接线）。
- 2026-09-08 冻结基线永不计入向前验证。
