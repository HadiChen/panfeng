# 实现路线图

## 第 0 阶段：当前基线

在这个文件夹之外，已经可用的内容包括：

- 已安装并验证过的 `hithink-finance` CLI。
- 已创建的本地盘中探针脚本：
  `/Users/huadi/Documents/Codex/2026-08-10/new-chat/tools/a_share_intraday_probe.py`
- 已更新的 heartbeat 自动化，要求 hithink 加盘中确认。

退出标准：

- 这套文档已经足够让新的实现线程直接开始。

## 第 1 阶段：项目脚手架和环境

交付物：

- 创建 conda 环境 `panfeng`。
- 添加 `pyproject.toml` 或 `requirements.txt`。
- 创建项目目录结构。
- 复制或以 vendor 方式纳入 `a_share_intraday_probe.py`。
- 添加 `configs/watchlist.yaml`。
- 添加基础日志和配置加载。

推荐依赖：

```bash
conda create -n panfeng python=3.11 -y
conda activate panfeng
pip install akshare pandas numpy duckdb pyarrow pyyaml backtrader matplotlib rich typer pytest
```

验收标准：

- `conda run -n panfeng python -c "import akshare, pandas, duckdb, backtrader"` 成功。
- `tools/a_share_intraday_probe.py 002837 --date 20260824 --pretty` 能成功运行，或者至少能诚实返回源失败。
- 配置文件无需改代码即可加载。

## 第 2 阶段：数据层

交付物：

- `fetch_hithink.py`
- `fetch_akshare.py`
- `storage.py`
- DuckDB schema 迁移或初始化脚本。
- `data/raw/` 下的原始响应缓存。

最小数据覆盖：

- 四大指数：`000001.SH`、`399001.SZ`、`399006.SZ`、`000688.SH`
- 固定 ETF：`159652.SZ`、`159516.SZ`
- 固定股票：`000603.SZ`、`000426.SZ`、`601899.SH`、`002185.SZ`、`600584.SH`、`002156.SZ`、`600183.SH`
- 板块指数：黄金、小金属、半导体、通信设备、液冷、算力、铜缆、储能/固态电池
- 涨停池

验收标准：

- 一条命令可以刷新某个日期的固定池数据。
- 可以从 DuckDB 查询日线数据。
- 原始数据和标准化输出都要保留。

## 第 3 阶段：指标与状态引擎

当前状态：基础实现已完成。外部数据源闸门先于指标实现，并要求缺失、过期、单源或冲突数据 fail-closed；指标和状态模块已通过固定夹具与边界测试，尚未进入信号扫描。

交付物：

- `indicators/ma.py`
- `indicators/rsi.py`
- `indicators/volume.py`
- `regime/market_regime.py`
- `regime/sector_stage.py`

初始指标：

- MA5/10/20/60。
- RSI6/14。
- 成交量比：今日 vs 5 日均量、5 日 vs 前 5 日。
- 与 MA5 和 MA20 的距离。
- 20 日高低点位置。
- 板块相对强弱。

初始状态规则：

- 大盘趋势/区间/弱势分类。
- 板块预启动/右侧确认/加速高潮/退潮分类。

验收标准：

- 在固定日期上，状态输出必须是确定性的。
- 单元测试要覆盖 MA、RSI 和成交量计算。
- 缺失指标字段时不能生成信号。

## 第 4 阶段：信号扫描器

当前状态：非执行型核心扫描已实现。扫描器只消费预计算特征和 source gate；缺失盘中确认时降级为 `tomorrow_confirm`，不会输出 `today_actionable`。

交付物：

- `tools/signal_scan.py`
- `strategies/rules.py`
- `risk/levels.py`
- JSON 和 Markdown 格式的信号输出。

初始信号模型：

- 震荡市 MA5 回踩确认。
- 主线预启动。
- 趋势突破或突破后回踩。
- 加速高潮禁追过滤。
- 科技持仓修复观察。

信号输出字段：

```text
code
name
signal_stage
action_strength
classification
entry_band
no_chase
pressure
invalidation
t1_plan
market_regime
sector_stage
indicators
source_status
```

验收标准：

- 候选不超过 5 只。
- 可执行候选不超过 2 只。
- 如果缺少盘中确认，就必须阻止 `today_actionable`。
- 明确把已错过或过度延伸的名字标成 `watch_only` 或 `reject`。

## 第 5 阶段：Backtrader 研究回测

当前状态：核心实现与深度回归测试已完成。回测只读取固定来源/复权的股票日线，使用只读上证指数基准，并按真实交易日处理预热、样本外和滚动窗口；不包含实盘下单路径。完整命令和限制见 [`backtesting.md`](backtesting.md)。

交付物：

- `tools/backtest.py`
- `backtesting/feeds.py`
- `backtesting/brokers.py`
- `backtesting/analyzers.py`
- 2-3 个真实规则对应的策略模块。

A 股约束：

- T+1 卖出限制。
- 佣金和印花税。
- 滑点。
- 涨停和跌停的成交假设。
- 不能使用同日信号前视。
- 可配置的板块过滤条件。

初始策略：

- `ma5_pullback_right_side`
- `sector_prelaunch_starter`
- `trend_breakout_pullback`

验收标准：

- 回测报告必须包含胜率、单笔平均盈亏、最大回撤、连续亏损次数、平均持有天数和年度拆分。
- 策略可以在固定池和固定时间范围内运行。
- 报告要明确说明数据来源限制和成交假设。

## 第 6 阶段：每日决策报告

当前状态：核心实现、真实离线 smoke、目标测试、全量 `pytest`、`compileall`
和 `pyflakes` 已在 2026-08-27 本地验证通过；最终独立 spec、
quality/security 和 completion review 已完成，Phase 6 已通过签收。

> **已停产归档（2026-09-21 标注）**：下面这一组 v1 日报与复盘已于
> **2026-09-18 停产**。`tools/daily_report.py` 不再是生产路径，
> `data/reports/daily/` 也零新增，两者保留只为读取历史工件。现行决策产物见
> [README.md](../README.md) 的"自动化入口（现行生产链）"，产物为
> `data/reports/v2/<run-id>/report.json`（`schema_version=2`）。

交付物：

- `tools/daily_report.py`
- `tools/review_signals.py`
- `data/reports/daily/<trade-date>/<report-id>/snapshot.json`
- `data/reports/daily/<trade-date>/<report-id>/report.json`
- `data/reports/daily/<trade-date>/<report-id>/report.md`
- `data/reports/daily/<trade-date>/<report-id>/reviews/<review-id>.json`
- `data/reports/daily/<trade-date>/<report-id>/reviews/<review-id>.md`
- DuckDB 里的 `report_runs`、`signals`、`daily_reviews` 轻索引。

精确 CLI 形态：

```bash
conda run -n panfeng python tools/daily_report.py \
  --db data/panfeng.duckdb \
  --watchlist configs/watchlist.yaml \
  --date 2026-08-24 \
  --session close \
  --generated-at 2026-08-27T03:00:00+00:00 \
  --report-id 2026-08-24-close-20260827T030000000000Z

conda run -n panfeng python tools/review_signals.py \
  --db data/panfeng.duckdb \
  --report-json data/reports/daily/2026-08-24/2026-08-24-close-20260827T030000000000Z/report.json \
  --review-date 2026-08-25 \
  --evaluation-horizon-trading-days 1
```

报告章节：

- 数据完整性。
- 市场状态。
- 主线与退潮板块。
- 机会池。
- 固定跟踪列表。
- 最终 1-3 条动作。
- 错过的信号和误报。

状态与兼容性：

- `decision_status` 只允许 `ready`、`partial`、`blocked`。
- `ready` 不要求存在 `today_actionable`；如果只有观察类候选，也会输出一条
  `no_action`。
- 没有可执行动作时，`final_actions` 必须且只能有一条 `action_type=no_action`，
  `executable=false`。
- 日报和复盘都是 research-only/offline 产物，只读取本地数据库、watchlist 和
  已落盘工件。
- `signal_scan` / `a_share_intraday_probe` 的 `schema_version=1` 工件为完整审计
  输入；严格匹配旧结构的无版本工件只按 `legacy_unversioned` 兼容处理。
- 复盘窗口用真实交易日计数；结果只允许 `confirmed`、`missed`、`not_missed`、
  `false_positive`、`pending`、`ambiguous`、`review_blocked`。

验收标准：

- 只要历史数据已经刷新完毕，就可以在没有网络的情况下生成报告。
- 报告必须引用准确的数据来源和时间戳。
- 错失机会要用原因码记录下来。
- 报告目录和轻索引必须是幂等且不可变的；同一 ID 内容冲突时直接失败。

## 第 7 阶段：自动化集成

交付物：

- 供 heartbeat 使用的 shell 包装器。
- 稳定的 Codex 输出格式。
- 缺数据或数据过旧时的失败提示。

heartbeat 流程：

```text
刷新数据
运行信号扫描
对接近触发的候选运行盘中探针
生成报告
返回 1-3 条简洁动作
```

已交付的项目入口是 `scripts/panfeng-heartbeat.sh`。它使用固定 argv 和 `shell=False` 调用刷新、signal-input builder、两遍 scan、按需 probe 与 Phase 6 日报；`report.json` 保持唯一动作事实源。状态合同为 `completed/degraded/failed`，日报失败时必须清空 `final_actions`。

离线验证入口：

```bash
scripts/panfeng-heartbeat.sh --date 2026-08-24 --session close --refresh none --format json
```

验收标准：

- 正常运行时，不要在 prompt 里临时抓行情。
- 自动化只调用项目命令并总结结果。
- 如果某一步失败，报告必须说清楚失败发生在哪一层，不能编造结果。

## 第 8 阶段：本地只读仪表盘

技术方向已于 2026-08-28 批准，Phase 8 实施已完成并通过后端、前端和浏览器验证。正式规格和计划分别位于：

- `docs/superpowers/specs/2026-08-28-phase8-local-dashboard-design.md`
- `docs/superpowers/plans/2026-08-29-phase8-local-dashboard.md`

固定技术栈和边界：

- 仅供本机单人使用，服务默认且只允许监听 `127.0.0.1`。
- 后端使用 FastAPI，通过独立的 DuckDB read-only 连接查询窄索引。
- 前端使用 React + TypeScript 7 + Rspack，测试使用 Rstest，代码检查使用 Biome，包管理使用 pnpm；UI 基础统一使用 Semi Design。
- `report.json` 和 review JSON 继续是事实源；前端不重新计算、排序或升级动作。
- 首期只有 GET API，不刷新行情、不运行 heartbeat、不修改配置、不连接券商。
- 数据质量页只展示选中日报冻结的 source gate，不混入当前可变的 `source_status`。
- heartbeat 运行监控和 ECharts 时间序列图表明确延后，待独立合同和 DTO。

实施已按上述顺序完成：只读数据库和工件路径安全、API 合同、React/Semi 页面、生产构建产物托管、桌面/移动端浏览器验证与全量回归均已落地。heartbeat 监控和 ECharts 连续时间序列仍按边界延后。

Phase 8 当前证据：后端全量 `pytest` 为 703 passed；前端冻结锁文件安装、API 类型漂移检查、TypeScript、Biome、Rstest 45 tests、Rspack build 和 Playwright 桌面/移动端 10 tests 均通过。Rspack 仍报告 bundle 体积建议，属于后续性能优化项，不影响构建正确性。
