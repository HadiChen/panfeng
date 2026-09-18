# 批次 4：2026-09-14 真实盘中验收

## 结论

- 真实 heartbeat 最终运行：`status=completed`、`decision_status=ready`、无失败层、最终动作不可执行。
- `002837.SZ` 曾在 10:06 取得腾讯和东方财富双源一致的 schema v2 probe。
- 双源 probe 的 raw 字节、SHA-256、endpoint、请求参数、采集时间、VWAP 和 15/30 分钟路径均可重放校验。
- 该标的当时 VWAP 为 `59.50225`，位于 VWAP 上方，15 分钟未创新低，30 分钟仍创新低；日线结构为 `downtrend`，板块为 `retreat`。
- v2 最终结果为 `watch_or_reject / watch_only / executable=false`，因此本批次真实拒绝/观察验收通过。
- 当日没有出现满足完整 required 条件的真实 setup，真实成立正例仍不得关闭。

## 运行说明

首次 `--refresh all` 运行暴露了决策时点早于刷新完成的问题；刷新完成后使用实际审计时间运行，并修复盘中模式读取上一完整交易日日线事实时错误使用当日 source status 的冲突。

最终真实 heartbeat：

```bash
/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng \
  python tools/heartbeat.py --date 2026-09-14 --session intraday \
  --refresh none \
  --generated-at 2026-09-14T02:31:38+00:00 \
  --run-id 2026-09-14-intraday-20260914T023138000000Z --format text
```

`heartbeat.json` 对应最终无失败层运行。`dual-source-capture-heartbeat.json` 对应取得双源样本时的原始运行；其后以同一不可变 probe 重建冻结 signal input 并生成 `v2-report.json`。

## 核心摘要

| 工件 | SHA-256 |
|---|---|
| `heartbeat.json` | `b95c8b46cf3d164ce35ca080c8278b4df228647acdb17e3d6b5551e12821520a` |
| `dual-source-capture-heartbeat.json` | `7a4aac6e1dd1f6487adf739cbfca01e187af1958ab0cc641fddae3630b90ae` |
| `probes/002837.SZ.json` | `de35ec306990d40045778401f8033729cc8468554e6a639d43bd855db5d680b0` |
| `probes/raw/002837.SZ/tencent.response.json` | `f75d02e4df0676ad9bd48b58a884a70d647b2aef344e8e61ec0257708aa74332` |
| `probes/raw/002837.SZ/eastmoney.response.json` | `2ec727f82c6be5269b2401a446af8c13efb7a662c0a8957db7bed7f3eaef516e` |
| `signal-input-final.json` | `173d1139ce2e3a440fc8ecf142393b25ef16af1958ab0cc641fddae3630b90ae` |
| `v2-report.json` | `c6ca14dc7fc25345194134f83ff865aef555bbefb4137b44be4b523a16db16f9` |
| `v2-report.md` | `76cee3ecc5a93a8a6f797486492df25b21cb8087b319c16b3e69534337d71449` |

## 已知限制

- 东方财富当前分钟接口存在间歇性失败，后续运行出现过 `single_source`；单源不会用于成立 setup。
- 当前没有真实 setup 正例。继续追加交易日时不得放宽双源、日期、raw、窗口或板块同步门槛。

## AKShare fallback 验证

2026-09-14 的 `002185.SZ` 真实 fallback 工件保存在 `akshare-fallback-2026-09-14/`。东方财富返回退出码 52 后，AKShare `stock_zh_a_minute` 返回当日 1 分钟数据；按交易日和交易时段过滤后，Tencent + AKShare 的 `last/high/low` 均通过一致性校验，最终 `validation.status=available`、`usable_sources=2`。该工件证明备用源已经接入，但当日板块阶段仍为 `retreat`，不构成 setup 正例。

## 11:29 盘中追加运行

运行标识：`2026-09-14-intraday-20260914T032916312512Z`。本次 heartbeat `status=completed`、`decision_status=ready`，并成功取得：

- `000426.SZ`：腾讯 + 东方财富双源，VWAP `35.5524`，15/30 分钟均未创新低。
- `002156.SZ`：腾讯 + 东方财富双源，VWAP `57.17915`，15/30 分钟均未创新低。

两者板块阶段均为 `retreat`，`sector_sync=unknown`，最终仍为观察/不可执行；该运行证明当前时点双源采集链可工作，但不构成真实 setup 正例。

## 13:01 `sector_sync` 生产运行

实现配置化板块代理 ETF 和核心股扩展后，heartbeat 自动追加采集 `159516.SZ`、`600183.SH`、`600584.SH` 等关联标的，并校验同交易日、同 15/30 分钟窗口。该次运行 `status=completed`、`decision_status=ready`，但东方财富全部退化为单源，所有板块阶段仍为 `retreat`，因此 `sector_sync=not_synchronized`，没有真实 setup 正例。

本次冻结工件保存在 `sector-sync-attempt-1301/`。该结果证明生产链能执行并失败即拒绝，但不能作为 `synchronized` 正例。

## 生产来源策略修订

2026-09-14 批次 4 收口后，生产盘中采集统一使用腾讯 + AKShare
`stock_zh_a_minute`。东方财富不再由新 probe、signal gate、日报执行证据或
复盘确认路径调用。本目录中已经生成的东方财富工件不改写，仅作为历史审计材料
保留，不能作为新的可执行信号来源。
