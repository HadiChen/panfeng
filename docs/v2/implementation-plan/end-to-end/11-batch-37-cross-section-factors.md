# 批次 37：横截面因子策略族（P3-1a，TODO:730–731）

> 开工日期：2026-10-18。依赖批次 36（候选池/screening 包先例）。
> 硬边界：不改 `configs/automation.yaml`/`configs/watchlist.yaml`/`configs/oos_runner.yaml` 既有绑定；
> 不改 signal_input.py / v2_pipeline.py；research_only 工件零账户动作；缺数据不伪造。

## 一、范围与数据现实（先声明，后实现）

**TODO:730 七个因子族的数据可得性（2026-10-18 库内核实）：**

| 因子族 | 数据源 | 本批状态 |
|---|---|---|
| 动量 | `daily_bars`（21 只，2022-01-04→2026-10-16） | ✅ 实现 |
| 波动率 | 同上（收益率 std） | ✅ 实现 |
| 流动性 | 同上（**绝对成交额/成交量**；换手率/量比/市值不可得禁用） | ✅ 实现 |
| 相对强弱 | 同上 + `index_daily_bars` 000001.SH 基准（复用 `features.relative_strength`） | ✅ 实现 |
| 质量 | 无任何财务/基本面表 | ⛔ data-gated 显式缺口 |
| 成长 | 无任何财务/基本面表 | ⛔ data-gated 显式缺口 |
| 估值 | 无任何估值字段 | ⛔ data-gated 显式缺口 |

质量/成长/估值**不做假实现**：无数据源即无可比证据，贸然用代理指标 = 伪造（对齐
cross_section.py「用了换手率/市值即伪造」同一纪律）。缺口写入工件 `data_gated_factors`
字段并在 tracker/证据留痕；待基本面数据接入批次后补。

**横截面范围口径**：因子排名 universe = 库内有足额日线的标的（当前 21 只 ≈ watchlist）。
**不伪造全市场宽度**——全市场因子覆盖需 universe 历史摄取扩展（独立批次）。tracker 依赖
注记「批次 37 依赖批次 36 提供标的宽度」按现状兑现：池成员/watchlist 有历史者进截面，
无历史者显式 `insufficient_history`，绝不静默缩样冒充完整。

## 二、实现要点

- `panfeng/screening/factors.py`：单标的因子值计算（动量 = N 日收益率；波动率 = 收益率
  标准差；流动性 = 20 日均成交额；相对强弱 = 个股 − 基准同期收益）。输入不足 N 日 →
  `None`（unknown，不猜 0）。
- `panfeng/screening/factor_rank.py`：截面编排——逐因子截面排名（rank 越前越强）、
  分层 tier（按多因子名次中位数分三档 `lead/mid/lag`，**不加权合成单一魔法分数**，
  对齐 v2.1「不做总分系统」边界）；工件 `factor-rank-YYYYMMDD.json`：
  `schema_version/run_id/as_of_date/universe_digest/factors/rows(per symbol: factor_values+
  ranks+tier)/tier_sector_exposure/crowding_context/oos_validation/research_only/offline`。
- **五项处理（TODO:731）落点**：
  - 因子拥挤 → `crowding_context`：各因子截面分布（p10/p50/p90 + 极值档占比）。
  - 行业暴露 → `tier_sector_exposure`：每档内行业分布（经批次 36 sector_map；map 缺失
    → `null` + `unavailable`，不猜）。
  - 风格切换 → OOS 验证按基准 regime（trend/range，复用现有 regime 口径）分解 IC。
  - 换手成本 → tier 迁移率（与上一交易日 rank 的重合度）+ 固定费率口径注记
    （BudgetPolicy 费率，只作研究注记，不伪造成交）。
  - 样本外失效 → IC（因子值 vs 次日+N 日收益的 spearman）in-sample/OOS 对比 + 衰减标记。
- registry：`cross_section_factor_rank`（family=`cross_section_factor`，lifecycle=**candidate**
  默认，OutputContract=("rank","tier","factor_values","reason_codes")，research_only 强制）。
  非 eligible 照旧被 v2_pipeline 门禁压制——本策略族产出**只进研究工件**，不进候选生成。
- 工件四件套照池惯例：render（sort_keys+allow_nan=False）/load（fail-closed 必填+flags）/
  validate observation-only（复用 forbidden 集合递归走树）/ 同 as_of 逐字节幂等 + 冲突拒绝。

## 三、文件清单

| 动作 | 文件 |
|---|---|
| Create | `panfeng/screening/factors.py`、`factor_rank.py` |
| Create | `tests/test_cross_section_factors.py` |
| Edit | `panfeng/strategies/definitions.py`（注册 candidate 定义） |
| Evidence | `docs/v2/implementation-plan/evidence/batch-37-factor-rank-2026-10-18/` |

## 四、验收门

- [ ] 四个可算因子全链（输入→值→排名→tier→工件），缺失历史 → unknown 不伪造
- [ ] 质量/成长/估值零实现零假装，`data_gated_factors` 显式留痕
- [ ] 换手率/量比/市值零出现（grep 级对抗测试）
- [ ] 工件 observation-only 对抗测试（动作字段注入即拒绝）；同 as_of 逐字节幂等、冲突拒绝
- [ ] IC 样本外对比可复算（测试内独立参考实现复算期望值）
- [ ] registry candidate 门禁：策略不 eligible 不产候选（复用 P0-4 测试模式）
- [ ] 行业暴露在 sector_map 缺失时 `unavailable`，不猜
- [ ] 真实数据冒烟：21 只库内标的 2026-10-16 截面工件 + 重放幂等
