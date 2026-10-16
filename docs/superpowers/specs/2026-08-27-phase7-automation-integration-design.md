# Phase 7 Automation Integration Design

## 1. Purpose

Phase 7 turns the existing Phase 1-6 commands into one heartbeat entrypoint. A scheduled Codex heartbeat must call the project, receive a stable result, and never reconstruct market conclusions in its prompt.

The delivered pipeline is:

```text
refresh primary data
  -> assemble local signal input
  -> pre-scan near-trigger candidates
  -> probe only near-trigger candidates
  -> rebuild signal input with persisted probes
  -> final signal scan
  -> offline immutable daily report
  -> stable JSON and plain-text heartbeat result
```

The existing daily and review CLIs remain offline. Network access stays isolated in the existing hithink, AKShare, and intraday-probe commands. No broker, order, position mutation, or automatic trading path is introduced.

## 2. Current Gaps

The repository already has data refresh, signal scan, intraday probe, daily report, and review CLIs, but it does not yet have:

- a command that assembles the documented signal input from DuckDB and the watchlist;
- a heartbeat orchestrator or shell wrapper;
- one stable automation result envelope;
- layer-specific failure reporting;
- a heartbeat prompt that invokes the project instead of fetching and interpreting data ad hoc.

`tools/signal_scan.py` requires `--input`; the older architecture example using `--date --watchlist` is not a real CLI contract and must be corrected.

## 3. Options Considered

### A. Complete project-owned pipeline (selected)

Add a local signal-input assembler, a Python orchestrator, and a thin shell wrapper. This closes the existing gap, keeps all decisions in tested project code, and gives the heartbeat one stable command.

### B. Orchestrator with externally supplied signal input

This is smaller, but the automation would still depend on an undocumented external producer. It does not satisfy the roadmap's end-to-end refresh and scan flow.

### C. Shell-only orchestration

This minimizes Python code but makes JSON validation, failure attribution, idempotence, and deterministic tests fragile. It is rejected in favor of a thin shell wrapper over a testable Python core.

## 4. Component Boundaries

### `configs/automation.yaml`

Contains automation-only configuration:

- an explicit per-symbol sector-index mapping for the signal universe;
- the primary refresh mode and `history_lookback_calendar_days` (default 400);
- the maximum number of probe candidates;
- output directories.

The mapping is explicit because sector membership must not be guessed. Every mapped symbol must also exist in the watchlist. Missing, duplicated, or unsupported mappings fail closed.

### `panfeng/automation/signal_input.py`

Builds a JSON-safe, versioned signal input from local DuckDB data only. It:

- reads the fixed signal universe from the watchlist plus explicit sector mappings;
- loads hithink stock/ETF bars through the existing table and adjustment contracts;
- computes Phase 3 features with `build_features()`;
- computes market regime from `000001.SH` without future rows;
- computes each symbol's sector stage from its explicitly mapped sector index versus the same-date benchmark;
- derives every non-price field consumed by current rules, including `technology_holding=true` only for symbols that belong to the `technology_holdings` watchlist group;
- serializes row-level daily source gates from persisted `source_status`;
- optionally converts persisted v1 probe artifacts into row-level intraday gates;
- requires exact `trade_date`, timezone-aware source observations, matching `data_date`, and finite values;
- preserves missingness and emits blocked gates instead of filling or guessing values.

The output follows `docs/signal-input-schema.md` and has additive metadata:

```json
{
  "schema_version": 1,
  "artifact_type": "signal_input",
  "trade_date": "2026-08-27",
  "generated_at": "2026-08-27T02:30:00+00:00",
  "gates": {},
  "rows": [
    {
      "code": "002185.SZ",
      "name": "华天科技",
      "trade_date": "2026-08-27",
      "technology_holding": true,
      "close": 18.5,
      "ma5": 18.2,
      "ma20": 17.8,
      "market_regime": "range",
      "sector_stage": "right_side_confirmed",
      "gates": {
        "daily": {
          "status": "available",
          "allowed": true,
          "reason": "required source coverage is available",
          "observations": [
            {
              "source": "hithink",
              "status": "available",
              "checked_at": "2026-08-27T10:00:00+08:00",
              "last_success_at": "2026-08-27T10:00:00+08:00",
              "provider": "hithink-finance",
              "requested_adjust": "qfq",
              "effective_adjust": "qfq",
              "data_date": "2026-08-27"
            }
          ]
        },
        "intraday": {
          "status": "unavailable",
          "allowed": false,
          "reason": "persisted intraday confirmation is unavailable",
          "observations": []
        }
      }
    }
  ]
}
```

Row gates must be embedded at `rows[i].gates`, which is the existing `tools/signal_scan.py` contract. A root-level `row_gates` field is not produced or accepted. Root `gates` is a conservative fallback only; row gates are authoritative for mapped symbols.

Only `load_probe_artifact(...).audit_capability == "complete"` plus a valid v1 probe and an allowed validation result may produce `intraday.allowed=true`. Legacy, `diagnostic_only`, single-source, conflict, stale, wrong-date, missing-timestamp, and otherwise invalid probes always produce a fail-closed row gate. `tools/signal_scan.py` will continue to accept the existing unversioned input shape. The new producer metadata is additive and must not change `scan_records()`.

### `tools/build_signal_input.py`

A thin offline CLI over the signal-input builder:

```text
--date YYYY-MM-DD                 required
--root PATH                       defaults to project root
--db PATH                         defaults to configured DuckDB
--watchlist PATH                  defaults to configs/watchlist.yaml
--automation-config PATH          defaults to configs/automation.yaml
--probe-json PATH                 repeatable
--output-json PATH                required for automation use
--generated-at ISO_OFFSET_TIME    test/replay override
```

It never fetches data and never scans candidates. Invalid explicit inputs return a non-zero exit with a single-line error and no traceback.

### `panfeng/automation/heartbeat.py`

Owns orchestration and the stable result contract. It executes child commands with argv lists and `shell=False` through an injected runner. It never imports network adapters or strategy rules directly.

The command sequence is:

1. Compute `history_start = trade_date - history_lookback_calendar_days` using calendar days. The default is 400 days; it is not silently converted to trading days.
2. Run `fetch_hithink.py` when refresh mode is `primary` or `all` with the exact argv suffix `--date <trade_date> --start-date <history_start> --watchlist <watchlist> --root <project_root>`.
3. Run `fetch_akshare.py` only when refresh mode is `all` with the exact argv suffix `--start <history_start> --end <trade_date> --watchlist <watchlist> --root <project_root> --adjust <configured_adjust>`.
4. Run the pre-scan builder with the exact argv suffix `tools/build_signal_input.py --date <trade_date> --root <project_root> --db <db> --watchlist <watchlist> --automation-config <automation_config> --output-json <run_dir>/signal-input-pre.json --generated-at <generated_at>` and no `--probe-json` arguments.
5. Run the pre-scan with the exact argv suffix `tools/signal_scan.py --input <run_dir>/signal-input-pre.json --output-json <run_dir>/signal-scan-pre.json --output-markdown <run_dir>/signal-scan-pre.md`.
6. Select candidates in persisted order whose classification is `tomorrow_confirm` and whose reasons contain `intraday_confirmation_missing`, capped by configuration.
7. For each selected candidate, run the exact argv suffix `tools/a_share_intraday_probe.py <code> --date <YYYYMMDD> --period 1 --source both`. Machine JSON is the default output, so `--pretty` is forbidden. Persist the exact stdout bytes at `<run_dir>/probes/<code>.json` before they are consumed.
8. Run the final builder with the exact argv suffix `tools/build_signal_input.py --date <trade_date> --root <project_root> --db <db> --watchlist <watchlist> --automation-config <automation_config> [--probe-json <persisted_probe> ...] --output-json <run_dir>/signal-input-final.json --generated-at <generated_at>`. Repeated probe arguments preserve candidate order.
9. Run the final scan with the exact argv suffix `tools/signal_scan.py --input <run_dir>/signal-input-final.json --output-json <run_dir>/signal-scan.json --output-markdown <run_dir>/signal-scan.md`.
10. Run the report with the exact argv suffix `tools/daily_report.py --root <project_root> --db <db> --watchlist <watchlist> [--signal-json <run_dir>/signal-scan.json] [--probe-json <persisted_probe> ...] --output-root <reports_directory>/daily --date <trade_date> --session <session> --generated-at <generated_at> --report-id <run_id>`. The signal option is present only after a successful final scan; repeated probe options include only valid persisted artifacts in candidate order. A degraded report invocation omits unavailable optional artifacts rather than pointing at missing files.
11. Load the immutable report at `<reports_directory>/daily/<trade_date>/<run_id>/report.json`; copy its final actions without re-ranking, upgrading, or rewriting them.

Every suffix above is prefixed with the current Python interpreter. The orchestrator uses no alternative executable and supplies each token as a separate argv item with `shell=False`. The shell wrapper is responsible for entering the `panfeng` Conda environment.

### `tools/heartbeat.py`

Thin CLI for the orchestrator:

```text
--date YYYY-MM-DD                 optional; defaults to Asia/Shanghai local date
--session preopen|intraday|close  optional; defaults from local market time
--refresh none|primary|all        default primary
--root PATH
--run-id YYYY-MM-DD-SESSION-YYYYMMDDTHHMMSSffffffZ
                                    optional canonical replay/recovery ID
--generated-at ISO_OFFSET_TIME    test/replay override
--output-json PATH                optional additional destination
--format json|text                default text
```

`--refresh none` is the deterministic offline smoke mode. It must not touch the network and must still generate a blocked/no-action report when local evidence is unavailable or stale.

When omitted, `--date` is the current Asia/Shanghai calendar date; it never rolls back to a prior trading day. The default session is `preopen` before 09:30, `intraday` from 09:30 through 14:59, and `close` from 15:00 onward. Weekends and holidays use the same clock rule and are expected to fail closed unless the caller provides an explicit historical date/session.

**Daily-bar anchor by session (2026-10-16, "direction 1").** The `--date` argument stays the run date for every session, but the *data anchor* — the last completed daily bar each row is computed against — differs:

- `preopen`: anchored to the previous trading day (`TimeContext.expected_data_date`). Within the 09:15–09:30 window the index/ETF history endpoints do not return the current day's bar, and the stock row is an opening-auction single point, so there is no same-day completed daily bar to anchor on. The builder derives the anchor from `000001.SH` `daily_history` facts strictly before the run date and fails closed when none exist. Run identity (`run_id`, root payload `trade_date`, universe snapshot) still belongs to the run date.
- `intraday` / `close`: anchored to the run date itself; behavior is unchanged.

Indicator snapshots persisted by a `preopen` run are keyed to the anchor date (they are the same values the previous close already recorded, or a backfill when that close never ran) and must never occupy the run date's snapshot slot, which belongs to the evening close run under first-write-wins.

**Two anchors are not one anchor (2026-10-16 regression note).** `anchor_date` (row/feature computation) and `TimeContext.expected_data_date` (the data date fact provenance is read against) are separate concepts and must never be asserted equal across all sessions. `expected_data_date` returns the run date for `close` and the previous trading day for every other session; the row anchor follows the table above. They coincide for `preopen` and `close` — the single-anchor sessions — but for `intraday` they are *inherently* different: rows are computed against the run date's unfinished daily bar (overwritten by the evening close run), while facts are still read against the last completed daily bar. `build_signal_input` therefore only enforces `expected_data_date == anchor_date` for `preopen`/`close` (`_SINGLE_ANCHOR_SESSIONS`); asserting it unconditionally made every intraday run fail with `signal input anchor date does not match expected data date`.

The heartbeat `run_id` is exactly the Phase 6 daily report `report_id`; both use `<trade-date>-<session>-<YYYYMMDDTHHMMSSffffffZ>`. When `--run-id` is omitted, it is derived from `trade_date`, `session`, and `generated_at`. When `--run-id` is supplied without `--generated-at`, the encoded UTC timestamp becomes `generated_at`. When both are supplied, their trade date, session, and UTC timestamp must match exactly or the CLI fails before creating artifacts. This single identity drives the automation directory, the explicit `daily_report.py --report-id`, and exact replay/immutable-conflict checks.

### `scripts/panfeng-heartbeat.sh`

The external heartbeat entrypoint. It resolves the repository directory without relying on the caller's cwd and runs:

```bash
conda run -n panfeng python tools/heartbeat.py "$@"
```

It contains no market logic, curl call, credentials, scheduling logic, or result reinterpretation.

## 5. Artifact Layout and Identity

Each heartbeat run uses an immutable directory:

```text
data/reports/automation/<trade-date>/<run-id>/
  signal-input-pre.json
  signal-scan-pre.json
  signal-scan-pre.md
  probes/<code>.json
  signal-input-final.json
  signal-scan.json
  signal-scan.md
  heartbeat.json
  heartbeat.txt
```

The daily report remains under the Phase 6 daily layout and is referenced by project-relative path. `run_id` is the canonical Phase 6 `report_id`, contains trade date, session, and a UTC timestamp, and is used unchanged by both artifact trees. Exact replay is idempotent; different bytes under an existing ID are rejected. Absolute paths and external basenames never appear in persisted envelopes.

The immutable Phase 6 `report.json` remains the conclusion truth source. `heartbeat.json.final_actions` and `heartbeat.txt` are exact projections of that report, never replacement facts.

## 6. Stable Automation Contract

`heartbeat.json` is the machine truth source:

```json
{
  "schema_version": 1,
  "automation_type": "heartbeat_daily_report",
  "research_only": true,
  "trade_date": "2026-08-27",
  "session": "intraday",
  "run_id": "2026-08-27-intraday-20260827T023000000000Z",
  "generated_at": "2026-08-27T02:30:00+00:00",
  "status": "completed",
  "decision_status": "ready",
  "failed_layer": null,
  "steps": [],
  "artifacts": {},
  "data_integrity": {},
  "final_actions": [],
  "errors": []
}
```

Automation status is `completed`, `degraded`, or `failed`:

- `completed`: all requested steps succeeded and a daily report exists;
- `degraded`: one or more upstream steps failed, but the offline daily report succeeded and exposes the resulting blocked/partial state;
- `failed`: the daily report could not be produced; `final_actions` must be empty.

Each step records a stable layer name, status, exit code, reason code, bounded stderr summary, a bounded `stdout_summary`, timestamps, and project-relative artifact paths. It does not persist full command environments or unrestricted stdout. Structured stdout is parsed and reduced through a per-command allowlist: hithink may retain `coverage`, `symbols`, and bounded `errors`; AKShare may retain `rows_written`, `symbols`, and bounded `errors`; other child commands retain only their documented identifiers, status, counts, and artifact paths. Unknown keys and raw stdout are not persisted.

`heartbeat.txt` is rendered only from the JSON envelope and uses fixed sections:

```text
【运行状态】
【失败层】
【数据完整性】
【最终动作】
【工件】
```

It contains one to three actions only when they exist in the immutable daily report. A blocked report keeps its single non-executable `no_action`. If no report exists, it states that the report layer failed and prints no invented action.

## 7. Failure Semantics

The pipeline continues far enough to produce an honest offline report whenever safe:

- refresh failure: record `data_refresh_failed`, continue using persisted local data;
- signal-input failure: record `signal_input_failed`, skip scans/probes, run daily report without a signal artifact;
- pre-scan failure: record `signal_scan_failed`, skip probes/final scan, run daily report without a signal artifact;
- individual probe failure or single-source result: persist the diagnostic artifact when valid, continue; final scan must remain downgraded by existing gates;
- final scan failure: run daily report without a signal artifact;
- daily-report failure: stop with automation status `failed` and no final actions.

No failed step may be presented as successful. No stale data may be relabeled current. No action may be created outside the daily report.

## 8. Security and Operational Boundaries

- Child commands use fixed project scripts and argv arrays; no `shell=True`, interpolated shell command, or arbitrary executable option.
- User paths are resolved under the project root unless an existing Phase 6 digest-only external descriptor contract explicitly applies.
- Logs and stable envelopes do not include environment variables, tokens, raw network responses, or absolute local paths.
- The automation package contains no HTTP client, hithink SDK call, AKShare call, broker, order, buy, or sell API.
- Existing refresh/probe CLIs remain the only network boundary.
- Existing report, review, scanner, and source-gate contracts remain authoritative.

## 9. Existing Heartbeat Migration

After repository verification, the leader uses the Codex app `automation_update` API, not a repository script or direct TOML edit, to migrate existing heartbeat `000426`:

1. View the current automation and retain its full pre-update response as the rollback source.
2. Preserve `id`, `kind`, `name`, schedule, status, notification policy, and target thread exactly.
3. Replace only the prompt with the project-wrapper instruction below.
4. View the automation again and verify every preserved field plus the new prompt.
5. If verification differs, restore the prior prompt and preserved fields through `automation_update`.

The replacement prompt instructs the heartbeat to:

1. run `scripts/panfeng-heartbeat.sh --session intraday --refresh primary --format text` in this project;
2. return the command output without adding market facts;
3. report a non-zero exit as the layer failure emitted by the wrapper.

The automation prompt must not invoke hithink, AKShare, Tencent, Eastmoney, or the probe directly.

## 10. Testing and Acceptance

### Signal-input tests

- exact-date stock and ETF feature rows;
- explicit symbol-to-sector mapping;
- `technology_holding` derived only from watchlist membership;
- no future-row use;
- daily source-status provenance and timezone preservation;
- v1 probe-to-row-gate conversion;
- missing/stale/conflict/single-source/wrong-date cases fail closed;
- invalid mapping/path/schema and non-finite values fail without a successful artifact.

### Orchestrator tests

- exact command order and argv construction;
- calendar-day lookback mapping into exact hithink and AKShare argv;
- two-pass scan/probe/final-scan flow;
- persisted-order probe selection and configured cap;
- refresh, input, scan, probe, and report failure attribution;
- degraded pipeline still produces a truthful blocked report;
- report failure produces no actions;
- final actions exactly equal the daily report and remain limited to one to three;
- stable JSON/text parity, bounded errors, relative paths, and deterministic clock/run ID;
- stdout allowlist extraction for refresh success and failure summaries;
- exact replay and immutable conflict behavior;
- `--refresh none` proves no network command is invoked.

### Integration and release gates

- shell syntax check;
- targeted Phase 3-7 tests;
- full `pytest`, `compileall`, and `pyflakes`;
- scans proving no network imports in `panfeng/automation`, `tools/build_signal_input.py`, or report code;
- scans proving no broker/order path;
- real DuckDB offline smoke using `--refresh none`;
- independent spec review, code-quality/security review, and completion verification;
- view the updated heartbeat through the Codex automation API and confirm schedule preservation plus project-wrapper-only prompt.

## 11. Explicit Non-Goals

- no UI or dashboard;
- no new scheduler implementation;
- no direct network implementation in the orchestrator;
- no automatic order placement, position sizing, stop execution, or brokerage integration;
- no strategy threshold changes, candidate re-ranking, or retrospective parameter tuning;
- no replacement of immutable report/review artifacts with automation stdout.
