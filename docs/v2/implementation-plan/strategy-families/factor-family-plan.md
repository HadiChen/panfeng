# 因子族（横截面排名）实施计划

> 状态：待启动。本文件是任务定义，实施时按 TDD 顺序逐 Task 执行并勾选。
> 上游：`docs/v2/strategy-family-catalog.md` 第二节；触发与通用约束见本目录 `README.md`。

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

## 6. 风险与不做事项

- 全市场数据使 DuckDB 体积增长约 10 倍，备份与重置流程需在 Task 1 同步更新文档。
- 因子拥挤/风格切换风险：排名有效性感随市场风格漂移，本计划只交付「正确计算的排名」，不承诺排名未来有效——有效性跟踪属于验证与学习层（`docs/v2/validation-and-learning.md`）。
- 不做：实时盘中因子、分钟级因子、因子 ML 合成、自动调权。
