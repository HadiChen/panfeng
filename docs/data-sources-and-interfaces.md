# 数据源与接口

## 源策略

可以使用多个数据源，但每个数据源都要有清晰角色。

- `hithink-finance` 是主行情和结构化市场数据源。
- AKShare 是补充研究和批量数据接口。
- ETF 日线默认先走 Hithink `fund`；当 Hithink 明确返回该基金不支持行情（例如 `FUYAO_3004`）时，AKShare 可作为受控 fallback。fallback 必须保留来源、实际 adjustment 和目标交易日校验，不能伪造 Hithink 成功。
- 腾讯和东方财富的盘中接口只是路径探针。
- 任何数据源都不能被视为绝对正确。

当不同来源发生冲突时：

- 保留原始值。
- 将该字段标记为冲突。
- 不要基于冲突字段输出可执行信号。

## hithink-finance

职责：

- 主日线市场数据。
- A 股股票快照和日线历史。
- ETF/LOF 快照和 ETF 历史。
- 指数/板块目录、成分、快照、历史。
- 涨停、跌停、炸板、热门股、异动、龙虎榜数据。
- 财务数据和估值数据。

已知命令路由：

```bash
hithink-finance market snapshot --thscodes 002185.SZ,601899.SH --format json
hithink-finance market history --thscode 002185.SZ --start-ms <ms> --end-ms <ms> --format json

hithink-finance fund snapshot --thscode 159652.SZ --format json
hithink-finance fund history --thscode 159652.SZ --start-ms <ms> --end-ms <ms> --format json

hithink-finance index catalog --tag cn_concept --format json
hithink-finance index snapshot --thscodes 000001.SH,399001.SZ,399006.SZ,000688.SH --format json
hithink-finance index history --thscode 885530.TI --start-ms <ms> --end-ms <ms> --format json

hithink-finance special limit-up-pool --date-ms <ms> --page 1 --size 100 --format json
```

重要规则：

- `159652.SZ` 和 `159516.SZ` 这类 ETF 必须使用 `fund`，不能用 `market`。
- 固定池刷新使用 raw-cache 目录中的进程共享请求槽；同一项目的并发
  `HithinkClient` 也遵守配置的最小请求间隔。对 429/rate-limit 和 timeout
  执行有上限的指数退避，其他错误不重试、不吞掉。
- `index history` 的成功原始响应可按完整 request key 和 TTL 复用；失败响应、
  过期响应、不同日期窗口或不同标的不能命中缓存。股票与 ETF 历史不使用该缓存。
- Hithink 明确返回 ETF 不支持行情时，失败仍写入 raw ingestion 和
  `source_status`，但不应单独导致 Hithink 刷新进程失败。`refresh primary`
  随后只用 AKShare 补充 ETF，`refresh all` 则补充股票和 ETF；signal-input
  只有在目标日和 adjustment 证据一致时才选择该 fallback。
- raw response 每次写入使用独立的最终文件和临时文件；同 request key 的并发
  重试不会互相覆盖，也不会因共享 `.tmp` 路径丢失审计证据。

## AKShare

职责：

- 批量历史数据。
- 研究数据采集。
- 指标输入数据。
- 在 ETF Hithink `fund` 路径明确不可用时，提供带 provenance 的日线 fallback。
- 在有需要时补充分钟线数据。

建议使用方式：

```python
import akshare as ak

df = ak.stock_zh_a_hist(
    symbol="002185",
    period="daily",
    start_date="20240101",
    end_date="20260824",
    adjust="qfq",
)

min_df = ak.stock_zh_a_hist_min_em(
    symbol="002185",
    start_date="2026-08-24 09:30:00",
    end_date="2026-08-24 15:00:00",
    period="1",
    adjust="",
)
```

局限性：

- AKShare 封装的是公开数据源，上游变化可能导致行为失效。
- 分钟数据可能有区间限制。
- 如果可能，应当缓存，并尽量与 hithink 或盘中探针交叉校验。

## 腾讯盘中接口

职责：

- 当日分钟路径。
- 15m/30m 不创新低确认。
- VWAP 和低点修复。

接口模式：

```text
https://web.ifzq.gtimg.cn/appstock/app/minute/query?code=sz002837
```

适用场景：

- 候选是否还在创新日内低点？
- 候选是否已经离开日内低点？
- 候选是否重新站回窗口 VWAP？

局限性：

- 公开接口。
- 可能返回收盘后重复行。
- 某些字段以手数而不是股数显示。
- 不要把它当作日线或板块结论的主数据源。

## 东方财富盘中接口

职责：

- 交叉校验腾讯盘中路径。
- 获取分钟 OHLCV 和均价路径。

推荐接口模式：

```text
https://push2.eastmoney.com/api/qt/stock/trends2/get?secid=0.002837&fields1=f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11,f12,f13&fields2=f51,f52,f53,f54,f55,f56,f57,f58&iscr=0&iscca=0&ndays=1
```

回退的历史分钟接口：

```text
https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=0.002837&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61&klt=1&fqt=1&beg=20260824&end=20260824&lmt=300
```

局限性：

- 公开接口可能返回空结果，或者受到频率限制。
- 需要低频请求并做好缓存。
- 如果腾讯和东方财富出现明显分歧，必须禁止基于冲突字段给出可执行信号。

## 本地存储

建议的数据表：

```text
symbols
daily_bars
minute_bars
index_daily_bars
fund_daily_bars
sector_snapshots
limit_up_pool
signals
backtest_runs
daily_reviews
```

建议的关键字段：

```text
source
thscode
trade_date
timestamp
open
high
low
close
volume
turnover
adjust
ingested_at
raw_path
```

## Phase 8 仪表盘接口

仪表盘不新增行情源，也不把当前可变的 `source_status` 当作历史结论。FastAPI 通过独立 DuckDB read-only 连接读取报告/复盘索引，再从路径受限的不可变工件目录加载事实：

```text
GET /api/v1/health
GET /api/v1/meta
GET /api/v1/reports
GET /api/v1/reports/latest
GET /api/v1/reports/{report_id}
GET /api/v1/reports/{report_id}/reviews
GET /api/v1/reports/{report_id}/data-quality
GET /api/v1/reviews/{review_id}
```

`report.json` 的 `final_actions`、`data_integrity.source_gates`、候选和 T+1 字段原样投影；review JSON 的结果和窗口字段原样投影。路径身份、schema 版本和索引摘要不一致时请求失败，不使用猜测值补齐。响应错误只包含稳定错误码、受控消息和 request id，不泄露绝对路径、provider URL、凭据、raw response 或 traceback。首期接口没有 POST/PUT/PATCH/DELETE 路由，也不会写入数据库或工件。

## 数据完整性规则

- 每一份报告都必须展示数据日期/时间和来源。
- `checked_at` 只表示检查发生的时间，不能替代行情实际 `data_date`；两者都要保留。
- 信号行的 `trade_date` 必须与日线和盘中观测的 `data_date` 一致。
- source status 时间戳必须显式携带时区；不得把无时区时间猜成 UTC。
- `available` 必须有不晚于 `checked_at` 且不超过一天的 `last_success_at`，不能同时携带错误。
- 双源确认按规范化后的唯一来源身份计数，同一来源重复返回不能冒充双源。
- 保留原始响应包，便于排查。
- 不要用猜测值去补缺失字段。
- 不要把前复权和不复权价格混在同一个信号里。
- 使用日线收盘价之前，至少要用一个主数据源复核。
- 盘中确认应优先使用腾讯 + 东方财富的双源状态。

## Phase 6 报告工件与兼容性

> **已停产归档（2026-09-21 标注）**：本节描述的 `data/reports/daily/` 工件，
> 以及下一节 heartbeat 合同里的 `automation_type=heartbeat_daily_report`，
> 均随 v1 日报于 **2026-09-18 停产**而失效 —— 该目录零新增，保留只为读取历史
> 工件。现行决策产物为 `data/reports/v2/<run-id>/report.json`（`schema_version=2`），
> 见 [README.md](../README.md) 的"自动化入口（现行生产链）"。

日报与复盘 CLI 的输入边界是本地数据库、watchlist YAML 和已经落盘的
signal/probe JSON。它们不会在执行时再抓网络数据，也不会连接 broker、
下单接口或自动交易通道。

## Phase 7 heartbeat 合同

`data/reports/automation/<trade-date>/<run-id>/heartbeat.json` 固定包含 `schema_version=1`、`automation_type=heartbeat_daily_report`、`research_only=true`、运行/决策状态、分层步骤、相对工件路径、数据完整性、日报动作和有界错误。`heartbeat.txt` 仅由该 JSON 渲染固定五段：运行状态、失败层、数据完整性、最终动作、工件。

- `completed`：请求的层全部成功且日报存在。
- `degraded`：上游有失败，但离线日报仍成功并诚实展示 blocked/partial 状态。
- `failed`：日报无法生成，`decision_status=unavailable` 且 `final_actions=[]`。

Builder、日报和复盘不联网；hithink、AKShare、Tencent/Eastmoney probe 保持独立网络边界。Heartbeat 不导入 broker/order 模块，不执行交易，也不允许 prompt 侧补抓或重新解释候选。

不可变目录布局固定如下：

```text
data/reports/daily/<trade-date>/<report-id>/
  snapshot.json
  report.json
  report.md
  reviews/
    <review-id>.json
    <review-id>.md
```

其中：

- `snapshot.json` 是日报输入快照，保留数据库、watchlist、signal/probe 描述符、
  data integrity、market state、sector rotation、opportunity pool、
  fixed watchlist 和最近 review 摘要。
- `report.json` / `report.md` 是同一 daily DTO 的双格式输出；`review` 章节只嵌入
 最近适用复盘的摘要，完整复盘事实源仍是 review JSON。
- `review.json` / `review.md` 是同一 review DTO 的双格式输出，评估窗口必须由
 真实交易日历驱动。

兼容性规则：

- `signal_scan` 和 `a_share_intraday_probe` 的 `schema_version=1` 工件是完整
  审计输入。
- 严格匹配旧根对象结构、但没有 `schema_version` 的 signal/probe 工件会被识别为
  `compatibility=legacy_unversioned`。
- legacy signal 可以作为历史候选输入；legacy probe 或缺少完整 quote/extrema
  证据的 v1 probe 只能算 `diagnostic_only`，不能冒充完整盘中确认。
- 未知显式版本、交易日不匹配、JSON 非 UTF-8、路径逃逸或结构不完整都必须直接
  fail-closed。

日报合同：

- `report.json` 根对象固定包含 `schema_version=1`、
  `report_type=daily_decision_report`、`research_only=true`、`offline=true`。
- `decision_status` 只允许 `ready`、`partial`、`blocked`。
- `final_actions` 必须限制在 1-3 条；若没有可执行买入，则只允许一条
  `action_type=no_action` 且 `executable=false`。
- `ready` 代表数据与证据足以得出稳定结论，不代表一定有买入动作；当全部候选都
  只是 `watch_only` / `tomorrow_confirm` 时，也会输出 `no_action`。
- `checked_at` 只是检查时间，不能替代 `data_date`；两者都必须保留，且不得伪造
  `data_date` 去把报告升级成 `ready`。

复盘合同：

- `review_signals.py` 必须显式提供 `--evaluation-horizon-trading-days`；CLI 不提供
  隐式默认值。
- `review_date` 必须是 ISO 日期，窗口按真实交易日而非自然日推进。
- `review_result` 只允许 `confirmed`、`missed`、`not_missed`、
  `false_positive`、`pending`、`ambiguous`、`review_blocked`。
- `missed_signals` 和 `false_positives` 只是从 `reviewed_signals` 过滤出的 code
  列表，不能凭空出现报告外候选。
