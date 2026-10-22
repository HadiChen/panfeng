# 批次 4：2026-09-14 收盘真实验收追加

## 运行

```text
/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng \
  scripts/panfeng-heartbeat.sh --session close --refresh primary --format text
```

运行标识：`2026-09-14-close-20260914T095036399958Z`

结果：

- `status=completed`
- `decision_status=ready`
- 15 个步骤全部成功，失败层为空
- 交易日、日报、signal input 和 probe 均为 `2026-09-14`
- 8 个盘中 probe 全部由 `tencent + akshare` 组成，`validation=available`
- 没有新的东方财富采集或东方财富信号 gate

## 真实结果

所有候选所属板块均为 `retreat`，`sector_sync_status=not_synchronized`。
候选最终均为 `classification=reject`、`action_strength=delete`，日报只有
`no_action` 且 `executable=false`。这证明 AKShare 替代链已经从 probe 贯通到
signal input、策略扫描和日报，并在板块退潮时保持失败即拒绝。

本次没有满足全部 required 条件的真实 setup 正例，因此不能关闭批次 4 的真实
正例门槛，也不能进入批次 5 的正式验收。

## 工件

- `heartbeat.json`、`signal-input-final.json`、`signal-scan.json`
- `daily-report.json`、`v2-report.json`
- `probes/*.json` 及每个 probe 的 `probes/raw/`
- `SHA256SUMS` 为本目录全部工件的 SHA-256 清单

东方财富历史工件未改写，仅保留在原目录用于审计兼容；新生产运行只允许
Tencent + AKShare。
