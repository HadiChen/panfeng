# 2026-09-07 Forward 追加证据

## 边界

- 冻结日保持为 `2026-09-02`，本批 `evaluation_end=2026-09-07`。
- 本批只追加独立工件，不修改 `evidence/task7-forward/` 的冻结验收内容。
- OOS 使用 2026-09-08 重新同步后已落定的 09-07 日线和对应 raw provenance。
- `2026-09-07-intraday-20260907T063124256734Z` 为 `ready` 且无可执行动作，只作为 system-level paper inventory；它不计为策略 paper trade。
- 回溯生成的 `2026-09-07-close-20260908T021344269357Z` 为 `partial`，未纳入 paper inventory、settlement 或晋级统计。
- 09-07 没有持久化的可执行 decision，因此本批不创建 settlement。

## 生成命令

三策略 OOS 均使用固定 split：

```bash
conda run --no-capture-output -n panfeng python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy ma5_pullback_right_side \
  --start 2025-01-02 --end 2026-09-07 --split-date 2026-09-02 \
  --watchlist-groups metals,technology_holdings,communication_liquid_cooling \
  --watchlist configs/watchlist.yaml --slippage-perc 0.001 \
  --output-json docs/v2/implementation-plan/evidence/forward-append-2026-09-07/forward-oos-ma5/report.json \
  --output-markdown docs/v2/implementation-plan/evidence/forward-append-2026-09-07/forward-oos-ma5/report.md
```

趋势突破和板块预启动使用相同参数，策略和输出目录分别替换为
`trend_breakout_pullback` / `forward-oos-trend` 与
`sector_prelaunch_starter` / `forward-oos-sector`。

Paper 和 lifecycle：

```bash
conda run --no-capture-output -n panfeng python tools/paper_report.py \
  --empty-manifest docs/v2/implementation-plan/evidence/forward-append-2026-09-07/paper-ma5-manifest.json \
  --output docs/v2/implementation-plan/evidence/forward-append-2026-09-07/paper-ma5 \
  --refresh none

conda run --no-capture-output -n panfeng python tools/lifecycle_report.py \
  --input-manifest docs/v2/implementation-plan/evidence/forward-append-2026-09-07/input-slice-manifest.json \
  --backtest-report docs/v2/implementation-plan/evidence/task7-forward/backtest-ma5/report.json \
  --oos-report docs/v2/implementation-plan/evidence/forward-append-2026-09-07/forward-oos-ma5/report.json \
  --paper-report docs/v2/implementation-plan/evidence/forward-append-2026-09-07/paper-ma5/report.json \
  --output docs/v2/implementation-plan/evidence/forward-append-2026-09-07/lifecycle-ma5 \
  --refresh none
```

趋势突破和板块预启动按同一结构替换 `ma5` 为 `trend`、`sector`。

## 结果

| 策略 | OOS 已平仓 | OOS 未平仓 | OOS 权益收益率 | 最大回撤 | Paper inventory | Paper 已结算 | 盈利样本 | 生命周期 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| MA5 回踩右侧 | 0 | 1 | -0.8591% | 0.8591% | 3 | 0 | 0 | `candidate` |
| 趋势突破回踩 | 0 | 0 | 0% | 0% | 3 | 0 | 0 | `candidate` |
| 板块预启动 | 0 | 0 | 0% | 0% | 3 | 0 | 0 | `candidate` |

所有生命周期报告仍拒绝晋级，主要原因是：

- OOS 已平仓少于 20；
- 策略归属的 paper 已结算少于 10；
- 盈利 paper 样本少于 2；
- 当前 backtest/OOS 仍是 `promotion_eligible=false` 的 aggregate scope，缺少完整的 `market_regime/sector_stage/setup/position` 生命周期范围。

## 工件 SHA-256

- 输入清单：`4e18ea47baef678c0cdfba6a7f5b2fd8837e03820fc5d433909453e382693422`。
- OOS JSON：MA5 `3dd923d4f6f603414643d7f47f0e5b29dff97b91bdf729a417e6d56fc9f14240`；趋势 `2afc400cb692478b0f073ad29ae79033b46f0cc6ab5880079a6547d5eb3608b4`；板块 `954e21e71d355f365809c433107bc875ac902ccd921f5f6484ea26849b88558e`。
- Paper manifest：MA5 `08785bfd40c5ea146369a22569dd181993faa6769381df38062c7f7aeec7ad78`；趋势 `3256c28b1bfe230284d3815c171f328d7e3d252cb0d963db740ce7f5e8831dd7`；板块 `f6f3af126c310d75d098993e3b1d158200633d676d17bc0b1a9ea61499784d6d`。
- Paper JSON：MA5 `e10b4bc393724e385d3b7e49b1560a5ccf7d7a84d973f87cfcd1f99af917bff6`；趋势 `d61e1cf232e64e4b8461211b062fdd0f503740382a9f34067f89d5839e9159d0`；板块 `81dc18a17403bb1ef2e0414422f129b49d3acb39c2616e1f19bf554a2fe06971`。
- Lifecycle JSON：MA5 `eea8dd0f9721fff1c44e2863ba666a3e997a545fd0acc05813001025e342c580`；趋势 `239cf56700a6b5a392d5bfe5499c9afbe8279a968b35eb5166c8c4b5cd4519cd`；板块 `8428e66cb65fa215f1e44c831c45cf4f2de40e044bab153650759075a2ee5225`。

## 后续追加规则

- 只在交易日收盘后、目标日期的日线和原始 provenance 完整时创建新批次目录。
- 零动作日报只进入 `source_inventory`；它不增加 `paper_trades`。
- 只有持久化可执行 decision 完成规定 horizon 的 review 后，才能生成 settlement 并进入对应策略 paper report。
- 每个批次重新绑定数据库切片、raw source、decision/review/settlement、paper 和 lifecycle 哈希。
- 任一策略只有在完整 scope 下同时通过 backtest、OOS、paper、盈利样本和风险门槛时才能变为 `active`；达到后停止自动追加并报告晋级证据。
