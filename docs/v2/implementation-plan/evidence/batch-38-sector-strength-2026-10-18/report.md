# 批次 38 证据：行业轮动与指数增强（P3-1b）

日期：2026-10-18。批次文档：`end-to-end/12-batch-38-sector-rotation.md`。
提交：见 tracker 批次 38 行。

## 一、产出

| 动作 | 文件 | 说明 |
|---|---|---|
| Create | `panfeng/screening/sector_strength.py` | 在库指数强弱排序 + 相关矩阵 + 高潮标记 + 基准确认 + 涨停梯队/龙头集中度 + ETF 注记 |
| Create | `tests/test_sector_strength.py` | 10 项（全离线注入） |
| Edit | `panfeng/strategies/definitions.py` | `sector_rotation_rank` candidate（随批次 37 的 research 定义组注册） |

## 二、数据现实与显式缺口

- `index_daily_bars` 仅 **13 只**（4 宽基 + 9 行业 .TI）；全行业目录（320 .TI）不在库，
  工件 `coverage.note` 显式披露「扩覆盖属独立数据批次」。
- `limit_up_pool` **无板块列**：龙头集中度的板块归属改为**可注入映射**（批次 36
  sector_memberships 工件），缺席 → `sector_attribution: "unavailable"` 不猜；梯队集中度
  （`continue_day_cnt`）无需归属、直接真实可算。
- 回测引擎不可交易 ETF/指数（engine.py 只允许 daily_bars 股票），轮动回测划出；ETF
  部分仅研究注记 + `data_gap` 字段。

## 三、验收门逐条

| 验收门 | 证据 |
|---|---|
| 排序可复算 | `test_sector_strength_ranks_by_relative_strength`（RS 公式测试内独立复算） |
| stage unavailable fail-closed | `test_insufficient_history_row_is_unavailable_not_dropped`（行级标注，不崩整池）；全部不可用 → 整体 blocked（`test_all_unavailable_rows_block_the_artifact`） |
| 高潮标记 / 基准确认 / 相关矩阵 | chase_risk（acceleration_climax）；基准 retreat → `risk_off: true`（`test_benchmark_confirmation_risk_off_on_retreat`）；20d pearson 对称+对角 1（`test_correlation_matrix_...`） |
| 防假主线 | 涨停梯队（≥2 占比/最高连板）+ 板块 Top1 占比（注入归属）；无归属 → unavailable（`test_leader_concentration_...`） |
| 覆盖缺口披露 | `coverage.note` + ETF `data_gap` 字段（工件级） |
| observation-only/幂等/冲突拒绝 | `test_sector_strength_artifact_is_frozen_and_observation_only`（逐字节重放 + `sell` 注入拒绝 + 篡改拒绝） |
| 换手率/量比/市值零出现 | `test_forbidden_vocab_never_appears_in_sector_strength`（grep 级） |
| registry candidate 门禁 | `test_research_definitions_registered_as_candidates`（批次 37 测试覆盖两定义） |
| 真实冒烟 | 见下节 |

## 四、真实数据冒烟（2026-10-18 跑，数据截至 2026-10-16）

- 输入：在库 13 指数全量日线、2026-10-16 真实涨停池（**95 家**）、在库 7 只 ETF、
  归属映射 = 批次 36 冒烟 2 指数 39 membership。
- 结果：**12 个非基准指数全部 rank，且全部 `retreat`**（与 2026-10-16 板块退潮的真实
  市场状态一致——正是 P0 阶段「0 动作根因」的板块环境）；基准 `risk_off: true`；
  梯队 ≥2 板 9 家（9.47%）、最高 **11 连板**；相关矩阵 13×13 available；7 只 ETF 注记。
- **如实披露**：`sector_top1_share: 1.0` 系归属覆盖太薄（冒烟图仅 2 指数，涨停 95 家中
  仅 1 只被归属），是**覆盖缺口不是市场结论**；全行业归属落地后该字段才有含义。
- 工件：`/tmp/pf-sector-strength-smoke/sector-strength-20261016.json`（12,480 B，
  load fail-closed 校验通过，逐字节确定性）。

## 五、实现要点记录

- 首版把排序后的 `ranked` 列表丢弃、返回了插入序 `rows`（rank 字段正确但行序未排），
  已修为排名优先重建元组。
- `classify_sector_stage` 输入用轻量 `_SeriesLike` 承载（免 pandas 行对象），RSI14 缺失
  走 unknown 不 fail-open。
- mypy 两处生成器类型错误（int|None 混入 bool 求和）改为先过滤再聚合。
