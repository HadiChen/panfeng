# Phase 7 Automation Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build one project-owned heartbeat command that refreshes data, assembles deterministic signal input, performs the two-pass scan/probe flow, produces the immutable offline daily report, and returns a stable research-only result without inventing actions.

**Architecture:** Add an offline signal-input builder and a Python heartbeat orchestrator behind thin CLIs and a shell wrapper. The orchestrator invokes only fixed project commands with argv arrays, persists immutable intermediate artifacts, and treats the Phase 6 `report.json` as the sole source of final actions. Existing scanner, report, review, network adapters, and strategy thresholds remain unchanged.

**Tech Stack:** Python 3.11, DuckDB, pandas, PyYAML, pytest, existing Panfeng report/source-gate contracts, POSIX shell.

**Approved spec:** `docs/superpowers/specs/2026-08-27-phase7-automation-integration-design.md`

**Workspace constraint:** This workspace has no `.git` metadata. Do not initialize Git or add commit steps; preserve all existing files and use the plan checkboxes plus test evidence as the execution ledger.

---

## File Structure

- Create `configs/automation.yaml`: explicit symbol universe to sector-index mapping, lookback, probe cap, and output settings.
- Create `panfeng/automation/__init__.py`: public automation package exports only.
- Create `panfeng/automation/signal_input.py`: offline configuration validation, DuckDB history reads, feature/regime/stage assembly, and row-gate serialization.
- Create `panfeng/automation/heartbeat.py`: command planning, injected subprocess runner, two-pass orchestration, immutable automation artifacts, result envelope, and text projection.
- Create `tools/build_signal_input.py`: thin fail-closed signal-input CLI.
- Create `tools/heartbeat.py`: thin heartbeat CLI with Asia/Shanghai defaults.
- Create `scripts/panfeng-heartbeat.sh`: cwd-independent Conda wrapper with no market logic.
- Create `tests/test_signal_input_builder.py`: unit/contract tests for local input assembly and probe gates.
- Create `tests/test_heartbeat_automation.py`: orchestration, failure, immutability, and JSON/text parity tests.
- Modify `README.md`: operator entrypoint, offline smoke, and research-only boundary.
- Modify `docs/implementation-roadmap.md`: Phase 7 delivered behavior and evidence.
- Modify `docs/technical-architecture.md`: replace stale `signal_scan --date --watchlist` example with the project wrapper flow.
- Modify `docs/data-sources-and-interfaces.md`: stable heartbeat schema, failure semantics, and authority boundary.

Do not modify `panfeng/strategies/rules.py`, `tools/signal_scan.py`, Phase 6 report/review network boundaries, backtesting brokers, or strategy thresholds unless a newly written regression proves an existing defect and the leader explicitly records the scope change.

## Task 1: Re-establish the Approved Baseline

**Files:**
- Verify: `panfeng/reports/snapshot.py`
- Verify: `panfeng/reports/review.py`
- Verify: `panfeng/storage/duckdb_store.py`
- Verify: `tests/test_report_snapshot.py`
- Verify: `tests/test_daily_report.py`
- Verify: `tests/test_review_signals.py`
- Verify: `tests/test_storage.py`

- [x] **Step 1: Run the four repaired regression suites**

Run:

```bash
conda run -n panfeng pytest -q \
  tests/test_report_snapshot.py \
  tests/test_daily_report.py \
  tests/test_review_signals.py \
  tests/test_storage.py
```

Expected: all pass. The observed approved-spec baseline is `141 passed`; record the actual count rather than treating a historical count as a permanent assertion. No failure may be classified as a Phase 7 baseline without investigation.

- [x] **Step 2: Run the full suite before new production code**

Run: `conda run -n panfeng pytest -q`

Expected: all tests pass. Record the exact count in this plan. If a failure appears, use `superpowers:systematic-debugging` and repair only the proven regression before continuing.

- [x] **Step 3: Record baseline evidence**

Append the exact targeted/full counts and date to the execution evidence section. Do not change application code in this task unless a test proves a defect.

## Task 2: Lock the Automation Configuration Contract

**Files:**
- Create: `configs/automation.yaml`
- Create: `panfeng/automation/__init__.py`
- Create: `panfeng/automation/signal_input.py`
- Create: `tests/test_signal_input_builder.py`

- [x] **Step 1: Write failing configuration tests**

Add tests that require:

```python
config = load_automation_config(root / "configs/automation.yaml", watchlist=watchlist)
assert config.history_lookback_calendar_days == 400
assert config.max_probe_candidates >= 0
assert config.sector_by_symbol["002185.SZ"] == "885756.TI"
```

Also assert fail-closed behavior for a missing mapped symbol, duplicate YAML key after normalization, sector code outside `sector_indices`, unsupported symbol syntax, Boolean integer fields, zero/negative lookback, and path values escaping the project root.

- [x] **Step 2: Run the configuration tests and verify RED**

Run: `conda run -n panfeng pytest -q tests/test_signal_input_builder.py -k automation_config`

Expected: FAIL because `panfeng.automation.signal_input` and `configs/automation.yaml` do not exist.

- [x] **Step 3: Add the minimal immutable config model and parser**

Implement focused frozen dataclasses, for example:

```python
@dataclass(frozen=True)
class AutomationConfig:
    history_lookback_calendar_days: int
    max_probe_candidates: int
    sector_by_symbol: Mapping[str, str]
    output_directory: Path
```

The YAML must enumerate each signal symbol explicitly. Use an automation-only `yaml.SafeLoader` subclass whose mapping constructor rejects duplicate raw keys before construction; after loading, separately reject symbol keys that collide after canonical normalization. Validate normalized codes against the loaded watchlist, require the mapped index in `sector_indices`, reject implicit sector guessing, and resolve the output directory under the project root. Do not add a YAML dependency.

- [x] **Step 4: Run the configuration tests and verify GREEN**

Run: `conda run -n panfeng pytest -q tests/test_signal_input_builder.py -k automation_config`

Expected: PASS.

## Task 3: Build Exact-Date Feature Rows Without Lookahead

**Files:**
- Modify: `panfeng/automation/signal_input.py`
- Modify: `tests/test_signal_input_builder.py`

- [x] **Step 1: Write failing stock/ETF/history tests**

Create a temporary initialized DuckDB with:

- a stock in `daily_bars`;
- an ETF in `fund_daily_bars`;
- `000001.SH` in `index_daily_bars`;
- each configured sector index in `index_daily_bars`;
- at least 80 chronological rows before the target and one deliberate future row.

Assert that `build_signal_input(...)` emits exactly one row per mapped symbol for the requested date, reads the correct table/adjustment, computes the current Phase 3 columns through `build_features()`, and is byte-equivalent when every future row is removed.

- [x] **Step 2: Run the exact-date tests and verify RED**

Run:

```bash
conda run -n panfeng pytest -q tests/test_signal_input_builder.py \
  -k 'exact_date or stock_and_etf or no_future or sector_mapping'
```

Expected: FAIL because history loading and row assembly are not implemented.

- [x] **Step 3: Implement local history reads and feature assembly**

Keep SQL fixed and parameterized. For every series use `trade_date <= requested_date`, ascending order, source `hithink`, and the configured effective adjustment. Use:

```python
features = build_features(history)
regimes = market_regime(build_features(benchmark_history))
sector_features["benchmark_close"] = aligned_benchmark_close
stages = sector_stage(build_features(sector_features))
```

Derive `technology_holding` only from membership in the `technology_holdings` group. Preserve `None` for unavailable/non-finite indicators in the row rather than coercing values. Include all fields currently consumed by `scan_symbol()`, including `prior_high_20` computed from history ending one row before the target date.

- [x] **Step 4: Add failure-path tests before relaxing any validation**

Assert no successful artifact for missing target-date bars, conflicting hithink adjustments, missing benchmark/sector rows, non-monotonic/duplicate dates, a mapping not present in the watchlist, or any JSON non-finite value. Expected failures must identify the symbol/layer without exposing absolute paths.

- [x] **Step 5: Run builder tests and verify GREEN**

Run: `conda run -n panfeng pytest -q tests/test_signal_input_builder.py -k 'exact_date or stock_and_etf or no_future or sector_mapping or technology_holding or non_finite'`

Expected: PASS.

## Task 4: Serialize Daily and Intraday Row Gates Fail-Closed

**Files:**
- Modify: `panfeng/automation/signal_input.py`
- Modify: `tests/test_signal_input_builder.py`

- [x] **Step 1: Write failing daily-gate provenance tests**

Insert source observations with timezone-aware `checked_at`, `last_success_at`, `data_date`, provider, requested adjustment, and effective adjustment. Assert the row contains `rows[i].gates.daily`, preserves those fields, and allows only an exact-date valid hithink observation.

Parameterize missing, stale, wrong-date, future timestamp, adjustment conflict, unavailable, and malformed observations. Each must serialize a blocked gate or reject invalid stored input; none may become `allowed=true`.

- [x] **Step 2: Write failing probe audit tests**

Use existing Phase 6 probe fixtures/helpers to cover:

- v1 dual-source, matching-date, time-verifiable, `audit_capability=complete` and allowed validation;
- valid v1 but `diagnostic_only`;
- legacy probe;
- single source;
- conflict;
- stale or wrong date;
- missing quote/extrema timestamps;
- duplicate normalized providers;
- mismatched code.

Only the first case may produce `rows[i].gates.intraday.allowed is True`.

- [x] **Step 3: Run gate tests and verify RED**

Run: `conda run -n panfeng pytest -q tests/test_signal_input_builder.py -k 'daily_gate or probe_gate or audit_capability'`

Expected: FAIL because row-gate production is incomplete.

- [x] **Step 4: Reuse existing source/probe validators**

Serialize `DuckDBStore.source_gate(...)` through the existing source-gate contract. Load probes through `load_probe_artifact(path, trade_date=...)`; require a present v1 artifact, matching symbol/date, `audit_capability == "complete"`, and an allowed recomputed validation result before opening the intraday gate. Keep all other probe states diagnostic and blocked.

Do not add a root-level `row_gates`. Keep row gates under `rows[i].gates`, with conservative unavailable root gates only as fallback.

- [x] **Step 5: Run all signal-input tests and existing scanner contract tests**

Run:

```bash
conda run -n panfeng pytest -q \
  tests/test_signal_input_builder.py \
  tests/test_signal_scan.py \
  tests/test_report_snapshot.py
```

Expected: all pass; existing unversioned signal inputs remain accepted.

## Task 5: Add the Offline Signal-Input CLI

**Files:**
- Create: `tools/build_signal_input.py`
- Modify: `tests/test_signal_input_builder.py`

- [x] **Step 1: Write failing CLI tests**

Call `main(argv, now=...)` directly and assert:

- required `--date` and `--output-json`;
- explicit `--root`, `--db`, `--watchlist`, `--automation-config`, repeated `--probe-json`, and `--generated-at`;
- one compact stdout summary with only documented identifiers/counts/relative artifact paths;
- stable pretty JSON artifact with `schema_version=1`, `artifact_type=signal_input`, `trade_date`, aware `generated_at`, `gates`, and `rows`;
- exit `2`, one bounded stderr line, no traceback, and no output artifact on invalid explicit input.

- [x] **Step 2: Run the CLI tests and verify RED**

Run: `conda run -n panfeng pytest -q tests/test_signal_input_builder.py -k cli`

Expected: FAIL because the CLI does not exist.

- [x] **Step 3: Implement the thin CLI**

Resolve defaults through `load_config()` and `load_watchlist()`. Call the builder once and write with `json.dumps(..., allow_nan=False)`. Use the existing immutable writer if the destination is part of an immutable run; otherwise refuse conflicting existing bytes and allow exact replay.

- [x] **Step 4: Run all builder tests and static checks**

Run:

```bash
conda run -n panfeng pytest -q tests/test_signal_input_builder.py
conda run -n panfeng python -m compileall -q panfeng/automation/signal_input.py tools/build_signal_input.py tests/test_signal_input_builder.py
conda run -n panfeng pyflakes panfeng/automation/signal_input.py tools/build_signal_input.py tests/test_signal_input_builder.py
```

Expected: PASS and no pyflakes output.

## Task 6: Lock the Heartbeat Result and Artifact Contracts

**Files:**
- Create: `panfeng/automation/heartbeat.py`
- Create: `tests/test_heartbeat_automation.py`

- [x] **Step 1: Write failing envelope and rendering tests**

Define a stable result model with:

```python
{
    "schema_version": 1,
    "automation_type": "heartbeat_daily_report",
    "research_only": True,
    "trade_date": "2026-08-27",
    "session": "intraday",
    "run_id": "...",
    "generated_at": "...+00:00",
    "status": "completed|degraded|failed",
    "decision_status": "ready|partial|blocked|unavailable",
    "failed_layer": None,
    "steps": [],
    "artifacts": {},
    "data_integrity": {},
    "final_actions": [],
    "errors": [],
}
```

Assert `render_heartbeat_text(result)` has exactly the fixed five sections and copies action wording, executable flag, and reason data from the report projection without upgrading or rewriting it.

- [x] **Step 2: Write failing path/error/immutability tests**

Assert:

- persisted paths are project-relative;
- external paths become digest-only descriptors where already permitted, never basenames or absolutes;
- stderr and child `errors` are bounded by deterministic item and character caps;
- child stdout is reduced through per-command allowlists;
- exact same `run_id` plus same bytes is idempotent;
- same `run_id` plus different bytes raises an immutable conflict;
- JSON never contains NaN, environment variables, tokens, or full raw network responses.

- [x] **Step 3: Run contract tests and verify RED**

Run: `conda run -n panfeng pytest -q tests/test_heartbeat_automation.py -k 'envelope or render or immutable or bounded or relative'`

Expected: FAIL because the heartbeat module does not exist.

- [x] **Step 4: Implement the result helpers and immutable writer**

Reuse `atomic_write_immutable()` and `project_relative_path()` rather than creating a second immutability/path system. Validate the exact status enums and enforce `status == "failed" -> final_actions == []`. Generate `heartbeat.txt` only from the validated JSON mapping.

- [x] **Step 5: Run contract tests and verify GREEN**

Run: `conda run -n panfeng pytest -q tests/test_heartbeat_automation.py -k 'envelope or render or immutable or bounded or relative'`

Expected: PASS.

## Task 7: Implement Fixed Command Planning and the Two-Pass Flow

**Files:**
- Modify: `panfeng/automation/heartbeat.py`
- Modify: `tests/test_heartbeat_automation.py`

- [x] **Step 1: Write failing exact-argv tests**

Inject a fake runner that captures `list[str]` argv and rejects string commands or `shell=True`. For `2026-08-27`, lookback 400, assert the exact order:

```text
fetch_hithink.py --date 2026-08-27 --start-date 2025-07-23 --watchlist ... --root ...
fetch_akshare.py --start 2025-07-23 --end 2026-08-27 --watchlist ... --root ... --adjust qfq
build_signal_input.py ... --output-json signal-input-pre.json
signal_scan.py --input signal-input-pre.json --output-json signal-scan-pre.json --output-markdown signal-scan-pre.md
... zero or more probe commands without --pretty ...
build_signal_input.py ... repeated --probe-json ... --output-json signal-input-final.json
signal_scan.py --input signal-input-final.json --output-json signal-scan.json --output-markdown signal-scan.md
daily_report.py ... --signal-json signal-scan.json ...
```

Assert refresh `none` includes no fetch or probe network command, `primary` includes only hithink refresh plus selected probes, and `all` includes both refresh commands.

- [x] **Step 2: Write failing persisted-order probe-selection tests**

Build a pre-scan artifact whose persisted candidates mix classifications/reasons. Assert selection retains file order, includes only `tomorrow_confirm` with `intraday_confirmation_missing`, de-duplicates codes, and honors the configured cap. No reranking is permitted.

- [x] **Step 3: Write failing happy-path orchestration test**

The fake runner must materialize the exact artifacts each child promises. Assert:

- pre-input -> pre-scan -> probes -> final-input -> final-scan -> report ordering;
- each probe stdout is persisted exactly as machine JSON;
- final builder receives only project-owned persisted probe paths;
- `daily_report.py` receives only valid persisted `--probe-json` artifacts in candidate order and omits every unavailable optional signal/probe argument;
- final actions equal the loaded immutable report actions byte-for-value;
- completed result contains only allowlisted child summaries.

- [x] **Step 4: Run orchestration tests and verify RED**

Run: `conda run -n panfeng pytest -q tests/test_heartbeat_automation.py -k 'argv or probe_selection or two_pass or happy_path or refresh_none'`

Expected: FAIL because orchestration is not implemented.

- [x] **Step 5: Implement the injected runner and orchestrator**

Use a small `CommandResult` value object whose `stdout` and `stderr` fields are raw `bytes`, and a runner protocol such as:

```python
def run(argv: Sequence[str], *, cwd: Path) -> CommandResult: ...
```

The production runner calls `subprocess.run(list(argv), cwd=..., shell=False, capture_output=True, text=False, check=False)`. Persist successful probe `stdout` bytes with `atomic_write_immutable()` before decoding or consuming them. For summaries and JSON validation, decode a separate copy with strict UTF-8 and fail closed on invalid bytes; never normalize newlines or re-encode the persisted probe. The orchestrator may parse child stdout but must load persisted artifacts for decision inputs. It must never import refresh adapters, network clients, or `scan_records()`.

- [x] **Step 6: Run orchestration tests and verify GREEN**

Run: `conda run -n panfeng pytest -q tests/test_heartbeat_automation.py -k 'argv or probe_selection or two_pass or happy_path or refresh_none'`

Expected: PASS.

## Task 8: Implement Layered Degradation and Honest Failure

**Files:**
- Modify: `panfeng/automation/heartbeat.py`
- Modify: `tests/test_heartbeat_automation.py`

- [x] **Step 1: Write the failure matrix as parameterized RED tests**

Cover each layer independently:

| Failed layer | Required continuation | Final status |
| --- | --- | --- |
| hithink/AKShare refresh | use local DB, continue input/scans/report | `degraded` if report succeeds |
| signal input | skip scans/probes, run report without signal | `degraded` if report succeeds |
| pre-scan | skip probes/final scan, run report without signal | `degraded` if report succeeds |
| individual probe | persist valid diagnostic if possible, final input remains blocked | `degraded` if report succeeds |
| final input/final scan | run report without signal | `degraded` if report succeeds |
| daily report | stop; no report-derived actions | `failed`, `final_actions=[]` |

Each result must identify a stable `failed_layer`/reason code and may never label a failed step successful.

- [x] **Step 2: Add hostile child-output tests**

Return malformed JSON, huge stdout/stderr, nonexistent declared artifact paths, wrong trade date, path traversal, duplicate candidates, and report actions exceeding the Phase 6 contract. Assert bounded, fail-closed outcomes and no traceback in the stable envelope.

- [x] **Step 3: Run failure tests and verify RED**

Run: `conda run -n panfeng pytest -q tests/test_heartbeat_automation.py -k 'failure or degraded or malformed or hostile or report_failed'`

Expected: FAIL until continuation and authority rules are implemented.

- [x] **Step 4: Implement minimal failure state transitions**

Represent steps as data rather than nested exception branches. Continue only along the approved safe paths. Once the daily report fails, force `decision_status="unavailable"`, `status="failed"`, and `final_actions=[]`. When a report succeeds, read its `decision_status`, `data_integrity`, and `final_actions`; do not synthesize them from earlier steps.

- [x] **Step 5: Run the full heartbeat test file**

Run: `conda run -n panfeng pytest -q tests/test_heartbeat_automation.py`

Expected: PASS.

## Task 9: Add the CLI and Cwd-Independent Shell Wrapper

**Files:**
- Create: `tools/heartbeat.py`
- Create: `scripts/panfeng-heartbeat.sh`
- Modify: `tests/test_heartbeat_automation.py`

- [x] **Step 1: Write failing CLI/default-time tests**

Assert:

- timezone is `Asia/Shanghai`;
- before 09:30 -> `preopen`;
- 09:30 through 14:59 -> `intraday`;
- from 15:00 -> `close`;
- weekend/holiday dates are not silently rolled backward;
- explicit `--date`, `--session`, `--refresh`, `--run-id`, `--generated-at`, `--output-json`, and `--format` override defaults;
- omitted `--run-id` derives the canonical ID from trade date, session, and `generated_at`;
- `--run-id` without `--generated-at` parses its encoded UTC timestamp as `generated_at`;
- `--run-id` plus `--generated-at` must match trade date, session, and UTC timestamp exactly;
- any ID/time mismatch exits before creating the automation or daily-report directories;
- JSON and text modes are projections of the same persisted envelope;
- invalid explicit values return exit `2` with one bounded error line.

- [x] **Step 2: Run CLI tests and verify RED**

Run: `conda run -n panfeng pytest -q tests/test_heartbeat_automation.py -k 'cli or default_session or shanghai'`

Expected: FAIL because the CLI/wrapper does not exist.

- [x] **Step 3: Implement the thin CLI**

Expose `parse_args(argv)` and `main(argv=None, now=None, runner=None)` for deterministic tests. `main()` resolves project paths/config, calls the orchestrator once, prints the selected persisted projection, and returns nonzero only when the automation result is `failed` or argument/config validation fails.

- [x] **Step 4: Implement the shell wrapper**

Use only:

```bash
#!/usr/bin/env bash
set -euo pipefail
script_dir="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
project_root="$(dirname -- "$script_dir")"
cd "$project_root"
exec conda run -n panfeng python tools/heartbeat.py "$@"
```

No credentials, network calls, market logic, prompt text, or shell interpolation of user-supplied executable names.

- [x] **Step 5: Verify wrapper and CLI**

Run:

```bash
bash -n scripts/panfeng-heartbeat.sh
conda run -n panfeng pytest -q tests/test_heartbeat_automation.py
```

Expected: shell syntax valid and tests pass.

## Task 10: Document the Delivered Operator Contract

**Files:**
- Modify: `README.md`
- Modify: `docs/implementation-roadmap.md`
- Modify: `docs/technical-architecture.md`
- Modify: `docs/data-sources-and-interfaces.md`
- Modify: `docs/superpowers/plans/2026-08-27-phase7-automation-integration.md`

- [x] **Step 1: Correct stale examples and add the entrypoint**

Document:

```bash
scripts/panfeng-heartbeat.sh --session intraday --refresh primary --format text
scripts/panfeng-heartbeat.sh --date 2026-08-24 --session close --refresh none --format json
```

Remove or correct any claim that `tools/signal_scan.py` accepts `--date --watchlist`. State that `report.json` is authoritative and heartbeat output is a projection.

- [x] **Step 2: Document failure and security boundaries**

Record the `completed/degraded/failed` distinction, per-layer errors, no network in builder/report/review, no broker/order/automatic trading, no prompt-side candidate interpretation, and no trading-day rollback for omitted dates.

- [x] **Step 3: Add exact verification evidence**

Update the roadmap and this plan only with commands actually run and their exact counts/results. Do not mark Phase 7 complete before Tasks 11-14, including the verified migration of automation `000426`.

## Task 11: Run Targeted and Full Repository Verification

**Files:**
- Verify all Phase 3-7 implementation and tests.

- [x] **Step 1: Run targeted Phase 3-7 suites**

Run:

```bash
conda run -n panfeng pytest -q \
  tests/test_features.py \
  tests/test_regime.py \
  tests/test_signal_scan.py \
  tests/test_report_snapshot.py \
  tests/test_daily_report.py \
  tests/test_review_signals.py \
  tests/test_signal_input_builder.py \
  tests/test_heartbeat_automation.py
```

Expected: all pass.

- [x] **Step 2: Run the full suite**

Run: `conda run -n panfeng pytest -q`

Expected: all pass. If any test fails, diagnose and return to the smallest affected task; do not waive it as unrelated without baseline evidence.

- [x] **Step 3: Run compile and static analysis**

Run:

```bash
conda run -n panfeng python -m compileall -q panfeng tools tests
conda run -n panfeng pyflakes panfeng tools tests
bash -n scripts/panfeng-heartbeat.sh
```

Expected: exit 0 and no pyflakes findings.

- [x] **Step 4: Audit forbidden boundaries**

Run:

```bash
if rg -n '^\s*(from|import)\s+(requests|httpx|urllib3|aiohttp|akshare|hithink)' \
  panfeng/automation tools/build_signal_input.py panfeng/reports \
  tools/daily_report.py tools/review_signals.py; then exit 1; fi

if rg -n 'shell\s*=\s*True|os\.system\(|subprocess\.(call|Popen)\(' \
  panfeng/automation tools/build_signal_input.py tools/heartbeat.py; then exit 1; fi

if rg -n '^\s*(from|import).*\b(broker|brokers|order|orders)\b|\b(place_order|submit_order|create_order)\s*\(' \
  panfeng/automation tools/build_signal_input.py tools/heartbeat.py \
  panfeng/reports tools/daily_report.py tools/review_signals.py; then exit 1; fi

rg -n 'subprocess\.run|shell\s*=' panfeng/automation tools/heartbeat.py
rg -n '\b(buy|sell)\s*\(' panfeng/automation tools/build_signal_input.py \
  tools/heartbeat.py panfeng/reports tools/daily_report.py tools/review_signals.py
```

Expected: the first three fail-if-found scans emit no hits and exit 0; the subprocess scan shows only the fixed runner with `shell=False`; any lexical `buy`/`sell` hits are inspected and must be report text/data only, never a callable trading side effect.

Expected: network calls remain confined to existing fetch/probe CLIs; automation contains no broker/order path and report/review remain offline.

## Task 12: Perform a Real DuckDB Offline Smoke

**Files:**
- Verify: `data/panfeng.duckdb`
- Produce: `data/reports/automation/<date>/<run-id>/...`
- Produce: existing Phase 6 daily report bundle referenced by the heartbeat.

- [x] **Step 1: Inspect the latest local data date without mutation**

Run this exact read-only query helper; it derives the required set from the shipped automation config rather than hard-coding a stale count:

```bash
conda run -n panfeng python - <<'PY'
from pathlib import Path
import duckdb
from panfeng.config import load_watchlist
from panfeng.automation.signal_input import load_automation_config

root = Path('/Users/huadi/Desktop/panfeng')
watchlist = load_watchlist(root=root)
config = load_automation_config(root / 'configs/automation.yaml', watchlist=watchlist, project_root=root)
funds = set(watchlist.get('etfs', ())) & set(config.sector_by_symbol)
stocks = set(config.sector_by_symbol) - funds
indexes = {'000001.SH', *config.sector_by_symbol.values()}
required = len(stocks | funds | indexes)
sql = '''
WITH bars AS (
  SELECT thscode, trade_date FROM daily_bars WHERE source = 'hithink'
  UNION ALL
  SELECT thscode, trade_date FROM fund_daily_bars WHERE source = 'hithink'
  UNION ALL
  SELECT thscode, trade_date FROM index_daily_bars WHERE source = 'hithink'
)
SELECT trade_date
FROM bars
WHERE thscode IN (SELECT * FROM UNNEST(?))
GROUP BY trade_date
HAVING COUNT(DISTINCT thscode) = ?
ORDER BY trade_date DESC
LIMIT 1
'''
connection = duckdb.connect(str(root / 'data/panfeng.duckdb'), read_only=True)
try:
    row = connection.execute(sql, [sorted(stocks | funds | indexes), required]).fetchone()
finally:
    connection.close()
if row is None:
    raise SystemExit('no common local data date')
print(row[0].isoformat())
PY
```

Expected: one ISO date. Use exactly that date for the smoke; do not pretend the wall-clock date is locally available.

- [x] **Step 2: Run the wrapper with network disabled by contract**

Run:

```bash
scripts/panfeng-heartbeat.sh \
  --date <verified-local-date> \
  --session close \
  --refresh none \
  --format json
```

Expected: exit 0 when a daily report is produced, status `completed` or `degraded` according to local evidence, `research_only=true`, project-relative artifact paths, and report-derived actions only. No fetch/probe network command may appear in the steps.

- [x] **Step 3: Re-run the exact run ID**

Run again with the emitted `--run-id` and same `--generated-at`.

Expected: exact idempotent replay. Then prove the immutable conflict test in pytest rather than deliberately corrupting a real artifact.

## Task 13: Independent Review and Completion Verification

**Files:**
- Review all created/modified Phase 7 files and the approved spec/plan.

- [x] **Step 1: Request spec-compliance review**

Use a fresh read-only reviewer with the approved spec, this plan, the implemented files, and exact test evidence. Require a verdict plus Critical/High/Medium/Low findings with file/line references.

- [x] **Step 2: Request code quality and security review**

Use an independent reviewer to inspect command injection, path traversal, artifact immutability, stdout/stderr leakage, report authority, network boundaries, no-broker/no-order guarantees, lookahead, and missing failure tests. Fix every accepted Critical/High/Medium finding with RED -> GREEN evidence; review Low findings explicitly.

- [x] **Step 3: Record pre-migration review verdicts**

Record both independent verdicts and all accepted fixes. Do not request the final completion verdict yet; Task 14 migration and post-update view evidence are part of the completion gate.

## Task 14: Migrate Existing Codex Heartbeat `000426`

**External state:** Codex automation API only. Do not edit automation TOML directly.

- [x] **Step 1: View and retain the complete existing automation**

Call `codex_app__automation_update` with exactly `{"mode":"view","id":"000426"}`. Retain the complete returned object in the active task as the rollback source. Confirm `id`, `kind`, `name`, `rrule`, `status`, `notificationPolicy`, `targetThreadId`, and `prompt`; also retain any other updateable fields returned by the API.

- [x] **Step 2: Update only the prompt**

Call `codex_app__automation_update` in `mode:"update"` with the full updateable field set from Step 1, changing only `prompt`. Preserve `id`, `kind`, `name`, `rrule`, `status`, `notificationPolicy`, `targetThreadId`, and every other returned non-prompt field exactly. The replacement prompt must instruct the heartbeat to run, from `/Users/huadi/Desktop/panfeng`:

```bash
scripts/panfeng-heartbeat.sh --session intraday --refresh primary --format text
```

It must return the wrapper output without adding market facts and surface non-zero exit through the wrapper's emitted layer failure. It must not directly invoke hithink, AKShare, Tencent, Eastmoney, or the intraday probe.

- [x] **Step 3: View and verify the updated automation**

Call `codex_app__automation_update` again with exactly `{"mode":"view","id":"000426"}`. Compare every preserved field and the prompt body. If any preserved field changed or the prompt differs, immediately call `mode:"update"` with the complete Step 1 updateable field set, including the original prompt, then view once more and report the failed migration.

- [x] **Step 4: Record release evidence**

Record the verified schedule/status/target preservation and wrapper-only prompt in this plan and the final report without exposing secrets or raw environment data.

- [x] **Step 5: Request final completion verification**

Use a fresh verifier after the successful post-update view. Require it to check all plan boxes/evidence, targeted/full/static/shell/offline smoke gates, both independent reviews, and the `000426` before/update/after field comparison. Do not claim completion until the verifier returns complete with no unresolved blocker.

---

## Execution Evidence

- Approved design: `docs/superpowers/specs/2026-08-27-phase7-automation-integration-design.md`
- Plan review: APPROVE on 2026-08-27
- Baseline targeted tests: `141 passed` on 2026-08-27
- Baseline full suite: `487 passed` on 2026-08-27
- Phase 7 targeted tests: `294 passed` (`tests/test_phase3_indicators.py`, `tests/test_signal_scan.py`, `tests/test_report_snapshot.py`, `tests/test_daily_report.py`, `tests/test_review_signals.py`, `tests/test_signal_input_builder.py`, `tests/test_heartbeat_automation.py`); latest heartbeat-only regression after probe-lock fix: `18 passed`
- Full suite: `555 passed`
- `compileall`: passed (`conda run -n panfeng python -m compileall -q panfeng tools tests`)
- `pyflakes`: passed (`conda run -n panfeng pyflakes panfeng tools tests`)
- shell syntax: `bash -n scripts/panfeng-heartbeat.sh` passed
- forbidden-boundary audit: passed; no automation network imports/order APIs; subprocess is `shell=False`, `text=False`
- real DuckDB offline smoke: passed with `--date 2026-08-24 --session close --refresh none`; local `index_daily_bars` null-key issue correctly degraded/blocked the report
- exact replay: fixed `run_id=2026-08-24-close-20260827T040000000000Z` plus `generated_at=2026-08-27T04:00:00Z` produced byte-identical heartbeat output
- custom lookback regression: `history_lookback_calendar_days=10` produced fetch start date `2026-08-17`; all command-plan stages receive the configured value
- spec-compliance review: `SPEC COMPLIANT`; latest re-review confirms lookback wiring and immutable replay
- quality/security review: `APPROVE`; latest re-review found `0 findings` after probe artifact lock fix
- completion verifier: `COMPLETE`; final gate found no blocker after latest probe-lock fix and current 294/555 verification
- Codex heartbeat migration verification: `000426` prompt-only update completed; post-view/TOML confirms preserved identity, schedule, status, and target thread
