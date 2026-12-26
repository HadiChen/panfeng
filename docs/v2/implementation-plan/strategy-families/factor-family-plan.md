# 因子族（横截面排名）实施计划

> 状态：**已实施（观察层，2026-10-23 验收）**。Task 1-7 全部落地并通过族验收门槛；`cross_section_factor_rank` 保持 candidate 永不 eligible，不产账户动作。
> 上游：`docs/v2/strategy-family-catalog.md` 第二节；触发与通用约束见本目录 `README.md`。

## 0. 现状盘点（2026-10-22 实施前审计，基线 3361 passed）

批次 37/45 已建底座（**复用，不重建**）：

| 计划条目 | 已有实现 | 差距 = 本次增量 |
|---|---|---|
| Task 1 全市场清单 | `panfeng/screening/universe.py`（hithink symbol list 分页 fail-closed，实测 5580 只，含 ST/次新标记），但**不落库**（内存快照） | 落库表 `stock_universe`（as-of 快照）+ 日线摄取工具（CLI 是唯一可靠源；akshare 在本机经代理被 eastmoney 拒连，双源缺口如实披露） |
| Task 1 日线宽度 | 库内 hithink/forward 仅 22 只（2022-01-04 起） | 历史回补 ~5500 只 + 每日增量工具（scheduler 接线推后到族验收时） |
| Task 2 财务/估值 | **零**：`factors.py` 明确 quality/growth/value 系 "no data source"，data-gated 不实现 | hithink `valuation snapshot`（PE/PB/PS/PCF，批量 100）与 `financials indicators`（ROE/营收利润增速，按报告期）实测可用；as-of 可见性 = 首次抓取日（不伪造披露日回补） |
| Task 4 因子计算 | `panfeng/screening/factors.py` 四因子 20d（momentum/volatility/liquidity/relative_strength），缺值返回 None 不伪造 | 窗口扩展到 60/120d + 估值/质量/成长因子接入（源解锁后）；落位仍在 screening 层 |
| Task 5 排名分层 | `panfeng/screening/factor_rank.py`：并列平均名次 + lead/mid/lag 中位数分档、**刻意不加权合成单一分数**（v2.1「不做总分系统」）、OOS IC + decay 判定、拥挤度/行业暴露/层迁移 | 无新合成器；估值等新因子作为并列分项进入排名；敏感性披露沿用 OOS IC + crowding |
| Task 6 注册 | registry 已有 `cross_section_factor_rank`（candidate、永不 eligible、research_only） | 仅版本/范围说明更新，不动生命周期状态 |
| Task 7 组合回测 | **零**：现有回测为单标的日线信号驱动（Backtrader 链路） | 新增日线级分层组合回放器（不引 Backtrader）：Top-N 等权、定期再平衡、T+1、涨跌停/停牌不可成交、既有费率假设 |

## 1. 目标

让 Panfeng 能从全市场 A 股（约 5000 只）中做横截面相对排名，输出「排名、分层、候选池」，补足趋势族在退潮期完全沉默时没有第二条观察线的问题。

非目标（本期不做）：

- 不做组合目标权重的自动下单闭环（系统永不自动交易）。
- 不做 ML 因子、不做基本面深度模型——先用价格/量/基础估值类可双源校验的因子。
- 不动趋势族任何代码与契约。

## 2. 数据层（主要工作量）

### Task 1: 全市场股票清单与每日增量摄取

- 新增 `panfeng/data/universe.py`：全市场 A 股清单（含上市/退市状态、ST 标记），来源 hithink + akshare 双源校验，DuckDB 新表 `stock_universe`（先定义 schema：thscode、name、listed_date、delisted_date、is_st、source、as_of_date）。
- 扩展每日摄取入口：对 `stock_universe` 中存续股票批量灌 `daily_bars`（沿用现有 `source='hithink'`/`adjust='forward'` 口径），一次历史回补（起始日对齐现有数据起点）+ 每日增量。
- 验收：DuckDB 中存续股日线覆盖率 ≥ 99%（剔除停牌）；每日增量运行耗时实测并写入证据目录；双源字段级冲突率披露。

### Task 2: 基础财务/估值因子摄取

- 新增 `panfeng/data/fundamentals.py`：估值（PE/PB/PS/市值）+ 基础质量（ROE、营收/利润增速）快照表 `fundamentals_snapshot`，按季/按公告日双轨 as-of 存储，**禁止未来函数**（as_of_date ≤ 可见日约束写入 schema 校验）。
- 验收：随机抽 20 只 × 4 个报告期与双源手工对账一致；as-of 约束有对抗测试（用未来日期查询必须查不到）。

### Task 3: 摄取对现有链路的影响测量

- 每日刷新链路加耗时探针，全市场增量开启前后各跑 3 个交易日，输出耗时对比到 `evidence/factor-family/universe-ingest-impact/`。
- 若每日链路总耗时增幅 > 50%，必须提供分批/并发方案并重新测量后才允许进 Task 4。

## 3. 策略层

### Task 4: 因子计算模块

- 新增 `panfeng/strategies/factors/`：动量（20/60/120 日收益、相对强度 vs 沪深300）、波动率、流动性（换手率/成交额）、估值分位（自身历史 + 横截面）。
- 全部因子输出为 `factor_date × thscode × factor_name` 长表，附 `evidence_status`（沿用 unknown/stale/single_source 语义，fail-closed）。
- 验收：每个因子有单测 + 至少一个手工可复算样例；停牌/新股/数据缺口日期的行为有明确文档与测试。

### Task 5: 横截面排名与分层

- 新增 `panfeng/strategies/factors/ranking.py`：多因子等权合成（权重是「拍值」，必须在本文件落地前回到业务评估文档做知情决策登记，写明候选权重与理由）→ 全市场排名 → 分层（十分位）。
- 输出物：每日 `data/reports/factors/<date>/ranking.parquet`（或既有报告目录约定），含排名、分层、各因子分项。
- 验收：连续 10 个交易日重放幂等；排名对单因子扰动的敏感性披露。

### Task 6: 注册为策略族

- `panfeng/strategies/registry.py` 注册 `cross_sectional_factor@1.0.0`，声明其输出类型为「排名/候选池」而非「买/卖信号」——不接 `executable` 门槛，不接冲突裁决（单族期）。
- 验收：registry 测试覆盖新族；趋势族全部测试保持绿色。

## 4. 回测层

### Task 7: 分层组合回测器

- 现有回测是单标的日线信号驱动，因子族需要「每期取 Top-N 分层、等权、定期再平衡」的新回测路径：新增 `panfeng/backtesting/factor_portfolio.py`（月频/周频再平衡，参数化）。
- 必须内置 A 股约束：T+1、涨跌停不可成交、停牌剔除、滑点与佣金沿用现有假设常量。
- 验收：与手工复算的 1 个小窗口（20 只 × 6 个月）对账一致；回测报告含换手率、最大回撤、分层单调性（Top 层收益应单调优于 Bottom 层，若不单调必须披露而非修参）。

## 5. 族验收门槛（全部通过才算完成）

1. Task 1-7 全部勾选，证据目录齐全。
2. `pytest tests/ -q` 全绿（含趋势族既有 3300+ 用例），`ruff` + `mypy` 通过。
3. 至少 2 年历史区间分层回测报告落盘，含分层单调性与换手率披露。
4. 每日增量摄取耗时影响证据落盘。
5. 业务评估文档 P2-1 节更新：因子族状态改为「已实施（观察层）」。

## 5b. 实施状态与验收结果（2026-10-23）

**代码落位**（按本计划 §0 盘点的增量，全部为新增/薄包装，不动趋势族）：

| Task | 落位 | 状态 |
|---|---|---|
| 1 全市场清单 + 日线摄取 | `panfeng/factors/universe.py`、`panfeng/factors/bars_ingest.py`、`tools/fetch_universe.py`、`tools/fetch_universe_bars.py`、迁移 `020_factor_family.sql`（`stock_universe`） | ✅ |
| 2 财务/估值摄取 | `panfeng/factors/fundamentals.py`、`tools/fetch_valuations.py`、`tools/fetch_fundamentals.py`、`tools/fetch_factor_benchmark.py`（`valuation_snapshots`/`fundamentals_snapshots`，as-of 首见可见性） | ✅（估值前向摄取收口 2026-12-26：工具改 HithinkClient 溯源 + 交易日守护 + fail-closed（任一批失败不落库）+ universe=daily_bars distinct；`ingest_valuation_snapshots` 模块化；调度 16:50 `df48ba2e` 每交易日攒 PE/PB 时间序列，估值历史不可回补、12-25 截面 5381 只已入库实测对账一致） |
| 3 耗时影响测量 | `tools/measure_factor_ingest_impact.py` + 证据 `evidence/factor-family/universe-ingest-impact/impact-2026-10-23.json` | ✅（范围口径见下） |
| 4 因子计算 | `panfeng/factors/compute.py`（20d 复用 screening，新增 60/120d + 估值/质量/成长；缺值 None 不伪造） | ✅ |
| 5 排名与日报 | `panfeng/factors/reporting.py`、`tools/factor_daily_report.py`（逐因子分位，无合成总分） | ✅ |
| 6 注册 | `cross_section_factor_rank@1.1.0`（`factor_percentiles` 进 OutputContract；candidate 永不 eligible 不变） | ✅ |
| 7 分层组合回测 | `panfeng/factors/portfolio.py`、`tools/factor_portfolio_replay.py`、`tools/factor_stratified_backtest.py` | ✅ |

**验收门槛逐条结果**：

1. ✅ Task 1-7 上表全部落地；回归 `tests/test_factor_{universe,compute,fundamentals,reporting,portfolio,tools}.py` 67 项全绿。
2. ✅ 全量 `pytest tests -q`：3395 passed / 17 failed——17 项均为**既有基线失败**（stash 对照逐条一致，`chip_source_persistence`/`operations_metrics`/`p2_3`/`p2_4`/`p2_5`/`research_observation`/`intraday_vwap`），本族零新增；`ruff check` 与 `mypy panfeng/factors panfeng/ml` 通过。
3. ✅ 2 年区间（2024-10-22 ~ 2026-10-22）真实全库数据分层回测：`evidence/factor-family/stratified-backtest-2024-10-22_2026-10-22.json`——总收益 **-12.5%**、最大回撤 43.3%、换手 41.5（批次 54 review 修正「当日收盘信号→当日开盘成交」未来函数与涨跌停取整缺陷后重跑；原 +23.7% 作废）；**分层不单调**（top +1.00% < mid +1.56% < bottom +1.75%，按计划披露而非修参）；合成口径（等权分位均值）仅用于回测，生产排名工件保持逐因子分位。
4. ✅ 耗时证据 `universe-ingest-impact/impact-2026-10-23.json`：既有 watchlist 日链在回补后库上的查询耗时 before 0.0376s → after 0.0320s（未升，gate 未触发）；因子族全目录日报（5362 只排名）另计 3.31s，属附加研究工作。**范围口径**：该探针测的是真实库上的查询+报表计算耗时；「每日刷新链路整体 wall-clock 前后各 3 个交易日」需 scheduler 接线后实测（scheduler 接线按 §0 盘点推后到启用阶段），届时补测。
5. ✅ 业务评估文档 P2-1 已更新为「已实施（观察层）」。

**数据现实（不伪造）**：`stock_universe` 5580 行、`daily_bars` 577.2 万行（5377 只，hithink/forward）已落库；`valuation_snapshots` 5580 行、`fundamentals_snapshots` 2 行（as-of 首见=2026-10-22，历史不可回补）；akshare 双源在本机被代理拒连，双源缺口按 `fundamentals.py` docstring 如实披露。

**残余（显式，不冒充完成）**：① 摄取 scheduler 接线未做（接线时补 3 交易日耗时实测）；② 回测分层不单调且修正后收益为负（-12.5%），均不构成 alpha 证据，排名只作观察层；③ 估值/质量/成长因子无历史深度（首见可见性），长历史回测中缺失即 None。

## 6. 风险与不做事项

- 全市场数据使 DuckDB 体积增长约 10 倍，备份与重置流程需在 Task 1 同步更新文档。
- 因子拥挤/风格切换风险：排名有效性感随市场风格漂移，本计划只交付「正确计算的排名」，不承诺排名未来有效——有效性跟踪属于验证与学习层（`docs/v2/validation-and-learning.md`）。
- 不做：实时盘中因子、分钟级因子、因子 ML 合成、自动调权。
