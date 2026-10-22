# 2026-09-10 Forward 追加证据

## 批次边界

- 交易日：`2026-09-10`，按 `Asia/Shanghai` 收盘后处理。
- 运行 ID：`2026-09-10-close-20260910T102820526025Z`。
- MA5 固定使用 `freeze_date/split-date=2026-09-08`、预注册文件 `docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json`、Hithink 股票前复权、基准 `000001.SH` 不复权，以及原 watchlist 和交易成本。
- 趋势突破和板块预启动没有独立预注册 scope，继续使用 legacy `split-date=2026-09-02`，只生成 aggregate diagnostic，不能晋级。
- 本批保持本机、离线、`research_only=true`；没有券商连接，也没有真实订单。
- 本批没有可执行 v2 decision，因此没有创建 settlement。`2026-09-09` 的 blocked 日报只记为 `data_blocked`，`2026-09-10` 的 ready/no-action 日报只记为 `monitored_no_signal`；两者都不计入策略 paper trade。

## 真实数据与生产工件

收盘刷新命令：

```bash
PATH=/Users/huadi/opt/anaconda3/condabin:$PATH \
scripts/panfeng-heartbeat.sh \
  --date 2026-09-10 \
  --session close \
  --refresh primary \
  --format text
```

最终 heartbeat 为 `status=completed`、`decision_status=ready`，唯一最终动作是不可执行的 `no_action`。关键生产工件 SHA-256：

- heartbeat：`13021860575f9d2f0fe04a60e1e2e5191eaa2a38400bcf13f1cc1cdbc4564ca8`。
- 最终 signal input：`be0043130568a9631e09e6795bc3125da6d0cbd58de1d8f3f0296ee04238ef97`。
- v2 report：`de951d586834e98f2e144b36d51786cc5d408d999072ff3618e6f75b5c515cf3`。
- daily report：`e56915cc0d778601bdf162168b7d026ac8fe0286aa7266dac5da5aba096640fb`。

事实校验命令：

```bash
conda run --no-capture-output -n panfeng \
  python tools/validate_facts.py \
  --db data/panfeng.duckdb \
  --date 2026-09-10 \
  --format json
```

结果为 10 个股票/ETF事实，`issues=[]`。核心 source gate 只使用目标交易日有效 observation；旧补充来源保留 `supplemental_source_stale` 警告，不再与当日 Hithink 主源制造伪冲突。真正的未来日期、缺来源身份和同日多复权仍失败即拒绝。同一交易日 16:00 后完成的收盘采集使用实际 `checked_at` 做 provenance 审计，不再误报 `future_checked_at`。

冻结基准复核发现后续全量指数刷新曾覆盖 `000001.SH` 冻结历史。已先备份数据库到 `data/backups/panfeng-before-ma5-freeze-benchmark-restore-20260911T020842Z.duckdb`，再从冻结 raw response 恢复冻结区间；冻结 benchmark 的 409 行切片重新得到原 SHA-256 `ec35151cac897c8d27cac9bff40dae79149a83fca3c4c98d80817c6985bcfe26`，09-09 和 09-10 行保持存在。后续 Hithink 基准历史刷新从冻结日次日开始，避免再次覆盖冻结区间。

## OOS、Paper 与 Lifecycle 命令

MA5 OOS：

```bash
conda run --no-capture-output -n panfeng python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy ma5_pullback_right_side \
  --start 2025-01-02 --end 2026-09-10 --split-date 2026-09-08 \
  --allowed-market-regimes trend,range \
  --watchlist-groups metals,technology_holdings,communication_liquid_cooling \
  --watchlist configs/watchlist.yaml --slippage-perc 0.001 \
  --output-json docs/v2/implementation-plan/evidence/forward-append-2026-09-10/forward-oos-ma5/report.json \
  --output-markdown docs/v2/implementation-plan/evidence/forward-append-2026-09-10/forward-oos-ma5/report.md
```

趋势突破和板块预启动使用相同 start/end、watchlist 和成本参数，但策略分别为 `trend_breakout_pullback`、`sector_prelaunch_starter`，并固定 `--split-date 2026-09-02`；不得传入 MA5 的预注册 binding。

MA5 paper、validation manifest 和 lifecycle：

```bash
conda run --no-capture-output -n panfeng python tools/paper_report.py \
  --empty-manifest docs/v2/implementation-plan/evidence/forward-append-2026-09-10/paper-ma5-manifest.json \
  --preregistration-artifact docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json \
  --output docs/v2/implementation-plan/evidence/forward-append-2026-09-10/paper-ma5 \
  --refresh none

conda run --no-capture-output -n panfeng python tools/scoped_promotion.py validation-manifest \
  --freeze-manifest docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/freeze-manifest.json \
  --db data/panfeng.duckdb \
  --evaluation-end 2026-09-10 \
  --oos-report docs/v2/implementation-plan/evidence/forward-append-2026-09-10/forward-oos-ma5/report.json \
  --paper-input-manifest docs/v2/implementation-plan/evidence/forward-append-2026-09-10/paper-ma5-manifest.json \
  --paper-report docs/v2/implementation-plan/evidence/forward-append-2026-09-10/paper-ma5/report.json \
  --daily-report data/reports/daily/2026-09-09/2026-09-09-close-20260909T083312675795Z/report.json \
  --daily-report data/reports/daily/2026-09-10/2026-09-10-close-20260910T102820526025Z/report.json \
  --output docs/v2/implementation-plan/evidence/forward-append-2026-09-10/input-slice-manifest.json

conda run --no-capture-output -n panfeng python tools/lifecycle_report.py \
  --input-manifest docs/v2/implementation-plan/evidence/forward-append-2026-09-10/input-slice-manifest.json \
  --backtest-report docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/backtest-ma5/report.json \
  --oos-report docs/v2/implementation-plan/evidence/forward-append-2026-09-10/forward-oos-ma5/report.json \
  --paper-report docs/v2/implementation-plan/evidence/forward-append-2026-09-10/paper-ma5/report.json \
  --preregistration-artifact docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json \
  --output docs/v2/implementation-plan/evidence/forward-append-2026-09-10/lifecycle-ma5 \
  --refresh none
```

趋势突破和板块预启动使用 `legacy-input-slice-manifest.json`、Task 7 历史 backtest 和各自本批 OOS/paper，不传 `--preregistration-artifact`。三份 OOS 均已重放到 `/tmp` 并与批次 JSON/Markdown 逐字比较；validation manifest、三份 paper 和三份 lifecycle 均连续运行两次，执行前后 SHA-256 不变。

## 数据切片与结果

- MA5 validation manifest SHA-256：`14c4416633fe52b150cc3892753831cffd6bcab7edd7cc5dbabfd80f675a35af`。
- Legacy aggregate manifest SHA-256：`678a59236e118cd5c2ad6051fd2546f63e3e26c14449132598caad57d148c8ec`。
- 股票切片：8 只股票、Hithink 前复权、`2025-01-02` 至 `2026-09-10`，3278 行，SHA-256 `e4af031fad2a80af3d01f1307dfbcc297488e3989fbe8786e39df3abbc592ac2`。
- 基准切片：`000001.SH`、Hithink 不复权、同一窗口，411 行，SHA-256 `183ea573d82db1da82da80c0c5b2f0cddebee5171272d4d05300393513476d87`。
- 两类切片组合 SHA-256：`cd758cad842896c23ab370456acd5587a90948b9307d8d90624db0f9204ffb95`。

| 策略 | Scope | 历史已平仓 | OOS 已平仓 | OOS 未平仓 | OOS 权益收益率 | OOS 最大回撤 | Paper inventory | 策略 Paper | 盈利样本 | 生命周期 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| MA5 回踩右侧 | 预注册 strategy lifecycle | 55 | 0 | 2 | 0.1673% | 0% | 2 | 0 | 0 | `candidate` |
| 趋势突破回踩 | aggregate diagnostic | 9 | 0 | 0 | 0% | 0% | 2 | 0 | 0 | `candidate` |
| 板块预启动 | aggregate diagnostic | 15 | 0 | 1 | -0.0072% | 0.0072% | 2 | 0 | 0 | `candidate` |

OOS、paper 和 lifecycle JSON SHA-256：

| 工件 | MA5 | 趋势突破 | 板块预启动 |
|---|---|---|---|
| OOS | `4f661491a629107173484b4121837addf7d7af119519ddd8dd209626aefa5e1d` | `f7263240aa7dc3309aa9a9f554afc709ecb1da41033c5c169de0da5e117d9d6c` | `d2499c76e0f08bdfcc807e82f543830f7c3e9c048a1731883bafe50b7ad0e6e9` |
| Paper manifest | `cc952f919d3845c8561b3ce98876c35403970d60b3f0ca00450141a6e82d0bf6` | `b997ed5065184c1ec43267900b0b0c51c79687cf0186d38b82329aa38837f034` | `303fa16b443a6bddddbce9085b1b7df8a5413c33b64bf79f7d990e033e83da93` |
| Paper report | `672cdfe07915004f9e792c7e04c72058bbab2098c5aaf831ff28fb7f4966e82b` | `387be063e6186cfe21a6e0c8e8bb0a2c19dc2ff47adae6d5dac4a9b3e2bf911c` | `a46e99a0d7650d58b528608905e007eb7e8766a3d704047cedb3514f64d1812b` |
| Lifecycle | `61327b02741140c5face9d388971bc96422304a018a24fd53c7820f172b71ad5` | `ba85851fc4e23fb0dd8c596f8493897160facf2bb725e2b530f39eb4371db20b` | `d7fb3b403959e323ce7cab832fee0ea5e6d77cce63531014278db59ff3374ef9` |

## 验证

- 本次相关测试：`152 passed`。
- Task 7/Scoped Promotion 计划专项回归：`389 passed`。
- 全量回归：`1138 passed`，仅有 1 条既有 FastAPI/Starlette `httpx` 弃用警告。
- 本次 10 个 Python 生产/测试文件通过 Ruff、changed-file mypy、Pyright、`py_compile` 和 pre-commit。
- 批次 14 个 JSON 文件均可解析；`git diff --check` 通过。
- 独立代码审查和证据链审查均为 `APPROVE`，没有未解决的 P0/P1/P2 问题。

## 晋级结论与限制

- MA5 仍缺至少 20 笔 OOS 已平仓、10 笔策略归属 paper 和 2 个盈利 paper 样本；当前分别为 `0/0/0`。历史 backtest 已达到 50 笔门槛，但不能替代 forward 和 paper 证据。
- 趋势突破和板块预启动没有独立预注册 scope，始终是 `promotion_eligible=false` 的 aggregate diagnostic；即使后续累计样本，也不能把该 aggregate inventory 直接晋级。
- MA5 的 `+0.1673%` 和板块预启动的 `-0.0072%` 都是含未平仓持仓的期末组合权益变化，不是已实现收益。
- 日线回测不能证明盘中先后顺序、排队成交和真实冲击成本；ST、停牌及逐日真实涨跌停元数据仍不完整。
- 旧 `task7-forward/` 与 `forward-append-2026-09-07/` 共 52 个文件的递归 inventory SHA-256 仍为 `f8118e6d81fc8529d239fad29834dcb40d2e1ddf2052f7844313568921b356f5`。

结论：2026-09-10 真实数据和独立 forward 批次已追加，三个策略均未晋级；下一次只在新的完整收盘交易日继续创建新的 `forward-append-YYYY-MM-DD/` 批次。
