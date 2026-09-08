# MA5 Scoped Promotion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 建立 MA5 独立预注册 scope、真实入场阶段过滤和贯穿 backtest/OOS/decision/settlement/paper/lifecycle 的可审计证据链。

**Architecture:** `panfeng.validation.preregistration` 定义唯一 binding 合同并负责 root-confined 路径、原始字节 SHA-256、identity/scope 和日期边界校验。回测在下单前执行 regime gate；decision 顶层携带注册 scope/binding，而 candidate 字段继续表示当天观测值。旧 Task 7 aggregate 工件保持可重放且不可晋级。

**Tech Stack:** Python 3.11、Backtrader、DuckDB、pytest、Ruff、mypy、不可变 JSON/Markdown artifacts。

**Frozen compatibility baseline:** start commit `409e45af4f84d674299e4676c9ad7d5984c03e77`; the recursive SHA-256 inventory of `evidence/task7-forward/` and `evidence/forward-append-2026-09-07/` contains 52 files and has digest `f8118e6d81fc8529d239fad29834dcb40d2e1ddf2052f7844313568921b356f5`.

---

### Task 1: 可配置的真实入场 Regime Gate

**Files:**
- Modify: `panfeng/backtesting/engine.py`
- Modify: `panfeng/backtesting/strategies/base.py`
- Modify: `tools/backtest.py`
- Test: `tests/test_backtest_strategies.py`
- Test: `tests/test_backtest_cli.py`
- Test: `tests/test_backtest_analyzers.py`

- [x] **Step 1: 写失败测试**：`BacktestConfig.allowed_market_regimes` 拒绝空值和未知值；仅允许 `trend` 时 `range/weak` 不得下单，`trend` 买单必须记录 `entry_regime=trend`。
- [x] **Step 2: 运行定向测试并确认因字段/参数不存在而失败**：RED 为 12 个预期失败，均由缺失 config/strategy/CLI/report contract 引起。
- [x] **Step 3: 最小实现**：配置字段规范化为去重 tuple；CLI 解析逗号分隔值；策略观察和入场 gate 共用配置集合；engine 向策略传参并在 `strategy_params`/`assumptions` 中披露。
- [x] **Step 4: 运行三份定向测试并确认通过；证明 `by_regime` 来自真实 closed trades**：回测子系统 `169 passed`，changed-file Ruff/mypy 和 hooks 通过。
- [x] **Step 5: 断言 aggregate wrapper 仍只含 count/segment 汇总，没有可事后重贴的 lifecycle scope**：规格与质量复核均 `APPROVE`，提交 `89c315a`。

### Task 2: 共享预注册合同与不可变生成 CLI

**Files:**
- Create: `panfeng/validation/preregistration.py`
- Create: `tools/scoped_promotion.py`
- Create: `tests/test_preregistration.py`
- Create: `tests/test_scoped_promotion.py`

- [x] **Step 1: 写失败测试**：覆盖 schema、research/offline、identity、四字段 scope、注册/冻结/forward 日期、path traversal、symlink escape、缺失文件和 SHA 漂移。
- [x] **Step 2: 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_preregistration.py` 并确认失败**：初始合同缺口和后续质量审查攻击均先得到预期 RED。
- [x] **Step 3: 实现 `PreregistrationBinding`、`load_preregistration_binding()`、`binding_from_payload()` 和 `forward_boundary()`；所有日期比较使用验证后的 binding，新证据不得读取固定全局日期**：增加闭合 MA5 scope 映射、策略版本和本地 Git 审计锚点。
- [x] **Step 4: 实现 `tools/scoped_promotion.py preregister`，使用 `atomic_write_immutable` 生成独立 JSON；相同参数幂等，不同内容冲突失败**：compare-or-create 由 bundle lock 串行化，并覆盖并发冲突回归。
- [x] **Step 5: 为 `freeze` 写失败测试**：覆盖 freeze manifest schema、预注册 binding、watchlist/symbols、benchmark、数据切片行数/哈希、combined digest、backtest path/SHA/参数，以及每个标的的 `fact_provenance` raw path/hash/checked_at/reason codes。
- [x] **Step 6: 实现 `freeze`**：只接受冻结日 15:30 后完成的 Hithink 日线 provenance；盘中记录、缺标的、缺 raw、hash 漂移、非空 reason codes 或 backtest 漂移都非零退出且不写文件；相同内容幂等，不同内容冲突。
- [x] **Step 7: 为 `validation-manifest` 写失败测试并实现**：从 freeze manifest 加 OOS、paper input/report、daily reports 和 `evaluation_end` 生成完整 `task7_forward_validation_input`；必须重验所有路径/SHA 和到 evaluation_end 的切片/provenance，且不得修改 freeze manifest。promotion-eligible 路径要求非空且日期位于冻结边界后的日报 cohort。
- [x] **Step 8: 运行 `conda run --no-capture-output -n panfeng python -m pytest -q tests/test_preregistration.py tests/test_scoped_promotion.py` 并确认通过**：连同 backtest 定向套件为 `104 passed`；提交 `70c39bd`、`0342898`、`21c40a9`、`c85859c`、`8db858c`。

### Task 3: Lifecycle Manifest 绑定和动态冻结日

**Files:**
- Modify: `tools/lifecycle_report.py` (`_bind_validation_manifest`, `_verify_strategy_manifest_sources`, `_read_report`, `_adapt_legacy_report`, `_has_forward_oos_segment`, `_build_report`)
- Test: `tests/test_lifecycle_evidence_bridge.py`

- [x] **Step 1: 写失败测试**：正常 binding、旧 manifest 兼容、缺失引用、path/SHA/strategy/version/scope 漂移、注册日晚于冻结日、manifest freeze 不一致、`evaluation_end == freeze_date`、09-08 OOS 和 digest 敏感性。
- [x] **Step 2: 逐条运行并确认因 `--preregistration-artifact`/动态边界不存在而失败**：补充无 binding 的 promotable spoof、来源多次读取和日报越界攻击。
- [x] **Step 3: 增加可选 CLI 参数；新 promotion-eligible manifest 强制携带 binding；预注册是 scope 权威来源并与 manifest 精确比对；旧无 binding manifest 继续要求 legacy freeze `2026-09-02`**。
- [x] **Step 4: legacy backtest/OOS adapter 从 binding 获取冻结日；新 lifecycle 输出 binding 并纳入 report ID/artifact digest**：backtest/OOS/paper 主来源只读取一次，同一字节用于语义校验、摘要和评估。
- [x] **Step 5: 运行 lifecycle 定向测试；重放旧 `task7-forward` 和 09-07 aggregate manifest，确认仍为 non-promotable**：隔离工作树结果 `96 passed, 1 deselected`；唯一排除项因 `data/panfeng.duckdb` 符号链接指向主工作区而被 root confinement 正确拒绝。规格复核和质量复核均 `APPROVE`。

### Task 4: Decision -> Settlement -> Paper 的注册 Scope 与边界传导

**Files:**
- Modify: `panfeng/reports/decision_bundle.py`
- Modify: `panfeng/validation/paper_evidence.py` (`_decision_strategy_identity`, `_decision_lifecycle_scope`, `_observation`, `_forward_evidence`, `build_paper_settlement_from_review`, `_settlement_index`)
- Modify: `tools/decision_report.py`
- Modify: `tools/paper_report.py`
- Modify: `tools/paper_settlement.py`
- Test: `tests/test_decision_bundle.py`
- Test: `tests/test_paper_tracking.py`
- Test: `tests/test_lifecycle_evidence_bridge.py`

- [x] **Step 1: 写失败测试**：candidate 的 observed market/sector 与顶层注册 scope 不同；decision 保留两套字段，settlement/paper/lifecycle 使用顶层注册 scope/binding。
- [x] **Step 2: 写攻击测试**：09-08 decision/paper/settlement 拒绝；09-09 在完整 binding 下接受；settlement/paper 缺引用、path/SHA 错配、identity/scope 错配或预注册字节变化均失败并改变下游 digest。
- [x] **Step 3: 运行测试并确认当前 helper 错误使用 candidate scope 或固定 09-02 边界而失败**：补充了半绑定静默升级、多 candidate 错误引用、`setup/position` 漂移和 lifecycle 同 identity/scope 不同 path/SHA 的攻击用例。
- [x] **Step 4: decision CLI 在写入前 root-confined 重验 binding；paper/settlement CLI 对每个 source decision 重验相同 binding；构建器把 binding 传入 observation、settlement、paper source refs 和顶层输出**。
- [x] **Step 5: 保留旧 artifact fallback，但 lifecycle CLI 不得把无独立 binding 的 fallback 提升为 promotion-eligible**：legacy 三字段全缺失时保持无绑定重放；任一部分绑定均 fail closed，不能由默认 MA5 工件隐式补齐。
- [x] **Step 6: 运行 decision、paper、settlement、lifecycle 定向回归**：最终定向结果 `147 passed, 1 deselected`，`tests/test_scoped_promotion.py` 为 `24 passed`；唯一排除项是隔离工作树 DuckDB 符号链接触发 root confinement，留待主工作区复验。Ruff、mypy、`py_compile`、pre-commit 和 `git diff --check` 通过；规格复审与代码质量复审均 `APPROVE`。实现提交为 `9a88098`、`51acc40`、`7ec3376`，维护清理提交为 `e572fcc`。

### Task 5: 09-08 Scoped Freeze Baseline（仅基线）

**Files:**
- Create: `docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json`
- Create: `docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/README.md`
- Create: `docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/freeze-manifest.json`
- Create: `docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/backtest-ma5/report.json`
- Create: `docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/backtest-ma5/report.md`
- Modify: `docs/v2/implementation-plan/acceptance-matrix.md`

- [x] **Step 1: 立即预注册**：`conda run --no-capture-output -n panfeng python tools/scoped_promotion.py preregister --strategy ma5_pullback_right_side --strategy-version 1.0.0 --market-regime trend_or_range --sector-stage not_applicable --setup ma5_pullback_right_side --position starter_only --registration-date 2026-09-08 --freeze-date 2026-09-08 --output docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json`。工件 SHA-256 为 `51d3be9781de092bc2fcef6d6a06d214f5981b8ad57ff13b1df845e5b06277b3`，在 `2026-09-08T15:09:11+08:00` 由提交 `bd6faee559530d62a91eab5193df813db8e679bb` 锚定。
- [x] **Step 2: 收盘后验证数据**：`2026-09-08T17:14+08:00` close/primary heartbeat 返回 `completed/ready`；8 个 watchlist 股票和 `000001.SH` 均有 09-08 Hithink 日线，最新 raw 文件存在、哈希匹配且 reason codes 为空。
- [ ] **Step 3: 生成 scoped in-sample backtest**：`conda run --no-capture-output -n panfeng python tools/backtest.py --db data/panfeng.duckdb --strategy ma5_pullback_right_side --start 2025-01-02 --end 2026-09-08 --watchlist-groups metals,technology_holdings,communication_liquid_cooling --watchlist configs/watchlist.yaml --slippage-perc 0.001 --allowed-market-regimes trend,range --output-json docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/backtest-ma5/report.json --output-markdown docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/backtest-ma5/report.md`。
- [ ] **Step 4: 生成 freeze manifest**：`conda run --no-capture-output -n panfeng python tools/scoped_promotion.py freeze --db data/panfeng.duckdb --watchlist configs/watchlist.yaml --watchlist-groups metals,technology_holdings,communication_liquid_cooling --benchmark-symbol 000001.SH --preregistration-artifact docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json --backtest-report docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/backtest-ma5/report.json --output docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/freeze-manifest.json`。
- [ ] **Step 5: 不生成 OOS、decision、settlement、paper 或 lifecycle**；README 记录 source/adjust/symbols/row counts/raw hashes/commands/artifact hashes、当前时间门槛及旧证据 inventory digest。

### Task 6: 09-09 起 Forward 追加、自动任务和发布门槛

**Files:**
- Modify: `/Users/huadi/.codex/automations/panfeng-oos/automation.toml` only after preregistration exists
- Modify: `docs/v2/implementation-plan/scoped-promotion/ma5-preregistration-implementation-plan.md`

- [ ] **Step 1: 更新自动任务**：MA5 改用 `freeze_date=2026-09-08`、`split-date=2026-09-08`、显式 preregistration binding 和 `--allowed-market-regimes trend,range`；只处理 `2026-09-09` 及以后完整收盘交易日。其它策略继续 legacy aggregate diagnostic，不得晋级。
- [ ] **Step 2: 首个 forward OOS 命令**：沿用 Task 5 的 start、watchlist、成本和 DB 参数，将 `tools/backtest.py --end <完整收盘日> --split-date 2026-09-08 --allowed-market-regimes trend,range` 输出到新的 `forward-append-<交易日>/forward-oos-ma5/`；`evaluation_end` 必须大于 09-08。
- [ ] **Step 3: 生成完整 validation manifest**：`conda run --no-capture-output -n panfeng python tools/scoped_promotion.py validation-manifest --freeze-manifest docs/v2/implementation-plan/evidence/ma5-scoped-freeze-2026-09-08/freeze-manifest.json --db data/panfeng.duckdb --evaluation-end <完整收盘日> --oos-report docs/v2/implementation-plan/evidence/forward-append-<交易日>/forward-oos-ma5/report.json --paper-input-manifest docs/v2/implementation-plan/evidence/forward-append-<交易日>/paper-ma5-manifest.json --paper-report docs/v2/implementation-plan/evidence/forward-append-<交易日>/paper-ma5/report.json --daily-report <该批纳入的每个持久化日报 report.json，可重复> --output docs/v2/implementation-plan/evidence/forward-append-<交易日>/input-slice-manifest.json`。该命令只读取并重验 freeze manifest，不能回写它；输出 schema 必须包含预注册 binding、扩展数据切片/raw provenance、scoped backtest、split OOS、paper input/report 和 daily monitoring refs。
- [ ] **Step 4: 生成 paper/settlement/lifecycle**：decision、paper、settlement CLI 都重验同一 binding；lifecycle 额外传 `--preregistration-artifact docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json` 和 Step 3 的 validation manifest。
- [ ] **Step 5: 运行 Task 7 规定回归**：`conda run --no-capture-output -n panfeng python -m pytest -q tests/test_preregistration.py tests/test_scoped_promotion.py tests/test_lifecycle_evidence_bridge.py tests/test_validation_universe.py tests/test_validation_evaluation.py tests/test_paper_tracking.py tests/test_strategy_lifecycle.py tests/test_backtest_analyzers.py tests/test_backtest_brokers.py tests/test_backtest_cli.py tests/test_backtest_feeds.py tests/test_backtest_strategies.py tests/test_review_signals.py tests/test_decision_bundle.py`。
- [ ] **Step 6: 运行全量回归、Ruff、changed-file mypy、`py_compile`、pre-commit 和 `git diff --check`**；真实数据测试必须在主工作区运行以通过 root confinement。
- [ ] **Step 7: 证明旧证据未变**：`git diff --exit-code 409e45af4f84d674299e4676c9ad7d5984c03e77 -- docs/v2/implementation-plan/evidence/task7-forward docs/v2/implementation-plan/evidence/forward-append-2026-09-07`，并重新计算 52 文件递归 SHA inventory，要求 digest 仍为 `f8118e6d81fc8529d239fad29834dcb40d2e1ddf2052f7844313568921b356f5`。
- [ ] **Step 8: 独立规格复核后再做独立代码质量复核**；所有问题修复并重审。
- [ ] **Step 9: 更新本计划勾选状态和验收记录，按 Lore Commit Protocol 创建提交；未经用户明确要求不推送包含用户提交的主分支**。

## 完成定义

- MA5 注册 scope 在 forward evidence 前以独立不可变文件冻结，并被 freeze manifest、validation manifest 和所有 promotion evidence binding。
- Scoped backtest 的每笔入场都真实满足允许的 market regime，不能由 aggregate 重贴标签得到。
- Decision candidate 的观测字段保持原值，settlement/paper 使用独立注册 scope/binding。
- 旧 Task 7/09-07 的 52 个工件逐字不变且仍可重放。
- 09-08 只形成预注册与 in-sample baseline，09-09 起才累计可晋级样本；样本不足时状态保持 `candidate`。
- 定向、全量和静态检查通过，规格审查与代码质量审查均无未解决问题。
