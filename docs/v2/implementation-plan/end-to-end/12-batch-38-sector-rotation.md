# 批次 38：行业轮动与指数增强（P3-1b，TODO:732–733）

> 开工日期：2026-10-18。依赖批次 36（sector_map）与批次 37（screening 包惯例）。
> 硬边界：同批次 37；回测引擎不可交易 ETF/指数（engine.py "Only stock symbols … are
> tradable"），本批轮动**只做研究工件**，引擎扩展划出。

## 一、数据现实（2026-10-18 库内核实）

- `index_daily_bars`：**13 只**（000001.SH/399001.SZ/399006.SZ/000688.SH + 9 只同花顺行业
  指数 .TI），2022-01-04→2026-10-16。全行业目录（320 个 .TI）**不在库**——扩摄取段是
  独立数据批次，本批对在库 9 行业 + 4 宽基做强弱排序，`coverage` 字段显式披露。
- `fund_daily_bars`：7 只 ETF 且到 2026-10-16 新鲜。ETF 轮动**只作研究注记**（在库 ETF
  的相对强弱排名），目标 ETF 一篮子扩摄取与引擎可交易性改造均划出。

## 二、实现要点

- `panfeng/screening/sector_strength.py`：对每只在库指数（基准 000001.SH 除外）：
  - 强弱排序：`sector_stage()`（复用 signal_input L826–858 同款流程：指数日线 +
    relative_strength）+ 5d/20d 收益 + RS → 排名。
  - **防单一龙头假主线**：主题宽度检查——`limit_up_pool` 当日各板块（池行自带的板块
    自由文本字段，只作题材标签不进主分类）涨停家数集中度（HHI/Top1 占比）；单板块
    占比过高时在工件标记 `leader_concentration` 警示。
  - **高潮追逐检查**：`acceleration_climax` 阶段指数显式标注 `chase_risk`，不进强排前列
    推荐（排名保留但加 flag）。
  - **行业相关性**：20 日收益 pearson 相关矩阵入工件（高相关行业组提示轮动假分散）。
  - **宏观假设确认**：基准 000001.SH 的 stage + RS 作 `benchmark_confirmation`——宏观
    假设必须由当前价格和相对强弱确认（TODO:733 原文），基准 retreat 时工件整体标
    `risk_off` 注记（不是动作，是研究结论）。
  - ETF 注记：在库 7 只 ETF 的 RS 排名 + `data_gap` 字段声明一篮子缺口。
- 工件 `sector-strength-YYYYMMDD.json`：池四件套惯例（render/load/validate observation-only/
  幂等冲突拒绝），`coverage`（13/320）、`research_only/offline` 强制。
- registry：`sector_rotation_rank`（family=`sector_rotation`，candidate，research_only）。

## 三、文件清单

| 动作 | 文件 |
|---|---|
| Create | `panfeng/screening/sector_strength.py` |
| Create | `tests/test_sector_strength.py` |
| Edit | `panfeng/strategies/definitions.py`（注册 candidate 定义） |
| Evidence | `docs/v2/implementation-plan/evidence/batch-38-sector-strength-2026-10-18/` |

## 四、验收门

- [ ] 强弱排序全链可复算（stage/RS/收益由测试内独立参考实现复算）
- [ ] stage `unavailable` → 该行 fail-closed 标注，不猜、不整池崩溃
- [ ] 高潮追逐 flag、基准确认（retreat → risk_off）、相关性矩阵三项落工件
- [ ] 主题宽度集中度（防假主线）真实计算（limit_up_pool 真实行测）
- [ ] 覆盖缺口显式披露（13/320 + ETF data_gap），不冒充全行业
- [ ] 工件 observation-only 对抗测试 + 逐字节幂等 + 冲突拒绝
- [ ] 换手率/量比/市值零出现（grep 级）
- [ ] registry candidate 门禁
- [ ] 真实数据冒烟：2026-10-16 在库 13 指数工件 + 重放幂等
