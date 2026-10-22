# v2 只读时序数据契约（P3-3 / 784）

> 状态：2026-10-15 落地后端契约 + 测试；前端消费页已实现（`DecisionTimeseriesPage`）。
> 注：因当前环境的安全删除守卫阻止安装 `echarts`（pnpm 重链 >500 文件被拦截），
> 前端暂用 Semi + 内联 SVG 渲染契约（仍满足“消费契约、不重算、断档不插值”）；
> 待依赖可安装后再切换到 ECharts，契约与端点不变。
> 依据：Phase 8 设计文档 §10 / §16 明确要求——在引入任何图表前，必须先定义
> 独立的**只读时间序列 API/DTO**、序列来源、日期范围、缺口、source gate 规则，以及
> 禁止未来数据 / 跨报告污染的测试。本文件即为该契约规格。

## 1. 目标与边界

- 仪表盘只展示**已冻结**的 v2 决策对应的日内价格序列；不刷新行情、不重算、不推断动作。
- 时序数据**唯一来源**是冻结只读 DuckDB 的 `minute_bars` 表（与现有 `/api/v1/market/minute-bars` 同源，只读）。
- 浏览器（ECharts）**只消费**本契约，禁止在客户端重新计算指标、填补缺失点或推断动作。

## 2. 端点

```
GET /api/v1/decisions/{report_id}/timeseries/{thscode}
```

- 仅 GET；POST/PUT/PATCH/DELETE 不存在（返回 405）。
- `report_id` / `thscode` 经 `_bounded_id` 守卫（拒绝 `/`、`\`、超长、未修剪），杜绝路径注入。
- 交易日期 `trade_date` 与决策生成时间 `generated_at` 由 `report_id` 解析（不依赖文件内容）。

## 3. 响应契约（DTO）

```jsonc
{
  "report_id": "2026-09-04-close-...Z",
  "thscode": "600460.SH",
  "trade_date": "2026-09-04",
  "source_status": "available",          // 来自 bundle.data_integrity.status
  "points": [                            // 按时间升序，逐字对应冻结数据
    { "time": "2026-09-04T02:00:00", "price": 10.5, "vwap": 10.5,
      "ma5": 10.5, "ma20": 10.5, "volume": 1000 }
  ],
  "actions": [ { "time": null, "label": "tomorrow_confirm", "action_type": "tomorrow_confirm" } ],
  "gaps":   [ { "time": "2026-09-04T02:00:00", "gap_type": "overnight_open", "pct": 0.05 } ]
}
```

字段语义：

| 字段 | 含义 | 计算方 |
|---|---|---|
| `time` | 分钟线时间戳（ISO，与冻结库逐字一致） | 冻结库 |
| `price` | 该分钟收盘价 | 冻结库 |
| `vwap` | 截至该分钟的累计 VWAP = Σ(turnover)/Σ(volume) | **服务端** |
| `ma5` / `ma20` | 截至该分钟的日内收盘简单移动均线（窗口 5 / 20 根） | **服务端** |
| `volume` | 该分钟成交量 | 冻结库 |
| `source_status` | 该决策的数据完整性状态（available/stale/single_source/diverged/conflict/unavailable/unknown） | bundle |
| `actions` | 该标的作为候选时的决策动作注解（整段序列共用） | bundle |
| `gaps` | 显式缺口标注；`overnight_open` = 开盘价相对**前一交易日收盘**的跳空比例 | **服务端** |

> 均线采用**日内窗口**（5/20 根分钟线），而非日级 MA。原因：时序 x 轴是单交易日
> 的分钟序列，日级 MA 需跨日历史且仪表盘只读库当前不含 `daily_bars`。若后续只读库
> 纳入 `daily_bars`，可在不破坏本契约字段的前提下把 `ma5/ma20` 改为日级。

## 4. 防未来数据 / 防跨报告污染

1. `repository.read_minute_bars` 在 SQL 层用 `CAST(timestamp AS DATE) = :trade_date`
   **严格按报告交易日**过滤，天然杜绝跨日污染。
2. 服务端 `_build_timeseries_response` 对 `intraday` 会话（或任意会话）额外丢弃
   `timestamp > generated_at` 的分钟线——决策生成之后的行情视为"未来数据"，fail-closed 丢弃，绝不展示。
3. 前一日收盘（`prior_close`）同样经 `CAST(timestamp AS DATE) < :trade_date` 只读查询，缺失即 `null`（缺口未知），不报错、不编造。

## 5. 浏览器约束（验收 797）

- ECharts 仅渲染 `points`；`vwap/ma5/ma20` 直接画线，不得二次计算。
- 缺失点必须显示为**断档**，不得插值成有效证据。
- `gaps` 以标注形式呈现；`actions` 以整段注解呈现，不改变点序。
- 同一真实工件经文件 / API / 前端读取，点序、价格、缺口、source_status 必须逐字一致。

## 6. 测试（已落地 `tests/test_dashboard_decision_timeseries.py`）

- VWAP 累计、日内 MA5/MA20、隔夜缺口比例计算正确。
- 未来数据分钟线被丢弃（同日期晚于 `generated_at`）。
- 缺失 `prior_close` / 空 `bars` 时返回空序列、空缺口、`source_status` 回退 `unknown`。
- 候选动作注解按 `code`/`symbol` 匹配提取。
- 端点 GET 返回契约；超长 `thscode` 经 `_bounded_id` 守卫返回 422。
