# Panfeng v2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在保留 v1 真实数据和 research-only 能力的前提下，逐步实现 Panfeng v2 的证据驱动、多策略、T+1 感知决策支持系统。

**Architecture:** v2 沿“事实与来源 -> 指标与状态 -> 策略运行时 -> 风险覆盖 -> 组合/持仓 -> 执行计划 -> 复盘/生命周期”单向流动，但代码仍按领域职责进入现有包，不建立 `panfeng/v2/` 平行目录。v1 负责已验证的数据抓取、标准化、存储、报告和回测底座，新增能力通过明确适配器复用这些能力；任何下游层都不能反向修改事实或绕过来源闸门。

**Tech Stack:** Python 3.11、DuckDB、pandas、Pydantic/FastAPI 现有依赖、pytest、mypy、ruff；前端继续使用现有 React/Rspack/Semi Design 只读 dashboard，直到后端 v2 合同稳定后再扩展。

---

## 1. 规格分析与当前状态

### 1.1 业务结论

Panfeng v2 不是自动预测器，也不是自动下单机器人。它把产业/宏观研究、市场和板块状态、MA60/20/5 结构、setup、风险覆盖、组合和持仓约束、A 股 T+1 执行计划、复盘和策略启停串成一条可审计链路。宏观和板块只能确定方向和观察池，个股价格结构决定阶段，setup 决定机会类型，风险层只能降级或否决，组合层才决定是否占用资金，人工最终确认交易。

### 1.2 统一 pipeline 与文档视图映射

| Canonical stage | 输入/输出 | 对应规格视图 |
| --- | --- | --- |
| `research_context` | thesis、假设、期限、证据引用 | `00-business-architecture`、`macro-research-foundation` |
| `market_sector_context` | 市场 regime、板块 stage、来源闸门、风险预算 | `business-decision-framework`、`macro-research-foundation` |
| `structure_stage` | MA60/20/5、斜率、黏合、价格阶段、硬失效 | `slope-regime-classifier` |
| `setup_candidate` | setup、required/supporting/veto、trigger、invalidation | `slope-regime-classifier`、`strategy-family-catalog` |
| `risk_overlay` | `none`、`downgrade`、`veto`、证据族和原因码 | `signal-conflict-and-divergence` |
| `account_action` | 账户、批次、核心/机动仓、可卖/锁定仓、资金预算 | `portfolio-and-capital-allocation`、`position-management-and-monitoring` |
| `execution_plan` | 入场、禁追、压力、失效、T+1 高/平/低开计划 | `execution-and-trading-plan` |
| `review_lifecycle` | 结果、误报/漏报/踏空、策略 active/downgraded/paused/retired | `validation-and-learning` |

四层决策树是上述 pipeline 的简化投影：市场/板块对应 `market_sector_context`，个股对应 `structure_stage + setup_candidate`，执行对应 `risk_overlay + account_action + execution_plan`。七层业务链是完整视图。实现只维护一套 canonical DTO 和状态迁移。

领域对象名称统一为 `research_thesis`、`sector_view`、`strategy_candidate`、`signal_evidence`、`holding_account`、`position_lot`、`action_plan` 和 `review_record`；Python 类可以使用 PascalCase，但序列化字段、持久化类型和文档引用必须保持这些 canonical 名称。

### 1.3 v1 可复用底座与 v2 缺口

已存在并必须复用的底座：

- `panfeng/data/`：Hithink 主源、AKShare 补充源、原始响应缓存、来源状态。
- `panfeng/storage/duckdb_store.py`：本地 DuckDB 和现有行情表。
- `panfeng/indicators/`、`panfeng/regime/`：现有 MA、RSI、成交量、市场/板块状态。
- `panfeng/strategies/rules.py`、`panfeng/backtesting/strategies/`：v1 三类规则和研究回测。
- `panfeng/automation/signal_input.py`、`panfeng/reports/`、`tools/*.py`：冻结输入、日报、复盘、heartbeat 和不可变工件。
- `panfeng/dashboard/` 与 `web/`：本机 loopback、GET-only、只读界面。

尚未实现的 v2 能力：统一领域契约和枚举、research/sector/evidence 对象、策略注册与版本、结构阶段和 setup 运行时、风险冲突裁决、账户与 lot ledger、T+1/正 T/反 T、组合预算、执行计划、样本外/纸面生命周期和策略启停。

### 1.4 当前必须先解决的跨文档风险

- 三套动作枚举漂移：v1 有 `today_actionable`/`tomorrow_confirm`/`watch_only`/`reject` 和 `action_strength`，v2 还出现 `starter_only`、`confirmed_entry`、`hold_manage`、`temporary_exit_watch`、`reduce`、`exit` 等名称。必须定义 canonical enum 与 v1 映射。
- 资产类型不能由代码前缀推断；股票、ETF、指数、板块必须来自 symbol catalog 或调用上下文。
- 缺失、过期、单源和冲突必须保留为 unknown/gate 状态；不能用辅助指标、旧均线或叙事补值。
- 同标的多策略不得直接输出互斥账户动作；必须有证据族去重、优先级和人工 override 审计。
- T+1 账本必须按 lot 记录，今日买入锁定，卖出不得超过可卖老仓；无底仓不得伪造正 T/反 T。
- 当前回测固定 watchlist 存在选择偏差，v2 必须支持 point-in-time universe、时间切分、成本/滑点/涨跌停和独立 OOS，不能把历史收益当实盘能力。

## 2. 交付顺序与依赖图

```text
Task 0 基线/合同冻结
  -> Task 1 数据事实与 source gate
  -> Task 2 指标、市场板块与结构阶段
  -> Task 3 策略注册、setup 与候选状态机
  -> Task 4 风险覆盖、冲突裁决与 action plan
  -> Task 5 账户、lot ledger、组合预算与 T+1
  -> Task 6 执行计划、报告和 v1 兼容输出
  -> Task 7 回测/OOS/纸面跟踪与生命周期
  -> Task 8 dashboard v2 只读投影与发布验收
```

Task 1-2 可分别交付但不能跳过；Task 3 必须依赖稳定的证据 DTO；Task 4 必须先于组合动作；Task 5-6 必须一起通过 T+1 账户验收；Task 7 是 `active` 策略的硬门槛；Task 8 最后实施，UI 通过不代表业务完成。

## 3. 实施任务

### Task 0: 基线、兼容策略和契约测试骨架

**Files:**

- Create: `panfeng/contracts.py`
- Create: `panfeng/research.py`
- Create: `panfeng/reports/compat.py`
- Create: `tests/test_contracts.py`
- Create: `tests/test_research_contracts.py`
- Create: `tests/test_v1_compat.py`
- Modify: `pyproject.toml` only if package discovery or test paths require it
- Test existing: `tests/test_daily_report.py`, `tests/test_review_signals.py`, `tests/test_signal_scan.py`

- [x] **Step 1: Write failing contract tests** for canonical enums and DTO validation: `DecisionStatus`, `StructureStage`, `SetupType`, `RiskOverlay`, `ActionType`, `Classification`, `EvidenceStatus`; reject unknown action combinations and invalid dates/source metadata. Add complete `ResearchThesis` (`research_thesis`) and `SectorView` (`sector_view`) tests for version, horizon, assumptions, invalidation, status, market/sector state, source gate and evidence references.
- [x] **Step 2: Run the focused tests** with `pytest tests/test_contracts.py tests/test_research_contracts.py tests/test_v1_compat.py -q`; expected failure because the canonical DTOs do not exist.
- [x] **Step 3: Implement immutable shared DTOs** in `contracts.py` with explicit `unknown` propagation, timezone-aware timestamps, `as_of`, `source`, `data_date`, `confidence`, `is_hard_constraint`, `evidence_refs` and `research_only=True` defaults. Implement `ResearchThesis` and `SectorView` in `research.py`; neither object may emit a stock setup or action, and the later decision bundle must reference their stable IDs and versions rather than copying ad hoc dictionaries.
- [x] **Step 4: Implement v1 adapters** in `compat.py`: map v1 `classification`/`action_strength`/`final_actions.action_type` to canonical v2 values and preserve original fields for round-trip rendering; never infer `confirmed_entry` from `actionable` alone.
- [x] **Step 5: Run focused and existing report tests**; expected all pass and existing v1 JSON contracts remain byte-compatible for unchanged inputs.
- [x] **Step 6: Commit only Task 0 files** using a Lore message that records the canonical enum decision and the rejected direct v1 field rewrite.

**Acceptance gate:** one canonical enum table is imported by every later v2 module; `ResearchThesis` and `SectorView` have versioned, provenance-bearing contracts consumable by a decision bundle; a v1 report can be adapted without changing its persisted JSON; invalid source/position/action combinations fail before any action is generated.

### Task 1: 事实层、资产类型、时间口径和来源闸门

**Files:**

- Create: `panfeng/data/facts.py`
- Modify: `panfeng/data/source_status.py`
- Create: `panfeng/data/time_context.py`
- Create: `tests/test_facts.py`
- Create: `tests/test_source_gate_contract.py`
- Create: `tests/test_time_context.py`
- Create: `tests/test_storage_coordination.py`
- Modify: `panfeng/symbols.py` only to expose a typed v2 catalog adapter, without changing normalization behavior
- Reuse: `panfeng/data/source_status.py` as the single source-gate implementation; preserve v1 behavior with regressions
- Modify: `panfeng/storage/duckdb_store.py` only for additive read queries/migrations
- Create: `panfeng/storage/write_coordinator.py`
- Create migration: `panfeng/storage/migrations/001_fact_provenance.sql`
- Create tool: `tools/validate_facts.py`

- [x] **Step 1: Add failing tests** for stock `000xxx`, ETF, index and sector symbols; prove asset type comes from catalog/context, not prefix; cover split-adjustment mismatch, stale date, duplicate bars, suspended/zero-volume bars and missing trading-calendar days.
- [x] **Step 2: Add source-gate truth-table tests** for `available`, `stale`, `single_source`, `diverged`, `conflict`, `unavailable`; assert `diverged` intraday and core source conflict cannot produce an executable downstream state.
- [x] **Step 3: Implement typed fact/provenance records** reading existing normalized DuckDB tables and raw-cache references; include source identity, request time, data date, adjustment mode, timezone, response hash and reason codes.
- [x] **Step 4: Implement calendar and point-in-time helpers** in `time_context.py`; reject future rows, natural-day lookahead and stale cached values; make a frozen input manifest for each run.
- [x] **Step 5: Write storage-coordination tests** proving one process holds the DuckDB writer lease at a time, a second writer fails with a bounded diagnostic instead of racing, and concurrent research reads use read-only connections or an explicit snapshot copy.
- [x] **Step 6: Implement `write_coordinator.py`** and route v2 migrations/writes through a project-local lock/queue contract; expose lock owner, start time and target DB in diagnostics, guarantee lock release on failure, and leave v1 read-only/report paths unchanged.
- [x] **Step 7: Add `validate_facts.py`** to emit JSON/Markdown audit reports without network access; failures retain raw references and exit non-zero.
- [x] **Step 8: Run** `pytest tests/test_facts.py tests/test_source_gate_contract.py tests/test_time_context.py tests/test_storage_coordination.py tests/test_symbols.py tests/test_source_status.py tests/test_storage.py -q` and `python tools/validate_facts.py --db data/panfeng.duckdb --date 2026-09-02 --format json`.
- [x] **Step 9: Commit** with a Lore record describing the fail-closed, asset-type and single-writer constraints.

**Acceptance gate:** a real fixed watchlist validation is reproducible; no missing/stale/conflicting core source can reach `executable`; facts are traceable to raw input and cannot be overwritten for the same run ID; simultaneous writers are rejected or serialized deterministically while parallel readers use a read-only connection/snapshot.

**Completion record (2026-09-03):** Task 1 focused regression gate passed with 230 tests; mypy passed on 18 production sources; specification and code-quality reviews passed. The real `2026-09-02` fixed-watchlist audit loaded 10 immutable facts from 10,646 provenance rows and exited 0 with `issues: []`.

### Task 2: 指标、市场/板块状态和结构阶段

**Files:**

- Create: `panfeng/indicators/structure_features.py`
- Create: `panfeng/regime/market_context.py`
- Create: `panfeng/regime/structure.py`
- Create: `tests/test_structure_features.py`
- Create: `tests/test_market_context.py`
- Create: `tests/test_structure.py`
- Modify: `panfeng/indicators/ma.py`, `panfeng/indicators/features.py`, `panfeng/regime/market_regime.py`, `panfeng/regime/sector_stage.py` only to reuse or expose deterministic primitives; do not alter v1 outputs without compatibility tests

- [x] **Step 1: Write deterministic fixture tests** for MA5/20/60 warm-up, five-day linear-regression slope (`+/-0.10%` initial thresholds), convergence score, price-to-MA distances, VWAP and 15/30-minute path facts.
- [x] **Step 2: Write structure transition tests** covering `downtrend`, `base_building`, `compression_turn`, `prelaunch_turn`, `trend_reclaim`, `trend_extension`, `breakdown`; test invalidation priority, same-day boundary, unknown propagation and no state flapping on unchanged inputs.
- [x] **Step 3: Implement pure feature functions** that return values plus provenance and `unknown` when sample size is insufficient; optional MACD/RSI/Bollinger/volume/chip/top fields never become hidden hard requirements.
- [x] **Step 4: Implement market/sector context** with source status, relative strength, breadth, core-symbol synchronization and explicit “direction only” output; a missing sector does not invent a positive or negative conclusion.
- [x] **Step 5: Implement the structure classifier** with ordered rules: hard breakdown -> extension -> reclaim -> prelaunch -> compression -> base -> downtrend; store the rule that won and all rejected alternatives.
- [x] **Step 6: Run** `pytest tests/test_structure_features.py tests/test_market_context.py tests/test_structure.py tests/test_phase3_indicators.py tests/test_signal_scan.py -q` and `mypy panfeng/contracts.py panfeng/research.py panfeng/data panfeng/indicators panfeng/regime`.
- [x] **Step 7: Commit** after deterministic outputs and v1 regression tests pass.

**Completion record (2026-09-04):** Task 2 implementation commit `e058c27` passed focused structure/context/indicator and v1 signal regressions (`129 passed`), mypy on 21 production source files, Ruff, and diff checks. Specification and quality review found no actionable defects. The implementation remains v2-only and does not alter v1 feature, market-regime, or sector-stage contracts; later strategy/setup integration is intentionally deferred to Task 3.

**Acceptance gate:** fixed input/date produces identical features and structure; missing daily samples yield `unknown` rather than stale MA; market/sector context cannot directly create a stock buy point.

### Task 3: 策略注册、setup evaluator 和候选状态机

**Files:**

- Create: `panfeng/strategies/registry.py`
- Create: `panfeng/strategies/definitions.py`
- Create: `panfeng/strategies/setup_evaluator.py`
- Create: `panfeng/strategies/candidates.py`
- Create: `tests/test_strategy_registry.py`
- Create: `tests/test_setup_evaluator.py`
- Create: `tests/test_candidate_state_machine.py`

- [x] **Step 1: Test registry behavior**: unique `strategy_id + strategy_version`, declared family, applicable market regimes, input requirements, output contract, enabled/paused status and no implicit default strategy.
- [x] **Step 2: Test each required setup**: `reversal_starter`, `ma_pullback_confirm`, `ma20_support_reclaim`, `trend_reclaim_vwap`, `breakout_follow`, `temporary_exit_watch`, `watch_or_reject`; distinguish `required`, `supporting` and `veto` fields.
- [x] **Step 3: Test candidate transitions** `candidate -> setup_confirmed -> risk_covered -> capital_available -> execution_ready`; assert starter can exist before confirmed, and invalidation or missing core evidence moves to watch/reject rather than upgrading.
- [x] **Step 4: Implement versioned strategy definitions** for the current three v1 strategies plus v2 trend/structure definitions; adapters must not claim v1 backtest evidence for untested v2 setups.
- [x] **Step 5: Implement setup evaluation** with trigger/invalidation prices, no-chase conditions, required-field checks, T+1 context requirements and explicit reason codes.
- [x] **Step 6: Implement candidate state machine** that records transition history and evidence references; do not emit account actions from this module.
- [x] **Step 7: Run** `pytest tests/test_strategy_registry.py tests/test_setup_evaluator.py tests/test_candidate_state_machine.py tests/test_backtest_strategies.py -q`.
- [x] **Step 8: Commit** with strategy version and evidence-boundary trailers.

**Completion record (2026-09-04):** Task 3 is implemented in commit `da439e1`. Focused setup/registry/candidate plus v1 backtest regression passed (`59 passed`), with Ruff and mypy passing on all four new production modules. The state machine is sequential and timezone-aware, setup evaluation fails closed on missing core/T+1/invalidation evidence, and no module emits orders or account actions. Later risk overlays and action resolution remain Task 4 scope.

**Acceptance gate:** each candidate has one versioned strategy contract, setup-specific gates and hard invalidation; a strategy can return no signal; no module in Task 3 can create an order or final account action.

### Task 4: 风险覆盖、证据族去重和多策略冲突裁决

**Files:**

- Create: `panfeng/risk/overlay.py`
- Create: `panfeng/strategies/conflict_resolution.py`
- Create: `panfeng/reports/action_plan.py`
- Create: `tests/test_risk_overlay.py`
- Create: `tests/test_conflict_resolution.py`
- Create: `tests/test_action_plan.py`

- [x] **Step 1: Write risk tests** for `none`, soft `downgrade` and hard `veto`; cover failed breakout, MA20 break/reclaim failure, confirmed swing escape, source conflict, sector退潮 plus structure damage, and loss-driven averaging without new setup.
- [x] **Step 2: Write evidence-family tests** proving `structure`, `momentum`, `volume_price`, `intraday`, `sector`, `risk` are deduplicated and one family cannot repeatedly reduce the same action.
- [x] **Step 3: Write multi-strategy conflict tests** for same-symbol open/hold/reduce/exit and positive-T/inverse-T conflicts; require deterministic priority, reason codes, retained alternatives and optional human override record.
- [x] **Step 4: Implement risk overlay** as a pure, ordered cover over candidate state; risk can reduce or veto but never creates a buy setup.
- [x] **Step 5: Implement conflict resolver** with explicit priority: data integrity/hard invalidation > risk veto > existing-position protection > confirmed setup > starter > watch; reject unresolved mutually exclusive actions.
- [x] **Step 6: Implement `action_plan`** with canonical action/classification, entry band, no-chase, pressure, invalidation, position precondition, evidence refs, executable flag and reason codes; enforce `executable=false` under blocking gates.
- [x] **Step 7: Run** `pytest tests/test_risk_overlay.py tests/test_conflict_resolution.py tests/test_action_plan.py tests/test_daily_report.py tests/test_signal_scan.py -q`.
- [x] **Step 8: Commit** and record why a score/vote aggregation was rejected.

**Completion record (2026-09-04):** Task 4 is implemented in commit `6f12113`. Risk, conflict, action-plan, daily-report, and signal regressions passed (`161 passed`); Ruff and mypy passed. Intraday divergence and source conflicts fail closed, six evidence families are deduplicated, conflict priority includes data integrity and hard invalidation with retained alternatives and optional human override, and incomplete action levels cannot become executable.

**Acceptance gate:** `diverged` intraday or hard veto yields zero executable buys; same-symbol conflicts always have one deterministic outcome or an explicit reject; no evidence family is double-counted.

### Task 5: 账户、批次账本、组合预算和 T+1

**Files:**

- Create: `panfeng/portfolio/__init__.py`
- Create: `panfeng/portfolio/account.py`
- Create: `panfeng/portfolio/lot_ledger.py`
- Create: `panfeng/portfolio/budget.py`
- Create: `panfeng/portfolio/t1.py`
- Create: `tests/test_lot_ledger.py`
- Create: `tests/test_portfolio_budget.py`
- Create: `tests/test_t1_constraints.py`
- Create migration: `panfeng/storage/migrations/002_portfolio.sql`

- [x] **Step 1: Write lot-ledger tests** for opening, partial fills, partial sells, cross-day settlement, cost basis, `core`/`trading` roles and strategy attribution.
- [x] **Step 2: Write T+1 tests** using 500 old shares + 500 shares bought today; assert `sellable=500`, `locked=500`, and sell quantity cannot exceed 500. Test no-base account and invalid positive/inverse T.
- [x] **Step 3: Write budget tests** for per-symbol, strategy, sector and correlated-exposure caps; hard risk handling and core maintenance must precede confirmed opportunities, then starter opportunities.
- [x] **Step 4: Implement account and lot ledger** with append-only transaction records, reconciliation source, idempotent transaction IDs and snapshot-at timestamps; never derive lots from average cost alone.
- [x] **Step 5: Implement T+1 calculator** with 100-share lots, suspension/limit/liquidity/fee/slippage constraints, available cash, sellable old lots and locked today-buy lots.
- [x] **Step 6: Implement portfolio budget** that converts an action plan into a proposed size or reject; losing position cost basis never grants budget without a fresh valid setup.
- [x] **Step 7: Run** `pytest tests/test_lot_ledger.py tests/test_portfolio_budget.py tests/test_t1_constraints.py tests/test_storage.py tests/test_backtest_brokers.py -q`.
- [x] **Step 8: Commit** with the T+1 invariant and no-broker boundary documented.

**Completion record (2026-09-04):** Task 5 is implemented in commit `44179a3`. Portfolio, storage, and broker regressions passed (`70 passed`); Ruff and mypy passed. Lot age, role, strategy attribution, idempotent transaction IDs, 100-share rounding, T+1 sellable/locked quantities, market gates, and exposure/cash budgets are explicit. No broker or live-order integration is included.

**Acceptance gate:** no over-sell, no same-day sale of locked shares, no false T action without base; budget caps and cash priority are auditable and deterministic.

### Task 6: 执行计划、不可变报告和 v1 兼容输出

**Files:**

- Create: `panfeng/reports/execution_plan.py`
- Create: `panfeng/reports/decision_bundle.py`
- Create: `tests/test_execution_plan.py`
- Create: `tests/test_decision_bundle.py`
- Create: `tools/decision_report.py`
- Modify: `panfeng/reports/snapshot.py`, `panfeng/reports/daily.py`, `panfeng/reports/artifacts.py` only through additive v2 rendering/adapter hooks
- Modify: `docs/signal-input-schema.md` only if the v2 input version and compatibility mapping are documented

- [x] **Step 1: Write execution tests** requiring action type, trigger/entry band, no-chase, pressure, invalidation, size, sellable/locked quantities, intraday evidence status and high/flat/low-open next-day plan.
- [x] **Step 2: Write immutability tests** for report ID, input manifest hash, deterministic re-run and content mismatch; ensure blocked/partial reports retain reasons and have no executable action.
- [x] **Step 3: Implement execution planner** as a pure projection of `action_plan + portfolio snapshot`; it may produce a research plan, never an order or broker call.
- [x] **Step 4: Implement v2 report DTO and renderer** with schema version, canonical objects, source dates, evidence refs, transition history, account constraints and explicit `research_only/offline` flags.
- [x] **Step 5: Implement additive v1 output mapping** so existing dashboard and Phase 6 reports continue to read their v1 fields while optionally exposing the v2 projection; do not reorder or upgrade existing actions.
- [x] **Step 6: Implement `tools/decision_report.py`** to read frozen local inputs only, write an immutable directory and exit non-zero on invalid artifacts.
- [x] **Step 7: Run** `pytest tests/test_execution_plan.py tests/test_decision_bundle.py tests/test_report_snapshot.py tests/test_daily_report.py tests/test_dashboard_artifacts.py -q` and smoke the CLI with `--refresh none`.
- [x] **Step 8: Commit** with report immutability and research-only trailers.

**Completion record (2026-09-04):** Task 6 is complete across commit `6aa3a4a` and the subsequent boundary fixes in `3ba2c1c`. The required regression gate passed with `131 passed`; Ruff, changed-file mypy, and `git diff --check` passed. The decision-report CLI reads frozen local inputs, writes an immutable JSON/Markdown bundle, is idempotent for identical inputs, rejects content mismatches, preserves blocked/partial reasons, and never emits a broker-facing side effect. v1 report/dashboard fields remain additive and compatible. Detailed fixed-watchlist evidence is recorded in `docs/v2/implementation-plan/acceptance-matrix.md`.

**Acceptance gate:** a v2 report can be reproduced from frozen local inputs; v1 reports remain compatible; a report never turns missing evidence into `ready` or creates a broker-facing side effect.

### Task 7: 真实回测、样本外、纸面跟踪和策略生命周期

**Files:**

- Create: `panfeng/backtesting/universe.py`
- Create: `panfeng/backtesting/evaluation.py`
- Create: `panfeng/reports/paper.py`
- Create: `panfeng/strategies/lifecycle.py`
- Create: `tests/test_validation_universe.py`
- Create: `tests/test_validation_evaluation.py`
- Create: `tests/test_paper_tracking.py`
- Create: `tests/test_strategy_lifecycle.py`
- Modify: `panfeng/backtesting/feeds.py`, `panfeng/backtesting/brokers.py`, `panfeng/backtesting/reports.py` only through additive v2 adapters and regression tests
- Create tools: `tools/oos_validate.py`, `tools/paper_report.py`
- Create docs: `docs/v2/implementation-plan/acceptance-matrix.md` only if the implementation team needs a separately maintained run ledger

- [x] **Step 1: Write universe tests** for point-in-time membership, delisted symbols, asset-type correctness, survivorship exclusion and no future constituent leakage.
- [x] **Step 2: Write evaluation tests** for train/test and rolling windows, benchmark, commission, stamp tax, slippage, limit-up/down rejects, MFE/MAE, drawdown, consecutive losses, turnover, confidence intervals and missing-bar behavior.
- [x] **Step 3: Write paper-order tests** for signal timestamp, hypothetical fill, locked T+1 quantity, next-day path, pending/ambiguous outcomes and no live order calls.
- [x] **Step 4: Implement validation adapters** that consume v2 candidates/action plans and reuse v1 Backtrader execution models without claiming intraday validity from daily bars.
- [x] **Step 5: Implement lifecycle scoring** by strategy/version/market/sector/setup/position; thresholds for `active`, `downgraded`, `paused`, `retired` must be configuration and evidence based, never inferred from one profitable sample.
- [x] **Step 6: Implement OOS and paper CLIs** with preregistered parameters, frozen input manifests and immutable reports; include missed opportunities, false positives, ambiguous and data-blocked outcomes.
- [x] **Step 7: Run** `pytest tests/test_validation_universe.py tests/test_validation_evaluation.py tests/test_paper_tracking.py tests/test_strategy_lifecycle.py tests/test_backtest_*.py tests/test_review_signals.py -q`.
- [x] **Step 8: Run independent-data checks** on at least one reserved market period and one reserved symbol set; record exact command, data dates, source status, slippage and limitations.
- [x] **Step 9: Verify the configured promotion gate** against the frozen OOS/paper evidence before committing; insufficient evidence must remain `candidate` rather than being promoted.

**Completion record (2026-09-07):** Task 7 is complete across `08a6cbc`, `86178a3`, `4b67d50`, the real-evidence closure `c6b40c8`, and its independent review fix. Lifecycle promotion is derived only after the CLI verifies root-confined immutable backtest, OOS, decision, settlement and paper artifacts; every promotion-chain CLI source path is confined before its bytes are read, and the public mapping evaluator cannot promote caller-signed values. Paper and settlement input manifests, report IDs and exact embedded references are re-derived rather than trusted, and duplicate settlement report IDs fail closed. Manual counts, cross-strategy/version/scope aggregation, source-mode relabeling, forged source chains, missing or altered persisted reviews, premature settlement and stage-diluted false-positive rates fail closed. Persisted review verification re-derives the source action type and settlement outcome, then replays the `open`/`add` fill rule: a promotion outcome requires `review_touched_entry`, while gap-above-entry or never-reached-entry evidence can only settle as `missed`. The frozen input manifest binds the exact historical/OOS and paper report bytes to the data slice, source, adjustment, universe, freeze date and evaluation end. A post-commit attack review additionally proved that checking only the OOS segment did not bind the actual split boundary; lifecycle now requires one research-only training segment for the same strategy whose source, adjustment, universe and start match the manifest and whose segment/data end dates equal the freeze date. Three strategies were rerun through the true `2026-09-03` to `2026-09-04` forward holdout; all remain `candidate` with 0 closed OOS trades and 0 promotion-eligible paper trades. The system-level no-action inventory is preserved as zero evidence rather than attributed to each strategy. Exact commands, hashes, results, limitations and the final regression gate are recorded in `docs/v2/implementation-plan/acceptance-matrix.md` and `docs/v2/implementation-plan/evidence/task7-forward/README.md`.

**Acceptance gate:** no strategy becomes `active` before OOS and paper stages; reports distinguish backtest, OOS and paper evidence; fixed watchlist results are not presented as general-market proof.

### Task 8: v2 dashboard 只读投影与发布验收

**Files:**

- Create: `panfeng/dashboard/decision_api.py`
- Create: `panfeng/dashboard/decision_schemas.py`
- Create: `tests/test_dashboard_decision_api.py`
- Modify: `panfeng/dashboard/api.py`, `panfeng/dashboard/service.py`, `panfeng/dashboard/repository.py` only with additive GET-only routes
- Modify: `web/src/api/models.ts`, `web/src/api/client.ts`, `web/src/api/queries.ts`
- Create/modify: `web/src/pages/DecisionPage.tsx`, `web/src/pages/DecisionPage.test.tsx`, `web/e2e/decision-dashboard.spec.ts`
- Modify: `web/src/app/router.tsx` and navigation only after API contract tests pass

- [x] **Step 1: Write API tests** for read-only v2 report, candidate detail, evidence, account snapshot and review endpoints; reject POST/PUT/DELETE and prevent network refresh from request handlers.
- [x] **Step 2: Write frontend tests** for evidence status, risk overlay, canonical action, T+1 quantities, high/flat/low-open plan and blocked/partial states; do not recompute or reorder actions in React.
- [x] **Step 3: Implement FastAPI projection** over immutable local v2 artifacts, loopback-only and same-source as the current dashboard; preserve v1 routes and schemas.
- [x] **Step 4: Generate/update typed API models** and implement the page using existing Semi Design primitives and current visual conventions; avoid adding account mutation controls.
- [x] **Step 5: Add Playwright coverage** for overview -> candidate -> evidence -> account -> review flow at desktop and mobile widths, including no-data and blocked fixtures.
- [x] **Step 6: Run** `pytest tests/test_dashboard_decision_api.py tests/test_dashboard_api.py tests/test_dashboard_openapi.py -q` from the repository root; then from `web/` run `pnpm run typecheck`, `pnpm run lint`, `pnpm run test`, `pnpm run build`, `pnpm exec playwright test e2e/decision-dashboard.spec.ts`.
- [x] **Step 7: Commit** only after API, browser and visual checks pass; document that UI completion is not strategy validation.

**Acceptance gate:** dashboard is loopback-only, GET-only, report-backed and non-mutating; every displayed action is traceable to persisted v2 `action_plan`; blocked and partial evidence is visually and semantically preserved.

## 4. 全局测试与发布门槛

### 4.1 每个 Task 的最小验证

```bash
pytest tests -q
mypy panfeng tests tools
ruff check panfeng tests tools
```

历史整树 mypy 错误必须单独列为 baseline debt；不得为了让 v2 通过而关闭 `explicit_package_bases`、放宽来源检查或把 `Any` 传播到契约边界。

### 4.2 真实数据验证

在 Task 1、Task 6、Task 7 分别运行真实固定池验证，记录：交易日、时区、复权口径、数据源身份、原始响应哈希、缺失/冲突、股票/ETF/指数/板块资产类型、滑点和费用。真实源失败时只能生成 `partial`/`blocked`，不能替换为 fixture 结果。

### 4.3 业务零容忍项

以下任一项失败，禁止进入下一阶段：

- 缺核心字段时沿用旧均线、把 unknown 当 0，或由辅助指标补结论。
- 分时 `diverged` 仍生成买点或 `single_source` 升为 `confirmed_entry`。
- 失效位触发后新增/补仓，亏损仅因成本压力获得预算。
- 今日买入计入可卖仓、卖出超过可卖老仓、无底仓生成正 T/反 T。
- 同标的同日互斥动作没有裁决，或同一报告 ID 可被不同内容覆盖。
- 把回测、OOS、纸面和 UI 通过混称为实盘有效。
- 任何路径调用券商、创建订单、自动交易或在报告阶段临时联网。

## 5. 明确不做事项

- 不把宏观叙事直接编码为个股买入条件。
- 不用单一综合分或多数投票替代证据优先级和风险覆盖。
- 不在 v2 第一阶段引入 ML、竞价或日内策略作为核心买点；它们只能在明确输入、时间切分和独立验证后作为辅助族。
- 不把筹码代理、MACD、RSI、布林或新闻缺失当作结构失败。
- 不在账户账本稳定前做 UI 账户编辑、订单发送或券商集成。
- 不因追求每日信号而降低 source gate、T+1 或 setup required 条件。
- 不删除或重写用户已有的 `docs/v2/product-technical/00-product-technical-blueprint.md` 修改。

## 6. 风险、依赖和回滚策略

| 风险 | 影响 | 预防/回滚 |
| --- | --- | --- |
| v1/v2 枚举漂移 | 报告和 dashboard 行为分叉 | Task 0 先做 canonical adapter；保留原始 v1 字段，必要时回滚 v2 projection |
| 真实源不稳定或口径冲突 | 伪造信号、错误回测 | raw cache + source gate + frozen manifest；失败则 blocked |
| 新指标让所有候选变成 unknown | 交易链路停摆 | 最小内核与可选覆盖层分开；每个 setup 声明 required 字段 |
| 固定池/幸存者偏差 | 过高收益假象 | Task 7 point-in-time universe 和独立 OOS 为 active 硬门槛 |
| lot ledger 迁移错误 | 超卖或虚假 T | 新表 additive migration、交易 ID 幂等、旧库只读备份和回放测试 |
| UI 提前消费未稳定合同 | 用户看到错误动作 | Task 8 最后做，只读 projection，API contract tests 先行 |
| 历史 mypy debt 混入 v2 | 无法判断回归 | changed-file gate + 明确 baseline 报告，不降低新边界类型要求 |

所有新增能力都应可以按模块关闭：保留 v1 路径，禁用新 route/CLI/strategy version，报告继续输出 v1 合同。不得用破坏性数据库迁移或删除历史工件作为回滚方式。

## 7. 完成定义与后续动作

只有同时满足以下条件，才能说“v2 实施阶段完成”：

1. Task 0-6 的契约、来源、结构、策略、风险、账户、T+1、报告测试全部通过。
2. Task 7 已有预注册参数、独立 OOS、纸面跟踪和策略生命周期证据；未达阈值的策略保持 `candidate`、`downgraded` 或 `paused`。
3. Task 8 的 UI 只展示持久化事实，没有重新计算、排序或升级动作。
4. 全链路仍是本地、离线优先、research-only、无券商、无自动下单。
5. 每个结论都可回溯到 source/data date/adjustment/evidence/report ID，失败时 fail-closed。

实施启动后的下一步不是直接做前端，而是先执行 Task 0：冻结 canonical contract、v1 映射和失败测试；然后以真实固定池完成 Task 1 的来源与资产类型验收。只有这两项通过，才允许进入结构和策略实现。
