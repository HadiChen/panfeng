# 批次 36：候选池构建（v2.1 提前，Step 2–8）

> 权威设计：`docs/v2.1/candidate-pool-construction.md`（Step 1 回放验证已于 2026-10-15 完成）。
> 开工日期：2026-10-18。落位已拍板：B（新建 `panfeng/screening/`）。
> 硬约束：不跑 data sync/init；不改 configs/watchlist.yaml、configs/automation.yaml；
> 不修改 signal_input.py / v2_pipeline.py（设计文档明令）；不引入第二主源。

## 一、范围

| Step | 内容 | 本批状态 |
|---|---|---|
| 2 | 行业映射：index catalog + constituents 反查落库 | ✅ 本批 |
| 3 | L0/L1 工具与测试（分页完整性 fail-closed） | ✅ 本批 |
| 4 | L2 板块排序接线（复用现有 sector 模块，不新建排序器） | ✅ 本批（映射层；强弱排序复用 regime/sector_stage 既有函数） |
| 5 | L3 结构准入接线（复用 structure.py + structure_features，注意限流分批） | ✅ 本批 |
| 6 | 工件契约与不可变性测试 | ✅ 本批 |
| 7 | 开关接入 automation.local.yaml + 进 pre_scan 附加观察池 | ⏳ 划出（见下） |
| 8 | 真实样本验收（连续 ≥3 真实交易日） | ⏳ 时间门 |

**Step 7 划出原因**：进 pre_scan 必须改 `v2_pipeline.py`/`signal_input.py`，设计文档
明令本批不触碰；单独开关联动文件（假开关不做）。在 pre_scan 消费批次中一并接线。
**Step 8 时间门**：连续真实交易日累积，随自动化运行验证（与批次 34 的 oos 任务同期观察）。

## 二、设计要点（对照设计文档 §五/§六/§八）

- L0 `universe.py`：`symbol list` 全集分页（`--limit/--offset`），**total 与实收不符即 blocked**，
  重复 thscode 即 blocked；ST/*ST 按 name、次新按 list_date 标注；universe 快照摘要复用
  `universe_snapshots` 语义（manifest digest 进池工件绑定 point-in-time）。
- L1 `cross_section.py`：排除式不评分——ST/退市/停牌（注入 suspension 集合，来自既有
  `suspension_events` 口径）/当日涨跌停（注入三池集合）/成交额 < 阈值（默认 2 亿，
  可调档）；保留条件 = 任一命中（强势池/龙虎榜/热榜 或 涨幅 ≥5% 且 成交额 ≥2 亿）。
  **换手率/量比/市值不得出现在任何规则中**（数据源不可得，用了即伪造）。
- L2 `sector_map.py`：`index catalog --tag industry|cn_concept` + 逐指数
  `index constituents` 反查；落库 migration `018_sector_memberships.sql` +
  冻结工件（同 as_of 不同内容拒绝覆盖）。闭合 P2-5 残余（行业标注可查）。
- L3：幸存者逐只拉 `market history`（前复权，60–120 日），经
  `panfeng/indicators/structure_features.py` 产特征 → `regime.structure.classify_structure`；
  `unknown`/样本不足 → **不进池**（`insufficient_history` 显式标注，不得当通过）。
- 编排 `pool.py`：任一层 blocked → 整体 blocked，不产残缺池；工件含
  `schema_version/run_id/as_of_date/generated_at/universe_manifest_digest/members/
  rejected_counts/source_status/status/research_only/offline`；同 as_of 幂等重放逐字节一致、
  内容冲突拒绝。池不输出买点/仓位/止损/任何账户动作（对抗测试钉死）。

## 三、文件清单

| 动作 | 文件 |
|---|---|
| Create | `panfeng/screening/__init__.py`、`universe.py`、`cross_section.py`、`sector_map.py`、`pool.py` |
| Create | `panfeng/storage/migrations/018_sector_memberships.sql`（store API 同步接线） |
| Create | `tools/build_candidate_pool.py`（sector-map / build 子命令） |
| Create | `tests/test_candidate_pool.py`、`tests/test_sector_map.py` |
| Evidence | `docs/v2/implementation-plan/evidence/batch-36-candidate-pool-2026-10-18/` |

## 四、验收门（设计文档 §八逐条）

- [x] 任一层 blocked → 整体 blocked，不降级
- [x] 池内每只有合法 structure_stage 或显式 insufficient_history 排除；unknown 不当通过
- [x] 涨停/跌停/停牌/ST 被排除或显式标注不可交易
- [x] 池工件零买点/仓位/止损/账户动作（对抗测试）
- [x] 同 as_of 不同内容拒绝覆盖；相同输入逐字节一致
- [x] 分页完整性断言：total 与实收不符即 blocked（含短页提前拦截）
- [x] 换手率/量比/市值零出现（grep 级对抗测试）
- [x] 真实 index catalog/constituents 冒烟（非交易日可取，不涉行情时点）：catalog 320 条、constituents 29 条、全链 sector-map 2 指数 39 membership 落库 + 工件 + 幂等重放同 digest
- [ ] Step 8 真实样本验收 ⏳ 随自动化运行补档
