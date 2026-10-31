# 批次 58：库表只读端点 + 复盘聚合 MFE/MAE（UI 优化批次 C-1b，后端）

> 来源：`docs/business-review/2026-10-30-ui-overhaul-analysis.md` §补充三（零暴露库表清单）+
> 批次 57 文档 §六边界（"库表端点与复盘聚合统计另立批次 58"）。
> 前置：批次 57（研究族工件端点）✅。
> 本批只做**后端只读端点**，前端四 tab 属批次 59（C）。
> 纪律：文档先行、红灯→绿灯、fail-closed、GET-only、强制分页、UI 通过不关闭任何业务待办。

## 一、背景与目标

分析文档 §补充三实测：dashboard 直接读库的只有 4 张表（report_runs / minute_bars /
daily_reviews / signals），大量有真实数据的库表零暴露：行情三表（577 万 / 38.9 万 /
4666 行）、涨跌停池、板块快照、情绪快照、指标快照、数据源健康、运维指标、paper
账户流水（2 / 8 / 43 / 21 行）。此外**复盘聚合统计**（1/3/5 日 MFE/MAE、胜率、
次日开盘分布）是全库唯一需要新增服务端计算的项——复盘工件只有 outcome_close /
outcome_date / evaluation_window，没有 MFE/MAE 字段，数据源 = 复盘工件 + daily_bars。

目标：15 个库表/工件只读端点 + 1 个新计算聚合端点，全部 GET-only、强制 limit/date
约束，供批次 59 前端四 tab 与批次 D 总览收口直接消费。

## 二、端点清单与契约（16 个，全部 GET）

错误体沿用 `ErrorResponse`；写方法由现有 `/api/v2/{v2_path:path}` 通配守卫兜底 405
（新路径注册在守卫之前即可自动覆盖）。日期参数统一合法 `YYYY-MM-DD`，非法 → 422。

### A. 行情组 `panfeng/dashboard/market_api.py`（7 个）

1. `GET /api/v2/market/daily-bars/{thscode}`
   - 表：`daily_bars`（5,771,688 行，**绝不全量**）。
   - 参数：`limit`（默认 120，1–500，取最近 N 根）、`date_from`/`date_to`（可选，
     与 limit 组合时先按日期过滤再取尾部 N 根）、`adjust`（可选，默认全部）。
   - thscode 校验：`^[A-Za-z0-9._-]{1,32}$`，否则 422。
   - 响应 `DailyBarsResponse`：`thscode`、`table`、`row_count`、`truncated`、
     `bars[]`（`trade_date`/`open`/`high`/`low`/`close`/`volume`/`turnover`/
     `source`/`adjust`），按 `trade_date` 升序。
2. `GET /api/v2/market/index-bars/{thscode}` — 同构，表 `index_daily_bars`
   （333 行业 + 宽基）。
3. `GET /api/v2/market/fund-bars/{thscode}` — 同构，表 `fund_daily_bars`（ETF）。
4. `GET /api/v2/market/limit-pools?date=`
   - 表：`limit_up_pool` + `limit_down_pool`，按日合并。
   - `date` 可选，缺省取两池最新公共日期。
   - 响应：`trade_date`、`limit_up[]`、`limit_down[]`、`counts`、
     `null_code_rows_skipped`（退市股 `thscode=null` 已知坑，查询侧过滤并计数，
      不写库不报错）。
5. `GET /api/v2/market/sentiment?date=` — `sentiment_snapshots` 单行快照；
   `errors_json`/`pools_json` 解析为对象；`trade_date` 是 VARCHAR，严格格式校验。
6. `GET /api/v2/sectors?date=` — `sector_snapshots` 当日全量（3525 行 / 30+ 日，
   单日 ≤ 333 行，无需分页，但保留 date 参数）。
7. `GET /api/v2/indicators/{thscode}?date=` — `indicator_snapshots` 全列
   （布林/ATR/量价/VCP/锚定 VWAP/顶部结构），`date` 缺省取该码最新一日。

### B. 账户与运维组 `panfeng/dashboard/account_api.py`（7 个）

8. `GET /api/v2/account/summary` — `holding_accounts` 全行（当前 2 账户快照）。
9. `GET /api/v2/account/transactions?limit=` — `portfolio_transactions`，
   `limit` 默认 100、1–500，`executed_at` 倒序。
10. `GET /api/v2/account/lots?limit=` — `position_lots`，同上分页。
    `lot_consumptions`（21 行）本批不做独立端点，边界声明。
11. `GET /api/v2/account/paper-round?date=`
    - 工件：`data/reports/v2/<YYYY-MM-DD>-paper/paper_round.json`，原样透传。
    - `date` 可选，缺省取最新可用日期；响应带 `available_dates[]`。
    - 有 `.sha256` sidecar 时校验（现无 sidecar → 不误报，照批次 57 模式）。
12. `GET /api/v2/ops/source-status?window_days=`
    - 表：`source_status`（当前 735 行）+ `source_status_history`（11,808 行）。
    - `window_days` 默认 7、1–90。响应：`current[]` + `history_daily[]`
      （每日按 status 计数，服务端聚合好，前端零计算）。
13. `GET /api/v2/ops/metrics?date=` — `operations_metrics` 当日全行，
    `detail_json` 解析为对象。
14. `GET /api/v2/ops/runs?limit=` — 复用 `ReadOnlyReportRepository.list_reports`
    （report_runs 已有分页 + 游标），本批零新查询。

### C. 复盘组 `panfeng/dashboard/review_api.py`（2 个）

15. `GET /api/v2/reviews/anomalies?date=`
    - 工件：`data/reports/v2/p2-7-scans/<YYYY-MM-DD>/p2-7-scan-*.json` 原样透传。
    - 工件自带 `research_only`/`offline`，必须为 true，否则 422（篡改检测）。
16. `GET /api/v2/reviews/mfe-mae?from=&to=`
    - **全库唯一新增服务端计算**，口径全部钉进测试（独立参考实现复算）。
    - 参数：`from`/`to` 复盘日期范围（review_date），均可选，`to` 缺省 = 最新
      review_date，`from` 缺省 = `to` 往前 90 个自然日；`from > to` → 422。
    - 数据源：`daily_reviews.json_path`（相对 project_root）→ 复盘工件
      `reviewed_signals[]` + `daily_bars`。
    - **逐信号口径**：
      - baseline = `daily_bars[code, signal_trade_date].close`；缺失 →
        `skipped(missing_baseline)`。
      - 窗口 = `evaluation_window.start_date` .. `evaluation_window.observed_through_date`
        （observed_through 缺失时用 `target_end_date`，且仅当工件 `complete=true`；
        不完整窗口照算但在组内计 `incomplete_window_count`，不猜测补全）。
      - `MFE% = (max(high)/baseline − 1) × 100`，`MAE% = (min(low)/baseline − 1) × 100`；
        high/low 为 NULL 的 bar 不参与极值；窗口内无有效 bar → `skipped(missing_window_bars)`。
      - outcome 收益% = `(outcome_close/baseline − 1) × 100`（outcome_close 与
        outcome_date 均非空才计入）；win = 收益 > 0。
      - 次日开盘 gap% = 信号日在 `daily_bars` 中次一交易日 `open / 当日close − 1`
        （无次日 bar → None，不推断）。
    - **分组聚合**：按 `signal_classification` 分组，每组输出
      `signal_count`、`mfe_samples`/`mfe_mean`/`mfe_median`、
      `mae_samples`/`mae_mean`/`mae_median`、`outcome_samples`/`win_count`/
      `win_rate_pct`（outcome_samples=0 时为 None，**不猜**）、
      `gap_samples`/`gap_mean`/`gap_median`、`incomplete_window_count`。
    - 响应 `MfeMaeResponse`：`window{from,to}`、`artifact_count`、`signal_count`、
      `skipped_counts{missing_baseline,missing_window_bars}`、`groups[]`。
    - 全库实测基数：493 个复盘工件、2585 条 reviewed_signals
      （review_blocked 1416 / not_missed 1184，confirmed/missed/false_positive 现为 0）
      —— 统计按**全部信号**算（不止 confirmed），分组维度是
      signal_classification；review_result 为 blocked 的信号照样有可证伪的
      MFE/MAE 分布，如实统计并保留 `review_result_dist` 字段。

## 三、fail-closed 纪律（逐条入测试）

1. **GET-only**：新 16 路径写方法 405（通配守卫，补断言）。
2. **强制分页**：所有可能大表的端点必须带 `limit` 且 1–500（daily/index/fund bars、
   transactions、lots、runs）；`limit` 0 / 501 / 非数字 / bool → 422。
3. **路径与代码校验**：thscode 不匹配 `^[A-Za-z0-9._-]{1,32}$`（含 `..`、`/`、
   空格、超长）→ 422；`date`/`from`/`to` 非 `YYYY-MM-DD` → 422。
4. **工件 sidecar**：有 `.sha256` 必须匹配，不符 422；无 sidecar 不误报。
5. **工件标志**：`research_only`/`offline` 存在时必须为 true，否则 422。
6. **非法 JSON / NaN**：`parse_constant` 拒绝非有限数 → 422。
7. **空表不造假**：表缺失或无行 → 空列表/空态（照 `read_minute_bars` 模式），
   但**参数非法永远是 422**，不因空表吞错误。
8. **日期缺省取"最新有数据日"**：SQL `MAX(trade_date)`，无数据 → 404
   `no_data`（而非返回全空 200），避免前端把"没数据"当"当天为空"。
   例外：bars 端点对存在的 thscode 无行 → 200 + `row_count=0`（标的本身可能
   无数据，这是事实不是错误）；不存在的过滤条件组合同理。
9. **不暴露绝对路径**：错误消息走 `_safe_message`。
10. **MFE/MAE 数值期望由测试内独立参考实现复算**，不硬编码期望值。

## 四、文件清单

**新增**
- `panfeng/dashboard/market_schemas.py` — 行情组 DTO
- `panfeng/dashboard/market_api.py` — 行情组路由 + 查询服务
- `panfeng/dashboard/account_schemas.py` — 账户/运维组 DTO
- `panfeng/dashboard/account_api.py` — 账户/运维组路由 + 查询服务
- `panfeng/dashboard/review_schemas.py` — 复盘组 DTO
- `panfeng/dashboard/review_api.py` — anomalies 透传 + MFE/MAE 聚合服务
- `tests/test_dashboard_market_api.py`
- `tests/test_dashboard_account_api.py`
- `tests/test_dashboard_review_aggregate_api.py`

**修改**
- `panfeng/dashboard/repository.py` — 扩展只读查询方法（bars 三表 / 池 / 情绪 /
  板块 / 指标 / source_status(+history) / operations_metrics / holding_accounts /
  portfolio_transactions / position_lots / daily_bars 窗口查询）；全部照
  `read_minute_bars` 模式：read_only 连接、参数化、表缺失返回空。
- `panfeng/dashboard/api.py` — 注册 16 路由（在 v2 通配 405 守卫之前）。
- `web/openapi.json` — `tools/export_dashboard_openapi.py` 重导出。
- `web/src/api/schema.d.ts` — `pnpm api:types` 重生成。

**不动**
- 前端页面（批次 59）；`configs/automation.yaml` / `watchlist.yaml`；冻结工件；
- `lot_consumptions`、`suspension_events`、`valuation_snapshots`、`stock_universe`、
  `fact_provenance`/`raw_ingestions`（边界：本轮不做端点，理由见 §六）。

## 五、验收

1. 三个新测试文件红灯先行，绿灯全绿（正常 + 对抗）。
2. 16 端点对真实库/真实工件返回预期形状：daily-bars 对 watchlist 标的 8 行/日
   量级、index-bars 对 333 行业之一、paper-round 对 2026-10-30、anomalies 对
   2026-10-30、mfe-mae 全库聚合（工件数/信号数与脚本统计一致）。
3. MFE/MAE：测试内独立参考实现复算均值/中位数/胜率，与端点输出一致；
   skipped 计数准确。
4. 后端全量 pytest 不回归；ruff format/check + mypy 只对改动文件跑。
5. openapi 纯增量重导出 + schema.d.ts 同步；前端链 build/rstest/tsc/biome 全绿
   （本批前端无功能改动）。
6. 批次文档补「执行记录与验收」、tracker 追加段落、memory 落盘、干净 commit。

## 六、边界

- 前端四 tab 属批次 59（C）；总览收口属批次 D。
- `lot_consumptions`（并入后续 account 需求）、`suspension_events`（41 行，待
  行情图标注需求）、`valuation_snapshots`/`stock_universe`（并入因子族 UI 时
  再评估）、`fact_provenance`/`raw_ingestions` 聚合计数（可选，未做）：全部
  显式不做，不是遗漏。
- MFE/MAE 是唯一新计算；其余端点全部是原样投影/透传。抽样不插值、缺失恒
  None、不填默认值。
- 不新增依赖；不开任何写通道；repository 全程 read_only 连接。

## 七、执行记录与验收

### 验收结果（2026-10-31）

| # | 验收项 | 结果 |
|---|---|---|
| 1 | 三个新测试文件红灯先行 | ✅ 40 failed（模块不存在）→ 实现后 **40 passed** |
| 2 | 16 端点对真实库/真实工件 | ✅ 冒烟 17 请求全 200：daily-bars 120 行 / index 3 行 / fund 3 行 / limit-pools 10-30 / sentiment 10-30 / sectors 329 行 / indicators 1 行 / account 2 账户 / transactions+lots 3 行 / paper-round 10-30 / source-status / metrics 42 行 / runs / anomalies 10-30 / **mfe-mae 500 工件 2630 信号 4 组** |
| 3 | MFE/MAE 独立参考实现复算 | ✅ mfe/mae mean+median、win_rate、gap 全部 `pytest.approx` 对齐；skipped 计数精确 |
| 4 | 后端全量不回归 | ✅ 见 commit 前全量 pytest |
| 5 | ruff/mypy 改动文件 | ✅ format+check 全绿；mypy 8 文件 0 错误 |
| 6 | openapi + schema.d.ts + 前端链 | ✅ 16 新 path / +22 schema 纯增量；build、rstest 72、tsc、biome 全绿 |
| 7 | 文档/tracker/memory/commit | ✅ 本批 |

### 真实库 MFE/MAE 聚合首读数（2026-10-31，500 工件 / 2630 信号 / 2.76s）

| 分类 | 信号数 | MFE 均值 | MAE 均值 | outcome 样本 | 胜率 | 次日开盘 gap 均值 |
|---|---|---|---|---|---|---|
| confirmed_entry | 91 | -0.84% | -5.71% | 0（pending） | — | -3.00% |
| reject | 1 | -4.16% | -9.62% | 1 | 0% | -8.20% |
| tomorrow_confirm | 3 | -0.13% | -3.96% | 3 | 66.7% | -3.54% |
| watch_only | 2460 | +0.74% | -3.81% | 1135 | **53.4%** | -1.43% |

skipped：missing_baseline 0、missing_window_bars 75；review_result_dist：
review_blocked 1416 / not_missed 1189 / pending 25。

### 实现过程中的五处返工（真实数据驱动）

1. **每信号 3 次 SQL 不可行**：生产库 daily_bars 577 万行，逐信号查询是 O(n)
   全表扫（约 7755 次）。改为两阶段：先解析全部信号收集 (code, min_date,
   max_date)，一次范围查询拉全 bars 到内存 dict，再逐信号在内存算。
   全库 2630 信号聚合仅 2.76s。
2. **`daily_reviews.json_path` 相对 project_root，p2-7 工件相对 v2 根**：
   两个基准不同，各用各的 `FlaggedArtifactStore`，不混拼（混拼 = 双重路径 404）。
3. **`signal_trade_date` 是工件级字段**，不在 reviewed_signals 信号级
   （实测形状）。端点用工件级兜底、信号级可覆盖的方式合并。
4. **`date.fromisoformat` 在 3.11+ 接受带时间的 ISO 串**（如
   `2026-10-09T00:00:00`），与"非法即 422"口径冲突 → 一律先
   `^\d{4}-\d{2}-\d{2}$` 正则再解析。
5. **source_status 历史窗口锚点 = 库内最新观察日，不用系统时钟**——数据集
   冻结，"今天"对历史数据无意义，且避免测试依赖真实时间产生 flaky。

### 实现要点

- `{thscode:path}` 路由转换器：URL 编码穿越（`..%2F..`）会被 ASGI 解码成
  多段路径导致 404（绕过 422 校验），path converter 捕获整段后由 service
  正则拒绝 → 422 `market_filter_invalid`。
- 库/表缺失 = 空态 200（照 `read_minute_bars` 模式），按日快照无数据日 =
  404 `no_data`（不返回空壳），参数非法恒 422——三层语义在测试中分别钉住。
- `MfeMaeWindow` 的 `from` 是 Python 关键字，Pydantic alias + `model_validate`
  dict 构造，mypy 干净。
- openapi.json 需 `biome format --write`（FastAPI 导出的多行数组与 biome
  单行风格冲突，纯格式无语义差异）。

### 边界声明

- 前端四 tab 属批次 59（C）；总览收口属批次 D。
- `lot_consumptions`、`suspension_events`、`valuation_snapshots`、
  `stock_universe`、`fact_provenance`/`raw_ingestions` 显式不做（§六）。
