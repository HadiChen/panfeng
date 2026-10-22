# P0-1 否决归因统计

- 区间：2026-09-24 起，共 12 个有报告交易日，96 个候选日记录
- 市场状态分布（按日）：{'unknown': 1, 'weak': 11}

## 一、首道否决门：结构路由

| setup_type（路由结果） | 候选日数 | 占比 |
|---|---|---|
| watch_or_reject | 72 | 75.0% |
| None | 24 | 25.0% |

**75.0% 的候选日在路由层就被 `watch_or_reject` 接住**——即结构阶段为 downtrend/breakdown，连进攻性 setup 的评估都没进入。

## 二、结构规则分布

| structure_rule | 候选日数 |
|---|---|
| hard_breakdown | 72 |
| None | 24 |

## 三、setup 层失败条件频次

| reason_code | 次数 |
|---|---|
| condition_failed:core_setup_unconfirmed | 72 |

## 四、veto 频次（注意：模板语义）

watch_or_reject 的 veto(source_conflict/missing_core_evidence) 来自 SETUP_SPECS 的静态模板声明（setup_evaluator.py），是占位语义，不代表当日真实发生数据冲突；不计入规则/数据类否决。

| veto | 次数 |
|---|---|
| source_conflict | 72 |
| missing_core_evidence | 72 |

## 五、每日概览

| 日 | 市场 | 板块退潮 | 候选数 | 报告 |
|---|---|---|---|---|
| 2026-09-28 | unknown | 0/0 | 8 | 2026-09-28-close-20260928T093222000000Z |
| 2026-10-08 | weak | 4/4 | 8 | 2026-10-08-close-20261008T093159000000Z |
| 2026-10-09 | weak | 4/4 | 8 | 2026-10-09-close-20261009T093208000000Z |
| 2026-10-12 | weak | 4/4 | 8 | 2026-10-12-close-20261012T095700000000Z |
| 2026-10-13 | weak | 4/4 | 8 | 2026-10-13-close-20261013T093203000000Z |
| 2026-10-14 | weak | 4/4 | 8 | 2026-10-14-close-20261014T093210000000Z |
| 2026-10-15 | weak | 4/4 | 8 | 2026-10-15-close-20261015T093247000000Z |
| 2026-10-16 | weak | 4/4 | 8 | 2026-10-16-close-20261016T093240000000Z |
| 2026-10-19 | weak | 4/4 | 8 | 2026-10-19-close-20261019T093214000000Z |
| 2026-10-20 | weak | 4/4 | 8 | 2026-10-20-close-20261020T093221000000Z |
| 2026-10-21 | weak | 4/4 | 8 | 2026-10-21-close-20261021T093222000000Z |
| 2026-10-22 | weak | 4/4 | 8 | 2026-10-22-intraday-20261022T063152000000Z |

## 六、结论

1. 否决**几乎全部发生在市场环境类门**：市场 weak、覆盖板块 4/4 退潮、个股结构 hard_breakdown，三者在区间内逐日同现。
2. **没有任何候选日卡在规则/数据类门**（无真实 source_conflict / 数据缺口 / 禁追触发记录）；veto 里的 source_conflict/missing_core_evidence 是 watch_or_reject 的模板占位，不是当日真实数据冲突。
3. 因此当前 0 信号的性质是『系统在退潮期按设计不开仓』，而非『规则过严误杀』。如果明天市场转暖，最先出信号的路径是：个股结构先离开 breakdown/downtrend （路由层解锁）→ 对应进攻性 setup（如 base_building→MA20_SUPPORT_RECLAIM）开始被评估。当前 8 只 watchlist 标的全部稳定处于 watch_or_reject，尚无结构修复迹象。
4. 业务含义：**现在不该改任何规则或阈值**；该等的是市场，不是参数。
