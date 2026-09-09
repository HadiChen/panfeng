# Panfeng TODO

## Market-dependent checks

- [x] On the next trading day after 09:30 Asia/Shanghai, run the intraday heartbeat and require valid Tencent + Eastmoney evidence for any candidate.
- [x] After that session closes, run `scripts/panfeng-heartbeat.sh --session close --refresh all --format text` and verify the target trade date, source gates, `final_actions[*].executable`, and T+1 fields. The 2026-08-31 close run was completed; it remained `degraded` / `blocked` because the intraday probe had no usable source.
- [x] After the one-trading-day evaluation window ends, rerun `tools/review_signals.py` with the actual review date and settle the current `pending` review. The latest 2026-08-28 close report was reviewed on 2026-08-31 with 5 `not_missed` and 0 `pending` results.
- [ ] Keep the fail-closed gate if either source is missing, timestamps are outside a trading session, dates disagree, or an ETF falls behind the target date. On 2026-08-31, Tencent's 16:00:54 quote timestamp did not match its last 15:30 minute bar, while Eastmoney returned curl exit 52; do not loosen this gate.

## Next product target

- [x] Prepare and approve the Phase 8 local read-only dashboard specification.
- [x] Write the Phase 8 implementation plan for FastAPI + React + TypeScript 7 + Rspack + Rstest + Biome + Semi Design.
- [x] Execute `docs/superpowers/plans/2026-08-29-phase8-local-dashboard.md` task by task, starting with the read-only repository and artifact-security boundaries. Completed with backend, frontend, and desktop/mobile E2E verification on 2026-09-01.
- [x] Reuse `report.json` as the only action fact source; expose provenance, gate status, blocked reasons, and review state without any order or broker path.

## Chip distribution feature

Current status: documentation and generic field contract only. The production
feature is not implemented. Do not treat the presence of `SignalEvidence.kind`
or the `chip_context` example in the v2 documents as evidence that the runtime
chain exists.

- [ ] Add a traceable chip-distribution source adapter, initially evaluating
  AKShare `stock_cyq_em`, without using a returned chip peak as actual holder or
  main-force cost.
- [ ] Persist the immutable raw response and provenance before normalization or
  interpretation, including source, endpoint/algorithm, algorithm version,
  adjustment mode, data date, calculated time, content hash and failure reason.
- [ ] Define a chip-specific evidence contract. Require
  `algorithm_or_endpoint`, `algorithm_version`, `adjustment_mode`,
  `calculated_at` and `confidence`; force `is_hard_constraint=false` and allow
  only `confirming` or `explanatory` roles.
- [ ] Produce `chip_context` for every evaluated symbol. Missing, stale or
  unusable data must be represented explicitly as `unknown` and must not block
  a core price-structure setup.
- [ ] Permit continuous-change comparisons only when source, endpoint or
  algorithm, algorithm version and adjustment mode are identical; reset the
  comparison baseline when any identity changes or observations are not
  continuous.
- [ ] Treat estimated dense zones only as potential support or pressure. Require
  confirming price structure, volume behavior and VWAP evidence before adding
  a support/pressure explanation.
- [ ] Keep chip evidence out of setup `required`, setup `veto`, hard scores,
  trigger prices, invalidation levels, stop-loss lines, portfolio budgets and
  account actions. A chip-only change must not change the canonical hard action.
- [ ] Add `chip_context` and its provenance to persisted signal artifacts,
  decision reports and the read-only dashboard without recomputing or upgrading
  actions in the reporting/UI layer.
- [ ] Add adversarial contract and pipeline tests for forged main-force cost,
  missing provenance, cross-source/version/adjustment comparisons, missing data,
  and attempts to inject chip evidence into hard actions.
- [ ] Run at least one frozen, real and replayable sample through raw response,
  calculation/adaptation, `signal_evidence`, `chip_context` and final decision.
  Record source time, hashes, calculation output and an action-invariance
  comparison; fixture-only evidence cannot complete this item.

Completion gate: all steps above pass focused tests and the full project gates;
the real sample is reproducible from persisted raw bytes; no report emits an
unqualified precise "main-force cost"; and changing only chip data cannot alter
`required`, `veto`, risk levels or account actions.

## Current evidence

- The `2026-08-31-intraday-20260831T032617378977Z` heartbeat completed through
  the updated `primary` path: Hithink refreshed 23 symbols and AKShare refreshed
  only the two ETFs. The candidate probe had matching Tencent + Eastmoney dates
  and prices, but Tencent quote-only extrema timestamps kept it
  `diagnostic_only`, so every indexed action remained non-executable.
- The Conda-backed wrapper is operational again. A same-window rerun kept the
  Hithink `index.history` raw count at `195 -> 195`, proving the successful cache
  was reused; the lunch-break probe failed closed without changing the report
  conclusion.
- Local data validation reports `issues=[]`; the full Conda Python suite passes
  with 623 tests.
- The `2026-08-31-close-20260831T075303996202Z` refresh reached 2026-08-31
  across Hithink daily bars, index bars, fund bars, sectors, and the limit-up
  pool; AKShare's ETF `qfq` fallback also reached 2026-08-31. The heartbeat
  correctly remained `degraded` / `blocked`, with no executable final action.
- The one-trading-day review for the latest 2026-08-28 close report is complete:
  all 5 non-executable classifications settled as `not_missed`, with 0 pending,
  false-positive, blocked, or execution-error results. This is a review of the
  classifications, not evidence that five trade signals succeeded.
- Data coverage still has 10 fail-closed `daily_history` provenance conflicts,
  including both ETFs. No ingestion failure was added on 2026-08-31, but the
  historical provenance conflicts remain an explicit residual risk.
- Phase 8 verification on 2026-09-01: backend full suite `703 passed`; frontend
  frozen-lockfile install, generated API type check, TypeScript, Biome, Rstest
  (`45 passed`), Rspack build, and Playwright desktop/mobile E2E (`10 passed`)
  all succeeded. The build retains non-failing bundle-size warnings.
- Phase 8 remains read-only and loopback-only. Follow-up product work is limited
  to the explicitly deferred heartbeat monitoring, ECharts time-series contract,
  and bundle-size optimization; none changes the current market-dependent gate.
- The 2026-09-02 backtest follow-up covered all 8 stock symbols in the three
  watchlist stock groups, with full-sample, 0/0.1%/0.2%/0.5% slippage scans,
  fixed `2026-03-31` in/out-of-sample splits, and 120/20 trading-day rolling
  out-of-sample windows for all three strategies. Results and reproducible
  commands are recorded in
  `docs/real-data-backtest-followup-2026-09-02.md`; sparse and mixed OOS
  windows do not support parameter changes.

## Research validation follow-up

- [x] Expand the real backtest universe to all 8 current watchlist stocks and
  run baseline, slippage sensitivity, fixed split OOS, and rolling OOS checks
  without changing strategy parameters (2026-09-02).
- [ ] Accumulate additional market regimes and independent validation data
  before considering any pre-registered parameter hypothesis; do not select an
  optimum from the current small or sparse samples.

- [x] Freeze a research specification before evaluating the newly fetched
  historical segment; use the 2022-01-04 to 2025-08-22 period as an unseen
  historical holdout and keep the previously inspected 2025-08-25 onward
  period labeled as replication only (2026-09-02).
- [x] Fetch and validate Hithink history back to 2022-01-04, then run all three
  strategies across the full 8-stock universe with baseline, four slippage
  levels, and 120/20 rolling OOS windows. Results are recorded in
  `docs/real-data-backtest-independent-validation-2026-09-02.md`; no parameter
  changes were made.
- [x] Run the first true forward holdout after the specification freeze using
  the complete 2026-09-03 to 2026-09-04 trading-day data. All three strategies
  remained sparse with 0 closed OOS trades and 0 promotion-eligible paper
  trades; evidence is frozen under `docs/v2/implementation-plan/evidence/task7-forward/`
  and must not be presented as strategy validation (2026-09-07).
- [ ] Continue appending newly available trading days until each strategy and
  lifecycle scope has enough independent OOS and paper evidence for its
  configured promotion gate; never backfill this requirement with historical
  or system-level no-action inventory.
