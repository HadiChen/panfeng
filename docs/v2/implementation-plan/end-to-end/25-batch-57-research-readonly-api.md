# 批次 57：研究族只读端点（UI 优化批次 C-1，后端）

> 来源：`docs/business-review/2026-10-30-ui-overhaul-analysis.md` §补充（批次 C-1）、§补充三。
> 前置：批次 55（antd 6 换库）✅、批次 56（决策工作台重构）✅。
> 本批只做**后端只读端点**，不动前端页面（前端可视化属批次 C）。
> 纪律：文档先行、红灯→绿灯、fail-closed、GET-only、UI 通过不关闭任何业务待办。

## 一、背景与目标

实测结论（分析文档 §补充）：策略族研究层——因子截面、行业轮动、ML 就绪、事件日内门——
**dashboard API 零覆盖**，22 个端点里没有任何 factor / rotation / ml / event 端点。
三族候选不进每日决策报告（2026-10-28 close 8 个候选 `strategy_id` 全是 `watch_or_reject`
基线族），走独立 CLI 工件。换 UI 库解决不了这块：**必须先加后端只读端点，前端才有东西可画。**

本批目标：把已有研究族工件以**只读、可审计、fail-closed**的方式暴露为 v2 GET 端点，
供批次 C 的四个研究 tab 直接消费。所有数值**原样透传冻结工件**，不重算、不插值、不推断。

## 二、端点清单与契约（7 个，全部 GET）

统一前缀 `/api/v2/research`。错误体沿用 `ErrorResponse`（code/message/request_id）。
写方法由现有 `v2_write_methods_rejected` 兜底 405（`/api/v2/{v2_path:path}` 通配已覆盖）。

### 1. `GET /api/v2/research/factor-ranking`

- 工件：`data/reports/factors/<YYYY-MM-DD>/ranking.json`（实测 2026-10-22：5362 行 × 12 因子）
- 参数：
  - `date`：可选。合法 `YYYY-MM-DD`；缺省取**最新可用日期目录**（目录名必须严格匹配日期格式）。
  - `top`：可选，默认 50，取值 1–500；越界 → 422。
  - `sort`：可选，`<factor_name>` 或 `<factor_name>:asc|:desc`，默认 `momentum_20d:desc`。
    因子名必须在工件实际出现的因子集合内（**不硬编码白名单**——工件加因子自动生效）；
    不在集合内 → 422。
  - `evidence_status`：可选，按行状态过滤（完整/部分/不足），不在工件出现集合内 → 422。
- 响应 `FactorRankingResponse`：
  `as_of_date`、`family`、`schema_version`、`status`、`blocked_reason`（None 直显）、
  `rejected_counts`、`factor_names`、`total_rows`、`returned_rows`、`truncated`、
  `sort_by`、`sort_direction`、`rows[]`
  - `FactorRankingRow`：`thscode`、`factor_values`（dict）、`factor_percentiles`（dict）、`evidence_status`
- 排序口径（写进测试）：`None`/缺失值**恒排末尾**（不填默认值）；数值降序时 None 最后。
  5362 行不全推前端：`truncated = total_rows > returned_rows`。

### 2. `GET /api/v2/research/rotation-ranking`

- 工件：`data/reports/rotation/<YYYY-MM-DD>/industry-ranking.json`（实测 333 行业）
- 参数：`date`（同 1）、`top`（默认 200，1–1000）、`tier`（可选，按 tier 过滤）
- 响应 `RotationRankingResponse`：
  `as_of_date`、`run_id`、`family`、`schema_version`、`status`、`blocked_reason`、
  `research_only`、`offline`、`composite_score`（**None 逐字直显**）、
  `composite_note`、`scope_note`、`coverage`、`tier_counts`、`total_rows`、
  `returned_rows`、`rows[]`、`replay`
  - `RotationRankingRow`：`thscode`、`name`、`rank`、`tier`、`dimension_values`、
    `dimension_percentiles`、`reason_codes`、`evidence_status`
  - `RotationReplaySummary`：`total_return`、`max_drawdown`、`rebalance_count`、`turnover`、
    `trade_count`、`equity_curve`（**抽样**，见下）、`equity_curve_sampled`(bool)、
    `scope_note`、`skipped_count`
- `equity_curve` 实测 1157 点：端点默认**等距抽样到 ≤ 366 点**（保留首尾），
  `equity_curve_sampled=true` 标明已抽样，`?full_equity_curve=true` 返回全量。
  抽样不插值、不改数值，只挑点。

### 3. `GET /api/v2/research/stop-baseline-replay`

- 工件：`docs/v2/implementation-plan/evidence/stop-baseline-replay-*/replay-results.json`
  （目录按后缀日期取最新）
- 参数：`include_positions`（默认 false）
- 响应 `StopBaselineReplayResponse`：`experiment_id`、`entries_replayed`、`symbols`、
  `date_range`、`market_regime`、`baseline_keys`、`baselines[]`、`positions`（include 时）
  - `BaselineSummary`：`key`、`positions`、`exit_signals`、`horizon_exits`、`net_pnl`、
    `wrong_exit_count`、`wrong_exit_fraction`、`sold_too_early_count`、
    `sold_too_early_fraction`、`avg_extra_loss_vs_fixed2_bps`（None 直显）、`execution_failures`
  - `StopBaselinePosition`：`baseline`、`segment`、`symbol`、`entry_date`、`entry_price`、
    `size`、`entry_regime`、`group`、`exit_date`、`exit_price`、`exit_reason`、`net_pnl`、
    `wrong_exit`、`sold_too_early`、`post_exit_min_low_10d`

### 4. `GET /api/v2/research/walk-forward`

- 工件：`docs/v2/implementation-plan/evidence/walk-forward-*/report.json`
- 响应 `WalkForwardResponse`：`strategy`、`strategy_version`、`benchmark_symbol`、`mode`、
  `research_only`、`schema_version`、`tradable_symbols`、`groups_by_symbol`、`selection`、
  `aggregate`（原样透传）、`segments[]`
  - `WalkForwardSegment`：`label`、`start`、`end`、`trade_count`、`win_rate_pct`、
    `total_return_pct`、`max_drawdown_pct`、`net_pnl`、`profit_factor`、`strategy_params`、
    `data_limitations`（缺字段 → None，不猜）
  - 段级字段从 `segment.performance` / `segment.summary` / `segment.data` 提取，
    **提取不到就是 None**（fail-closed，不补默认）。

### 5. `GET /api/v2/research/ml-readiness`

- 工件：`docs/v2/implementation-plan/evidence/*/ml-readiness-*.json`
  （实测存在多份：batch-41、batch-50；按 `(as_of_date, generated_at)` 取最新）
- 响应 `MlReadinessResponse`：`as_of_date`、`run_id`、`schema_version`、`research_only`、
  `offline`、`generated_at`、`ready`、`failed_gates`、`feature_mode`、`features`、
  `model_status`、`discrimination`（`auc_mean`/`auc_min`/`aucs`/`verdict`/`passed`/
  `lift_mean`/`failed_checks`/`permutation_verdict`，缺则 None）、
  `folds[]`（`fold`/`train_start`/`train_end`/`test_start`/`test_end`/`n_train`/`n_test`/
  `n_train_positives`/`n_test_positives`/`purge_days`/`embargo_days`）、
  `label_definition`、`future_leakage`、`overfit`、`constraint_boundaries`
- 纪律：模型**未过 OOS 门、research-only 永不 eligible** 是事实，端点只直显，
  不做任何"是否可用"推断；`model_status` 原样透传。
  - ⚠️ 2026-11-14 更正：这句里「未过 OOS 门」是当时的工件表述。当前最新冻结
    工件为 batch-50 rank 运行（`ready=true`、`auc_mean=0.563 ≥ 0.52`，AUC 门已过），
    未过项是 `discrimination_gate` 的 `top_quantile_lift`；`passed=false`、
    `model_status="enabled but insufficient signal: research-only"` 的结论不变。
    **端点「只直显、不推断」的纪律不变**，但前端置顶声明已改为由响应字段驱动
    （见 `web/src/pages/ResearchPage.tsx`），不再硬编码这句会过期的结论。

### 6. `GET /api/v2/research/event-gates`

- 工件：`docs/v2/implementation-plan/evidence/event-family/data-feasibility/hithink-capabilities.json`
  （95 条能力清单）+ 同目录 README（只作来源标注，不解析md）
- 响应 `EventGatesResponse`：`source`、`capability_count`、`capabilities[]`
  （`id`/`command`/`window`/`paging`，其余原样透传）、`task_gate_status`（见下）、`note`
- `task_gate_status`：事件日内族**无日更工件**（Task 0 硬门 + Task 1–6 时间门的状态没有
  落盘工件），因此门状态一律 `"unknown"` 并附 `missing_artifact_note`，
  **绝不猜"已开/未开"**。这是 fail-closed 的显式声明，不是缺陷。

### 7. `GET /api/v2/research/attribution/{kind}`

- `kind` ∈ `rejection` | `trend-regime` | `silence-window`；其它值 → 422
- 工件映射：
  - `rejection` → `rejection-attribution-*/attribution.json`
  - `trend-regime` → `trend-regime-attribution-*/attribution.json`
  - `silence-window` → `silence-window-*/silence-window.json`
- 参数：`records`（默认 false，是否返回明细数组）
- 响应 `AttributionResponse`：`kind`、`source`、`artifact_dir`、`summary`（原样透传）、
  `record_count`、`records`（可选）

## 三、fail-closed 纪律（照批次 35 模式，逐条入测试）

1. **GET-only**：写方法 405（现有通配守卫已覆盖，补 research 路径断言）。
2. **路径约束**：所有工件解析后必须 `relative_to(root)`，目录名必须匹配白名单正则
   （`^\d{4}-\d{2}-\d{2}$` 或已知 evidence 前缀 + 日期后缀）；`..`、绝对路径、空段 → 422。
3. **摘要校验**：存在 `<file>.sha256` sidecar 时必须与内容 SHA-256 一致，不符 → 422
   （实测 `rotation/2026-10-22/industry-ranking.sha256` 存在；factors 无 sidecar → 视为
    legacy，不误报）。
4. **标志校验**：工件自带 `research_only` / `offline` 字段时必须是 `true`，否则 422；
   字段不存在时不猜（research 工件不强制要求带该字段）。
5. **非法 JSON / NaN/Infinity**：`parse_constant` 拒绝非有限数，解析失败 → 422。
6. **缺失即 404**：工件或日期目录不存在 → 404（`artifact_missing`），不返回空壳。
7. **参数越界即 422**：`top`、`sort`、`kind`、`date`、`tier`、`evidence_status`。
8. **不暴露绝对路径**：错误消息走 `_safe_message` 消毒（现有机制）。

## 四、文件清单

**新增**
- `panfeng/dashboard/research_schemas.py` — 7 组响应 DTO + 行/子结构（Pydantic v2）
- `panfeng/dashboard/research_api.py` — `ResearchArtifactStore`（root-confined 加载 +
  sidecar 摘要 + 标志校验）、`ResearchProjectionService`（7 个投影方法）、错误层级
- `tests/test_dashboard_research_api.py` — 红灯测试（正常 + 对抗）

**修改**
- `panfeng/dashboard/config.py` — 增加 research 工件根：`factor_reports_root`、
  `rotation_reports_root`、`evidence_root`（全部 `project_root` 之内，构造时校验相对性）
- `panfeng/dashboard/api.py` — 注册 7 个 v2 路由 + `install_service_error_mapping` 增加
  research 错误映射（missing 404 / invalid 422 / not_found 404）
- `web/openapi.json` — `tools/export_dashboard_openapi.py` 重导出
- `web/src/api/schema.d.ts` — `pnpm api:types` 重生成

**不动**（本批范围外）
- 前端页面/组件（批次 C）；`web/src/api/client.ts`（批次 C 再加消费方法，
  client.test.ts 的 GET-only 源码守卫本批不受影响）

## 五、验收

1. `pytest tests/test_dashboard_research_api.py` 全绿（红灯先行：实现前必须失败）。
2. 7 个端点对**真实工件**（2026-10-22 因子/轮动、evidence 四类）返回预期字段，
   数值与工件逐字段一致（测试内独立读工件复算，不硬编码期望值）。
3. 对抗测试全绿：篡改摘要 422、路径穿越 422、非法 sort/kind/date/top 422、
   research_only=false 422、缺工件 404、写方法 405。
4. `ResearchProjectionService` 不写任何文件、不建表、不开网络连接（只读）。
5. openapi 重导出 + `schema.d.ts` 同步；`rspack build` / `rstest` / `tsc -b --noEmit` /
   `biome check` 全绿（前端本批无功能改动，只类型同步）。
6. 后端全量 `pytest` 不回归；`ruff format/check` + `mypy` 只对改动文件跑。
7. 批次文档补「执行记录与验收」、tracker 追加段落、memory 落盘，干净 commit。

## 六、边界

- 本批**只做后端**，前端四 tab 属批次 C。
- 库表端点（`market/daily-bars`、`sectors`、`indicators`、`ops/*`、`account/*`、
  `reviews/anomalies`）与**复盘聚合统计**（MFE/MAE，唯一的新计算逻辑）量级独立，
  另立批次 58（C-1b），本批不做。
- 不做任何服务端新计算：抽样只挑点不插值；排序只排现有值；缺失恒 None。
- 不新增依赖、不改冻结工件、不改 `configs/automation.yaml` / `watchlist.yaml`。

## 七、执行记录与验收

### 验收结果（2026-10-30）

| # | 验收项 | 结果 |
|---|---|---|
| 1 | `pytest tests/test_dashboard_research_api.py` | ✅ **19 passed**（红灯先行：模块不存在时 ImportError，实现后全绿） |
| 2 | 7 端点对真实工件字段一致 | ✅ 实测跑通：因子 5362 行 / 轮动 333 行业 / 五基线 / 5 段 walk-forward / ML（3 折，auc_mean 0.563）/ 95 条能力 / 三类归因 |
| 3 | 对抗测试全绿 | ✅ 详见下表 |
| 4 | 只读（不写文件/不建表/不联网） | ✅ service 只做 `read_bytes` + `json.loads` |
| 5 | openapi + schema.d.ts + 前端链 | ✅ 纯增量（+18 schema / +7 path，零删除）；build / rstest 72 / tsc / biome 全绿 |
| 6 | 后端全量不回归 + ruff/mypy | ✅ **3483 passed**（+19）；ruff format+check、mypy 对改动文件全绿 |
| 7 | 文档/tracker/memory/commit | ✅ 本批 |

### 对抗测试清单（19 条中的 11 条 fail-closed）

| 用例 | 断言 |
|---|---|
| `test_research_endpoints_are_get_only` | POST/PUT/PATCH/DELETE → 405（含 `/attribution/{kind}` 路径） |
| `test_factor_ranking_rejects_invalid_parameters` | 10 组非法参数：日期带时间/斜杠/`../`/编码穿越、`top` 0/501/非数字、未知排序因子、非法方向、未知 evidence_status → 全部 422 |
| `test_factor_ranking_missing_date_is_404_not_empty_shell` | 合法格式但无工件 → 404 `artifact_missing`（不返回空壳） |
| `test_rotation_ranking_rejects_tampered_sidecar_digest` | 伪造 `.sha256` → 422 `artifact_invalid` |
| `test_rotation_ranking_rejects_non_research_artifact` | `research_only=false` → 422 |
| `test_research_artifacts_reject_malformed_json_and_non_finite_numbers` | 坏 JSON / `NaN` → 422（`parse_constant` 拒绝非有限数） |
| `test_attribution_rejects_unknown_kind_and_missing_artifact` | 未知 kind → 422；工件被移走 → 404 |
| `test_missing_evidence_artifacts_are_reported_not_guessed` | 清空 evidence 下工件 → 四个端点全 404，不猜默认值 |

### 实现过程中的三处形状修正（真实工件驱动的返工）

1. **归因三类工件结构完全不同**（rejection = `summary` + `candidate_records`；
   trend-regime = `purpose`/`segments`/`reproduction_sanity`；silence-window =
   `market_anchor`/`live_observation`）。最初按"固定取 summary + candidate_records"
   实现，真实工件下 trend-regime / silence-window 的 summary 是**空 dict**。
   改为：工件自带 `summary` 就用它，否则顶层非列表键值整体透传；明细数组按
   "顶层第一个元素全为 dict 的 list" 识别并回传 `records_key`（缺失就是 `None`）。
   **教训：端点 DTO 不能假设工件有统一形状，先 dump 全部真实样本再定 schema。**
2. **`baseline_keys` 字典序**：`close_below_ma20` < `close_below_ma5`（字符序），
   测试按数字序写期望是错的，改测试。
3. **mypy 类型窄化**：`payload.get(k) if isinstance(payload.get(k), dict) else {}`
   这种二次取值的写法 mypy 无法窄化（31 处报错）。统一收敛为
   `_mapping/_sequence/_flag/_optional_text/_version/_length` 六个类型化辅助函数，
   代码更短且类型干净。

### 边界声明

- 本批未动任何前端页面（前端四 tab 属批次 C）。
- 库表端点与复盘聚合统计（MFE/MAE）另立批次 58（C-1b）。
