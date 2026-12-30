# Panfeng 系统同一性与旧版遗留清理方案

> 状态：**口径已生效**（2026-12-31 老大拍板）；**安全批已执行**（`cleanup/system-identity` 分支，见 §9）；指标口径 / 接口 / 不可逆数据删除批待单独审批。
> 权威性：本文是「系统只有一套、v2 是 v1 的升级、不存在 v1/v2 并行系统」的唯一口径来源。仓库内历史文档、代码注释、提交记录中与本文冲突的“v1/v2 两套系统 / 并行 / 回退 v1”表述，一律按本文解释，不再作为现状依据。
> 适用范围：仓库全部代码、文档、配置、数据、前端与接口。

---

## 1. 唯一口径（拍板结论）

1. **系统只有一套。** 历史名称“v2”指 2026-09 完成的架构升级之后的现行系统，仍沿用为目录/接口/工件的命名；**它不是与 v1 并行的第二套系统**，仓库里也不存在第二套在生产链上运行的决策系统。
2. **v2 是 v1 的升级。** v1 是早期实现。升级过程中被现行系统继续使用的代码、规则、数据表、工件、脚本，**一律属于现行系统**（下称“共享组件”），不得再称“v1”，也不得按旧口径去改或删。判据只有一条：**它是否在现行生产调用链上，或是现行只读投影/复盘的输入**；在，就是现行系统。
3. **只有两类东西允许保留“v1”字样**：
   - 已退役、无任何现行依赖的旧实现/旧数据（删除前的退役清单，见 §5、§6）；
   - 不可改写的**历史证据/变更记录原文**（保留原文供审计，阅读时按本文口径理解）。
4. **以下“v1/v2”不是代际含义，不要改名**：
   - HTTP 路由前缀 `/api/v1/*`、`/api/v2/*`——接口版本号；
   - 工件字段 `schema_version`——数据结构版本（当前决策工件为 `schema_version=2`，复盘工件为 `1`）；
   - 目录 `docs/v2/`、`data/reports/v2/`——历史路径名，改名破坏文档链接、回放与历史引用，保留并在文档中说明；
   - 已持久化的历史标识串（如策略定义 id `v2_trend_structure`、`v2_setup_evaluator`）——兼容键，不改值。
5. **现行决策唯一来源**：`tools/heartbeat.py → panfeng/automation/heartbeat.py → run_v2_decision / v2_pipeline → data/reports/v2/<run_id>/report.json`。`final_actions` 只来自它；任一环节失败即 fail-closed 空动作，**没有回退到旧 scan 的路径**（`tests/test_v2_production_chain.py` 钉死）。
6. **共享组件行为冻结原则**：归入现行系统的旧文件（尤其盘前取证预扫）只做归位、改名、补文档，**不改选股/排序/取证行为**。改动这些文件的行为会改变 probe 名单 → 改变 `sector_sync` / `intraday_vwap` 证据覆盖 → 改变决策，必须单独立项做对照验证，不属于“磨平歧义”。

---

## 2. 实测盘点（2026-12-31）

| 面 | 结论 | 数据 |
|---|---|---|
| 唯一决策链 | heartbeat 每轮 `build_signal_input` → prescan → 盘中 probe → `signal-input-final.json` → 决策引擎 → v2 工件 | 产物 `data/reports/v2/` 377 个目录，其中决策 `report.json` 325 份，全部 `schema_version=2` |
| 旧日报（v1） | 已停产（2026-09-15 12:50 最后写入） | `data/reports/daily/` 15 个交易日、383 个文件（253 json / 130 md）、19 MB；含 `schema_version=1` 报告 123 份、快照 123 份、复盘 7 份 |
| 旧 DB 索引表 | 两张纯 v1 表 + 一张共享表 | `report_runs` 136 行（2026-08-24~09-15）；`signals` 470 行（2026-08-28~09-15）；`daily_reviews` 1377 行（1370 行指向 `data/reports/v2/` 现行复盘工件，7 行指向 `data/reports/daily/` 旧复盘） |
| 历史运行目录 | 升级前（≤2026-09-15）与现行（≥2026-09-16）共存 | `data/reports/automation/` 506 个 run 目录：升级前 132 个（1190 文件 / 17.2 MB，其中 93 个含旧终扫 `signal-scan.json`），现行 374 个 |
| 盘前预扫 | 仍在现行心跳链上 | 每轮跑 `tools/signal_scan.py`（`strategies/rules.py`），产出 `signal-scan-pre.json`，只用于选 probe 名单；最新 12-30 运行目录仍在产出 |
| 共享复盘 | 现行 v2 复盘写入旧名表 `daily_reviews` | `tools/review_signals_v2.py` 写 index；`/api/v2/reviews/mfe-mae`、`/api/v2/reviews/anomalies` 读它 |
| 旧代码入口 | 旧日报/旧复盘/旧兼容层仍在仓库，但无现行生产调用方 | 见 §5；42 个测试文件涉及旧模块/旧接口，需逐项改或删 |

---

## 3. 共享组件 → 归入现行系统（保留，行为冻结）

| 组件 | 位置 | 现行用途 | 处置 |
|---|---|---|---|
| 盘前取证预扫（prescan） | `panfeng/strategies/rules.py`（`scan_symbol`/`scan_records`）；`tools/signal_scan.py`；`panfeng/automation/heartbeat.py` 的 `select_probe_candidates` / `_expand_sector_probe_codes`；`tools/analyze_symbol.py` | 每轮按日线特征排 probe 候选（≤5 只）+ 全评估板块的 core probe，去做 `a_share_intraday_probe.py` 双源取证；产物 `signal-scan-pre.json` 影响 `sector_sync`、`intraday_vwap` 等证据，**不直接产生交易动作** | **保留，行为冻结**。改称“盘前取证预扫”；§6 做改名与去“signal/交易信号”语义词。规则口径冻结，不作为策略改动入口 |
| probe 工件加载器 | `panfeng/reports/snapshot.py::load_probe_artifact` 及其依赖（`LocalArtifact`、probe 校验函数） | `signal_input.py:63`、`heartbeat.py:66` 用于校验/读取 probe 工件 | **保留**，从旧报告模块抽出到独立模块（§7 Phase 1），校验行为逐字节不变 |
| 板块阶段分类 | `panfeng/regime/sector_stage.py` | prescan、setup 评估、v2 管道共用（含 `repair_watch`） | **保留**，唯一真源；`rules.py:51` 手抄 `SECTOR_STAGES` 后续改为引用 |
| 复盘引擎与现行入口 | `panfeng/reports/review.py`、`tools/review_signals_v2.py`；`tools/review_signals.py` 中被复用的 5 个 helper（`_coerce_sql_date`、`_coerce_sql_datetime`、`_finite_positive_float`、`_load_trading_dates`、`_string`） | 对 v2 close 报告生成复盘工件到 `data/reports/v2/<run>/reviews/` 并写 `daily_reviews` 索引 | **保留**。先抽 helper 到 `panfeng/reports/review_support.py`，再删旧 `tools/review_signals.py` |
| `daily_reviews` 表 | DuckDB `daily_reviews`（1377 行） | 现行 v2 复盘索引（1370 行）+ `/api/v2/reviews/*` 聚合 + ops 指标读取 | **保留为现行共享表**（表名为历史命名，不改名）；仅删 7 条 v1 行（§5.3） |
| 策略定义与注册表 | `panfeng/strategies/definitions.py` 的 `SETUP_DEFINITIONS`、`registry.py` | 现行形态注册表 | **保留**；`V1_DEFINITIONS`/`V2_DEFINITIONS` 是历史登记项，仅在 §6 改名，不参与决策 |
| 信号候选适配视图 | `panfeng/reports/signal_candidate.py` | prescan 输出在心跳侧的唯一解析点 | **保留**，随 prescan 一起更名/注释，结构兼容 |
| 现行决策工件与投影 | `panfeng/automation/v2_pipeline.py`、`v2_decision.py`、`panfeng/reports/decision_bundle.py`、`panfeng/dashboard/decision_api.py`、`data/reports/v2/` | 唯一决策生成、存储、只读投影（`/api/v1/decisions*` 是现行决策 API 的接口版本前缀） | **保留**，不动业务字段与规则 |

**职责纪律（写入评审清单）**：`panfeng/strategies/rules.py` 是盘前取证预扫器，**不是策略规则的第二实现**；策略/板块准入口径的唯一生效点是 `panfeng/strategies/setup_evaluator.py` + `panfeng/automation/v2_pipeline.py`。不得把 v2 的板块门同步进 `rules.py`，也不得把 `rules.py` 的输出当成交易信号。2026-12-30 在 `rules.py` 上叠加的板块门、`sector_repair` 泛候选等改动（提交 `00275a2`）属于**角色外修改**：它们会改变 probe 名单从而影响取证覆盖，不因落在 prescan 文件里就自动成为策略口径；是否保留/回退按 probe 覆盖对照与评审记录另案处理（评审意见：不建议原样保留；若回退，不在本清理批混做）。

---

## 4. 「v1 历史遗留数据」的界定

本文所称“v1 历史遗留数据”**只指**：仍会进入现行系统读路径、但格式/语义属于旧代际、且无法直接为现行系统所用的数据（旧日报、旧索引表、旧路由页面的数据源）。

**不属于**此类的：
- **共享组件正在读写的数据**（如 `daily_reviews` 的 v2 行、`data/reports/v2/`）——属于现行数据；
- **已冻结、不被任何现行路径读取的历史审计档案**（`data/reports/automation/` 中 2026-09-15 以前的 run 目录）——处置为只读归档，见 §5.4（删除会破坏不可变审计与证据链）；
- **备份文件**（`data/panfeng.duckdb.bak-*`、`data/backups/`）——不是数据源，不在清理范围；
- **2026-08~09 的研究类产物**（`data/reports/backtest-smoke.*`、`data-coverage.*`、`facts-audit-*`）——与代际切换无关，保持不动。

---

## 5. 退役资产清单（无现行依赖 → 删）

### 5.1 旧代码 / 工具 / 脚本

| 资产 | 现状 | 处置 |
|---|---|---|
| `tools/daily_report.py` | 旧日报 CLI，唯一调用 `build_report_snapshot`/`index_daily_report` | 删 |
| `panfeng/reports/daily.py` | 旧日报 DTO 构造，无现行调用方 | 删 |
| `panfeng/reports/snapshot.py` | 旧报告快照 + 信号加载 + probe 加载器混合；仅 `load_probe_artifact` 被现行使用 | Phase 1 先抽 probe 加载器到 `panfeng/reports/probe_artifact.py`，其余整文件删；对应 `tests/test_report_snapshot.py` 仅保留 probe loader 用例并改导入 |
| `panfeng/reports/compat.py` | v1 单向兼容适配器，仅 `tests/test_v1_compat.py` 引用 | 删文件与测试 |
| `tools/review_signals.py` | 旧日报复盘编排；被 `review_signals_v2.py` 借 5 个私有 helper | Phase 1 抽 helper 到 `panfeng/reports/review_support.py` 并改导入，随后删整个旧 CLI |
| `panfeng/reports/__init__.py` 旧导出 | 导出旧日报/快照构建函数 | 随删改移除导出，只留现行报告辅助 |
| `scripts/panfeng-scheduler.sh:97` | close() 里调 `tools/daily_report.py`（该 launchd 未加载，是死脚本） | 删该行；其余调度说明另随实际调度入口清理 |
| `panfeng/dashboard/service.py`、`panfeng/dashboard/artifacts.py` | 只服务 `/api/v1/reports*` 旧接口；`artifacts.py` 路径常量 `data/reports/daily` | 删（先迁移 `review_api.py` 需要的 `_require_relative_path` helper 到中性位置） |
| `panfeng/dashboard/repository.py` | `ReadOnlyReportRepository` 查 `report_runs`/`signals`/`daily_reviews`；被旧 reports API 与 `/api/v2/ops/runs` 复用 | 删 `report_runs`/`signals` 查询方法与旧接口依赖；若 `/api/v2/ops/runs` 改读 v2 工件或下线（见 5.2），整文件可删 |
| `panfeng/ops/metrics.py` 的 `signals` 查询 | v2 运维指标 `candidate_count`/`executable_count` 查的是 v1 `signals` 表（停在 09-15） | 删表前改为从 v2 close 报告的 `strategy_candidates`/`position_actions` 派生，或显式 `source_absent`；不得保留“v2 接口读 v1 表” |

### 5.2 接口与前端

| 资产 | 现状 | 处置 |
|---|---|---|
| `/api/v1/reports`、`/api/v1/reports/latest`、`/api/v1/reports/{id}`、`/api/v1/reports/{id}/reviews`、`/api/v1/reports/{id}/data-quality`、`/api/v1/reviews/{review_id}` | 旧日报/旧复盘接口，数据源 `report_runs`/`signals`/`daily_reviews` 旧行 + `data/reports/daily` | 删路由、response model 与测试；**不要动** `/api/v1/health`、`/api/v1/meta`、`/api/v1/decisions*`（现行 API，前缀只是接口版本） |
| `/api/v2/ops/runs` | 外壳是 v2，内部 `AccountQueryService.runs()` 读 `report_runs`（v1 表，最后 09-15）——**两套混用的典型** | 二选一：改读 `data/reports/v2` 决策工件列表；或确认无调用方后下线端点并同步 `openapi.json`/`schema.d.ts` 与测试 |
| `/api/v2/reviews/mfe-mae`、`/api/v2/reviews/anomalies` | 读 `daily_reviews`（1370 条 v2 行）与 v2 复盘工件 | **保留**（`ReviewAggregateService` 是现行能力，不随旧接口删除） |
| 前端 `ReportsPage`、`ReportDetailPage`、`ReviewsPage`、`ReviewDetailPage` 及其测试；`router.tsx` 的 `/reports*`、`/reviews*` 路由；`navigation.ts` 旧路径映射；`api/client.ts` 旧接口方法与类型；`api/schema.d.ts` 生成项 | 旧归档页已不在菜单，仅旧链接直达，数据源即 v1 日报/复盘 | 删页面、路由、客户端方法、测试与生成类型；`/reports`、`/reviews` 不再提供旧归档（或由产品另行决定重定向到 `/decisions`） |
| `/api/v1/health` 的 `reports_readable` | 检查 `data/reports/daily` 是否存在 | 删除旧数据后同步移除或改为检查 v2 工件根，更新 openapi/前端类型/测试 |

### 5.3 可删数据（不可修正 → 删）

**不可修正判定**：`data/reports/daily` 是 `schema_version=1` 日快照，没有 v2 的冻结事实清单、候选评估证据、风险/预算/执行链字段，无法在不伪造内容的前提下转成 `schema_version=2` DecisionBundle，也无对应 `signal-input-final` 可重放；`report_runs` / `signals` 是 v1 分类体系（`classification`/`action_strength`/`signal_stage`），与 v2 的 `strategy_candidates`/`position_actions` 不同构，没有迁移目标；7 条旧复盘 `reviewed_signals` 全为空，且其 `report_id` 在 v2 中不存在。

| 数据 | 位置 / 量 | 处置（顺序固定） |
|---|---|---|
| 旧日报及其快照/复盘文件 | `data/reports/daily/`：15 个交易日、383 文件、19 MB（含 123 份 `schema_version=1` report.json、7 份 review json/md） | **删目录**。前置：5.2 旧接口与页面下线、`report_runs`/`signals` 读路径已删 |
| 旧报告索引表 | DuckDB `report_runs` 136 行 | **删全部行并 DROP TABLE**。前置：旧 reports API、`/api/v2/ops/runs`、`tools/daily_report.py` 的读/写路径已删 |
| 旧信号索引表 | DuckDB `signals` 470 行 | **删全部行并 DROP TABLE**。前置：旧 reports API、`ops/metrics.py` 对 `signals` 的读取已改掉 |
| `daily_reviews` 中的 v1 行 | 7 行（2026-08-25~08-31，`json_path` 指向 `data/reports/daily/`，`reviewed_signals` 全空） | **DELETE 这 7 行**；**保留表与 1370 条 v2 行**（现行复盘索引，v2 写入、v2 API 读取） |
| 一次性备份 | 不可逆删除前 | 对 `data/reports/daily` 与 `report_runs`/`signals`/7 条复盘行做一次只读备份（`data/backups/legacy-v1-cleanup-20261231/`），以防误删需回溯；备份不是现行数据源 |

**删除后验收**：

- `data/reports/daily` 不存在；`report_runs`、`signals` 表不存在；`daily_reviews` 恰好 1370 行且全部指向 `data/reports/v2/`；
- 公开接口只剩 v2 现行集合（`/api/v1/health|meta|decisions*`、`/api/v2/*`）；`/api/v1/reports*`、`/api/v1/reviews/{id}` 返回 404/已移除；`/api/v2/ops/runs` 不再返回 09-15 之前的 v1 数据；
- 前端构建链通过，旧页面路由不可达；`web/src/api/schema.d.ts` 已重生成。

### 5.4 历史运行档案（冻结保留，不删不改写）

`data/reports/automation/` 中 **2026-09-15 及以前**的 132 个 run 目录（1190 文件 / 17.2 MB；其中 93 个含旧终扫 `signal-scan.json/md`，40 个同时产出了 v2 报告）属于**升级前历史审计记录**：

- 属历史证据范围，含 `docs/v2/implementation-plan/end-to-end/evidence/` 中批次 4/5/7c 等引用过的 run 标识；改写或删除会破坏不可变审计链与复现记录；
- 不被现行系统任何入口读取（`heartbeat` 只写当前 run 目录；dashboard 不读这些目录）；
- **处置：只读冻结归档**。不迁移、不改写、不删除；本文明确其边界为“升级前历史档案”，任何现行代码不得读取；如未来确需物理清除，须单独审批并按整批目录清单执行（132 个目录，不得只删其中 `signal-scan*` 文件造成半截工件）。

`data/reports/automation/` 中 **2026-09-16 及以后**的 374 个 run 目录属于现行系统历史输出，保留；其中 `signal-scan-pre.json/md` 是现行 prescan 工件，保留原名（历史回放与心跳按此文件名读取）。

---

## 6. 命名与注释清理表（机械操作，不改行为）

| 位置 | 现状 / 问题 | 处置（Phase 3） |
|---|---|---|
| `panfeng/strategies/rules.py`（文件/模块名 + docstring：“candidate rules / emits report candidates”），`tools/signal_scan.py`（“Generate non-executable signal candidates”） | 产出叫“signal/candidate/classification”，像交易信号，实为 prescan | 文件改名 `panfeng/strategies/prescan.py`、`tools/probe_prescan.py`（23 处 imports 同步）；docstring 明确“只决定 probe 取证名单，不产生交易动作”；`signal-scan-pre.json` 产物名保留兼容 |
| `panfeng/reports/signal_candidate.py`（`SignalScanCandidate` 等） | 旧信号词义 | 随 prescan 更名 `ProbeScanCandidate` / 文件名 `probe_candidate.py`（保留旧名 re-export 一个版本周期，若成本高可只改注释） |
| `panfeng/automation/heartbeat.py:632-633, 1046-1053, 2419` | “v1 final scan … / The unified v2 decision … v1 scan above is diagnostics only / retired v1 daily …” | 改成现行口径：“盘前预扫只选 probe 候选，不产生交易动作；决策唯一来源是决策引擎；失败不回退旧扫描” |
| `panfeng/automation/v2_decision.py:6-7, 380`、`panfeng/automation/v2_pipeline.py:1624` | “No v1 scan_records logic lives here… / v1 的震荡回踩…” | 去掉代际称呼，改“盘前预扫/历史 prescan 口径” |
| `panfeng/strategies/setup_evaluator.py:165, 275-278, 295, 301, 438, 1136` | “v1 range_pullback / 照搬 v1” | 改“历史 prescan 口径（仅作来源说明）”；规则与阈值不动 |
| `panfeng/strategies/definitions.py:3-19, 62, 91, 234-235` | “Two generations live here: V1_DEFINITIONS / V2_DEFINITIONS” | 文档改为“历史登记定义（不参与现行决策）”；常量改 `HISTORICAL_DEFINITIONS` / `PROTOTYPE_DEFINITIONS`；策略 id 字符串保留（兼容键）；`tests/test_strategy_registry.py` 跟进 |
| `panfeng/storage/duckdb_store.py:213-216` | “v1-legacy vocabularies kept verbatim” | 改“prescan 词表（历史命名，校验持久化兼容）” |
| `panfeng/dashboard/decision_api.py:186`、`panfeng/execution/orders.py:29`、`tools/review_signals_v2.py:1-15` | 注释里的 v1 对比表述 | 改为现行口径（过滤器面/扁平 rows 形状/共享 review 引擎） |
| 模块名：`panfeng/automation/v2_pipeline.py`、`v2_decision.py`、`tools/v2_decision.py` | 文件名的“v2”与“唯一系统”口径冲突 | 单独批次机械改名 `pipeline.py` / `decision.py` / `tools/decision.py`；涉及范围大（grep 约 153 / 68 个文件，含测试 monkeypatch 字符串），不与删除批混做；`data/reports/v2`、`/api/v2`、`docs/v2` 路径不动 |

---

## 7. 执行顺序与验收

> 每阶段独立提交；不可逆数据操作前先备份（§5.3）。

**Phase 0（本次）：口径与清单落地**
- [x] 本文档入库；`README.md`、`docs/v2/README.md`、`docs/v2/product-technical/README.md` 与 `docs/v2/implementation-plan/end-to-end/README.md` 更新链接与冲突表述（“当前 v1 代码”等改为现行系统）。
- 交付判定：仓库出现本文件；入口文档不再声称“当前 v1 代码”或“v1/v2 并行”。

**Phase 1（零行为变化抽取）**
- [x] 把 `load_probe_artifact` + `LocalArtifact` + probe 校验函数（51 个符号）从 `reports/snapshot.py` 抽到 `panfeng/reports/probe_artifact.py`，`snapshot.py` re-export 保持兼容，`heartbeat.py` / `signal_input.py` 改导入；相关 278 个单测全绿。
- [x] 把 `tools/review_signals.py` 的 5 个 helper 抽到 `panfeng/reports/review_support.py`，`review_signals_v2.py` 改导入；旧 CLI re-export 保持兼容。
- 验收：受影响模块 ruff/mypy 过；全量 pytest 与改动前基线一致（零新增失败）。

**Phase 2（删除退役代码与不可修正数据）**
- [ ] 按 §5.1/§5.2 删旧工具、旧模块、旧路由、旧前端页面与生成类型；改掉 `ops/metrics.py` 对 `signals` 的读取；决定并执行 `/api/v2/ops/runs` 的改读或下线。
- [ ] 备份后按 §5.3 删 `data/reports/daily`、`report_runs`、`signals`、7 条旧 `daily_reviews` 行。
- [ ] 更新/删除受影响测试（42 个涉及文件的清单在实施批逐项核对：纯旧删 `test_v1_compat.py`、`test_daily_report.py`、`test_signal_scan.py`、`test_review_signals.py` 等；混合的改导入/断言，保留 `test_review_signals_v2.py`、`test_v2_production_chain.py` 等现行契约）。
- 验收：§5.3 删除后验收项全部满足；全量 pytest（含 arm64 git 前缀）通过；`ruff`、改动文件 `mypy`、前端 `rspack build → rstest → tsc → biome` 通过；`web/src/api/schema.d.ts` 由 `openapi.json` 重新生成。
- 提交后追加一条强制回归测试：仓库内活跃代码不得再出现 `v1 scan` 决策/回退路径，`/api/v1/reports*` 不再注册，`data/reports/daily` 不存在（数据检查可放脚本/CI，视环境而定）。

**Phase 3（纯命名统一）**
- [x] 按 §6 清理现行活跃代码的代际注释/docstring，明确 prescan 职责边界，并新增 `tests/test_system_identity_contract.py` 钉死共享组件唯一实现与无代际并列表述。
- [ ] 单独批改 prescan 模块/工具名、`definitions.py` 常量名、`v2_pipeline`/`v2_decision` 模块名（会动子进程路径、错误码或 67 个文件 monkeypatch，需独立对照）。
- 验收：全量测试 + 前端链过；`grep -rn "\bv1\b\|V1" panfeng tools web/src` 只剩 §1.4 合法例外与历史证据说明；没有任何活跃代码把旧版说成并行系统。

---

## 8. 今后维护约束（写入评审规则）

1. 新代码、新文档、新测试不得引入“v1/v2 两套系统”“回退 v1”“v1 scan 诊断”之类代际并列表述；涉及现行系统统称“系统/现行系统/决策引擎”，涉及盘前预扫统称“盘前取证预扫（prescan）”。
2. 判断一个文件是不是“旧代际残余”：看它是否在现行生产/读路径上。**在，就是共享组件（现行系统），按现行口径修；不在，才进退役清单。**
3. 修改 `panfeng/strategies/rules.py`（prescan）的选股/排序/阈值必须附带 probe 覆盖对照证据，否则评审拒收；策略口径修改一律落到 `setup_evaluator.py` + `v2_pipeline.py`。
4. 历史证据文档、归档工件与已固化 run 目录只读，不改写；口径解释以本文为准。
5. 数据处置遵循：**能无损迁移到现行 schema 的修正后保留；不能迁移且现行系统仍在读的删除（先删读路径再删数据）；不可变历史审计档案冻结保留并明确边界。**

---

## 9. 安全批执行记录（2026-12-31，分支 `cleanup/system-identity`）

在主工作区 `/Users/huadi/Desktop/panfeng` 完全不动的前提下，新开 worktree `/Users/huadi/Desktop/panfeng-identity-cleanup` 执行了**零行为变化**的歧义抹平：

| 提交 | 内容 |
|---|---|
| `a407196` | Phase 0：口径文档与 4 个入口文档更新 |
| `9098cdb` | Phase 1：`load_probe_artifact` 依赖闭包（51 符号）抽到 `panfeng/reports/probe_artifact.py`，`tools/review_signals.py` 的 5 个 helper 抽到 `panfeng/reports/review_support.py`；旧入口全部 re-export 兼容 |
| `309703f` | 现行活跃代码代际注释清理；新增 `tests/test_system_identity_contract.py` 钉死共享组件唯一实现与无并行代际表述 |

**风险边界（本批刻意不做，需单独审批）**：
- `panfeng/ops/metrics.py` 的 `candidate_count` / `executable_count` 读 `signals` 表；改成从 v2 报告派生会改变指标口径，因此 `signals` 表也不能在本批删除。
- `/api/v2/ops/runs` 下线/改读、`/api/v1/reports*` 与前端 4 个旧页删除、`data/reports/daily` 与 `report_runs` / `signals` / 7 条旧 `daily_reviews` 行物理删除：涉及接口面与不可逆数据操作。
- `rules.py` / `tools/signal_scan.py` 改名会动 `heartbeat.py:582` 子进程路径与 `signal_scan_failed` 错误码；`v2_pipeline` / `v2_decision` 模块改名涉及 67 个文件（含 monkeypatch）。均属机械改名但非零噪声，独立批次执行。

**worktree 测试环境说明**：`data/` 与 `configs/automation.local.yaml` 为 gitignore 本地数据，worktree 内使用同卷硬链接副本（不进版本库，主库 mtime 未变）。基线 `3867 passed + 1 failed`，该失败为 `test_lifecycle_cli_requires_and_binds_frozen_strategy_manifest`：`fact_provenance.raw_path` 存主目录绝对路径，worktree 内 `_require_inside` 必然拒绝，属环境差异而非代码缺陷。
