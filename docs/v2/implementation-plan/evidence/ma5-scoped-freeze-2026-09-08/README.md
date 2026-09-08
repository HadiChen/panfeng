# MA5 Scoped Freeze Baseline - 2026-09-08

## 边界

- 本批只冻结 `ma5_pullback_right_side@1.0.0` 的 scoped in-sample baseline。
- 预注册 scope 为 `trend_or_range / not_applicable / ma5_pullback_right_side / starter_only`。
- 冻结日和 `forward_start_after` 均为 `2026-09-08`。
- `2026-09-08` 不计入 OOS、decision、settlement、paper 或 lifecycle 晋级证据；可晋级 forward 证据最早从 `2026-09-09` 开始。
- 范围仍是本机、单人、离线、research-only，不连接券商或创建真实订单。

## 生成命令

```bash
/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng \
  python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy ma5_pullback_right_side \
  --start 2025-01-02 \
  --end 2026-09-08 \
  --watchlist-groups metals,technology_holdings,communication_liquid_cooling \
  --watchlist configs/watchlist.yaml \
  --slippage-perc 0.001 \
  --allowed-market-regimes trend,range \
  --output-json docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/backtest-ma5/report.json \
  --output-markdown docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/backtest-ma5/report.md

/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng \
  python tools/scoped_promotion.py freeze \
  --db data/panfeng.duckdb \
  --watchlist configs/watchlist.yaml \
  --watchlist-groups metals,technology_holdings,communication_liquid_cooling \
  --benchmark-symbol 000001.SH \
  --preregistration-artifact docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json \
  --backtest-report docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/backtest-ma5/report.json \
  --output docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/freeze-manifest.json
```

Freeze 命令在同一内容上连续执行两次，均退出 `0`，第二次只验证既有不可变工件。

## 数据切片

- 数据库：`data/panfeng.duckdb`。
- 股票：Hithink 前复权，`2025-01-02` 至 `2026-09-08`，8 个固定池标的，共 `3262` 行，切片 SHA-256 为 `5bfb68d03fa6421558b1785cbbead69c9d2d12986f78d1a2ba862d535ae8e621`。
- 基准：上证指数 `000001.SH`，Hithink 不复权，同期 `409` 行，切片 SHA-256 为 `ec35151cac897c8d27cac9bff40dae79149a83fca3c4c98d80817c6985bcfe26`。
- 两类 canonical JSON 切片组合 SHA-256 为 `04d1a0f05a4b24b4e077a0fe15b093e0e7c186e6bf1e945a27228782f9833485`。
- Watchlist SHA-256 为 `d70e8bceafa67e467238e3d9e06714787f89f668b4ef9c768a6cf798b85ea8dd`。

标的集合：`000426.SZ`、`000603.SZ`、`002156.SZ`、`002185.SZ`、`002837.SZ`、`600183.SH`、`600584.SH`、`601899.SH`；`000001.SH` 只作为不可交易基准。

## Raw Provenance

| 标的 | checked_at | raw SHA-256 | raw path |
|---|---|---|---|
| `000001.SH` | `2026-09-08T17:14:29.794388+08:00` | `9303c0bf867b7a84cb2ce0e129ca912d9df3564e42d8d169e06ae1685f90185d` | `data/raw/hithink/index.history/95bbddaf7aaaf5e8-20260908T013047363919Z-03802a71baf046169dda43440794d8ae.json` |
| `000426.SZ` | `2026-09-08T17:14:38.948243+08:00` | `f8513d43355c38bbb21f91ac969a62d3a71554a5529c173bd0d58abb0f167889` | `data/raw/hithink/market.history/aca0488a439565f3-20260908T091438926930Z-8356e773ebc34743ac3d744225bedfdc.json` |
| `000603.SZ` | `2026-09-08T17:14:37.548149+08:00` | `f3ae44b13b8db760a79738d0d330a91f3aba22875f46b3157e4e01ac2515ce9b` | `data/raw/hithink/market.history/d0c3d9539922ce25-20260908T091437520569Z-33dba8193ef94eebbfbdc3124c7d5bbc.json` |
| `002156.SZ` | `2026-09-08T17:14:45.977550+08:00` | `0fd5175bfd27798db344740be4cbfd400b807c851a155ef543c080dca14941b0` | `data/raw/hithink/market.history/ba7f93ddbe4c0cf0-20260908T091445955326Z-fa39e7dddd594e20a910a641e218b417.json` |
| `002185.SZ` | `2026-09-08T17:14:41.726093+08:00` | `1c83a889eb3ae9bb5776861c8515062353147ee6c212f591f6cb95165fee7fcb` | `data/raw/hithink/market.history/48c313ede359982a-20260908T091441705372Z-035441798604457085960534c3919fd2.json` |
| `002837.SZ` | `2026-09-08T17:14:47.427419+08:00` | `eb5cbe1033b80ab190887f111f066daa13abef06d64f1e5be577633e95524532` | `data/raw/hithink/market.history/5040510dbfb93e62-20260908T091447401088Z-5260b553ca43410da10678d411799ee4.json` |
| `600183.SH` | `2026-09-08T17:14:43.081743+08:00` | `2e851b78c33aac05885f17e55d5cd89305d1dbd020c40bb3c16a79f0868f96af` | `data/raw/hithink/market.history/51587a54d8bb3209-20260908T091443059430Z-a39ef9292c3440be8630b964ce71d5cf.json` |
| `600584.SH` | `2026-09-08T17:14:44.529875+08:00` | `384076693e23c86c5097f92b3f4ea04ee9213bbf3962b96f7a09e5caafbd24bb` | `data/raw/hithink/market.history/698b260ce769b820-20260908T091444505300Z-aae81925c29445a9b725057fd0c3bfa5.json` |
| `601899.SH` | `2026-09-08T17:14:40.353954+08:00` | `570b267d4e0cd03e65adc608ce3068782b2d641d32b82920590a078db476ef7f` | `data/raw/hithink/market.history/b8ab89de352cdd59-20260908T091440329208Z-9b3fb4e151484ac8a78280120fe9aa66.json` |

全部记录的 `data_date` 均为 `2026-09-08`，`reason_codes` 均为空，raw 文件存在且内容哈希匹配。

## In-Sample 结果

- 初始资金 `100000`，期末权益 `162360.5920`，总收益率 `62.3606%`。
- `55` 笔已平仓，胜率 `40.00%`，净收益 `62360.5920`，最大回撤 `15.9501%`，期末无未平仓持仓。
- `range`：`29` 笔，净收益 `22738.5650`；`trend`：`26` 笔，净收益 `39622.0270`；`weak`：`0` 笔。
- 佣金 `0.0003`、最低佣金 5 元、卖出印花税 `0.001`、滑点 `0.001`、100 股整数手、T+1 和次日开盘撮合代理保持启用。
- 该结果只描述固定池历史回测，不证明全市场有效性、真实盘中成交能力或策略已晋级。

## 工件哈希

- 预注册 JSON：`51d3be9781de092bc2fcef6d6a06d214f5981b8ad57ff13b1df845e5b06277b3`；本地 Git 锚点 `bd6faee559530d62a91eab5193df813db8e679bb`，提交时间 `2026-09-08T15:09:11+08:00`。
- Backtest JSON：`4088afde7f1664c83c5f5b1ea7a8013f7493761bbc76cc6539cccf8e4d3004d4`。
- Backtest Markdown：`9522906869f68025e5415dac95762c96120b199b618e0cd38a13b7d1f1bca380`。
- Freeze manifest：`94da476cd601dc248fc344e79f742e9b7e5f33e170e245c547ef53e266eee27d`。
- 旧 `task7-forward/` 与 `forward-append-2026-09-07/` 的 52 文件递归 inventory 预期保持 `f8118e6d81fc8529d239fad29834dcb40d2e1ddf2052f7844313568921b356f5`，最终验收会重新计算。

## 结论

09-08 scoped freeze baseline 已建立，但没有生成任何 forward promotion evidence。下一次合法动作是在 `2026-09-09` 或更晚的完整收盘交易日，使用固定 `split-date=2026-09-08` 和同一 preregistration binding 追加 OOS、decision、paper/settlement 与 lifecycle 工件；未达到样本门槛前状态继续为 `candidate`。
