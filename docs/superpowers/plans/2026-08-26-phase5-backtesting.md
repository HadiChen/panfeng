# Phase 5 Backtrader Research Backtesting Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a research-only Backtrader pipeline that evaluates three Phase-4-aligned A-share strategies under T+1, fee, slippage, price-limit, no-lookahead, and data-provenance constraints.

**Architecture:** DuckDB frames are validated before becoming Backtrader feeds. A custom broker and commission scheme enforce A-share execution constraints, separate strategy modules emit next-bar orders, and a focused analyzer/runner layer produces JSON and Markdown research reports including OOS and sensitivity evidence.

**Tech Stack:** Python 3.11, Backtrader 1.9.78.123, DuckDB, Pandas, pytest.

**Workspace constraint:** This directory is not a Git repository, so commit steps are replaced by verified checkpoints. Do not initialize Git as part of Phase 5.

---

### Task 1: Build strict DuckDB feeds

**Files:**
- Create: `panfeng/backtesting/__init__.py`
- Create: `panfeng/backtesting/feeds.py`
- Create: `tests/test_backtest_feeds.py`

- [x] Write failing tests for a valid stock frame, source/adjust isolation, duplicate dates, invalid OHLC, zero/negative prices, insufficient warmup, and non-stock watchlist codes.
- [x] Write failing tests that `000001.SH` is loaded from `index_daily_bars` as a read-only benchmark and cannot appear in the tradable feed set.
- [x] Run `conda run -n panfeng pytest tests/test_backtest_feeds.py -q`; RED observed with missing module/API.
- [x] Implement `load_stock_frame(store, symbol, start, end, source, adjust, warmup_bars)` using parameterized SQL and canonical symbol validation.
- [x] Implement `validate_bar_frame()` requiring sorted unique dates, finite positive OHLC, `low <= open/close <= high`, nonnegative volume, and at least 60 bars including warmup.
- [x] Implement `to_backtrader_feed(frame, name)`, explicit tradable guard, and benchmark loading from `index_daily_bars`.
- [x] Re-run targeted tests; `13 passed`, spec and quality reviews approved.

### Task 2: Implement A-share commission and broker constraints

**Files:**
- Create: `panfeng/backtesting/brokers.py`
- Create: `tests/test_backtest_brokers.py`

- [x] Write failing unit tests for minimum commission, proportional commission, sell-only stamp tax, and 100-share lot rounding.
- [x] Write failing integration fixtures proving one-price limit-up buy rejection, one-price limit-down sell rejection, zero-volume rejection, and same-day sell rejection.
- [x] Add tests that a per-symbol 20% limit override changes only the configured symbol while the conservative global default remains 10%.
- [x] Run `conda run -n panfeng pytest tests/test_backtest_brokers.py -q`; RED observed for missing broker constraints and later review regressions.
- [x] Implement `AShareCommissionInfo._getcommission()` with configurable commission, minimum commission, and sell stamp tax.
- [x] Implement `round_lot_size()` with finite positive validation and 100-share floor rounding.
- [x] Implement `AShareBroker` by overriding market execution: reject unsafe bars with explicit `reject_reason`, record buy execution dates, apply per-symbol limit overrides, and prevent sell execution on the buy date.
- [x] Re-run targeted tests; `28 passed`, spec and quality reviews approved.

### Task 3: Implement strategy base and three rule modules

**Files:**
- Create: `panfeng/backtesting/strategies/__init__.py`
- Create: `panfeng/backtesting/strategies/base.py`
- Create: `panfeng/backtesting/strategies/ma5_pullback_right_side.py`
- Create: `panfeng/backtesting/strategies/trend_breakout_pullback.py`
- Create: `panfeng/backtesting/strategies/sector_prelaunch_starter.py`
- Create: `tests/test_backtest_strategies.py`

- [x] Write failing tests proving signal-day close never fills on the same bar and orders execute no earlier than the next bar open.
- [x] Add a dedicated red/green fixture where the current bar makes a new high but the prior 20 bars do not; prove `prior_high_20` excludes the current bar and cannot use the current high as its own breakout threshold.
- [x] Add boundary tests for every numeric threshold from the approved design, including RSI/no-chase and exact MA distance limits.
- [x] Add tests for weak/insufficient history, group exclusion, maximum positions, no pyramiding, and T+1 exit.
- [x] Add benchmark fixtures for exact `trend` (`close > ma20 > ma60`), `weak` (`close < ma20 < ma60`), and `range` fallback tagging, including aligned-date behavior.
- [x] Implement `AShareStrategyBase` with per-data pending orders, lot sizing, benchmark regime tagging, group metadata, next-bar orders, and shared MA20 exit.
- [x] Implement the MA5 pullback strategy with the exact Phase-4 thresholds.
- [x] Implement the trend breakout/pullback strategy with `Highest(high(-1), 20)` and a 10-bar breakout window.
- [x] Implement the sector prelaunch proxy with required watchlist groups and exact volume/RSI/distance thresholds.
- [x] Re-run targeted tests; `46 passed`, spec and quality reviews approved.

### Task 4: Implement analyzers and report contract

**Files:**
- Create: `panfeng/backtesting/analyzers.py`
- Create: `panfeng/backtesting/reports.py`
- Create: `tests/test_backtest_analyzers.py`

- [x] Write failing tests using fixed closed-trade/equity fixtures for win rate, average net PnL, consecutive losses, holding days, annual breakdown, regime/group/symbol breakdown, and worst drawdown dates.
- [x] Add report-contract tests for start cash, end cash, total return, open-position count, rejected-order count/reasons, data range, source, adjust, strategy parameters, ST limitation, and every execution assumption.
- [x] Implement pure metric helpers first, then a Backtrader analyzer that records orders, trades, daily equity, entry regime, and group metadata.
- [x] Implement `render_backtest_markdown(report)` with escaped table cells and mandatory assumption/data-limit sections.
- [x] Re-run targeted tests; `14 passed`, spec and quality reviews approved.

### Task 5: Build the runner and CLI

**Files:**
- Create: `panfeng/backtesting/engine.py`
- Create: `tools/backtest.py`
- Create: `tests/test_backtest_cli.py`

- [x] Write failing tests for config validation, strategy registry, explicit symbol/group resolution, non-stock rejection, fixed-period execution, and JSON/Markdown parity.
- [x] Add tests for parsing a per-symbol limit override mapping and rejecting malformed/unknown symbols or percentages outside `(0, 1)`.
- [x] Implement `BacktestConfig` validation: dates, cash, rates, global/per-symbol limit percentages, position fraction, maximum positions, source/adjust, split/walk-forward arguments.
- [x] Implement `run_backtest()` to load `000001.SH` from `index_daily_bars` as the nontradable benchmark plus stock feeds, configure broker/commission/slippage, add the selected strategy/analyzers, and return the complete serializable report contract.
- [x] Implement CLI arguments and nonzero fail-closed errors without traceback for expected input/data failures.
- [x] Re-run targeted tests; `48 passed`, including CLI JSON/Markdown output and real-trading-calendar warmup regressions.

### Task 6: Add OOS, rolling, and sensitivity research modes

**Files:**
- Modify: `panfeng/backtesting/engine.py`
- Modify: `tools/backtest.py`
- Modify: `tests/test_backtest_cli.py`

- [x] Write failing pure tests for split-date segments and non-overlapping walk-forward test windows.
- [x] Write failing tests that sensitivity variants are predefined, include baseline, and never select or label an optimum from test results.
- [x] Implement segment generation with warmup history while suppressing trades before each segment start.
- [x] Implement baseline/conservative/lenient parameter variants and report comparable trades, win rate, return, and max drawdown.
- [x] Add per-regime, per-group, per-symbol, annual, and worst-period results to every segment.
- [x] Re-run targeted tests; Phase-5 suite `152 passed`, with stateful walk-forward and weak-regime boundary coverage.

### Task 7: Documentation and completion verification

**Files:**
- Modify: `README.md`
- Modify: `docs/implementation-roadmap.md`
- Create: `docs/backtesting.md`

- [x] Document commands, strategy thresholds, data qualification, T+1, fees, slippage, global/per-symbol price-limit assumptions, OOS/sensitivity usage, missing ST metadata, and known limitations.
- [x] Run a real DuckDB smoke backtest over `600183.SH` (`2025-08-25` to `2026-08-24`) and inspect JSON/Markdown outputs.
- [x] Run `conda run -n panfeng pytest -q`; `323 passed`.
- [x] Run `conda run -n panfeng python -m compileall -q panfeng tools tests`; clean.
- [x] Run `conda run -n panfeng pyflakes panfeng tools tests`; clean.
- [x] Search the project for broker/order API integration outside the research simulator and confirm there is no live-order path.
- [x] Dispatch a final independent code review; all CRITICAL/HIGH/MEDIUM findings were fixed and the final verdict was `FINAL APPROVED`.
