# 批次 36 证据：候选池构建（v2.1 提前，Step 2–6）

日期：2026-10-18。批次文档：`end-to-end/10-batch-36-candidate-pool.md`。
权威设计：`docs/v2.1/candidate-pool-construction.md`。提交：见 tracker 批次 36 行。

## 一、产出

| 动作 | 文件 | 说明 |
|---|---|---|
| Create | `panfeng/screening/__init__.py` `universe.py` `cross_section.py` `sector_map.py` `pool.py` | L0–L3 分层 + 编排 |
| Create | `panfeng/storage/migrations/018_sector_memberships.sql` | 反查落库表（PK 含 as_of/thscode/sector） |
| Create | `tools/build_candidate_pool.py` | `sector-map` / `build` 两个子命令 |
| Create | `tests/test_candidate_pool.py`（14 项）、`tests/test_sector_map.py`（6 项） | 全部注入 runner 离线运行 |

## 二、验收门逐条（批次文档 §四）

| 验收门 | 证据 |
|---|---|
| 任一层 blocked → 整体 blocked，不降级 | `test_pool_without_sector_map_is_blocked_not_partial`（sector_map 缺失 → status=blocked、members=()、不产出残缺池）；cross_section blocked 同样短路返回 |
| structure_stage 合法或显式排除 | `test_pool_structure_admission_and_history_gate`：trend_extension 入池；UNKNOWN → `structure_unknown` 计数；history 空/缺特征 → `insufficient_history` 计数（`_missing` 空列表安全） |
| 涨停/跌停/停牌/ST 排除 | `test_screen_excludes_st_suspended_and_limit_up`、`test_screen_zero_turnover_row_counts_as_suspended`；跌停对称排除（`limit_down_untradeable`） |
| 池工件零动作字段 | `validate_pool_is_observation_only` 深度 ≤6 walk；注入 `final_actions`/`buy` 即 `CandidatePoolBlockedError`（对抗测试） |
| 同 as_of 幂等、冲突拒绝 | `test_pool_artifact_is_observation_only_and_frozen`（逐字节一致 + 篡改 `research_only=False` 拒载）；CLI 端 sector-map/pool 工件落盘前与既有文件比对，不同内容 `immutable ... conflict` 拒绝 |
| 分页完整性 | `test_universe_total_drift_is_blocked`（total 漂移）、`test_universe_short_page_is_blocked_not_truncated`（**短页提前拦截**，不再等到重复/截断）、`test_universe_duplicate_code_is_blocked`、overshoot 显式拒绝 |
| 换手率/量比/市值零出现 | `test_turnover_rate_and_market_cap_never_appear`（grep 级源码断言，设计 §八） |
| 真实 index catalog/constituents 冒烟 | 见下节 |
| Step 8 真实样本验收 | ⏳ 时间门（连续 ≥3 真实交易日，随自动化补档） |

## 三、真实冒烟（2026-10-18，周日，静态映射不涉行情时点）

1. **`index catalog --tag industry`**：320 条，首条 `{"thscode": "881101.TI", "name": "种植业与林业"}`。
2. **`index constituents --thscode 881101.TI`**：29 条，首条 `{"thscode": "000713.SZ", ...}`。
3. **全链路 `sector-map` 子命令**（临时 root，`--max-indices 2`）：
   `{"indices": 2, "memberships": 39, "db_inserted": 39, "digest": "sha256:eb0b43ea..."}`
   —— 工件 + DuckDB `sector_memberships` 均落盘。
4. **幂等重放**：再次运行同参 → 同 digest、`db_inserted: 0`、库仍 39 行。

## 四、实测修正的实现偏差（与设计文档差异，均有记录）

1. **CLI 信封解包按实测形状**：hithink CLI 输出为
   `{"ok": bool, "data": {"item": [...]}, "meta": {"count": N}}`（列表键 `item` 单数、
   count 在 `meta.count`），`_unwrap_cli_envelope` 按此解包；非信封 payload 原样透传。
2. **L3 特征输入改读冻结 `daily_bars`**（设计文档原文「逐只拉 market history」）：
   前复权日线已在库内且带 provenance，比运行时再拉更 point-in-time 安全，也不受
   HithinkClient 限流影响；`build_structure_feature_snapshot` 特征语义与决策链完全同源。
3. **migration 编号**：设计文档 §七 预写 `016_candidate_pools.sql`（仅当需独立表）未采用——
   池工件为文件工件（复用 universe_snapshots 语义绑定 digest），落库的是 sector 反查表
   `018_sector_memberships.sql`（017 已被批次 34 operations_metrics 占用）。
4. **`--max-indices` 前移**：截断在 `build_sector_map` 内部生效（constituents 抓取前），
   而非抓完 320 个指数后再切——否则冒烟一次要 ~11 分钟（320 × ~2s/个，实测）。
5. **`build` 子命令自动加载同 as_of 的 sector-map 工件**：存在即加载、缺失传 None
   （池 blocked fail-closed，原因 `sector_map not provided`），Step 8 验收可先 sector-map 后 build。

## 五、状态

- Step 2/3/4（映射层）/5/6：✅ 本批（板块强弱排序复用 regime/sector_stage 既有函数，未新建排序器）。
- Step 7（automation.local.yaml 开关 + pre_scan 附加观察池）：⏳ **划出**——进 pre_scan
  必须改 `v2_pipeline.py`/`signal_input.py`，设计文档明令本批不触碰；在 pre_scan 消费批次一并接线。
- Step 8（真实 ≥3 交易日验收）：⏳ 时间门。
