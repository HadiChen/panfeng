# 批次 37 证据：横截面因子策略族（P3-1a）

日期：2026-10-18。批次文档：`end-to-end/11-batch-37-cross-section-factors.md`。
提交：见 tracker 批次 37 行。

## 一、产出

| 动作 | 文件 | 说明 |
|---|---|---|
| Create | `panfeng/screening/factors.py` | 四因子计算（momentum/volatility/liquidity/relative_strength，窗口 20d，缺输入=unknown） |
| Create | `panfeng/screening/factor_rank.py` | 截面排名 + tier（并列平均名次 + 中位数分档，不切开并列组）+ 拥挤/行业暴露/迁移率 + OOS IC 验证 |
| Create | `panfeng/screening/guards.py` | 共享 observation-only 守卫（池/因子/行业工件统一 forbidden 集合，pool.py 薄委托） |
| Create | `tests/test_cross_section_factors.py` | 13 项（全离线注入） |
| Edit | `panfeng/strategies/definitions.py` | `cross_section_factor_rank` / `sector_rotation_rank` 注册为 **candidate**（批次 38 顺带） |

## 二、数据现实与显式缺口（不伪造）

- **质量/成长/估值因子不实现**：库内无任何基本面/财务/估值表，代理即伪造。缺口以
  `data_gated_factors` 字段落进每个工件，grep 级测试钉住换手率/量比/市值零出现。
- **截面范围 = 库内有前复权日线的 21 只**（`adjust='forward'` 主口径；实测曾误用
  `adjust='none'` 发现每只仅 1 行快照——历史在 forward 口径，已按真实口径冒烟）。
  全市场宽度依赖 universe 历史摄取扩展，不在本批假装。

## 三、验收门逐条

| 验收门 | 证据 |
|---|---|
| 四因子全链 + 缺失 unknown | `test_compute_factors_known_values`（测试内独立参考实现复算）、`test_compute_factors_insufficient_history_is_unknown_not_zero` |
| 质量/成长/估值零假装 | `test_data_gated_factors_declared` + 工件 `data_gated_factors` 字段 |
| 换手率/量比/市值零出现 | `test_forbidden_vocab_never_appears_in_factor_modules`（grep 级） |
| observation-only + 幂等 + 冲突拒绝 | `test_factor_rank_artifact_is_frozen_and_observation_only`（逐字节重放 + 动作字段注入拒绝 + research_only 篡改拒绝） |
| IC 样本外可复算 | `test_validate_factor_oos_detects_persistent_momentum`（合成"强者恒强"面板 → momentum IC>0.5、不衰减） |
| registry candidate 门禁 | `test_research_definitions_registered_as_candidates` + P0-4 既有门禁 33 项全过 |
| 行业暴露 map 缺失 unavailable | `test_sector_exposure_without_map_is_unavailable` |
| 真实冒烟 + 幂等 | 见下节 |

## 四、真实数据冒烟（2026-10-18 跑，数据截至 2026-10-16 收盘）

- 输入：21 只（`daily_bars adjust='forward'`，各 ~608 行）+ 000001.SH 基准。
- 结果：**21 只全排名、零拒绝**；tier 分档（并列中位数不切组）：
  lead = 002371/600489/601899/603986/688008/688012/688072，mid/lag 各 7 只。
- **OOS IC（horizon=5，70/30 切分，按基准 regime 分解）——诚实结论：四因子在 21 只
  小样本上均无显著预测力，全部标记 `decayed`**（如 momentum in=-0.064 / out=+0.005）。
  这正是样本外失效检查该产出的真话：当前小截面下不把因子排名当 alpha，只当观察层。
- 工件：`/tmp/pf-factor-smoke/factor-rank-20261016.json`（14,229 B，逐字节确定性）。

## 五、实现要点记录

- 因子排名用**并列平均名次**（首次实现用 sorted 位置，并列值拿到任意名次 → tier 分档
  成为排序噪声，已修）；tier 边界不切开并列中位数组。
- `_spearman` 自实现（rank 后 pearson），不引入 scipy 依赖。
- OOS IC 的 factor/forward 配对走**交集**（初版直接索引 KeyError，已修）。

## 六、Review pass 补充（2026-10-19）

- `validate_factor_oos` 循环体末尾一处死分支（`continue` 位于循环体最后一句，无
  效果）在独立复查中移除，无行为变化；详见批次 40 证据报告 Review pass 节。
