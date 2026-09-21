# 技术架构

> **状态标注（2026-09-21）**：本文是项目早期的架构**意图**文档，写于 v1 时代。
> 其中"第 6 阶段日报/复盘"、`tools/daily_report.py` 作为生产路径、
> `data/reports/daily/` 产出布局、以及"自动化集成"的五步流程**均已失效** ——
> v1 日报于 **2026-09-18 停产**，`final_scan` 已删除，生产决策链切到 v2，产物
> 落在 `data/reports/v2/<run-id>/report.json`（`schema_version=2`）。
> **现行行为以 [README.md](../README.md) 为准**；本文其余内容只作为分层与模块
> 划分的历史参考，文中的命令与路径不要照抄。

## 系统形态

Panfeng 应实现为一个本地 Python 项目，并优先提供命令行工具。等数据层和信号层稳定后，再考虑增加界面（UI）。

推荐的仓库结构如下：

```text
panfeng/
  README.md
  docs/
  configs/
    watchlist.yaml
    strategies.yaml
    risk.yaml
    data_sources.yaml
  data/
    raw/
    processed/
    reports/
    panfeng.duckdb
  tools/
    fetch_hithink.py
    fetch_akshare.py
    a_share_intraday_probe.py
    signal_scan.py
    backtest.py
    daily_report.py
    review_signals.py
  panfeng/
    data/
    indicators/
    strategies/
    backtesting/
    regime/
    risk/
    reports/
  tests/
```

## 分层

### 1. 数据层

职责：

- 从 `hithink-finance` 获取市场数据。
- 从 AKShare 获取补充数据。
- 从腾讯和东方财富获取盘中分钟路径。
- 统一标的格式：`002185.SZ`、`600519.SH`、ETF 代码、`.TI` 板块指数。
- 保存原始响应和标准化后的 K 线数据。

推荐存储：

- DuckDB：用于可查询的本地表。
- Parquet：用于体量较大的历史面板。
- JSON：用于原始响应包和日常报告。

### 2. 指标层

职责：

- MA5/10/20/60。
- RSI6/14。
- MACD。
- 成交量比。
- 与均线的距离。
- N 日高低点位置。
- 相对板块强弱。
- 来自探针工具的盘中 VWAP 确认。

这一层必须确定性输出，并使用固定样本做单元测试。

### 3. 状态层

职责：

- 对大盘状态进行分类。
- 对板块阶段进行分类。
- 识别活跃板块与退潮板块。

初始分类：

- `trend`
- `range`
- `weak`

板块阶段：

- `pre_launch`
- `right_side_confirmed`
- `acceleration_climax`
- `retreat`

### 4. 信号层

职责：

- 扫描自选池和板块候选池。
- 将指标和状态事实转化为信号候选。
- 把“观察”与“可执行机会”区分开。

信号类型：

- `today_actionable`
- `tomorrow_confirm`
- `watch_only`
- `reject`

每个信号都必须包含：

- 入场区间
- 禁追位
- 压力位
- 失效位
- T+1 计划
- 使用了哪些证据字段

### 5. 回测层

职责：

- 使用 Backtrader 做策略模拟。
- 加入 A 股特有约束。
- 评估信号规则是否存在优势。

A 股必须考虑的约束：

- T+1：买入当天不能卖出。
- 涨停：不能假设封死板能够成交。
- 跌停：不能假设任何时候都能顺利卖出。
- 费用和印花税。
- 滑点与跳空风险。
- 禁止未来函数。
- 如果数据支持，应过滤 ST、新股和停牌标的。

### 6. 报告层

职责：

- 生成 `preopen` / `intraday` / `close` 三种 session 的离线每日决策报告。
- 基于历史日报与后续真实交易日数据生成 signal review。
- 生成回测摘要。
- 追踪误报和错过的机会。

报告输出应同时包含 Markdown 和机器可读 JSON。

报告层只消费本地 DuckDB、watchlist YAML 和已落盘的 signal/probe JSON。它不在
CLI 内抓行情，也不连接券商。不可变工件目录是事实源，DuckDB 只保留窄索引：

```text
data/reports/daily/<trade-date>/<report-id>/
  snapshot.json
  report.json
  report.md
  reviews/
    <review-id>.json
    <review-id>.md
```

索引表只记录定位与摘要：

- `report_runs`: `report_id`、`trade_date`、`session`、`generated_at`、
  `decision_status` 和 bundle 路径。
- `signals`: 某日报历史上固化过的候选 code/classification/executable 摘要。
- `daily_reviews`: `review_id`、`report_id`、`review_date`、交易日窗口和计数摘要。

重跑同一 `report_id` 或 `review_id` 时，只允许字节级相同内容的幂等重放；同 ID
下内容不一致必须直接失败，避免历史报告被覆盖。

## 命令行工具

初始 CLI 命令：

```bash
conda run -n panfeng python tools/fetch_hithink.py --date 2026-08-24
scripts/panfeng-heartbeat.sh --date 2026-08-24 --session close --refresh none --format json
conda run -n panfeng python tools/a_share_intraday_probe.py 002185 --date 20260824 --pretty
conda run -n panfeng python tools/backtest.py --strategy ma5_pullback --start 2023-01-01 --end 2026-08-24
conda run -n panfeng python tools/daily_report.py --db data/panfeng.duckdb --watchlist configs/watchlist.yaml --date 2026-08-24 --session close --report-id 2026-08-24-close-20260827T030000000000Z
conda run -n panfeng python tools/review_signals.py --db data/panfeng.duckdb --report-json data/reports/daily/2026-08-24/2026-08-24-close-20260827T030000000000Z/report.json --review-date 2026-08-25 --evaluation-horizon-trading-days 1
```

## 自动化集成

现有的 heartbeat 自动化应当只调用项目包装器，而不是临时散点式地去抓数据：

```text
1. 刷新 hithink 快照和历史数据。
2. 运行信号扫描。
3. 对接近触发的候选运行盘中探针。
4. 生成报告。
5. 从不可变 `report.json` 原样投影 1-3 条动作。
```

正式入口为 `scripts/panfeng-heartbeat.sh --session intraday --refresh primary --format text`。包装器本身不含市场逻辑；Python orchestrator 只使用固定脚本和 argv 数组，禁止 `shell=True`。prompt 不得重新抓行情、重新筛选候选或改写日报动作。

在信号扫描和盘中探针都没有给出结果之前，助手不应该直接凭空编造一个候选。

## 本地只读仪表盘

Phase 8 的正式规格和实施计划位于：

- `docs/superpowers/specs/2026-08-28-phase8-local-dashboard-design.md`
- `docs/superpowers/plans/2026-08-29-phase8-local-dashboard.md`

首期仅供本机单人使用。FastAPI 默认且只允许监听 `127.0.0.1`；前端使用 React + TypeScript 7 + Rspack，测试使用 Rstest，代码检查和格式化使用 Biome，包管理使用 pnpm，通用 UI 统一使用 Semi Design。FastAPI 通过独立的 DuckDB read-only 连接查询窄索引，再从路径受限的不可变 `report.json` / review JSON 读取事实；不得复用会执行 schema 初始化或迁移的 `DuckDBStore`。

首期只有 GET API 和只读页面，不刷新行情、不运行 heartbeat、不修改配置、不连接券商。`report.json` 仍是最终动作唯一事实源，review JSON 是复盘事实源，UI 不重新计算、排序或升级 `executable`。heartbeat 运行状态、当前可变 `source_status` 监控和需要连续时间序列的 ECharts 图表延后到单独规格。

运行时由 `scripts/panfeng-dashboard.sh` 调用 `tools.dashboard`，默认绑定 `127.0.0.1:8765`，并拒绝其他 host。生产态 FastAPI 同源托管 `web/dist`，对无扩展名路径提供 SPA fallback；缺少构建产物、未知 API、缺失静态资源和路径穿越分别返回受控 JSON 错误。开发态由 Rspack Dev Server 监听 `127.0.0.1:5173` 并仅代理 `/api` 到后端。

前端依赖通过 `web/pnpm-lock.yaml` 锁定，使用 React、TypeScript 7+、Rspack、Rstest、Biome、Semi Design、TanStack Query 和 React Router。OpenAPI 文档保存在 `web/openapi.json`，`pnpm run api:types` 生成 `web/src/api/schema.d.ts`，`api:types:check` 防止声明漂移。后端与前端均使用临时 fixture 做自动化验证，不读取或修改当前工作区数据库。
