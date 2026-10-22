# 批次 4：2026-09-15 真实盘中追加验收

## 运行

本目录冻结了 2026-09-15 的真实 heartbeat 工件。第一次冻结运行发现
`159652.SZ` 两源窗口起点不同，已作为 superseded 工件保留；修复共同时间戳
裁剪后重新生成最终冻结运行：

```bash
scripts/panfeng-heartbeat.sh \
  --date 2026-09-15 \
  --session intraday \
  --refresh primary \
  --format text

scripts/panfeng-heartbeat.sh \
  --date 2026-09-15 \
  --session intraday \
  --refresh none \
  --format text
```

主数据源为 Hithink，盘中双源为腾讯和 AKShare。Hithink CLI 通过项目
`scripts/hithink-finance.sh` 稳定启动，使用本机已配置的官方 keyring；没有把
AKShare 日线或旧状态冒充 Hithink。

## 实际结果

- `status=completed`
- `decision_status=ready`
- `failed_layer=none`
- 最终动作：`no_action`
- `executable=false`
- 候选数：5；可执行数：0
- 盘中 probe：8 个（4 个 `available`、4 个 `conflict`），冲突源没有放行。
- 所有 probe 的腾讯与 AKShare 15m/30m 窗口点数、起始分钟、结束分钟完全一致；
  `159652.SZ` 的共同窗口被裁剪为 11:14-11:30（15m）和 10:59-11:30
  （30m）。
- 板块代理 ETF 和核心股已被 heartbeat 自动扩展采集，并出现在
  `sector_sync_evidence_refs`；确认标的没有进入交易候选。
- 候选当日处于弱势/退潮或加速拒绝状态，没有满足全部 required 条件的真实
  `ma_pullback_confirm`、`ma20_support_reclaim`、`trend_reclaim_vwap` 或
  `breakout_follow` 正例。

## 验收结论

本批次的生产采集、双源校验、raw/provenance、VWAP、15/30 分钟窗口、
sector_sync 关联和 fail-closed 拒绝链路通过真实工件验证；真实 setup 正例门槛
仍未关闭。不得因为本次 `ready` 或双源采集成功而把批次 4 标记为全部完成，
也不得进入依赖真实正例的后续验收。

最终文件哈希见同目录下
`production-intraday-20260915T043656488840Z/SHA256SUMS`。此前的
`production-intraday-20260915T032951780555Z/` 仅作为修复前审计工件保留，
不作为批次 4 最终验收依据。

## 收盘时点说明

2026-09-15 12:50（Asia/Shanghai）提前执行 `session=close` 会被系统以
`checked_at cannot be earlier than as_of` 阻断；这是时间闸门按规格工作，不是
Hithink 或盘中双源失败。必须在 2026-09-15 15:00 之后重新运行 close，才能
形成收盘工件；在此之前不能把 close 运行标记为完成。
