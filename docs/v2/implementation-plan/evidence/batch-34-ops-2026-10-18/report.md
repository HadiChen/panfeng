# 批次 34 验收记录（P3-2 运行运维和监控）

- 日期：2026-10-18
- 分支：`codex/v2-implementation`
- 批次文档：`end-to-end/08-batch-34-ops-monitoring.md`

## 交付

| 项 | 内容 |
|---|---|
| 34a 工件公共头 | `panfeng/reports/artifact_header.py`（build/validate，7 字段 fail-closed）；`build_daily_report` 嵌入 `artifact_header`（run_id 缺省 report_id）；`tools/daily_report.py --run-id` + 上游 signal/probe 摘要 |
| 34b 监控指标持久化 | migration `017_operations_metrics.sql`；`DuckDBStore.write/load_operations_metrics`（同键同值幂等、异值冲突拒绝）；`panfeng/ops/metrics.py`（21 项指标：source_success_rate/date_drift/status_flaps/逐层 latency/candidate/executable/策略信号频率/复盘六计数/互斥冲突/T+1 错误，缺席源显式 `source_absent` 不造零）；CLI `tools/persist_operations_metrics.py` |
| 34c panfeng-oos 自动任务 | `configs/oos_runner.yaml`（预注册固定绑定：MA5 split 2026-09-08 + preregistration artifact、legacy split 2026-09-02、trend,range、前复权、000001.SH、slippage 0.001、原 watchlist groups）；`panfeng/ops/oos_runner.py` + `tools/panfeng_oos.py`（合格性闸门/跳过记录幂等/批次目录/验收索引/重放逐字幂等/受保护证据前后 SHA 清单/禁 git/禁券商） |
| 34d 写入锁 | `writer_lease` 新增 `target_task`；陈旧锁恢复（同主机死亡 pid 安全接管，远端主机/存活进程不抢，`recovered_from` 留痕） |

## 真实运行验收

- **无合格日场景（TODO:770）**：2026-10-18（周日）真实运行
  `python tools/panfeng_oos.py --date 2026-10-18` → exit 0，输出
  `decision=skipped, reason_code=not_a_trading_day`，仅新增
  `data/reports/oos/skips/skip-2026-10-18.json`，零 forward-append 目录、
  零受保护工件变化、零 git 写操作。
- **合格完整收盘日场景（TODO:771）**：机制已落地（批次/索引/逐字幂等/固定绑定逐字段
  一致由 37 条测试钉住），真实运行排在下一交易日（2026-10-19 周一）收盘后由
  automation 触发 `tools/panfeng_oos.py`，验收记录随后补档本目录。
- **指标持久化真实样本**：2026-10-16 close 收集 21 条写入 `operations_metrics`
  （heartbeat 逐层 latency、source 成功率、复盘计数、互斥冲突等）。

## 测试

- 新增：`tests/test_artifact_header.py`（8）、`tests/test_write_coordinator.py`（6）、
  `tests/test_operations_metrics.py`（8）、`tests/test_oos_runner.py`（15）。
- 更新：`tests/test_daily_report.py` 根契约登记 `artifact_header` 并钉头字段。
- 全量 pytest / 改动文件 ruff+mypy / py_compile：见当日提交说明。

## 范围声明

- 既有冻结输入/唯一 ID/不可覆盖/主源先补充源等条目侦察确认已实现（见
  `07-hard-work-progress-tracker.md` 批次 34 侦察备注），本批只做真缺口。
- 手动 forward 批次中的 paper/lifecycle 步骤依赖人工 paper manifest，
  自动任务当前覆盖 OOS 回测报告链（向前验证核心）；paper/lifecycle 接线在
  PT 样本累积后另批推进（已在批次文档声明）。
