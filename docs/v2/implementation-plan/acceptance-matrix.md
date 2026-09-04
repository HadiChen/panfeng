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

- 验收日期：2026-09-04，时区 `Asia/Shanghai`。
- 实现提交：`08a6cbc`；本次补齐 OOS/paper 不可变工件和 promotion fail-closed 边界。
- 规定回归：`python -m pytest -q tests/test_validation_universe.py tests/test_validation_evaluation.py tests/test_paper_tracking.py tests/test_strategy_lifecycle.py tests/test_backtest_*.py tests/test_review_signals.py`，结果 `214 passed`。
- 静态检查：Task 7 的 11 个生产/测试文件通过 Ruff 与 mypy；`git diff --check` 通过。
- OOS 和 paper CLI 从输入原始字节计算 `input_manifest_hash`，相同输入可幂等重跑，不同内容不能覆盖既有输出，同时生成 JSON 和 Markdown。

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

- 验收时数据库 SHA-256：`f715cde0d82ebf16da320f34b85e1f20f640df488da6dc2c51660c43306ae182`；数据范围 `2022-01-04` 至 `2026-09-04`。
- 最新 Hithink raw SHA-256：`000426.SZ` 为 `4d1754238f8a94354d7c85c9bd277cb799df75ce08517dd8867264b43f8b05c9`；`600584.SH` 为 `621d7e9f6ff168a6e1223f319096575fc2e9f7d8893a0059a882379ce0f06d77`；`600183.SH` 为 `fa9c7b5f9a83e324d8c839a4578578ba9286f6744bf8d5fe5c78be4686474d00`；`601899.SH` 为 `c47cb911f4f4b48486ca884d217d7f73da190d6c3bd5df5e8165e757b5d8af74`；`000001.SH` 为 `e97e64ccd8d3b4aa9333ba2fb5918ac42816c6400d97207b454fcbd3de5ce9d3`。
- 资产类型：四个交易标的是 `stock`；`000001.SH` 是不可交易的 `index`；ETF 和板块指数未混入交易集合。

### Paper 和生命周期结论

- 冻结输入：`docs/v2/implementation-plan/evidence/task7-paper-manifest.json`。
- manifest SHA-256：`08e9b00fef41ff34e351bfe160dcfca28ca43aadb2c377cf039043c7d3c4fe93`。
- 使用 `python tools/paper_track.py --input docs/v2/implementation-plan/evidence/task7-paper-manifest.json --output <temp>/paper --refresh none` 连续运行两次；两次均成功且输出保持不变。冻结输出 SHA-256：`report.json`=`7bff1963d62e6d51868653233897c2cd65ff6fc8b769750d22d4c879da805ea0`，`report.md`=`7539afa8543c6ef74818af18958fe259d55e53328c2db7b17a7309670d156636`。
- 截至验收时真实 forward paper orders 为 0；该事实必须保留，不能用历史回测交易冒充 paper 样本。
- 生命周期门槛要求至少 50 笔 backtest、20 笔 OOS、10 笔 paper 和 2 个盈利样本。当前证据不足，策略状态正确保持 `candidate`，reason codes 包含 backtest/OOS/paper evidence 缺口。
- 实际调用：`score_lifecycle(trades=7, oos_trades=3, paper_trades=0, profitable_samples=1, max_drawdown=-0.058795)` 返回 `candidate`，reason codes 为 `backtest_evidence,oos_evidence,paper_evidence,profitable_samples`；没有策略被错误提升为 `active`。
- 日线撮合不能证明盘中顺序、排队成交和真实冲击成本；ST、停牌及逐日真实涨跌停元数据仍不完整。

结论：Task 7 的验证、OOS、paper 和 lifecycle 闭环已完成并正确 fail-closed；当前没有策略获得 `active` 晋级。后续新增真实 paper 样本只更新证据和生命周期状态，不回写本次冻结验收工件。

## Task 8

- 实现状态：代码和测试已完成，待本次提交后关闭 Step 7。
- API：新增 v2 决策包、候选证据、数据证据、账户/T+1 和复盘 GET-only 投影；工件路径 root-confined，必须 `research_only=true` 且 `offline=true`，缺失/篡改/不完整工件 fail-closed。
- UI：React/Semi 页面只展示持久化 DTO，不重算或重排动作；明确展示 partial/blocked、风险覆盖、canonical action/object、T+1 数量和 high/flat/low-open 次日路径。
- 测试证据：dashboard API 定向测试 `30 passed`；前端需用 Node `22.18+` 运行 Rstest、typecheck、Biome、Rspack build 和双 viewport Playwright。
- 边界：Task 8 只证明本地只读投影和发布验收，不代表策略已通过 OOS/paper 晋级门槛，也不提供账户 mutation 或券商调用。
