# Task 7 真实 Forward 验证证据

## 验收边界

- 规格冻结日：`2026-09-02`。
- 已完成的冻结后交易日：`2026-09-03`、`2026-09-04`。
- 验收时区：`Asia/Shanghai`。
- 范围：本机、离线、research-only；不连接券商，不创建真实订单。
- 2026-09-07 复验发生在午间休市，09-07 交易日尚未结束，因此没有把当日盘中报告冒充完整 forward 样本。

输入事实记录在 `input-slice-manifest.json`。该文件 SHA-256 为
`6c2a5fcd8b7e6fb29ec33248415b8aa542de88f08f0b0ff727e0f1d76a74ef04`。
整库文件会因新增行情或 DuckDB 内部写入变化，因此验收使用回测实际读取列的确定性数据切片哈希：

- 8 只股票、Hithink、前复权、2025-01-02 至 2026-09-04：3246 行，SHA-256
  `d39d03c391d3a1649f9316f3981180a023cfdd9158a776410c275ce5b8dd193e`。
- 上证指数 `000001.SH`、Hithink、不复权、同一日期范围：407 行，SHA-256
  `79133f4dc14b980003a8118fd65b01ddf021980f15e2068581c904ae75e8e047`。
- 股票与基准切片 canonical JSON 数组组合 SHA-256：
  `ff5483338215e2849af192844eaf05c184e2e3ce1d62b25a33522da93b732481`。

## 固定假设

- 初始资金：100000 元。
- 佣金率：`0.0003`，最低佣金 5 元。
- 卖出印花税：`0.001`。
- 滑点：`0.001`。
- A 股 100 股整数手、T+1、次日开盘撮合代理、零成交和封板拒绝。
- 默认涨跌停代理：10%；ST、停牌和逐日真实涨跌停元数据仍不完整。
- 日线撮合不能证明盘中先后顺序、排队成交或真实冲击成本。

## 重跑命令

历史基线使用冻结日前数据：

```bash
.venv/bin/python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy ma5_pullback_right_side \
  --start 2025-01-02 --end 2026-09-02 \
  --watchlist-groups metals,technology_holdings,communication_liquid_cooling \
  --watchlist configs/watchlist.yaml --slippage-perc 0.001 \
  --output-json docs/v2/implementation-plan/evidence/task7-forward/backtest-ma5/report.json \
  --output-markdown docs/v2/implementation-plan/evidence/task7-forward/backtest-ma5/report.md

.venv/bin/python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy trend_breakout_pullback \
  --start 2025-01-02 --end 2026-09-02 \
  --watchlist-groups metals,technology_holdings,communication_liquid_cooling \
  --watchlist configs/watchlist.yaml --slippage-perc 0.001 \
  --output-json docs/v2/implementation-plan/evidence/task7-forward/backtest-trend/report.json \
  --output-markdown docs/v2/implementation-plan/evidence/task7-forward/backtest-trend/report.md

.venv/bin/python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy sector_prelaunch_starter \
  --start 2025-01-02 --end 2026-09-02 \
  --watchlist-groups metals,technology_holdings,communication_liquid_cooling \
  --watchlist configs/watchlist.yaml --slippage-perc 0.001 \
  --output-json docs/v2/implementation-plan/evidence/task7-forward/backtest-sector/report.json \
  --output-markdown docs/v2/implementation-plan/evidence/task7-forward/backtest-sector/report.md
```

真实 forward split 的 `--split-date` 是训练段最后一天，因此使用冻结日 2026-09-02；OOS 从 09-03 开始：

```bash
.venv/bin/python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy ma5_pullback_right_side \
  --start 2025-01-02 --end 2026-09-04 --split-date 2026-09-02 \
  --watchlist-groups metals,technology_holdings,communication_liquid_cooling \
  --watchlist configs/watchlist.yaml --slippage-perc 0.001 \
  --output-json docs/v2/implementation-plan/evidence/task7-forward/forward-oos-ma5/report.json \
  --output-markdown docs/v2/implementation-plan/evidence/task7-forward/forward-oos-ma5/report.md

.venv/bin/python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy trend_breakout_pullback \
  --start 2025-01-02 --end 2026-09-04 --split-date 2026-09-02 \
  --watchlist-groups metals,technology_holdings,communication_liquid_cooling \
  --watchlist configs/watchlist.yaml --slippage-perc 0.001 \
  --output-json docs/v2/implementation-plan/evidence/task7-forward/forward-oos-trend/report.json \
  --output-markdown docs/v2/implementation-plan/evidence/task7-forward/forward-oos-trend/report.md

.venv/bin/python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy sector_prelaunch_starter \
  --start 2025-01-02 --end 2026-09-04 --split-date 2026-09-02 \
  --watchlist-groups metals,technology_holdings,communication_liquid_cooling \
  --watchlist configs/watchlist.yaml --slippage-perc 0.001 \
  --output-json docs/v2/implementation-plan/evidence/task7-forward/forward-oos-sector/report.json \
  --output-markdown docs/v2/implementation-plan/evidence/task7-forward/forward-oos-sector/report.md
```

Paper 和 lifecycle 工件分别使用 `paper-{ma5,trend,sector}-manifest.json`、对应的历史/OOS 报告生成：

```bash
.venv/bin/python tools/paper_report.py \
  --empty-manifest docs/v2/implementation-plan/evidence/task7-forward/paper-ma5-manifest.json \
  --output docs/v2/implementation-plan/evidence/task7-forward/paper-ma5 \
  --refresh none

.venv/bin/python tools/lifecycle_report.py \
  --input-manifest docs/v2/implementation-plan/evidence/task7-forward/input-slice-manifest.json \
  --backtest-report docs/v2/implementation-plan/evidence/task7-forward/backtest-ma5/report.json \
  --oos-report docs/v2/implementation-plan/evidence/task7-forward/forward-oos-ma5/report.json \
  --paper-report docs/v2/implementation-plan/evidence/task7-forward/paper-ma5/report.json \
  --output docs/v2/implementation-plan/evidence/task7-forward/lifecycle-ma5 \
  --refresh none
```

趋势突破和板块预启动使用相同命令结构，将 `ma5` 分别替换为 `trend`、`sector`。Paper 和 lifecycle 命令各连续执行两次，第二次均验证既有 JSON/Markdown 内容完全一致。

## 最终验收

- 全量回归：`/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng python -m pytest -q`，结果 `1016 passed`，另有 1 条 FastAPI/Starlette 测试客户端弃用警告。
- Task 7 规定回归：`.venv/bin/python -m pytest -q tests/test_lifecycle_evidence_bridge.py tests/test_validation_universe.py tests/test_validation_evaluation.py tests/test_paper_tracking.py tests/test_strategy_lifecycle.py tests/test_backtest_analyzers.py tests/test_backtest_brokers.py tests/test_backtest_cli.py tests/test_backtest_feeds.py tests/test_backtest_strategies.py tests/test_review_signals.py`，结果 `309 passed`。
- 真实证据闭环的 8 个 Python 生产/测试文件和提交后复审修改的 2 个 Python 文件通过 Ruff、changed-file mypy、`py_compile` 和 pre-commit；`git diff --check` 通过。整树 mypy 仍复现 `193 errors in 19 files` 的历史基线，本次文件没有新增类型错误。
- 原最终规格复审和代码质量复审均为 `APPROVE`；提交后独立复审发现并修复 1 个 High 问题：生命周期 OOS 校验此前未把同一 split 报告的训练段身份和结束日绑定到规格冻结契约。缺失训练段、重复训练段、训练段策略漂移、`segment.data_end` 漂移和 `data.end` 漂移五种攻击均已有 CLI 级回归并 fail-closed。
- 三组 paper/lifecycle CLI 在最终代码上再次各连续执行两次，命令全部退出 0，下面记录的文件 SHA-256 均保持不变。

## 结果

| 策略 | 历史已平仓 | 历史收益率 | 历史最大回撤 | Forward 已平仓 | Forward 未平仓 | Forward 权益收益率 | Paper 已结算 | 生命周期 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| MA5 回踩右侧 | 51 | 63.6435% | 15.9501% | 0 | 1 | -0.4591% | 0 | `candidate` |
| 趋势突破回踩 | 9 | 37.3610% | 6.4250% | 0 | 0 | 0% | 0 | `candidate` |
| 板块预启动 | 15 | 6.2821% | 7.9286% | 0 | 0 | 0% | 0 | `candidate` |

报告文件 SHA-256：

| 工件 | MA5 | 趋势突破 | 板块预启动 |
|---|---|---|---|
| 历史 backtest | `7b2d7a190f27d147b7425708c2b962e72123d78427f20e39baa4d37720493072` | `1fb8e282afa6036815de0ec5cea3bf0309358b1ac35f72f26b88dab8bc9c3908` | `b81e10735a2ff8d737b89ff91edf752acaf3f651b1edf1462a59a9d12344e388` |
| Forward OOS | `3c128b9e5ebef00b5256aefb6c77a494ab9994d58b4256d2facc312e1c6f6ebf` | `5ed1c74e4889ab19d8c82e7b8f2e207d9c6854496c79f8fceda0e330bf2ee57a` | `53a84f911abdabdf374fe3a2a78dc66725ca49aa380c82da67a633d0cdc263cf` |
| Paper | `70296798d389ff371ea3aeb66cb822a3cc32ba240c860b5e209bd2d94a49db9e` | `e24b41065170703cfd8dee587b2ec68b985c4690a022bc27efb535df54720ab8` | `dc54f79a9dfe5a8dbdd3b172cfcc2000c81972879bbeb030b86c5883b48a3fe0` |
| Lifecycle | `b118921fc68c201c9d4a4a7f6f4bc3babef6a27aa4df33419d4393d1d52e72aa` | `8dae8d7bcec18d1a099b091cafe22ff6fb38dd21a14cd268fb2250b0b10dd145` | `eba10e28597ccc9adb509c7ee04b2ca10bd7728e143b744f558995eab735a03b` |

## 结论和限制

Task 7 的验证工具链缺口已经封闭：公开的内存 artifact evaluator 只能返回 `candidate`，只有 lifecycle CLI 完成持久化路径和冻结输入清单验证后才可进入晋级评分；晋级链路的 CLI 输入路径都在读取前约束到项目根目录，清单同时绑定 backtest/OOS、paper input manifest 和实际 paper report 的路径与 SHA，以及策略版本、数据源、复权口径、标的集和 forward 日期。split OOS 必须同时包含唯一训练段和唯一样本外段；训练段必须属于同一 research-only 策略，其数据源、复权、标的集和起点必须与冻结清单一致，两个结束日期字段必须等于冻结日。`tools/oos_validate.py` 的平铺收益统计没有逐笔日期归属，只作为诊断报告，不作为 lifecycle 晋级证据。paper manifest 内容必须精确对应报告内嵌的 decision/settlement 引用，paper 和 settlement 的 input hash/report ID 均重新派生，重复 settlement report ID 被拒绝。backtest/OOS 不能复用同一来源或用 split 顶层指标覆盖真实分段；每个 settlement 都必须携带 review 工件，paper/lifecycle CLI 会从项目 daily report 树重新读取并校验 review 的路径、哈希、ID、父报告、日期、horizon、窗口和标的，并从持久化 decision 唯一重建 action type、从 review result 重新派生 settlement outcome。`open`/`add` 的 promotion outcome 必须有 `review_touched_entry`，跳空高于入场区间或从未触及入场区间只能结算为 `missed`；零订单 inventory 也必须回读项目内真实日报并校验路径、哈希、ID、日期、状态和无可执行动作。

这批真实证据没有证明任何策略有效或可晋级：

- 只有两个完成交易日，三个策略均为 0 笔 OOS 已平仓、0 笔已结算 paper。
- MA5 的 `-0.4591%` 是一个未平仓组合的期末权益变动，不是已实现收益。
- 当前 backtest/OOS 是跨市场阶段和板块的 aggregate 结果，没有完整的 `market_regime/sector_stage/setup/position` lifecycle scope；生命周期因此额外记录 scope 缺失并保持 fail-closed。
- 两份日报 inventory 只能证明对应交易日的持久化日报没有可执行最终动作。每份生命周期报告将其记录为 `paper_inventory=2` 和 `system_daily_report_inventory`，但不提供策略归属，也不计入 `paper_trades`。
- 生命周期晋级门槛仍为至少 50 笔 backtest、20 笔 OOS、10 笔 paper、2 个盈利样本；当前任何策略都不满足全部条件。

后续只追加新交易日的独立 OOS、v2 decision、settlement 和 paper 工件，不回写本次冻结证据。参数变更必须先形成新的预注册规格和独立验证批次。
