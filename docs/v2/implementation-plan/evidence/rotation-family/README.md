# 轮动族实施证据目录

> 日期：2026-10-23
> 分支：`codex/rotation-family`（与因子族并行；迁移编号自 021 起）
> 数据：`index_daily_bars`（hithink / adjust='none'）真实 320 个 THS 行业指数，
> 2022-01-04 ~ 2026-10-22 约 4.7 年；入口 `tools/rotation_ranking.py`

## 1. 行业排名（Task 4）

工件：`industry-ranking-2026-10-23.json`（sha256 见同目录 sidecar）。

- 排名范围 334 个指数（320 THS 行业 + 宽基/其他，基准 000001.SH 剔除出截面），
  可排名 334/334；分层 lead 118 / middle 101 / lag 114。
- `evidence_status` 全部 `partial`：activity 维度缺指数换手数据（None 不伪造），
  其余三维（momentum_60d / excess / trend_quality）全员可算。
- **无合成总分**（v2.1）：逐维度分位并列，tier = 可用分位的中位数档。

## 2. 指数级轮动回测（Task 7，研究锚）

工件：同上 `rotation_replay` 段。

| 口径 | 值 |
|---|---|
| 区间 | 2022-01-04 ~ 2026-10-22（约 4.7 年，56 次调仓） |
| 组合 | 每 20 个交易日全仓再平衡进当时 lead 档前 5 行业，等权 |
| 总收益 | **-51.3%** |
| 最大回撤 | 67.7% |
| 换手 | 94.9（相对均值权益） |
| 同期基准 000001.SH | **+0.7%** |

**诚实结论：该口径的领先行业轮动大幅跑输基准。** 按计划 §Task 7「不单调必须披露
而非修参」——不调 top_n、不调窗口、不加过滤器去凑结果。-51.3% 与 +0.7% 的差距
说明「20 日动量 + 中位数分位领先档」在本数据上不成立；轮动族当前只交付「正确
计算的排名」，不主张任何交易能力。后续若要再评估，须先做知情决策登记（换排名
口径/持有期/分层定义），不得静默改参。

范围口径：回测持有的是**行业指数**（排名锚，不可交易）；ETF 轮动待
`industry_etf_map` 有 curated 数据后才能做，费用/滑点未建模（指数无佣金，
成本敏感性未测——显式残余）。

## 3. 下钻（Task 5）

工具 `tools/rotation_drilldown.py` 从真实 `sector_memberships` 读成分股，
经注入的趋势族求值器过滤（只做减法）。本轮以「无候选」求值器实跑验证链路：
`drilldown-2026-10-23.json`。**非空候选证据是集成门**：需把趋势族生产链
（build_signal_input → evaluate_setup）接进下钻入口后，在真实退潮段回放，
属显式残余，不用排名行冒充候选。

## 4. 数据现实（不伪造）

- 320/320 THS 行业指数已在库（881xxx L1 + 884xxx L2，adjust='none'）。
- ETF：`fund_daily_bars` 仅 7 只且历史短（最短 242 天）；`fund profile` 无跟踪
  指数字段，`fund industry-allocation` 给的是申万行业名而非 881 代码——
  `industry_etf_map` 只能来自人工 curated 文件（`panfeng/rotation/etf.py`
  的解析器 + 门禁已就绪），**未伪造任何自动映射**。
- `sector_memberships` 10282 行真实成分（as_of 2026-10-19）。
