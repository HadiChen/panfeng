# v2 Task 6-7 验收记录

## Task 6

- 验收日期：2026-09-04，时区 `Asia/Shanghai`。
- 实现提交：`6aa3a4a`；组合与执行边界复核修复：`3ba2c1c`。
- 规定回归：`python -m pytest -q tests/test_execution_plan.py tests/test_decision_bundle.py tests/test_report_snapshot.py tests/test_daily_report.py tests/test_dashboard_artifacts.py`，结果 `131 passed`。
- 静态检查：Task 6 生产文件和测试通过 Ruff 与 mypy；`git diff --check` 通过。
- 不可变 CLI：`tools/decision_report.py --refresh none` 对相同冻结输入幂等；相同输出目录收到不同内容时非零退出并报告 `immutable bundle conflict`。
- v1 兼容：`tests/test_report_snapshot.py` 和 `tests/test_daily_report.py` 覆盖 legacy/versioned 输入；适配只增加 v2 投影，不改写、重排或升级 v1 动作。

真实固定池证据：

- 日报：`data/reports/daily/2026-09-04/2026-09-04-intraday-20260904T063346046634Z/report.json`。
- 报告 ID：`2026-09-04-intraday-20260904T063346046634Z`；报告 SHA-256：`8844c631f046981b87099b42a8c61ede38ae6eff3bc764958f9afcd742c570d2`。
- 冻结输入记录的数据库 SHA-256：`0a3bedbcc8811d4dd3e4811646d6f293ce770a01e645d10ae65d9c5151ace6d8`；signal artifact SHA-256：`f3fb9cf1444605041f4fefabedb6df603c15974419d0985d889badf078392f58`；watchlist SHA-256：`d70e8bceafa67e467238e3d9e06714787f89f668b4ef9c768a6cf798b85ea8dd`。
- 结果为 `decision_status=ready`，但最终动作是不可执行的 `no_action`；盘中双源缺失没有被升级成买入动作。
- 边界：报告为本地、离线、research-only；无券商或订单调用。

结论：Task 6 acceptance gate 通过。

## Task 7

- 验收日期：2026-09-07，时区 `Asia/Shanghai`。
- 基础实现提交：`08a6cbc`、`86178a3`、`4b67d50`，真实证据闭环提交 `c6b40c8`；本记录包含其后的独立复审修复。
- 全量回归：`/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng python -m pytest -q`，结果 `1016 passed`，另有 1 条 FastAPI/Starlette 测试客户端弃用警告。
- 规定回归：`.venv/bin/python -m pytest -q tests/test_lifecycle_evidence_bridge.py tests/test_validation_universe.py tests/test_validation_evaluation.py tests/test_paper_tracking.py tests/test_strategy_lifecycle.py tests/test_backtest_analyzers.py tests/test_backtest_brokers.py tests/test_backtest_cli.py tests/test_backtest_feeds.py tests/test_backtest_strategies.py tests/test_review_signals.py`，结果 `309 passed`。
- 静态检查：真实证据闭环的 8 个 Python 生产/测试文件和本次复审修改的 2 个 Python 文件均通过 Ruff、changed-file mypy、`py_compile` 和 pre-commit；`git diff --check` 通过。整树 mypy 仍有 `193 errors in 19 files` 的历史基线，本次文件为零错误，未通过放宽配置规避。
- 复审结论：原规格复审和代码质量复审均为 `APPROVE`；提交后独立复审发现 1 个 High 问题：OOS 校验只绑定 `out_of_sample` 自述日期，未验证同一 split 报告的训练段是否唯一、策略一致且结束于规格冻结日。缺失训练段、重复训练段、训练段策略漂移和两个结束日期字段漂移共五种攻击均已有回归并 fail-closed。三个 CLI 的路径、JSON 和不可变写入辅助逻辑仍存在可后续整理的重复，但不改变本次信任边界或验收结论。
- 生命周期 CLI 不再接收手填交易计数，只消费 root-confined 的持久化 `report.json` 和冻结输入清单；backtest/OOS、paper input manifest 和实际 paper report 必须逐文件绑定路径与 SHA，paper manifest 内容必须精确对应报告内的 decision/settlement 引用，paper/settlement 的 input hash 和 report ID 必须可重新派生，重复 settlement report ID 被拒绝。策略版本、数据源、复权口径、标的集和 forward 日期也必须一致。split OOS 必须同时包含唯一 `in_sample` 和唯一 `out_of_sample`；训练段必须为同一 research-only 策略，其数据源、复权、标的集和起点必须与冻结清单一致，`segment.data_end` 与 `data.end` 必须等于冻结日。split 来源只能读取对应分段，不能用顶层指标覆盖真实 OOS；公开内存 artifact evaluator 始终保持 `candidate`。`tools/oos_validate.py` 的平铺收益统计没有逐笔日期归属，只作为诊断报告，不作为 lifecycle 晋级证据。
- Paper 交易必须嵌入并重验完整 decision/settlement 工件；decision、settlement 和 empty-paper manifest 均在读取前约束到项目根目录。每个 settlement 都强制绑定持久化 review，paper 和 lifecycle CLI 均从项目 daily report 树重新读取 review，校验 root confinement、文件 SHA-256、review ID、父报告 ID、信号/复盘日期、horizon、窗口及行动标的，并从持久化 decision 唯一重建 action type、从 review result 重新派生 settlement outcome。`open`/`add` 的盈利、亏损或假阳性结果必须存在 `review_touched_entry`；`review_gap_above_entry` 或 `review_never_reached_entry` 只能归类为 `missed`。空订单 inventory 同样必须回读项目内真实日报，校验报告 ID、交易日、状态和无可执行动作。
- OOS、paper、settlement 和 lifecycle 输出保持离线、不可变、幂等；不同内容不能覆盖同一输出目录。

### 独立数据检查 A：预留市场期间与标的集

```bash
python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy ma5_pullback_right_side \
  --start 2024-01-04 \
  --end 2024-12-31 \
  --symbols 000426.SZ,600584.SH \
  --slippage-perc 0.001 \
  --output-json /tmp/panfeng-oos-period-a.json \
  --output-markdown /tmp/panfeng-oos-period-a.md
```

- 输出 SHA-256：`f81b5a3aecf9f6b8925b9f2f16876dbe5ae74a8611aae032fe60dd0d68a21729`。
- 结果：7 笔平仓交易，胜率 `28.5714%`，总收益率 `2.8397%`，最大回撤 `5.8795%`，期末仍有 1 个未平仓持仓。
- 数据：Hithink 日线，前复权 `forward`；基准为只读上证指数 `000001.SH`；佣金 `0.0003`、最低佣金 5 元、卖出印花税 `0.001`、滑点 `0.001`。

### 独立数据检查 B：显式样本外切分与不同标的集

```bash
python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy trend_breakout_pullback \
  --start 2025-01-02 \
  --end 2025-12-31 \
  --symbols 600183.SH,601899.SH \
  --split-date 2025-06-30 \
  --slippage-perc 0.001 \
  --output-json /tmp/panfeng-oos-period-b.json \
  --output-markdown /tmp/panfeng-oos-period-b.md
```

- 输出 SHA-256：`0deaee62f993cb50108a234cb84cf5e998e41215a5df22e41ba4d5af260f8124`。
- OOS 交易起点 `2025-07-01`；OOS 段 3 笔平仓交易，胜率 `66.6667%`，总收益率 `18.0360%`，最大回撤 `4.7196%`，期末仍有 1 个未平仓持仓。
- 结果只代表这段历史和这两个标的，不能作为全市场证明，也不能等同真实盘中成交。

### 数据来源和 provenance

- 冻结输入清单：`docs/v2/implementation-plan/evidence/task7-forward/input-slice-manifest.json`，文件 SHA-256 为 `6c2a5fcd8b7e6fb29ec33248415b8aa542de88f08f0b0ff727e0f1d76a74ef04`。
- 清单冻结了 8 只股票的 3246 行 Hithink 前复权日线切片、407 行上证指数只读基准切片、watchlist SHA、各标的 raw source SHA，以及三策略历史/OOS 报告和 paper manifest 的路径与 SHA。股票切片 SHA-256 为 `d39d03c391d3a1649f9316f3981180a023cfdd9158a776410c275ce5b8dd193e`，指数切片 SHA-256 为 `79133f4dc14b980003a8118fd65b01ddf021980f15e2068581c904ae75e8e047`，两类 canonical JSON 数组的组合 SHA-256 为 `ff5483338215e2849af192844eaf05c184e2e3ce1d62b25a33522da93b732481`。
- 六份回测 JSON/Markdown 已用当前 DuckDB 和冻结参数重新生成到临时目录并逐字比较，全部一致。交易集合只含 8 只 `stock`；`000001.SH` 只作为不可交易的 `index` 基准，ETF 和板块指数未混入交易集合。

### 真实 forward、Paper 和生命周期结论

- 冻结日为 `2026-09-02`；真实 forward 区间为随后完整收盘的 `2026-09-03` 至 `2026-09-04`。三策略 forward OOS 都来自 `--split-date 2026-09-02` 的 `out_of_sample` 分段，而不是重新切割已审阅历史结果。
- MA5 forward 段有 0 笔已平仓、1 个未平仓持仓，期末组合权益 `-0.4591%`；趋势突破和板块预启动均为 0 笔已平仓、0 个未平仓、权益 0%。这些记录是有效的零/稀疏 forward 观察，不是策略有效性证明。
- 三份 paper manifest 只引用 `2026-09-03`、`2026-09-04` 两份项目内持久化日报。CLI 回读并验证路径约束、文件 SHA、报告 ID、日期、状态和无可执行最终动作；这些 system-level inventory 在 lifecycle 中记录为 `paper_inventory=2`，但没有策略归属，因此 `paper_trades=0`。
- 生命周期门槛要求至少 50 笔 backtest、20 笔 OOS、10 笔 paper 和 2 个盈利样本。三策略都由 artifact-only CLI 返回 `candidate`；aggregate 历史/OOS 缺少完整 `market_regime/sector_stage/setup/position` scope，明确不可用于晋级。
- 具体重跑命令、报告哈希和三策略结果位于 `docs/v2/implementation-plan/evidence/task7-forward/README.md`。Paper 和 lifecycle CLI 均连续运行两次，第二次只验证既有不可变内容，没有覆盖工件。
- 日线撮合不能证明盘中顺序、排队成交和真实冲击成本；ST、停牌及逐日真实涨跌停元数据仍不完整。

结论：Task 7 的真实验证工具链缺口已关闭并正确 fail-closed；真实 forward holdout 已执行，但样本量仍不足，当前没有策略获得 `active` 晋级。后续新增交易日只追加新的 OOS、decision、settlement、paper 和 lifecycle 工件，不回写本次冻结验收工件。

### 2026-09-07 追加证据

- 独立批次：`docs/v2/implementation-plan/evidence/forward-append-2026-09-07/`；输入清单 SHA-256 为 `4e18ea47baef678c0cdfba6a7f5b2fd8837e03820fc5d433909453e382693422`。
- 09-07 最终日线在 09-08 同步后重新绑定到 3254 行股票切片和 408 行基准切片；组合切片 SHA-256 为 `2eba08fe27d8ca9315aceb40745c6f1a28824cbeffc418f022595a03ad5a8805`。
- 09-07 的 `ready/no_action` 日报只追加为 system-level inventory，`paper_inventory` 从 2 增至 3；回溯 `close` 报告为 `partial`，未纳入。没有合法可结算 decision，因此没有生成 settlement，三策略 `paper_trades` 均仍为 0。
- MA5 OOS 仍为 0 笔已平仓、1 个未平仓，权益收益率由 `-0.4591%` 变为 `-0.8591%`；趋势突破和板块预启动仍无 OOS 交易。
- 三份 lifecycle CLI 均通过清单、切片、raw provenance 和逐文件哈希校验，状态保持 `candidate`。完整命令、结果和 SHA 位于该批次的 `README.md`。
- 当前仍不满足至少 20 笔 OOS、10 笔策略归属 paper、2 个盈利样本；aggregate scope 也仍为 `promotion_eligible=false`，不能仅靠继续累计 inventory 晋级。

### 2026-09-08 MA5 Scoped Freeze Baseline

- 独立预注册文件为 `docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json`，SHA-256 `51d3be9781de092bc2fcef6d6a06d214f5981b8ad57ff13b1df845e5b06277b3`，由提交 `bd6faee559530d62a91eab5193df813db8e679bb` 在 `2026-09-08T15:09:11+08:00` 锚定。批准的本机单人离线威胁模型接受本地 Git `%cI` 作为审计元数据，但不把它表述为第三方可信时间戳。
- Task 4 已把同一 binding 贯穿 decision、settlement、paper 和 lifecycle。半绑定自动补齐、错误 candidate identity、`setup/position` 漂移、09-08 边界、path/SHA/字节漂移和 lifecycle 不同引用攻击均 fail closed；candidate 的 observed `market_regime/sector_stage` 仍与注册 scope 分离。规格复审和代码质量复审均为 `APPROVE`。
- 隔离工作树中因 DuckDB 符号链接被排除的真实 lifecycle 用例，在主工作区运行结果为 `1 passed`。
- Scoped in-sample backtest 使用 `allowed_market_regimes=trend,range`，覆盖 `2025-01-02` 至 `2026-09-08`：55 笔已平仓、胜率 `40.00%`、总收益率 `62.3606%`、最大回撤 `15.9501%`、期末无持仓；`range=29`、`trend=26`、`weak=0`。Backtest JSON SHA-256 为 `4088afde7f1664c83c5f5b1ea7a8013f7493761bbc76cc6539cccf8e4d3004d4`。
- Freeze manifest SHA-256 为 `94da476cd601dc248fc344e79f742e9b7e5f33e170e245c547ef53e266eee27d`。它冻结 8 只股票 Hithink 前复权 `3262` 行、上证指数 Hithink 不复权 `409` 行，组合切片 SHA-256 为 `04d1a0f05a4b24b4e077a0fe15b093e0e7c186e6bf1e945a27228782f9833485`；9 个标的的 09-08 raw 文件均存在、哈希匹配、盘后检查且 reason codes 为空。
- Freeze 命令连续执行两次均成功并保持不可变幂等。本批目录没有 OOS、decision、settlement、paper 或 lifecycle 工件；09-08 只作为 in-sample/freeze baseline，不计为 forward 证据。
- Canonical backtest 输出本身不是 compare-or-create，冻结后禁止直接向其路径重跑；复验必须输出到 `mktemp` 临时目录并与 canonical JSON/Markdown 逐字比较。DuckDB 和九份 raw 文件未纳入 Git，必须保留本机数据或精确备份；若丢失或字节变化，只能创建新的证据批次，不能改写本冻结目录。
- 完整命令、标的、raw path/hash、切片和工件哈希记录在 `docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/README.md`。可晋级 forward 证据必须使用同一 binding，并严格从 `2026-09-09` 或更晚的完整收盘交易日开始。

### 2026-09-10 Forward 追加证据

- 独立批次：`docs/v2/implementation-plan/evidence/forward-append-2026-09-10/`；只处理已经完整收盘的 `2026-09-10`，没有把 09-11 盘中数据提前纳入。
- 最终 heartbeat `2026-09-10-close-20260910T102820526025Z` 为 `completed/ready`，唯一最终动作是不可执行的 `no_action`。heartbeat、最终 signal input、v2 report 和 daily report SHA-256 分别为 `13021860575f9d2f0fe04a60e1e2e5191eaa2a38400bcf13f1cc1cdbc4564ca8`、`be0043130568a9631e09e6795bc3125da6d0cbd58de1d8f3f0296ee04238ef97`、`de951d586834e98f2e144b36d51786cc5d408d999072ff3618e6f75b5c515cf3`、`e56915cc0d778601bdf162168b7d026ac8fe0286aa7266dac5da5aba096640fb`。
- 事实校验覆盖 10 个股票/ETF事实且 `issues=[]`。目标交易日有效 observation 决定核心 source gate；旧补充来源只产生 `supplemental_source_stale` 警告，未来日期、缺来源身份和同日多复权仍失败即拒绝。同日收盘后实际采集时间作为 provenance `checked_at`，不再被错误判为未来事实。
- 后续全量指数刷新造成的 09-08 benchmark 冻结切片漂移已从冻结 raw response 精确恢复；409 行冻结切片 SHA-256 回到 `ec35151cac897c8d27cac9bff40dae79149a83fca3c4c98d80817c6985bcfe26`，09-09/09-10 行保留。后续刷新从冻结日次日开始，避免再次覆盖冻结区间；恢复前数据库备份位于 `data/backups/panfeng-before-ma5-freeze-benchmark-restore-20260911T020842Z.duckdb`。
- MA5 validation manifest SHA-256 为 `14c4416633fe52b150cc3892753831cffd6bcab7edd7cc5dbabfd80f675a35af`，绑定 3278 行股票前复权切片、411 行上证指数不复权切片、9 个 evaluation-end raw provenance、09-09/09-10 日报、固定 freeze manifest、OOS、paper input/report 和预注册 artifact；组合切片 SHA-256 为 `cd758cad842896c23ab370456acd5587a90948b9307d8d90624db0f9204ffb95`。
- MA5 固定 `split-date=2026-09-08` 和 `allowed_market_regimes=trend,range`：历史 55 笔已平仓，OOS 为 0 笔已平仓、2 个未平仓，期末权益 `+0.1673%`。趋势突破使用 legacy `split-date=2026-09-02`，OOS 为 0 笔已平仓、0 个未平仓、权益 0%；板块预启动同为 legacy aggregate，OOS 为 0 笔已平仓、1 个未平仓、权益 `-0.0072%`。
- 09-09 blocked 日报只作为 `data_blocked` inventory，09-10 ready/no-action 日报只作为 `monitored_no_signal` inventory。没有持久化可执行 v2 decision，所以没有创建 settlement；三策略 `paper_inventory=2`，但 `paper_trades=0`、`profitable_samples=0`。
- 三份 lifecycle 都为 `candidate`。MA5 当前仍缺 OOS 20、策略归属 paper 10 和盈利样本 2；趋势突破和板块预启动没有独立预注册 scope，只能保持 `promotion_eligible=false` 的 aggregate diagnostic。
- 三份 OOS 已重放到临时目录并与批次 JSON/Markdown 逐字一致；MA5 validation manifest、三份 paper 和三份 lifecycle 均连续执行两次且 SHA-256 不变。旧 `task7-forward/` 与 `forward-append-2026-09-07/` 共 52 文件的递归 inventory digest 仍为 `f8118e6d81fc8529d239fad29834dcb40d2e1ddf2052f7844313568921b356f5`。
- 本次相关测试 `152 passed`，Task 7/Scoped Promotion 专项回归 `389 passed`，全量回归 `1138 passed`；Ruff、changed-file mypy、Pyright、`py_compile`、pre-commit、14 个批次 JSON 解析和 `git diff --check` 均通过。唯一警告为既有 FastAPI/Starlette `httpx` 弃用提示。
- 独立代码审查与独立证据链审查均为 `APPROVE`，没有未解决的 P0/P1/P2 问题。
- 完整命令、工件 SHA、限制和下一批追加规则记录在本批 `README.md`。这些结果只证明 09-10 数据与证据链可重放，不证明任何策略已有效或可用于真实交易。

## Task 8

- 实现状态：代码和测试已完成，待本次提交后关闭 Step 7。
- API：新增 v2 决策包、候选证据、数据证据、账户/T+1 和复盘 GET-only 投影；工件路径 root-confined，必须 `research_only=true` 且 `offline=true`，缺失/篡改/不完整工件 fail-closed。
- UI：React/Semi 页面只展示持久化 DTO，不重算或重排动作；明确展示 partial/blocked、风险覆盖、canonical action/object、T+1 数量和 high/flat/low-open 次日路径。
- 测试证据：dashboard API 定向测试 `30 passed`；前端需用 Node `22.18+` 运行 Rstest、typecheck、Biome、Rspack build 和双 viewport Playwright。
- 边界：Task 8 只证明本地只读投影和发布验收，不代表策略已通过 OOS/paper 晋级门槛，也不提供账户 mutation 或券商调用。
