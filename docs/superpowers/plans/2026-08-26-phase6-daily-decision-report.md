# Phase 6 Daily Decision Report And Signal Review Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build offline, immutable, auditable daily decision reports and later-trading-day signal reviews without weakening Phase 4 classifications or source gates.

**Architecture:** Immutable JSON/Markdown run directories are the historical source of truth. DuckDB remains the market-data store and gains only narrow report/signal/review indexes; pure snapshot, daily, review, and render modules sit behind thin CLIs. All executable semantics remain owned by the persisted Phase 4 candidate contract, and missing, stale, conflicted, single-source, wrong-date, or unversioned-inadequate evidence fails closed.

**Tech Stack:** Python 3.11, DuckDB, Pandas, PyYAML, pytest, standard-library `dataclasses`, `hashlib`, `json`, `pathlib`, `zoneinfo`.

**Approved design:** `docs/superpowers/specs/2026-08-26-phase6-daily-decision-report-design.md`

**Workspace constraint:** `/Users/huadi/Desktop/panfeng` is not a Git repository. Do not initialize Git. Replace commit steps with explicit tested checkpoints and record the exact commands/results in the task handoff.

**Execution constraint:** Run every Python command through `conda run -n panfeng`. Use strict RED -> GREEN. After each task, run an implementer self-check, dispatch a read-only native `architect`/spec reviewer against the approved spec, then dispatch a read-only native `code-reviewer`; fix all blocking findings before starting the next task.

---

## File Structure

### New production files

- `panfeng/reports/__init__.py`: public Phase 6 package exports only.
- `panfeng/reports/snapshot.py`: local artifact validation, DuckDB/watchlist reads, Phase 3 diagnostic assembly, and immutable `ReportSnapshot` creation.
- `panfeng/reports/daily.py`: pure daily DTO construction, decision-status calculation, fixed-watchlist mapping, and final-action selection.
- `panfeng/reports/review.py`: pure trading-calendar window construction and deterministic signal-review evaluation.
- `panfeng/reports/render.py`: pure Markdown rendering for daily and review DTOs.
- `panfeng/reports/artifacts.py`: safe report/review identifiers, SHA-256 descriptors, project-relative paths, and atomic immutable bundle writes.
- `tools/daily_report.py`: argument parsing and orchestration only.
- `tools/review_signals.py`: argument parsing and orchestration only.

### Modified production files

- `panfeng/data/source_status.py`: shared parse/validate/serialize helpers for observations and gates.
- `panfeng/storage/duckdb_store.py`: Phase 6 index tables, storage-aware observation reconstruction, and transactional idempotent index APIs.
- `tools/data_coverage.py`: reuse shared source serialization so persisted UTC timestamps regain `+00:00`.
- `tools/signal_scan.py`: additive v1 artifact metadata; no rule, threshold, ranking, or candidate-shape changes.
- `tools/a_share_intraday_probe.py`: additive v1 artifact metadata and timezone-aware generation time; no fetch/cross-validation changes.

### New and modified tests

- Modify `tests/test_source_status.py` and `tests/test_data_coverage.py` for shared serialization and UTC restoration.
- Modify `tests/test_signal_scan.py` and `tests/test_source_status.py` for additive producer metadata.
- Modify `tests/test_storage.py` for index schema and idempotence.
- Create `tests/test_report_snapshot.py` for artifact compatibility, safe paths, local-only assembly, Phase 3 diagnostics, and immutable snapshot contracts.
- Create `tests/test_daily_report.py` for daily DTO, fail-closed status, watchlist mapping, final actions, renderer parity, and CLI behavior.
- Create `tests/test_review_signals.py` for trading-day windows, result/reason contracts, ambiguity protection, renderer parity, and CLI behavior.

### Documentation and checked-in artifacts

- Modify `README.md`.
- Modify `docs/implementation-roadmap.md`.
- Modify `docs/technical-architecture.md` (`panfeng/reporting/` -> canonical `panfeng/reports/`).
- Modify `docs/data-sources-and-interfaces.md` with the narrow index tables and immutable-artifact rule.
- Create one real blocked daily smoke run and one review smoke under `data/reports/daily/`.

---

### Task 1: Share Source Observation Parsing And Serialization

**Files:**
- Modify: `panfeng/data/source_status.py`
- Modify: `panfeng/storage/duckdb_store.py`
- Modify: `tools/data_coverage.py`
- Modify: `tests/test_source_status.py`
- Modify: `tests/test_data_coverage.py`

- [x] **Step 1: Write failing serializer tests**

Add tests proving an aware observation serializes with an offset, a forged naive observation is rejected, and gate serialization recomputes safety instead of trusting `allowed=True`:

```python
def test_source_observation_dict_requires_aware_timestamp():
    forged = SourceObservation("hithink", "unavailable", datetime(2026, 8, 25, 9, 30))
    with pytest.raises(ValueError, match="timezone-aware"):
        source_observation_to_dict(forged)


def test_source_gate_dict_revalidates_allowed_and_expected_date():
    gate = SourceGate("available", True, "forged", (...,))
    result = source_gate_to_dict(
        gate,
        required_sources=frozenset({"hithink"}),
        expected_data_date="2026-08-25",
    )
    assert result["allowed"] is False
```

- [x] **Step 2: Write the persisted-timezone regression**

Create a temporary DuckDB, persist a `+08:00` observation through `write_source_status()`, build the data-coverage report through an extracted pure builder, and assert:

```python
assert report["source_status"][0]["checked_at"].endswith("+00:00")
assert report["source_status"][0]["last_success_at"].endswith("+00:00")
```

Also keep a regression that arbitrary external naive timestamps still raise instead of being guessed as UTC.

- [x] **Step 3: Run RED tests**

Run:

```bash
conda run -n panfeng pytest -q \
  tests/test_source_status.py \
  tests/test_data_coverage.py
```

Expected: failures for missing `source_observation_to_dict`, `source_gate_to_dict`, and coverage builder/storage reconstruction APIs.

- [x] **Step 4: Implement shared pure helpers**

Add these public signatures in `panfeng/data/source_status.py`:

```python
def source_observation_to_dict(observation: SourceObservation) -> dict[str, object]: ...

def source_gate_to_dict(
    gate: SourceGate | None,
    *,
    required_sources: frozenset[str] = frozenset(),
    expected_data_date: str | None = None,
) -> dict[str, object]: ...

def source_observation_from_dict(value: Mapping[str, object]) -> SourceObservation: ...

def source_gate_from_dict(value: Mapping[str, object] | None) -> SourceGate | None: ...
```

Parsing must accept `Z` as UTC, reject naive timestamps, validate ISO `data_date`, validate adjustments/errors/success ordering, normalize source identities, and call `observation_issue()` before allowing a gate.

- [x] **Step 5: Centralize storage-aware reconstruction**

In `DuckDBStore`, add a private `_source_observation_from_storage_row()` that attaches `timezone.utc` only to timestamps read from `source_status`, because those columns are written exclusively through `_naive_utc()`. Reuse it from `source_gate()` and a new `read_all_source_status()` API. Do not make the generic parser accept naive values.

- [x] **Step 6: Refactor coverage report construction**

Extract `build_coverage_report(store, config, generated_at)` from `tools/data_coverage.py`. Serialize status rows with the shared helper instead of calling `.isoformat()` on raw DuckDB naive datetimes. Preserve the existing JSON/Markdown fields and CLI behavior.

- [x] **Step 7: Run GREEN and regression tests**

Run the Step 3 command, then:

```bash
conda run -n panfeng pytest -q tests/test_signal_scan.py tests/test_storage.py
```

Expected: all pass; existing Phase 4 fail-closed behavior remains unchanged.

- [x] **Step 8: Complete review checkpoint**

Verify no serializer fabricates `data_date`, no external naive timestamp is accepted, and `tools/data_coverage.py` emits offsets only for store-reconstructed observations. Run spec review then quality review; resolve all blocking findings.

---

### Task 2: Version Signal And Probe Artifacts With Strict Legacy Compatibility

**Files:**
- Create: `panfeng/reports/__init__.py`
- Create: `panfeng/reports/snapshot.py`
- Modify: `tools/signal_scan.py`
- Modify: `tools/a_share_intraday_probe.py`
- Modify: `tests/test_signal_scan.py`
- Modify: `tests/test_source_status.py`
- Create: `tests/test_report_snapshot.py`

- [x] **Step 1: Write failing producer-contract tests**

Add tests that new signal artifacts contain exactly additive metadata and unchanged Phase 4 counts/candidates:

```python
artifact = build_signal_artifact(scan_report, trade_date="2026-08-25")
assert artifact["schema_version"] == 1
assert artifact["artifact_type"] == "signal_scan"
assert artifact["trade_date"] == "2026-08-25"
assert artifact["candidates"] == scan_report["candidates"]
```

Add a probe test with an injected aware clock:

```python
artifact = build_probe_artifact(result, generated_at=datetime(2026, 8, 26, tzinfo=UTC))
assert artifact["schema_version"] == 1
assert artifact["artifact_type"] == "intraday_probe"
assert artifact["generated_at"].endswith("+00:00")
```

- [x] **Step 2: Write failing legacy/unknown-version tests**

In `tests/test_report_snapshot.py`, prove:

- strict current bare signal shape is detected as v0;
- strict current bare probe shape is detected as v0 and `audit_capability="diagnostic_only"`;
- malformed bare objects are rejected;
- unknown explicit versions are rejected;
- v0 probe cannot satisfy a required timestamp gate or resolve an OHLC path ambiguity.

- [x] **Step 3: Run RED tests**

```bash
conda run -n panfeng pytest -q \
  tests/test_signal_scan.py \
  tests/test_source_status.py \
  tests/test_report_snapshot.py
```

Expected: missing builders/detectors fail before production edits.

- [x] **Step 4: Add additive v1 producer metadata**

Extract `build_signal_artifact(scan_report, trade_date)` and `build_probe_artifact()` so `main()` remains thin. Signal v1 records the single ISO `trade_date` derived from input rows; multiple dates are rejected, and an explicit empty artifact without a verifiable date cannot be used as a Phase 6 signal input. Probe validation normalizes its existing `YYYYMMDD` date for comparison while preserving the original field. Preserve existing root fields and stdout/file behavior. Do not modify `scan_records()`, source gates, rankings, limits, fetch functions, or `cross_validate()`.

- [x] **Step 5: Implement strict artifact detection**

In `panfeng/reports/snapshot.py`, add:

```python
@dataclass(frozen=True)
class LocalArtifact:
    artifact_type: str
    schema_version: int
    compatibility: str
    audit_capability: str
    sha256: str
    content: dict[str, Any]

def load_signal_artifact(path: Path, *, trade_date: date) -> LocalArtifact: ...
def load_probe_artifact(path: Path, *, trade_date: date) -> LocalArtifact: ...
```

Strictly validate candidate roots, dates, observation timestamps, source identities, and JSON-safe finite values. For v0 signal artifacts, infer a date only from one consistent set of candidate observation `data_date` values; an empty or inconsistent v0 artifact is not date-verifiable. Preserve raw parsed content and digest; never rewrite v0 into v1.

- [x] **Step 6: Run GREEN and invariant tests**

Run the Step 3 command plus:

```bash
conda run -n panfeng pytest -q tests/test_signal_scan.py -k "candidate or actionable or source"
```

Expected: all pass and the 5-candidate/2-actionable contract remains unchanged.

- [x] **Step 7: Complete review checkpoint**

Confirm all metadata additions are backward-compatible and a legacy probe remains diagnostic-only. Run spec review then quality review; fix blockers.

---

### Task 3: Add Narrow Immutable DuckDB Index APIs

**Files:**
- Modify: `panfeng/storage/duckdb_store.py`
- Modify: `tests/test_storage.py`

- [x] **Step 1: Write failing schema and allowlist tests**

Assert `report_runs`, `signals`, and `daily_reviews` are created and counted through `ALL_TABLES`, while `write_dataframe()` rejects them because they are not market `DATA_TABLES`.

- [x] **Step 2: Write failing idempotence/transaction tests**

Cover exact replay as a no-op, same ID with different digest/path as a conflict, multiple signal rows in one transaction, and rollback when any signal/review row is invalid.

```python
store.index_report_run(run)
store.index_report_run(run)
assert store.count("report_runs") == 1

with pytest.raises(ValueError, match="immutable report_id conflict"):
    store.index_report_run({**run, "input_digest": "different"})
```

- [x] **Step 3: Run RED tests**

```bash
conda run -n panfeng pytest -q tests/test_storage.py
```

Expected: missing tables/APIs fail.

- [x] **Step 4: Extend schema exactly as approved**

Add the approved columns and primary keys for `report_runs`, `signals`, and `daily_reviews`. Keep full JSON out of DuckDB. Add all three to `ALL_TABLES`, not `DATA_TABLES`.

- [x] **Step 5: Implement explicit typed index methods**

Add focused APIs:

```python
def index_daily_report(
    self,
    run: Mapping[str, Any],
    signals: Iterable[Mapping[str, Any]],
) -> None: ...
def index_daily_review(self, row: Mapping[str, Any]) -> None: ...
def latest_review_index(self, *, before_or_on: date) -> tuple[Any, ...] | None: ...
```

Validate enums, booleans, relative paths, aware timestamps, counts, and identifiers before SQL. Convert aware times to UTC naive only at the storage boundary. `index_daily_report()` writes `report_runs` and all `signals` inside one transaction. Compare every existing primary-key row field-for-field: exact replay succeeds; any mismatch raises and rolls back the complete index operation without mutation.

- [x] **Step 6: Run GREEN and full storage tests**

```bash
conda run -n panfeng pytest -q tests/test_storage.py tests/test_source_status.py
```

- [x] **Step 7: Complete review checkpoint**

Inspect transactions and prove index conflicts cannot overwrite the immutable artifact reference. Run spec review then quality review; fix blockers.

---

### Task 4: Build The Offline Immutable Report Snapshot

**Files:**
- Modify: `panfeng/reports/snapshot.py`
- Modify: `panfeng/reports/__init__.py`
- Modify: `tests/test_report_snapshot.py`

- [x] **Step 1: Write failing snapshot root-contract tests**

Use a temporary DuckDB with 60+ chronological bars, a small watchlist, a v1 signal file, and no network. Assert `ReportSnapshot.to_dict()` is JSON-safe and contains trade date, generated time, input descriptors, frozen source gates, market state, sector rows, watchlist rows, opportunity pool, and optional review summary.

- [x] **Step 2: Write failing Phase 3 diagnostic tests**

Cover:

- `000001.SH` market state uses `build_features()` then `market_regime()`;
- sector indices align to the same benchmark dates and use `relative_strength` then `sector_stage()`;
- missing warmup produces `unavailable`, never a fabricated state;
- diagnostic values may exist with `verified=false` when source/date gates fail;
- candidate market/sector classifications stay exactly as persisted in the signal artifact.

- [x] **Step 3: Write failing watchlist/provenance tests**

Assert stocks and ETFs appear once with all groups, indices/sector indices are excluded from `fixed_watchlist`, symbols missing from `symbols.name` fall back to code, and an exact `trade_date` is never replaced with latest-available data. Missing `source_status.data_date` must keep diagnostics unverified.

- [x] **Step 4: Write failing local-only and path tests**

Monkeypatch socket/HTTP/adapter entry points to raise. Prove snapshot assembly reads only DuckDB, YAML, and supplied JSON. For an input outside project root, assert the descriptor exposes no absolute path and embeds content/digest in `snapshot.json`.

- [x] **Step 5: Run RED tests**

```bash
conda run -n panfeng pytest -q tests/test_report_snapshot.py
```

Expected: snapshot DTO and builders are missing/incomplete.

- [x] **Step 6: Implement immutable DTO and parameterized readers**

Use a frozen dataclass with tuple-backed collections and a single JSON conversion boundary:

```python
@dataclass(frozen=True)
class ReportSnapshot:
    schema_version: int
    trade_date: str
    generated_at: str
    inputs: Mapping[str, Any]
    data_integrity: Mapping[str, Any]
    market_state: Mapping[str, Any]
    sector_rotation: Mapping[str, tuple[Mapping[str, Any], ...]]
    opportunity_pool: Mapping[str, Any]
    fixed_watchlist: tuple[Mapping[str, Any], ...]
    review: Mapping[str, Any]

    def to_dict(self) -> dict[str, Any]: ...
```

All SQL uses parameters for values. Stocks read `daily_bars` with source/adjust isolated; ETFs read `fund_daily_bars`; broad/sector indices read `index_daily_bars`. Do not mix stock `forward` history with `none` snapshots. Require exact target-date rows for verified output.

- [x] **Step 7: Implement `build_report_snapshot()`**

```python
def build_report_snapshot(
    store: DuckDBStore,
    *,
    project_root: Path,
    trade_date: date,
    generated_at: datetime,
    watchlist_path: Path,
    signal_path: Path | None,
    probe_paths: Sequence[Path],
) -> ReportSnapshot: ...
```

Freeze the complete parsed artifacts, their detected versions, SHA-256, safe path descriptors, source observations, failed-ingestion summaries relevant to the date/watchlist, and Phase 3 diagnostics. Never call `scan_records()`.

- [x] **Step 8: Run GREEN and Phase 3 regression tests**

```bash
conda run -n panfeng pytest -q \
  tests/test_report_snapshot.py \
  tests/test_phase3_indicators.py \
  tests/test_signal_scan.py
```

- [x] **Step 9: Complete review checkpoint**

Confirm snapshot assembly is offline, immutable, deterministic under an injected clock, and does not promote/recompute candidates. Run spec review then quality review; fix blockers.

---

### Task 5: Build The Daily Report DTO And Fail-Closed Actions

**Files:**
- Create: `panfeng/reports/daily.py`
- Modify: `panfeng/reports/__init__.py`
- Create: `tests/test_daily_report.py`

- [x] **Step 1: Write failing root-contract and finite-JSON tests**

Assert every approved root key, schema version, `research_only=true`, `offline=true`, deterministic reason ordering, and strict rejection of NaN/Infinity.

- [x] **Step 2: Write failing decision-status matrix tests**

Parameterize:

| Evidence/outcome | Expected status |
| --- | --- |
| healthy artifact, only `watch_only`/`reject` | `ready` |
| healthy artifact, no eligible candidates | `ready` |
| executable action healthy, unrelated sector gap | `partial` |
| executable action healthy, another candidate source-blocked | `partial` |
| missing signal artifact | `blocked` |
| all potentially executable candidates downgraded by single-source/conflict/wrong date/naive time | `blocked` |

Healthy no-op days must produce one `no_action` with `no_eligible_action`, not a data-blocked reason.

- [x] **Step 3: Write failing fixed-watchlist mapping tests**

Lock the approved mapping exactly: actionable -> action, tomorrow -> confirm, watch -> watch, reject -> remove, diagnostic not-evaluated -> watch, unavailable not-evaluated -> unavailable. Assert `remove` never edits the YAML file.

- [x] **Step 4: Write failing final-action tests**

Prove preserved candidate order, length 1-3, at most two executable, exact action types `actionable|confirm|watch|no_action`, and no `entry_band`/buy-day fields for non-executable actions. Revalidate embedded source observations; a forged upstream `allowed=true` must result in non-executable output.

- [x] **Step 5: Run RED tests**

```bash
conda run -n panfeng pytest -q tests/test_daily_report.py -k "not markdown and not cli"
```

- [x] **Step 6: Implement pure DTO construction**

```python
def build_daily_report(
    snapshot: ReportSnapshot,
    *,
    report_id: str,
    session: str,
) -> dict[str, Any]: ...
```

Derive all section counts and statuses from the frozen snapshot. Use Phase 4 candidate order; do not call strategy rules, re-rank, or fill missing values. `evidence_refs` must be stable relative artifact JSON pointers, never absolute paths.

- [x] **Step 7: Run GREEN and Phase 4 invariant tests**

```bash
conda run -n panfeng pytest -q \
  tests/test_daily_report.py -k "not markdown and not cli" \
  tests/test_signal_scan.py
```

- [x] **Step 8: Complete review checkpoint**

Audit every path that can set `executable=true`; prove only persisted `today_actionable` plus freshly revalidated frozen gates can do so. Run spec review then quality review; fix blockers.

---

### Task 6: Render Daily And Review Markdown From DTOs Only

**Files:**
- Create: `panfeng/reports/render.py`
- Modify: `tests/test_daily_report.py`
- Create: `tests/test_review_signals.py`

- [x] **Step 1: Write failing daily parity and escaping tests**

Include names/reasons containing `` ` | < > [ ] ( ) `` and newlines. Assert Markdown exposes the same report ID, trade date, decision status, blocked sections, candidate/action counts, sources, timestamps, classifications, and reason codes as JSON.

- [x] **Step 2: Write failing review renderer contract tests**

Use a fixed review DTO and assert the Markdown shows the same horizon, signal/review dates, every result count, missed/false-positive code lists, counterfactual marker, and evidence references.

- [x] **Step 3: Run RED tests**

```bash
conda run -n panfeng pytest -q \
  tests/test_daily_report.py -k markdown \
  tests/test_review_signals.py -k markdown
```

- [x] **Step 4: Implement pure renderers**

```python
def render_daily_markdown(report: Mapping[str, Any]) -> str: ...
def render_review_markdown(review: Mapping[str, Any]) -> str: ...
```

Use one private `escape_cell()` and one inline-text escape helper. Renderers must not open files, query DuckDB, call feature/rule functions, or alter DTOs.

- [x] **Step 5: Run GREEN tests**

Run the Step 3 command, then `conda run -n panfeng pytest -q tests/test_daily_report.py tests/test_review_signals.py`.

- [x] **Step 6: Complete review checkpoint**

Compare representative JSON and Markdown manually for parity and readability. Run spec review then quality review; fix blockers.

---

### Task 7: Write Immutable Artifacts And Build The Daily CLI

**Files:**
- Create: `panfeng/reports/artifacts.py`
- Create: `tools/daily_report.py`
- Modify: `tests/test_daily_report.py`

- [x] **Step 1: Write failing identifier/path tests**

Reject traversal, separators, control characters, wrong trade-date/session prefixes, and report directories outside `output_root`. Accept generated IDs such as `2026-08-24-close-20260826T071000123456Z`.

- [x] **Step 2: Write failing atomic/immutable bundle tests**

Test same-directory temp files plus `Path.replace()`, exact-content replay, different-content conflict, no index before all three files exist, and preservation of complete files when index insertion fails.

- [x] **Step 3: Write failing CLI contract tests**

Cover required/optional arguments, `ready|partial|blocked` all exiting 0, malformed explicit JSON exiting nonzero without traceback, missing signal generating blocked/no-action, and monkeypatched network functions never being invoked.

- [x] **Step 4: Run RED tests**

```bash
conda run -n panfeng pytest -q tests/test_daily_report.py -k "artifact or cli or atomic or idempotent"
```

- [x] **Step 5: Implement safe artifact helpers**

```python
def make_report_id(trade_date: date, session: str, now: datetime) -> str: ...
def validate_report_id(value: str, *, trade_date: date, session: str) -> str: ...
def atomic_write_immutable(path: Path, content: bytes) -> None: ...
def write_daily_bundle(run_dir: Path, snapshot: dict, report: dict, markdown: str) -> None: ...
```

Paths must resolve beneath the explicit output root. If a complete explicit `--report-id` bundle exists, validate and reuse it for index recovery without regenerating timestamps; if content conflicts, fail. Do not delete complete facts because index insertion failed.

- [x] **Step 6: Implement thin `tools/daily_report.py`**

Parse the approved options, validate ISO dates/session, construct snapshot/report/Markdown, write the bundle, then index `report_runs` and `signals` in one DuckDB transaction boundary. Expected input errors print one stderr line and return nonzero without traceback.

- [x] **Step 7: Run GREEN CLI tests**

```bash
conda run -n panfeng pytest -q tests/test_daily_report.py
```

- [x] **Step 8: Complete review checkpoint**

Inspect failure injection for every ordering boundary: snapshot write, report write, Markdown write, report index, signal index. Run spec review then quality review; fix blockers.

---

### Task 8: Evaluate Historical Signals On Real Trading-Day Windows

**Files:**
- Create: `panfeng/reports/review.py`
- Modify: `panfeng/reports/__init__.py`
- Modify: `tests/test_review_signals.py`

- [x] **Step 1: Write failing root/row contract tests**

Assert all approved root fields and every review-row field, including canonical `reviewed_signals`, code-only `missed_signals`/`false_positives`, reason namespaces, evaluation-window dates, outcome date/close, evidence refs, and summary counts.

- [x] **Step 2: Write failing horizon/calendar tests**

Reject boolean/zero/negative horizons. Use an index calendar containing a weekend/holiday gap and prove the window uses the next N `000001.SH` dates, never natural-day arithmetic. Exclude the signal date.

- [x] **Step 3: Write failing result-order tests**

Use synthetic future closes for:

- pressure first -> `confirmed`;
- invalidation first -> `false_positive`;
- complete window with neither -> `false_positive` + `review_no_follow_through`;
- window not yet complete -> `pending`;
- missing target bar/provenance/levels -> `review_blocked`;
- persisted non-final candidate reaching pressure first -> `missed`;
- persisted non-final candidate invalidating first -> `not_missed`;
- non-executable/source-blocked missed -> `counterfactual_only=true` and excluded from `execution_error_count`.

- [x] **Step 4: Write failing ambiguity tests**

When evaluation needs touch ordering and the same OHLC aggregate covers mutually exclusive pressure/invalidation paths, require `ambiguous` unless a versioned, dated, source-valid probe establishes order. Legacy v0 probe cannot resolve it. The default close-only rule must not invent intraday ordering.

- [x] **Step 5: Run RED tests**

```bash
conda run -n panfeng pytest -q tests/test_review_signals.py -k "not markdown and not cli"
```

- [x] **Step 6: Implement calendar and realized-bar loaders**

Build the calendar from `index_daily_bars` for `000001.SH`. Load target rows from `daily_bars` or `fund_daily_bars` by persisted asset type, `source="hithink"`, and the persisted effective adjustment. Require finite positive OHLC, matching trade date/source/adjust, and non-null ingestion provenance. Never consult future data beyond `review_date` or the explicit horizon.

- [x] **Step 7: Implement pure review evaluation**

```python
def build_signal_review(
    report: Mapping[str, Any],
    *,
    review_id: str,
    review_date: date,
    generated_at: datetime,
    evaluation_horizon_trading_days: int,
    trading_dates: Sequence[date],
    realized_bars: Mapping[str, Sequence[Mapping[str, Any]]],
    probes: Sequence[LocalArtifact] = (),
) -> dict[str, Any]: ...
```

Evaluate only persisted candidates. Preserve `signal_reason_codes`; validate `review_reason_codes` against a fixed whitelist; keep human explanation in `note`. Derive filtered code arrays and all summary counts from canonical rows.

- [x] **Step 8: Run GREEN and no-lookahead tests**

```bash
conda run -n panfeng pytest -q \
  tests/test_review_signals.py -k "not markdown and not cli" \
  tests/test_backtest_cli.py -k "lookahead or trading_start"
```

- [x] **Step 9: Complete review checkpoint**

Audit query date bounds and every terminal review result. Prove same-day bars never evaluate their own signal and incomplete evidence never yields missed/false-positive. Run spec review then quality review; fix blockers.

---

### Task 9: Build The Review CLI, Review Bundles, And Indexing

**Files:**
- Create: `tools/review_signals.py`
- Modify: `panfeng/reports/artifacts.py`
- Modify: `tests/test_review_signals.py`

- [x] **Step 1: Write failing review-ID and bundle tests**

Use an injected UTC clock to create a stable review ID tied to report ID, review date, horizon, and run time. Reject traversal/conflicts and ensure review JSON/Markdown are written under the target run's `reviews/` directory.

- [x] **Step 2: Write failing CLI tests**

Cover required `--report-json` and positive `--evaluation-horizon-trading-days`, optional review date/DB/probes, pending review exit 0, malformed report/schema/path failures without traceback, offline execution, and JSON/Markdown/index parity.

- [x] **Step 3: Write failing index-failure recovery test**

Assert a complete immutable review bundle remains after `index_daily_review()` fails, and an exact replay can add the missing index without overwriting facts.

- [x] **Step 4: Run RED tests**

```bash
conda run -n panfeng pytest -q tests/test_review_signals.py -k "cli or artifact or index or offline"
```

- [x] **Step 5: Implement review artifact helpers and thin CLI**

Read and validate a Phase 6 daily report, ensure it resides inside the chosen project/output root, query bounded market/target data, load optional probe artifacts through the same detector, build the review DTO/Markdown, atomically persist both, then write one `daily_reviews` index row.

- [x] **Step 6: Run GREEN review tests**

```bash
conda run -n panfeng pytest -q tests/test_review_signals.py
```

- [x] **Step 7: Complete review checkpoint**

Verify CLI imports contain no network adapters and output paths cannot escape the report run. Run spec review then quality review; fix blockers.

---

### Task 10: Document, Smoke-Test, And Audit Phase 6 Completion

**Files:**
- Modify: `README.md`
- Modify: `docs/implementation-roadmap.md`
- Modify: `docs/technical-architecture.md`
- Modify: `docs/data-sources-and-interfaces.md`
- Create: `data/reports/daily/2026-08-24/<report-id>/snapshot.json`
- Create: `data/reports/daily/2026-08-24/<report-id>/report.json`
- Create: `data/reports/daily/2026-08-24/<report-id>/report.md`
- Create: `data/reports/daily/2026-08-24/<report-id>/reviews/<review-id>.json`
- Create: `data/reports/daily/2026-08-24/<report-id>/reviews/<review-id>.md`

- [x] **Step 1: Update documentation**

Document exact daily/review commands, immutable layout, v0/v1 compatibility, `ready|partial|blocked`, no-action semantics, review horizon/results, offline guarantee, and non-trading boundary. Update architecture to use only `panfeng/reports/`. Mark Phase 6 implemented only after all verification below passes.

- [x] **Step 2: Run targeted Phase 6 suites**

```bash
conda run -n panfeng pytest -q \
  tests/test_source_status.py \
  tests/test_data_coverage.py \
  tests/test_storage.py \
  tests/test_report_snapshot.py \
  tests/test_daily_report.py \
  tests/test_review_signals.py \
  tests/test_signal_scan.py
```

Expected: exit 0.

- [x] **Step 3: Run the full suite and static checks**

```bash
conda run -n panfeng pytest -q
conda run -n panfeng python -m compileall -q panfeng tools tests
conda run -n panfeng pyflakes panfeng tools tests
```

Expected: all exit 0 with no warnings/errors treated as ignored failures.

- [x] **Step 4: Run the real DuckDB daily smoke fully offline**

Use `data/panfeng.duckdb`, `configs/watchlist.yaml`, date `2026-08-24`, no signal/probe artifact, and an explicit safe report ID. Inspect both outputs and assert:

```python
assert report["schema_version"] == 1
assert report["decision_status"] == "blocked"
assert report["offline"] is True
assert len(report["final_actions"]) == 1
assert report["final_actions"][0]["action_type"] == "no_action"
assert report["final_actions"][0]["executable"] is False
```

The report must still contain diagnostic market, sector, and fixed-watchlist sections. Do not fabricate `data_date` to make it ready.

- [x] **Step 5: Run a real DuckDB review smoke**

Review the smoke report with an explicit one-trading-day horizon and `--review-date 2026-08-25`. Inspect schema/Markdown parity and confirm no candidate outside the historical report appears.

- [x] **Step 6: Prove offline and no-order boundaries**

Run repository scans and inspect imports:

```bash
rg -n "requests|urllib|httpx|fetch_|socket|hithink-finance|akshare" \
  panfeng/reports tools/daily_report.py tools/review_signals.py
rg -n "submit|place_order|broker|order|buy\(|sell\(" \
  panfeng/reports tools/daily_report.py tools/review_signals.py
```

Expected: no network fetch path and no broker/order path; benign words in docs/DTO fields must be manually classified rather than blindly ignored.

- [x] **Step 7: Audit every approved acceptance criterion**

Build a requirement-to-evidence table covering both CLIs, immutable JSON/Markdown, all seven daily sections, 1-3 actions, accurate sources/timestamps, legacy compatibility, fail-closed cases, review reason codes/trading horizons, idempotent indexes, atomic writes, real smoke, and no-network/no-order constraints. Any missing or indirect evidence remains incomplete.

- [x] **Step 8: Run final independent reviews**

Dispatch a full Phase 6 spec-compliance review, then a code-quality/security review, then a completion verifier. Fix every CRITICAL/HIGH/MEDIUM or spec-blocking finding and rerun affected tests plus the full suite.

- [x] **Step 9: Record completion evidence**

Update this plan's checkboxes and final verification counts/commands only after reading fresh outputs. Do not claim Phase 6 complete while any task, review finding, test, smoke, or acceptance row remains unresolved.

#### Task 10 completion evidence (2026-08-27 final verification)

Verification commands actually read:

- `conda run -n panfeng pytest -q tests/test_source_status.py tests/test_data_coverage.py tests/test_storage.py tests/test_report_snapshot.py tests/test_daily_report.py tests/test_review_signals.py tests/test_signal_scan.py` -> `287 passed in 4.32s`
- initial `conda run -n panfeng pytest -q` -> RED on `tests/test_backtest_feeds.py::test_load_benchmark_frame_reads_index_table_as_read_only` plus 12 `tests/test_backtest_cli.py` fixture/setup errors; root cause was benchmark rows still using `adjust=None` after `index_daily_bars` had been tightened to non-null adjust keys
- regression fix checkpoint: `conda run -n panfeng pytest -q tests/test_backtest_feeds.py tests/test_backtest_cli.py` -> `61 passed in 5.85s`
- final `conda run -n panfeng pytest -q` -> `479 passed in 8.41s`
- `conda run -n panfeng python -m compileall -q panfeng tools tests` -> exit 0
- `conda run -n panfeng pyflakes panfeng tools tests` -> exit 0

Final independent review evidence:

- Phase 6 spec review -> `SPEC COMPLIANT`; focused contract suites reported `225 passed`
- code quality/security review initially found a concurrent same-ID immutable-bundle race; the fix added cross-process `O_CREAT|O_EXCL` locks, unique writer temp files, stale-lock handling, and four deterministic daily/review concurrency regressions
- quality/security re-review repeated the conflicting-writer, stale-lock, and rollback repros -> `APPROVE`, with no remaining Critical/High/Medium findings
- completion verification confirmed the real report/review artifacts, DuckDB index parity, offline/no-order boundary, and current test evidence; its only closeout findings were the stale Step 8/docs/count records corrected here

Real smoke artifacts actually written:

- daily report ID: `2026-08-24-close-20260827T030000000000Z`
- review ID: `2026-08-24-close-20260827T030000000000Z-review-2026-08-25-h1-20260827T033744803264Z`
- daily bundle: `data/reports/daily/2026-08-24/2026-08-24-close-20260827T030000000000Z/{snapshot.json,report.json,report.md}`
- review bundle: `data/reports/daily/2026-08-24/2026-08-24-close-20260827T030000000000Z/reviews/2026-08-24-close-20260827T030000000000Z-review-2026-08-25-h1-20260827T033744803264Z.{json,md}`
- smoke assertions read from `report.json`: `schema_version == 1`, `decision_status == "blocked"`, `offline is True`, `len(final_actions) == 1`, `final_actions[0]["action_type"] == "no_action"`, `final_actions[0]["executable"] is False`
- smoke diagnostics still present: `market_state.state == "unavailable"`, `sector_rotation.unavailable` non-empty, `len(fixed_watchlist) == 10`, `opportunity_pool.candidate_count == 0`
- review smoke assertions read from review JSON: `schema_version == 1`, `report_type == "signal_review"`, `research_only is True`, `review_date == "2026-08-25"`, `evaluation_horizon_trading_days == 1`, `len(reviewed_signals) == 0`, and `extra_review_codes == []`

Repository scans actually read:

- `rg -n "requests|urllib|httpx|fetch_|socket|hithink-finance|akshare" panfeng/reports tools/daily_report.py tools/review_signals.py` -> exit 1, no matches
- `rg -n "submit|place_order|broker|order|buy\\(|sell\\(" panfeng/reports tools/daily_report.py tools/review_signals.py` -> only benign sequencing hits in `panfeng/reports/daily.py` and `panfeng/reports/review.py` (`ordered`, `_probe_order`, `_source_order`); no broker/order submission path

Requirement-to-evidence matrix:

| Requirement | Evidence |
| --- | --- |
| Daily CLI exists and is exact | `README.md`, `docs/implementation-roadmap.md`, `docs/technical-architecture.md`; smoke command `conda run -n panfeng python tools/daily_report.py --db data/panfeng.duckdb --watchlist configs/watchlist.yaml --date 2026-08-24 --session close --generated-at 2026-08-27T03:00:00+00:00 --report-id 2026-08-24-close-20260827T030000000000Z` exited 0 |
| Review CLI exists and is exact | same docs; smoke command `conda run -n panfeng python tools/review_signals.py --db data/panfeng.duckdb --report-json data/reports/daily/2026-08-24/2026-08-24-close-20260827T030000000000Z/report.json --review-date 2026-08-25 --evaluation-horizon-trading-days 1` exited 0 |
| Immutable JSON/Markdown layout | real smoke bundle under `data/reports/daily/2026-08-24/...`; layout documented in `README.md`, `docs/technical-architecture.md`, `docs/data-sources-and-interfaces.md`; immutability/atomic bundle coverage in `tests/test_daily_report.py` and `tests/test_review_signals.py` |
| All seven daily sections present | smoke `report.md` contains `Data Integrity`, `Market State`, `Sector Rotation`, `Opportunity Pool`, `Fixed Watchlist`, `Final Actions`, `Review` |
| Final actions limited to 1-3 | smoke `report.json` has exactly one `no_action`; selection limits covered by `tests/test_daily_report.py` |
| Accurate sources and timestamps | smoke `report.json`/`report.md` preserve `trade_date`, `generated_at`, `data_date`, `source`, `checked_at`, `last_success_at`; source/timezone contract covered by `tests/test_source_status.py` and `tests/test_report_snapshot.py` |
| Legacy compatibility | `tests/test_report_snapshot.py` covers `legacy_unversioned` signal/probe detection and `diagnostic_only` probe downgrade; docs updated in `README.md` and `docs/data-sources-and-interfaces.md` |
| Fail-closed behavior | smoke report stays `blocked` without signal/probe artifacts and keeps only `no_action`; target suites `tests/test_report_snapshot.py`, `tests/test_daily_report.py`, `tests/test_review_signals.py`, `tests/test_signal_scan.py` all passed |
| Review reason codes and trading-day horizons | `tests/test_review_signals.py` passed; docs now state explicit `--evaluation-horizon-trading-days` and result namespace; smoke review used horizon `1` on `2026-08-25` |
| Idempotent indexes | `tests/test_storage.py` passed, including exact replay/conflict handling for `report_runs`, `signals`, and `daily_reviews`; CLI idempotence coverage in `tests/test_daily_report.py` / `tests/test_review_signals.py` |
| Atomic writes | `tests/test_daily_report.py` and `tests/test_review_signals.py` cover mid-write rollback and immutable bundle persistence; `compileall`/`pyflakes` stayed green after Task 10 doc+smoke updates |
| Real offline smoke | actual daily/review bundles listed above were generated from `data/panfeng.duckdb` and `configs/watchlist.yaml` with no signal/probe inputs and no fabricated `data_date` |
| No-network / no-order boundary | network scan returned no matches; order scan hits were manually classified as non-trading helper names only; docs now state research-only/offline/non-broker boundary |
