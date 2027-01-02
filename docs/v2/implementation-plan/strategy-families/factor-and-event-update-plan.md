# 因子截面与事件日内更新方案

> 日期：2026-12-31
> 性质：**现状盘点 + 日更操作手册 + 后续开发实施路线**（本文只记录方案与口径，不修改业务代码、不改动数据库、不执行抓取）。
> 纪律：遵循本项目 `research-only`（只读研究、不产生自动交易动作）与 `fail-closed`（缺失即缺失，不填默认值、不伪造历史或门状态）约束。文中所有数据水位、表行数、文件路径与代码位置均为 2026-12-31 本地实测结果。

---

## 1. 一页总览：三层链路现状对比

「策略族研究」页（`web/src/pages/ResearchPage.tsx`）中，「因子截面」与「事件日内」的更新现状不在同一个阶段：

| 链路层级 | 因子截面（Factor Ranking） | 事件日内（Event Intraday） |
|---|---|---|
| **1. 底层数据入库** | ✅ 已有（全市场日线与估值在日更；沪深 300 基准与股票清单停在 `2026-10-22`，待补跑并挂调度） | ⚠️ 部分已有（涨停池在日更；集合竞价表刚攒 **3** 个交易日；分钟线因数据源限制暂不纳入验收） |
| **2. 后端计算 + 日报落盘 + API** | ✅ 已打通（运行 `tools/factor_daily_report.py` 即可生成 `ranking.json`，API 自动读取最新日期） | ❌ 尚未开发（事件检测与日报落盘未启动；`panfeng/dashboard/research_api.py` 的 `event_gates()` 恒返回 `status="unknown"`） |
| **3. 前端页面展示** | ✅ 已打通（有新 `ranking.json` 后刷新页面即自动切换） | ❌ 仅占位展示（渲染「事件日内族没有日更工件落盘」警告与 95 行静态接口能力清单） |
| **当下操作结论** | 补齐上游基准并跑脚本，**立即就能更新到最新交易日** | 单跑数据脚本**不会**让页面提示消失；需先落轻量日更工件并接通后端与前端 |

---

## 2. 因子截面（Factor Ranking）更新方案

### 2.1 当前数据水位（2026-12-31 实测 `data/panfeng.duckdb`）

| 数据源 / 工件 | 表名 / 路径 | 当前水位 | 自动调度状态 |
|---|---|---|---|
| 全市场前复权日线 | `daily_bars` (`source='hithink'`, `adjust='forward'`) | 6,028,936 行，5,381 只，最新 **`2026-12-31`** | ✅ 已日更（盘后约 19:00–19:50） |
| 估值截面（PE/PB/PS 等） | `valuation_snapshots` | 16,342 行，3 个交易日，最新 **`2026-12-30`** | ✅ 已日更（盘后 16:50） |
| 基准指数日线（`000300.SH`） | `index_daily_bars` | 1,161 行，停在 **`2026-10-22`** | ❌ 未挂调度 |
| 全市场股票清单 | `stock_universe` | 5,580 行，停在 **`2026-10-22`** | ❌ 未挂调度 |
| 财报指标（`source='hithink'`） | `fundamentals_snapshots` | **2 行**（`2026-2`，`as_of_date=2026-10-22`） | ❌ 仅手工跑过样本 |
| 财报指标（`source='hithink_pit_restated'`） | `fundamentals_snapshots` | **77,215 行 / 5,516 只**（最新报告期 `2025-4`，`as_of_date=2026-04-30`） | ℹ️ 已历史回补，但日报默认不读（见 §2.5） |
| 截面排名日报工件 | `data/reports/factors/<date>/ranking.json` | 最新 **`2026-11-03`**（5,369 行，剔除 `insufficient_history: 211`） | ❌ 未挂调度 |

> 注：`data/reports/factors/2026-12-14/` 与 `data/reports/factors/2026-12-29/` 目录中仅含 `pool-screener.json`，不含 `ranking.json`。后端 `ResearchArtifactStore.dated_artifact()`（`panfeng/dashboard/research_api.py:161-189`）会跳过不含目标文件的目录，默认取「最新且确实带 `ranking.json`」的日期，因此前端当前仍显示 `2026-11-03`。

### 2.2 现有脚本分工表（抓数 vs 算表）

当前尚无单一一键脚本，完整链路拆为以下独立脚本：

| 步骤 | 脚本路径 | 职责（抓数 / 算表） | 当前是否自动跑 | 备注 |
|---|---|---|---|---|
| 1 | `tools/fetch_universe_bars.py` | 抓数：补全市场前复权日线 | ✅ 已在跑 | 盘后约 19:00–19:50 |
| 2 | `tools/fetch_valuations.py` | 抓数：抓 PE/PB/PS/PCF 当日截面 | ✅ 已在跑 | 盘后 16:50；非交易日拒跑、任一批失败整日不落库、不可回补历史 |
| 3 | `tools/fetch_factor_benchmark.py` | 抓数：补 `000300.SH` 基准日线 | ❌ 未挂调度 | 计算 `relative_strength_20d` 必需 |
| 4 | `tools/fetch_universe.py` | 抓数：刷新全市场代码与 ST 状态 | ❌ 未挂调度 | 写入 `stock_universe` |
| 5 | `tools/factor_daily_report.py` | **算表（不联网）**：读 DuckDB 计算 12 个因子与百分位并写出 `ranking.json` | ❌ 未挂调度 | 全市场约 5,300+ 只，耗时数秒 |
| 6 | `tools/fetch_fundamentals.py` / `tools/fetch_fundamentals_pit.py` | 抓数：财报指标（ROE / 营收增速 / 净利增速） | — | 按季报期运行，**不需要**每天跑 |

### 2.3 手动更新命令与顺序（盘后跑 1 次即可）

在项目根目录执行，日期替换为目标交易日（示例按 2026-12-31 日线与 2026-12-30 估值演示）：

```bash
# 1. 补沪深 300 基准日线（必须，否则 relative_strength_20d 缺失）
.venv/bin/python tools/fetch_factor_benchmark.py --date 2026-12-31

# 2. 刷新全市场股票清单（建议，补齐 2026-10-22 之后的新股与 ST 状态）
.venv/bin/python tools/fetch_universe.py --date 2026-12-31

# 3. （可选）收盘后补当日估值；若直接基于 2026-12-30 估值出表可跳过
.venv/bin/python tools/fetch_valuations.py --date 2026-12-31

# 4. 生成当日截面工件（写入 data/reports/factors/<date>/ranking.json）
.venv/bin/python tools/factor_daily_report.py --date 2026-12-30
```

**前端生效方式**：`factor_daily_report.py` 写出新的 `data/reports/factors/<date>/ranking.json` 后，无需改代码或重启，刷新浏览器「策略族研究 → 因子截面」即自动切换为最新日期。

### 2.4 每日自动更新落地设计

- **更新频率**：**每个交易日盘后 1 次**即可（无需盘中高频运行）。
- **建议调度时间**：北京时间 **20:00**——排在 `16:50` 估值快照与 `~19:50` 全市场日线落库完成之后，避免抓到半成品数据。
- **封装建议**：新增串联脚本（如 `scripts/panfeng-factor-daily.sh`），按顺序执行：
  1. 非交易日校验（休市日直接退出，避免产出冗余快照）；
  2. `tools/fetch_factor_benchmark.py --date <today>`；
  3. `tools/fetch_universe.py --date <today>`；
  4. `tools/factor_daily_report.py --date <today>`；
  5. 若撞上 DuckDB `writer_lease` 写锁冲突，记录明确失败退出码或有限重试，绝不跳过校验强行写入。

### 2.5 已知坑点与边界声明

1. **财务因子 `source` 不一致（导致 3 个财务因子几乎全空）**
   - 现状：`2026-11-03/ranking.json` 中 `roe_weighted`、`revenue_yoy`、`net_profit_yoy` 仅 **2 只**股票有值；根因是 `panfeng/factors/fundamentals.py:247-263`（`build_factor_inputs`）与 `panfeng/storage/duckdb_store.py:1007-1037`（`read_latest_fundamentals`）默认只查询 `source='hithink'`，读取不到 `tools/fetch_fundamentals_pit.py` 回补的 5,516 只 `source='hithink_pit_restated'`。
   - 处理选项（二选一）：
     - **选项 A（严格同源）**：按季报期运行 `tools/fetch_fundamentals.py --report <period>`（如 `2026-3`）写入 `source='hithink'`（全市场约 5,500 次请求，支持断点续传）。
     - **选项 B（复用已回补数据）**：经评审后调整 `build_factor_inputs()` / 调用方，在 `hithink` 缺失时显式回退读取 `hithink_pit_restated`，并在工件/界面中如实披露其为“法定最晚披露日 as-of 的重述值口径”（非首次披露点对点快照）。
2. **观察层边界**：修正未来函数与涨跌停取整缺陷后，因子族 2 年分层回测（`2024-10-22 ~ 2026-10-22`）总收益为 **`-12.5%`**、分层不单调（详见 `factor-family-plan.md` §5b）。因此因子截面日更仅保障研究观察的时效性，**不构成** alpha 证据，也不接 `executable` 或自动交易。

---

## 3. 事件日内（Event Intraday）更新与打通方案

### 3.1 当前数据水位与硬门约束（2026-12-31 实测）

| 数据表 | 当前水位 | 历史可回补性 | 约束 / 门状态 |
|---|---|---|---|
| `auction_snapshot` | 16,143 行，已攒 **3 个交易日**（`2026-12-25`、`2026-12-28`、`2026-12-31`，每日 5,381 只） | **0 天**（`market.auction-snapshot` 为 `window=today-only`） | 时间门要求连续稳定前向摄取 **≥ 20 个交易日** |
| `limit_up_pool` | 5,668 行，已覆盖 **78 个交易日**（`2026-08-24` ~ `2026-12-31`），持续日更 | ≈ **6.2 年**（`special limit-up-pool --date-ms` 可回补至 2020-08） | 可支撑日线级涨停队列历史回测；仍缺 `max_seal_money` / `limit_up_reason` / 炸板标记（详见 `event-intraday-family-plan.md` Task 2） |
| `minute_bars` | 601,169 行 / 123 只 | hithink 零分钟线接口；akshare 单源探测成功率 1/15 | Task 0 已降级为**可选、暂不纳入本期验收** |

### 3.2 页面恒报「事件日内族没有日更工件落盘」的源码根因

- **后端**：`panfeng/dashboard/research_api.py:66-69, 800-828` 中的 `event_gates()` 目前只加载静态文件 `docs/v2/implementation-plan/evidence/event-family/data-feasibility/hithink-capabilities.json`（95 条接口能力声明），并硬编码返回：
  ```python
  task_gate_status=EventTaskGateStatus(
      status="unknown",
      tasks=[],
      missing_artifact_note=EVENT_TASK_GATE_NOTE,
  )
  ```
  它**没有**读取 `auction_snapshot`、`limit_up_pool` 或任何日更事件报告目录。
- **前端**：`web/src/pages/ResearchPage.tsx:571-652` 的 `EventGatesPane` 遵守 fail-closed 纪律，如实渲染警告横幅（「事件日内族没有日更工件落盘」）、`unknown` 状态标签以及下方 95 行能力清单表。

因此，**只运行数据摄取脚本不会改变该页面提示**；必须补齐「后端日更工件 + API 读取投影 + 前端展示升级」链路。

### 3.3 底层数据日更操作（竞价前向攒样 + 涨停队列）

- **集合竞价快照**（每个交易日北京时间 **09:26**，即 09:25 集合竞价撮合结束后运行 1 次）：
  ```bash
  .venv/bin/python tools/fetch_auction.py --date YYYY-MM-DD
  ```
  内建 fail-closed 契约（见 `tools/fetch_auction.py` 与 `panfeng/data/auction.py`）：
  - 非交易日直接拒跑（不调上游、不写库）；
  - 仅写入 `data_status=final`；
  - 强制校验 `timestamp` 派生交易日等于请求日（防止 `today-only` 源错位/回退）；
  - 任一批失败整体不落库；
  - 同日重跑按键替换幂等。
- **涨停队列补全**（对照 `event-intraday-family-plan.md` Task 2 另一半，尚未启动）：
  - 需扩列或新建表补齐 `max_seal_money`、`limit_up_reason`、`price_change_ratio_pct` 与炸板标记；
  - 历史回补走 `special limit-up-pool --date-ms`（约 6.2 年），完成后才具备日线级涨停队列回测前提。

### 3.4 打通后端与前端的两阶段路线

#### 阶段 A：轻量状态与观测闭环（推荐优先落地）

目标：在不提前伪造策略结论的前提下，让「事件日内」Tab 真实反映攒样进度与当日市场事件观测。

1. **接通竞价调度**：将 `tools/fetch_auction.py --date <today>` 接入工作日 **09:26** 定时任务，稳定累计至 **≥ 20 个交易日**。
2. **新增轻量日更汇总工件**：新增只读汇总脚本，每日盘后产出 `data/reports/event/<date>/gate-status.json`（及 `.sha256` sidecar 摘要），内容限于可复核事实：
   - Task 0 判定结论（降级为前向样本积累）；
   - `auction_snapshot` 已积累交易日数、起止日期、距离 20 天时间门的进度与空值率/覆盖率；
   - 当日 `limit_up_pool` 涨停家数、连板分布及基础观测统计（纯观测，不接 `executable`）。
3. **扩展后端 API 与 DTO**：在 `panfeng/dashboard/research_schemas.py` 与 `panfeng/dashboard/research_api.py`（`event_gates()`）中优先读取最新且通过摘要校验的 `gate-status.json` 投影真实门进度与观测指标；工件缺失或校验失败时保持现有 fail-closed `unknown` 降级。
4. **升级前端 `EventGatesPane`**：在 `web/src/pages/ResearchPage.tsx` 中展示真实门进度卡片与当日事件观测摘要；将 95 行静态接口能力清单折叠或后置为二级参考信息。

#### 阶段 B：完整策略族落地（对应 `event-intraday-family-plan.md` Task 3–6）

触发前提：竞价前向摄取满足 **≥ 20 个交易日** 时间门，且 `limit_up_pool` 补齐扩展字段。

1. **事件检测策略模块**（Task 3）：新增 `panfeng/strategies/event/`（涨停质量、竞价异动、分歧转一致等形态），全部输出事件记录与 `evidence_status`，不接 `executable`。
2. **与日线族边界衔接**（Task 4）：仅在既有日线族候选池内做时机增强，空池必须输出空（fail-closed）。
3. **回测器**（Task 5）：新增 `panfeng/backtesting/intraday_engine.py`，日线级涨停队列回测先行（6.2 年历史），分钟级撮合留待分钟线数据门通过；报告须披露封单排队「必中 vs 必不中」双边界，并声明「截至数据门通过日无分钟级回测结论」。
4. **注册与每日报告**（Task 6）：在策略注册表注册 `event_intraday@1.0.0`，每日事件报告落盘至 `data/reports/event/<date>/` 并接入阶段 A 的展示通道。

---

## 4. 推荐推进优先级（P0–P3 Checklist）

- [ ] **P0｜立即见效 + 开始连续攒样**
  - 手动执行 §2.3 步骤，生成最新日期的 `data/reports/factors/<date>/ranking.json`，核对前端「因子截面」展示刷新正常。
  - 将 `tools/fetch_auction.py --date <today>` 接入工作日 **09:26** 定时任务，确保不漏交易日。
- [ ] **P1｜因子截面自动化与财务口径拍板**
  - 新增因子截面盘后串联脚本（如 `scripts/panfeng-factor-daily.sh`），挂工作日 **20:00** 调度（排在估值与全市场日线落库之后）。
  - 决策 §2.5 中财务因子 `source` 方案（补抓 `hithink` 季报 vs 显式回退读取 `hithink_pit_restated`）。
- [ ] **P2｜事件日内阶段 A（打通观测展示闭环）**
  - 落地轻量 `data/reports/event/<date>/gate-status.json` + `.sha256` 生成脚本。
  - 扩展 `event_gates()` API、DTO 与前端 `EventGatesPane`，保留缺工件时的 `unknown` fail-closed 行为。
- [ ] **P3｜事件日内阶段 B（完整策略族 Task 3–6）**
  - 补齐 `limit_up_pool` 扩列与历史回补；竞价攒满 ≥ 20 个交易日后，按 `event-intraday-family-plan.md` 推进 Task 3–6。

---

## 5. 关联文件索引

- **计划与文档**：
  - `docs/v2/implementation-plan/strategy-families/README.md`
  - `docs/v2/implementation-plan/strategy-families/factor-family-plan.md`
  - `docs/v2/implementation-plan/strategy-families/event-intraday-family-plan.md`
  - `docs/v2/implementation-plan/evidence/event-family/data-feasibility/hithink-capabilities.json`
- **脚本入口（`tools/`）**：
  - 因子截面：`tools/fetch_universe_bars.py`、`tools/fetch_valuations.py`、`tools/fetch_factor_benchmark.py`、`tools/fetch_universe.py`、`tools/factor_daily_report.py`、`tools/fetch_fundamentals.py`、`tools/fetch_fundamentals_pit.py`
  - 事件日内：`tools/fetch_auction.py`、`tools/build_event_intraday_plan.py`
- **后端核心与 API（`panfeng/`）**：
  - `panfeng/factors/fundamentals.py`
  - `panfeng/storage/duckdb_store.py`
  - `panfeng/data/auction.py`
  - `panfeng/dashboard/research_api.py`
  - `panfeng/dashboard/research_schemas.py`
- **前端页面（`web/`）**：
  - `web/src/pages/ResearchPage.tsx`
- **运行工件目录（`data/`）**：
  - `data/panfeng.duckdb`
  - `data/reports/factors/<date>/ranking.json`
  - `data/reports/event/<date>/`（待建）
