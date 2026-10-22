# 批次 4 真实数据验收

## 输入与命令

- 分支：`codex/v2-implementation`
- 批次日期：`2026-09-10`
- 会话：`close`
- 运行标识：`2026-09-10-close-20260910T120800000000Z`
- 数据来源：本地 DuckDB 的 hithink 原始响应、事实 provenance 和冻结 signal input。

执行命令：

```bash
/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng \
  python tools/heartbeat.py --date 2026-09-10 --session close --refresh none \
  --generated-at 2026-09-10T20:08:00+08:00 \
  --run-id 2026-09-10-close-20260910T120800000000Z --format text
```

结果：`status=completed`、`decision_status=ready`、无失败层；v2 报告为研究模式，最终动作 `executable=false`。

## 结构与 setup

`signal-input-final.json` 的每个股票/ETF 行包含 MA5/MA20/MA60、五日斜率、均线黏合度和结构 provenance。v2 报告的 `strategy_candidates` 由冻结输入直接投影，包含 `structure_stage`、`setup_type`、结构规则、setup 状态、required/supporting/veto 和逐条件状态。

本样本中市场结构主要落在 `downtrend -> watch_or_reject`，没有产生可执行买入；这证明候选链已接入且在缺乏成立条件时保持观察/拒绝，不越权生成账户动作。

## 文件摘要

| 文件 | SHA-256 |
|---|---|
| `heartbeat.json` | `dbf643e7621e39904f994fe10fd81d658ca99765bcc21abc5e5d913c2babb2ae` |
| `signal-input-final.json` | `cb6c954be664fcc0e08034d150c3d3b5161e42b6668d56962470541b11e603bf` |
| `v2-report.json` | `aeaad86dc610e0533f22719d81455326a5ecb75c28228d4c4f32bfe78aaa3596` |
| `v2-report.md` | `75e48fe2dd97145d2c7eb11ed92765f62cd2c13028c4f9ef337b1d7d49aeb262` |
