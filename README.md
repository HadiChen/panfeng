# Panfeng

Panfeng 是一个本地 A 股 T+1 右侧交易研究与决策支持系统。

本项目不是为了做成全自动交易机器人。它的目标是把结构化市场数据、指标扫描、回测、盘中确认和复盘记录结合起来，让人工交易决策有更多依据、少一些漏检。

## 定位

- 量化辅助执行，不是自动执行。
- 充分考虑 A 股 T+1，包括跳空风险和次日处理。
- 以右侧交易为中心，尤其是趋势延续和回踩确认。
- 先做全市场扫描，再做个股分析。
- 数据来源要诚实：开源接口可以支持研究和决策辅助，但不是机构级行情源。

## 核心流程

```text
数据获取
  -> 本地缓存
  -> 指标计算
  -> 市场状态分类
  -> 策略信号扫描
  -> Backtrader 研究回测
  -> 盘中腾讯/东方财富确认
  -> T+1 行动计划
  -> 交易后/错过信号复盘
```

## 文档

- [项目背景与目标](docs/project-background-and-goals.md)
- [产品愿景与最大范围](docs/product-vision-and-maximum-scope.md)
- [技术架构](docs/technical-architecture.md)
- [数据源与接口](docs/data-sources-and-interfaces.md)
- [实现路线图](docs/implementation-roadmap.md)
- [Backtrader 研究回测](docs/backtesting.md)
- [V2 业务文档导航](docs/v2/README.md)
- [V2 业务决策总纲](docs/v2/business-decision-framework.md)
- [V2 宏观与板块研究参考](docs/v2/macro-research-foundation.md)
- [V2 远近斜率交易架构](docs/v2/slope-regime-classifier.md)
- [V2 指标冲突与背离风控](docs/v2/signal-conflict-and-divergence.md)
- [V2 持仓管理与跟踪框架](docs/v2/position-management-and-monitoring.md)
- [量化标准与边界](docs/quant-standards-and-limits.md)

## Python 环境

本机已安装 Anaconda，路径如下：

```bash
/Users/huadi/opt/anaconda3
```

请使用项目内的 `environment.yml` 创建独立环境，不要直接使用系统 Python：

```bash
conda env create -f environment.yml
conda activate panfeng
```

如果环境已存在，更新依赖时使用：

```bash
conda env update -f environment.yml --prune
```

在自动化场景中运行时，建议显式指定环境：

```bash
conda run -n panfeng python tools/signal_scan.py --input data/reports/signal-input.json
```

## 第一、二阶段与外部源闸门已实现

当前代码已覆盖项目脚手架和数据层：配置加载、标的代码转换、DuckDB 初始化、hithink 固定池抓取、AKShare 日线补充、原始响应缓存、盘中探针纳入和数据覆盖摘要。

外部源状态会写入 `source_status`，并在覆盖报告中展示。状态包括
`available`、`stale`、`unavailable`、`conflict` 和 `single_source`；除
`available` 外均不允许下游信号放行。`available` 观测还必须使用带时区
时间、拥有不晚于检查时间的近期成功记录、没有隐藏错误，并保持复权口径
一致；双源状态按唯一来源身份计数。盘中探针即使腾讯成功、东方财富失败，
也只会输出诊断结果，不会标记为可执行确认。

```bash
conda run -n panfeng python tools/init_db.py
conda run -n panfeng python tools/fetch_hithink.py --date 2026-08-24 --watchlist configs/watchlist.yaml
conda run -n panfeng python tools/fetch_akshare.py --start 2026-01-01 --end 2026-08-24 --watchlist configs/watchlist.yaml
conda run -n panfeng python tools/data_coverage.py
```

抓取命令遇到上游失败时会保留原始响应并以非零状态退出，不会用猜测值补齐；摘要位于 `data/reports/data-coverage.md` 和 `data/reports/data-coverage.json`。第 3 阶段基础指标与状态引擎已实现，测试覆盖缺口重置、预热期、边界、异常值和未来数据不回写。第 4 阶段现已提供非执行型信号扫描器，只接受预计算特征和 source gate，不包含订单接口。第 5 阶段回测报告版本 2 在所有运行模式下保留统一的研究用途根契约，并分别报告期末现金与期末组合权益。

非执行型扫描器输入必须显式提供数据源状态和来源观测；仅声明
`available`、缺失观测或缺失 gate 都默认 fail-closed。输入契约见
[`docs/signal-input-schema.md`](docs/signal-input-schema.md)：

```bash
conda run -n panfeng python tools/signal_scan.py \
  --input data/reports/signal-input.json \
  --output-json data/reports/signals.json \
  --output-markdown data/reports/signals.md
```

## 可复用的现有产物

盘中探针脚本已经存在于之前的工作区：

```text
/Users/huadi/Documents/Codex/2026-08-10/new-chat/tools/a_share_intraday_probe.py
```

请复制或以 vendor 方式纳入本项目，路径如下：

```text
tools/a_share_intraday_probe.py
```

它会校验腾讯和东方财富的盘中路径，并报告 15m/30m 不创新低以及 VWAP 确认状态。

## 第 5 阶段研究回测

项目现已提供研究专用的 Backtrader 回测入口，覆盖三个第 4 阶段规则、A 股 T+1、佣金与印花税、滑点、一字涨跌停拒单、100 股整数手、样本内/样本外分割、滚动样本外窗口和预先声明的敏感性对照。

```bash
conda run -n panfeng python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy ma5_pullback_right_side \
  --start 2025-08-25 \
  --end 2026-08-24 \
  --symbols 600183.SH \
  --output-json data/reports/backtest.json \
  --output-markdown data/reports/backtest.md
```

该入口只读取本地历史数据并模拟成交，不连接券商。数据资格、策略阈值、分割/滚动/敏感性命令和已知限制见 [Backtrader 研究回测](docs/backtesting.md)。

## 第 6 阶段离线日报与复盘 CLI

第 6 阶段的 `tools/daily_report.py` 和 `tools/review_signals.py` 已能基于本地
DuckDB、watchlist 和已落盘的 signal/probe 工件生成不可变历史报告。这里记录
的是当前可用合同与本地 smoke 命令；独立 spec、quality/security 和 completion
review 已于 2026-08-27 完成，Phase 6 已通过最终签收。

日报命令只读取本地 `data/panfeng.duckdb`、`configs/watchlist.yaml` 和显式传入
的 signal/probe JSON；不在 CLI 内抓行情、不调用网络，也不提交订单：

```bash
conda run -n panfeng python tools/daily_report.py \
  --db data/panfeng.duckdb \
  --watchlist configs/watchlist.yaml \
  --date 2026-08-24 \
  --session close \
  --generated-at 2026-08-27T03:00:00+00:00 \
  --report-id 2026-08-24-close-20260827T030000000000Z
```

复盘命令必须显式提供历史日报 JSON、交易日窗口和复盘日期。窗口以真实交易日
计数，而不是自然日；同样只读取本地库和本地工件：

```bash
conda run -n panfeng python tools/review_signals.py \
  --db data/panfeng.duckdb \
  --report-json data/reports/daily/2026-08-24/2026-08-24-close-20260827T030000000000Z/report.json \
  --review-date 2026-08-25 \
  --evaluation-horizon-trading-days 1
```

每日报告与复盘都写入不可变目录，重跑同一 ID 且内容一致时允许幂等重放，内容
不一致则直接报错：

```text
data/reports/daily/<trade-date>/<report-id>/
  snapshot.json
  report.json
  report.md
  reviews/
    <review-id>.json
    <review-id>.md
```

Phase 6 的机器可读合同包括：

- `report.json` 根对象固定包含 `schema_version=1`、`report_type=daily_decision_report`、
  `research_only=true`、`offline=true` 和 `decision_status`。
- `decision_status` 只允许 `ready`、`partial`、`blocked`。`ready` 不代表一定有
  买入动作；如果候选都只是 `watch_only`/`tomorrow_confirm`，仍会输出一条
  `action_type=no_action`。
- `final_actions` 始终限制在 1-3 条；没有可执行买入时，只输出且只输出一条
  非执行 `no_action`。`blocked`/`partial` 时它总结阻断原因，`ready` 时它表示
  当前没有合格动作。
- `review.json` 根对象固定包含 `schema_version=1`、`report_type=signal_review`、
  `research_only=true`、`review_date` 和
  `evaluation_horizon_trading_days`，结果只会落在 `confirmed`、`missed`、
  `not_missed`、`false_positive`、`pending`、`ambiguous`、
  `review_blocked`。
- `signal_scan` 和 `a_share_intraday_probe` 的 `schema_version=1` 工件是完整审计
  输入；严格匹配旧根对象的无版本工件会被识别为
  `compatibility=legacy_unversioned`。其中 legacy probe 或不完整 v1 probe
  只能作为 `diagnostic_only` 证据，不能冒充完整盘中确认。

日报/复盘渲染只消费已经持久化的本地 DTO：会展示 data source、`data_date`、
`checked_at`、`last_success_at` 和原因码，但不会为了把报告变成 `ready` 而伪造
行情日期。整个 Phase 6 仍然是 research-only 边界：它可以给出 T+1 观察与复盘，
但没有 broker、下单或自动交易路径。

## 第 7 阶段自动化入口

Heartbeat 现在只调用项目自有包装器，完整执行主数据刷新、两遍扫描、按需盘中探针和离线日报：

```bash
scripts/panfeng-heartbeat.sh --session intraday --refresh primary --format text
scripts/panfeng-heartbeat.sh --date 2026-08-24 --session close --refresh none --format json
```

`--refresh primary` 先运行 Hithink，再只用 AKShare 刷新 ETF，确保 Hithink 明确不支持 ETF 时仍有受控 fallback；`--refresh all` 才会用 AKShare 刷新股票和 ETF。`--refresh none` 是确定性的离线 smoke 模式。输出状态分为 `completed`、`degraded` 和 `failed`；上游失败会尽量继续生成诚实的 blocked/partial 日报，日报本身失败时 `final_actions=[]`。`report.json` 是结论事实源，`heartbeat.json` 和固定五段 `heartbeat.txt` 只复制其 `decision_status`、`data_integrity` 和 `final_actions`，不会重新排序、升级或解释候选。

signal-input builder、日报和复盘均不联网；网络只存在于已有的 hithink、AKShare 和双源盘中 probe CLI。该链路不连接券商、不创建订单、不执行自动交易，也不会把周末或节假日自动回滚为前一个交易日。

## 第 8 阶段本地只读仪表盘

仪表盘是本机单人只读界面。后端只监听 `127.0.0.1`，只提供 `GET` API；它不会刷新行情、运行 heartbeat、修改配置、连接券商或创建订单。日报动作来自不可变 `report.json`，复盘来自 review JSON，前端不会重新排序候选或改写 `executable`。

首次准备 Python 依赖（已有 `panfeng` 环境时可跳过创建）：

```bash
conda env create -f environment.yml
conda run -n panfeng python -m pip install -e '.[dashboard]'
```

安装并构建 React 前端：

```bash
export PATH="/Users/huadi/.nvm/versions/node/v22.18.0/bin:$PATH"
cd web
pnpm install --frozen-lockfile
pnpm run api:types
pnpm run typecheck
pnpm run lint
pnpm run test
pnpm run build
cd ..
```

Rspack/Rstest 需要 Node.js `20.19+` 或 `22.12+`；上面的路径是本机示例，其他环境请使用满足该版本要求的 Node.js。

生产态由 FastAPI 同源托管构建产物：

```bash
scripts/panfeng-dashboard.sh
# 浏览器打开 http://127.0.0.1:8765
```

开发态可以分别启动后端和 Rspack Dev Server；前端的 `/api` 请求只代理到本机后端：

```bash
scripts/panfeng-dashboard.sh --port 8765
cd web && pnpm run dev
# 浏览器打开 http://127.0.0.1:5173
```

也可以从项目根目录一键启动开发态前后端。脚本会等待 FastAPI 健康检查通过后再启动 Rspack，并在任一进程退出时清理另一端：

```bash
scripts/panfeng-dev.sh
# 浏览器打开 http://127.0.0.1:5173
```

需要临时更换端口时，可使用 `--api-port`、`--web-port`，或设置 `PANFENG_API_PORT`、`PANFENG_WEB_PORT`；两端仍只绑定 `127.0.0.1`。

如果尚未执行 `pnpm run build`，API 仍可用，但 UI 路由会返回受控的 `ui_not_built`（503），而不会返回伪造页面。主要只读接口为 `/api/v1/health`、`/api/v1/meta`、`/api/v1/reports`、`/api/v1/reports/latest`、`/api/v1/reports/{report_id}`、`/api/v1/reports/{report_id}/reviews`、`/api/v1/reports/{report_id}/data-quality` 和 `/api/v1/reviews/{review_id}`。

前端验证命令：

```bash
cd web
pnpm run api:types:check
pnpm run test:e2e
```
