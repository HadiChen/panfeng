# Phase 8 Local Read-Only Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local single-user, read-only dashboard that presents immutable Panfeng daily reports and reviews without changing Phase 3-7 decisions or artifacts.

**Architecture:** A FastAPI application bound to `127.0.0.1` reads DuckDB indexes through a dedicated read-only connection and loads indexed immutable report/review JSON through a root-confined artifact loader. A React + TypeScript + Rspack frontend uses Semi Design for the application shell, tables, filters, status semantics, and detail panels; production assets are served by FastAPI as one local service.

**Tech Stack:** Python 3.11, FastAPI, Pydantic, DuckDB read-only connection, React, TypeScript 7+, Rspack, Semi Design, TanStack Query, React Router, Rstest, Testing Library, MSW, Playwright, Biome.

**Approved Spec:** `docs/superpowers/specs/2026-08-28-phase8-local-dashboard-design.md`

**Repository Note:** This workspace has Git metadata and may contain unrelated
working-tree changes. Do not create commits or branches unless the user asks.
Each task ends with a verification checkpoint; preserve unrelated files and
generated report artifacts.

---

## File Structure

### Python backend

- `panfeng/dashboard/__init__.py`: package exports.
- `panfeng/dashboard/config.py`: immutable dashboard path and host configuration.
- `panfeng/dashboard/schemas.py`: Pydantic API DTOs and stable error envelope.
- `panfeng/dashboard/repository.py`: direct `duckdb.connect(..., read_only=True)` queries for narrow indexes.
- `panfeng/dashboard/artifacts.py`: report/review path confinement, JSON parsing, schema and identity validation.
- `panfeng/dashboard/service.py`: joins index summaries to immutable artifacts and creates presentation DTOs without recomputing decisions.
- `panfeng/dashboard/api.py`: FastAPI app factory, GET-only `/api/v1` routes, error mapping, request IDs, SPA mounting.
- `tools/dashboard.py`: local CLI that binds to `127.0.0.1` and starts Uvicorn.
- `tools/export_dashboard_openapi.py`: deterministic OpenAPI exporter that does not open the production database.
- `scripts/panfeng-dashboard.sh`: cwd-independent fixed-argv launcher.

### Python tests

- `tests/dashboard_fixtures.py`: temporary DuckDB and immutable report/review fixtures.
- `tests/test_dashboard_config.py`: loopback-only and no-filesystem-mutation configuration tests.
- `tests/test_dashboard_repository.py`: read-only connection, ordering, filters, cursor pagination.
- `tests/test_dashboard_artifacts.py`: traversal, symlink escape, schema, identity, and JSON validation.
- `tests/test_dashboard_service.py`: report/review projection and no-reinterpretation contracts.
- `tests/test_dashboard_api.py`: routes, error envelope, GET-only OpenAPI, path/error redaction, static fallback.
- `tests/test_dashboard_openapi.py`: deterministic OpenAPI export and schema drift checks.
- `tests/test_dashboard_cli.py`: loopback defaults and fixed startup contract.

### React frontend

- `web/package.json`, `web/pnpm-lock.yaml`: locked frontend dependencies and scripts.
- `web/rspack.config.ts`, `web/rstest.config.ts`, `web/tsconfig*.json`, `web/biome.json`: build, proxy, typecheck, lint and test configuration.
- `web/index.html`: Rspack HTML entry.
- `web/src/main.tsx`: providers and root mount.
- `web/src/app/router.tsx`: application routes.
- `web/src/app/AppShell.tsx`: Semi Design navigation shell and responsive layout.
- `web/src/api/client.ts`: bounded API client and error decoding.
- `web/src/api/schema.d.ts`: generated OpenAPI types checked into the workspace.
- `web/src/api/models.ts`: narrow aliases and view-safe helpers over generated types.
- `web/src/api/queries.ts`: TanStack Query keys and query functions.
- `web/scripts/check-api-types.mjs`: regenerate-to-temp and byte-compare OpenAPI type drift check without Git.
- `web/src/components/DecisionStatusTag.tsx`: report decision semantics.
- `web/src/components/SourceGateBadge.tsx`: source-gate semantics.
- `web/src/components/ReviewResultTag.tsx`: exact review result semantics.
- `web/src/components/EvidencePanel.tsx`: provenance and reason-code presentation.
- `web/src/pages/OverviewPage.tsx`: latest report overview.
- `web/src/pages/ReportsPage.tsx`: paginated report history and URL filters.
- `web/src/pages/ReportDetailPage.tsx`: report sections and candidate SideSheet.
- `web/src/pages/ReviewsPage.tsx`: reviews for reports and result summaries.
- `web/src/pages/ReviewDetailPage.tsx`: immutable review detail.
- `web/src/pages/DataQualityPage.tsx`: selected-report frozen source-gate evidence.
- `web/src/styles/theme.css`: Panfeng semantic tokens and restrained Semi overrides.

### Frontend tests

- `web/src/test/setup.ts`: DOM and accessibility test setup.
- `web/src/test/fixtures.ts`: typed report/review/data-quality fixtures.
- `web/src/test/handlers.ts`, `web/src/test/server.ts`: MSW handlers.
- `web/src/**/*.test.tsx`: component and page behavior tests colocated with implementation.
- `web/playwright.config.ts`: built-app end-to-end configuration.
- `web/e2e/dashboard.spec.ts`: desktop and mobile-width user journeys.

## Delivery Order

The dependency order is strict:

1. Lock backend read-only and artifact-security boundaries.
2. Define DTO and API contracts.
3. Generate frontend types from the verified OpenAPI schema.
4. Implement status semantics and pages against MSW fixtures.
5. Connect the UI to the real API.
6. Add production static serving and full end-to-end verification.

Do not start a later task while an earlier contract test is red.

---

### Task 1: Add Dashboard Dependency Boundaries and Configuration

**Files:**
- Modify: `pyproject.toml`
- Create: `panfeng/dashboard/__init__.py`
- Create: `panfeng/dashboard/config.py`
- Create: `tests/test_dashboard_config.py`

- [x] **Step 1: Write failing configuration tests**

Add tests that assert:

- dashboard defaults to host `127.0.0.1` and a documented local port;
- database and report roots resolve from the existing `load_config(root)` result;
- configuration validation rejects non-loopback hosts in Phase 8;
- database and reports directories may be configured outside `project_root`, while every indexed artifact must remain under the resolved configured reports root; the current opaque `external/<digest>` locator must fail closed until a reversible versioned locator contract is implemented;
- constructing dashboard configuration does not create directories or database files.

- [x] **Step 2: Run the tests and confirm RED**

Run:

```bash
conda run -n panfeng pytest -q tests/test_dashboard_config.py
```

Expected: collection or import failure because `panfeng.dashboard.config` does not exist.

- [x] **Step 3: Add optional Python dependencies**

Add a `dashboard` optional dependency group containing FastAPI and Uvicorn. Add `httpx` to development dependencies for `TestClient`. Do not put Web dependencies into the core dependency list and do not modify `requirements.txt`, which remains the core CLI environment.

Install the approved optional group into the project environment before running API tests:

```bash
conda run -n panfeng python -m pip install -e '.[dashboard,dev]'
```

- [x] **Step 4: Implement immutable configuration**

Create a frozen configuration model with:

- `project_root`
- `database_path`
- `daily_reports_root`
- `static_root`
- `host="127.0.0.1"`
- `port`

Reject `0.0.0.0`, LAN addresses and malformed ports. Resolve database and reports paths exactly through existing `load_config(root)` semantics, including legitimate absolute paths outside `project_root`; do not replace them with project-relative guesses. Keep `static_root` fixed to the dashboard build location under the project, and do not accept arbitrary client-controlled filesystem roots. Do not call `StoragePaths.ensure()`.

- [x] **Step 5: Run focused verification**

```bash
conda run -n panfeng pytest -q tests/test_dashboard_config.py
conda run -n panfeng pyflakes panfeng/dashboard/config.py tests/test_dashboard_config.py
```

Expected: all focused tests pass and pyflakes is silent.

---

### Task 2: Implement a Truly Read-Only Report Index Repository

**Files:**
- Create: `panfeng/dashboard/repository.py`
- Create: `tests/dashboard_fixtures.py`
- Create: `tests/test_dashboard_repository.py`

- [x] **Step 1: Build a minimal temporary index fixture**

Create a temporary DuckDB with only the existing `report_runs`, `signals`, and `daily_reviews` schemas plus deterministic rows covering multiple dates, sessions and statuses. Create the database before opening the repository.

- [x] **Step 2: Write failing repository tests**

Cover:

- opening a missing database fails without creating it;
- direct read-only connection is used and `DuckDBStore` is never instantiated;
- list reports orders by `generated_at DESC, report_id DESC`;
- filters validate dates, session and decision status;
- cursor pagination has no duplicates or gaps when timestamps tie;
- report/review lookup returns only indexed relative paths;
- fixture locators exactly mirror the live writer's project-relative `data/reports/daily/...` contract;
- database bytes, size and mtime do not change after reads;
- SQL injection strings are treated as values and never identifiers.

- [x] **Step 3: Run RED**

```bash
conda run -n panfeng pytest -q tests/test_dashboard_repository.py
```

Expected: import failure or unimplemented repository failures.

- [x] **Step 4: Implement minimal read-only queries**

Use `duckdb.connect(str(path), read_only=True)`. Keep SQL static and bind all user values. Do not call schema initialization, migrations, `CREATE`, `PRAGMA` mutation, `INSERT`, `UPDATE`, `DELETE` or `COPY`.

Return immutable repository records rather than raw DuckDB connections or tuples.

- [x] **Step 5: Run GREEN and mutation audit**

```bash
conda run -n panfeng pytest -q tests/test_dashboard_repository.py
rg -n "DuckDBStore|CREATE|ALTER|INSERT|UPDATE|DELETE|COPY" panfeng/dashboard/repository.py
```

Expected: tests pass; the audit finds no `DuckDBStore` or write statements.

---

### Task 3: Securely Load Immutable Report and Review Artifacts

**Files:**
- Create: `panfeng/dashboard/artifacts.py`
- Create: `tests/test_dashboard_artifacts.py`
- Modify: `tests/dashboard_fixtures.py`

- [x] **Step 1: Add representative immutable fixtures**

Create compact version-1 `report.json` and review JSON fixtures containing:

- `ready` and `blocked` reports;
- executable false and true values copied verbatim;
- `single_source` and `conflict` source gates;
- `pending`, `not_missed` and `review_blocked` review results;
- bounded provider errors containing fake absolute paths to verify redaction.

- [x] **Step 2: Write failing security and identity tests**

Cover:

- index path must use the current project-relative `data/reports/daily/...` locator contract, resolve against `project_root`, and remain under `daily_reports_root` after canonical resolution; never join that locator directly to `daily_reports_root`;
- opaque `external/<digest>` locators fail closed until a reversible, versioned external-root contract is implemented;
- `..`, absolute paths and symlink escape are rejected;
- invalid UTF-8, non-object JSON, non-finite values and unsupported schemas fail closed;
- report directory, `report_id`, `trade_date`, `session` and payload identity match;
- review directory, `review_id`, `report_id` and `review_date` match;
- loader never searches for a nearby replacement when an indexed file is missing;
- public exceptions do not contain absolute paths or raw provider responses.

- [x] **Step 3: Run RED**

```bash
conda run -n panfeng pytest -q tests/test_dashboard_artifacts.py
```

- [x] **Step 4: Implement root-confined loaders**

Reuse existing report identifier and JSON-safety validation helpers where they are public and exact. Do not weaken Phase 6 validation to accept malformed historical artifacts. Return typed internal records with the original payload held read-only.

- [x] **Step 5: Run GREEN**

```bash
conda run -n panfeng pytest -q tests/test_dashboard_artifacts.py
conda run -n panfeng pyflakes panfeng/dashboard/artifacts.py tests/test_dashboard_artifacts.py
```

---

### Task 4: Define Stable Dashboard DTOs and Projection Services

**Files:**
- Create: `panfeng/dashboard/schemas.py`
- Create: `panfeng/dashboard/service.py`
- Create: `tests/test_dashboard_service.py`

- [x] **Step 1: Write failing DTO and no-reinterpretation tests**

Lock these contracts:

- report summary and detail preserve `decision_status`, report order, `final_actions[*].executable`, reason codes and T+1 fields exactly;
- review result enums remain `confirmed`, `missed`, `not_missed`, `false_positive`, `pending`, `ambiguous`, `review_blocked`;
- data-quality rows come only from the selected report's frozen `data_integrity.source_gates`;
- source observations preserve source, status, timestamps, data date, provider and adjustments while exposing only a bounded sanitized error;
- no service method derives heartbeat `completed/degraded/failed` state;
- no service method recomputes candidate ranking, actionability, indicators or review verdicts.

- [x] **Step 2: Run RED**

```bash
conda run -n panfeng pytest -q tests/test_dashboard_service.py
```

- [x] **Step 3: Implement explicit Pydantic response models**

Create purpose-specific DTOs for health, metadata, paginated reports, report detail, review summary/detail, data-quality rows and error responses. Use explicit enums and bounded strings; do not expose arbitrary database rows.

- [x] **Step 4: Implement projection service**

Join repository locators to validated artifacts. Treat indexed-but-missing artifacts, unsupported schema and identity conflicts as distinct typed service errors. Flatten source gates deterministically without consulting the mutable `source_status` table.

- [x] **Step 5: Run GREEN**

```bash
conda run -n panfeng pytest -q tests/test_dashboard_service.py
conda run -n panfeng python -m compileall -q panfeng/dashboard tests/test_dashboard_service.py
```

---

### Task 5: Expose a GET-Only FastAPI Contract

**Files:**
- Create: `panfeng/dashboard/api.py`
- Create: `tools/export_dashboard_openapi.py`
- Modify: `tests/test_dashboard_api.py`
- Create: `tests/test_dashboard_openapi.py`

- [x] **Step 1: Write failing API contract tests**

Cover:

- `GET /api/v1/health` and `/api/v1/meta` return bounded local/read-only facts;
- `/api/v1/reports`, `/latest`, `/{report_id}`, `/{report_id}/reviews`, `/{report_id}/data-quality`, and `/reviews/{review_id}` return declared DTOs;
- `/latest` resolves the first indexed row and surfaces its artifact error instead of silently falling back to an older report;
- invalid query values return 422 through the stable error envelope;
- missing, invalid, unsupported and conflicted artifacts map to distinct 404/409/422 codes;
- every error includes a request ID but no absolute path, SQL or traceback;
- OpenAPI contains no business `POST`, `PUT`, `PATCH` or `DELETE` operations;
- API requests leave database and artifact hashes unchanged;
- unknown enum values never map to `ready` or executable.

- [x] **Step 2: Run RED**

```bash
conda run -n panfeng pytest -q tests/test_dashboard_api.py -k api
```

- [x] **Step 3: Implement the app factory and routes**

Use dependency injection for repository/service fixtures. Generate a per-request local request ID. Keep exception logging local and return only the stable error envelope.

Do not add CORS. Development uses the Rspack dev-server proxy; production is same-origin.

Register `/reports/latest` and other static subpaths before `/reports/{report_id}` so the dynamic route cannot capture them. Keep all report/review routes explicitly `GET` handlers.

- [x] **Step 4: Inspect the OpenAPI contract without coupling it to the frontend scaffold**

Add a deterministic exporter and test helper that build the app with dependency wiring that does not open any database, serialize a stable OpenAPI document, and support an explicit `--output` path. Tests write only to `tmp_path`. Do not write `web/openapi.json` yet; the `web/` directory is created in Task 6.

- [x] **Step 5: Run GREEN and boundary audit**

```bash
conda run -n panfeng pytest -q tests/test_dashboard_api.py
conda run -n panfeng pytest -q tests/test_dashboard_openapi.py
conda run -n panfeng python -m compileall -q panfeng/dashboard
conda run -n panfeng pyflakes panfeng/dashboard tools/export_dashboard_openapi.py tests/test_dashboard_api.py tests/test_dashboard_openapi.py
```

---

### Task 6: Scaffold React, TypeScript, Rspack and Semi Design

**Files:**
- Create: `web/package.json`
- Create: `web/pnpm-lock.yaml`
- Create: `web/rspack.config.ts`
- Create: `web/tsconfig.json`
- Create: `web/tsconfig.app.json`
- Create: `web/tsconfig.node.json`
- Create: `web/rstest.config.ts`
- Create: `web/biome.json`
- Create: `web/index.html`
- Create: `web/src/main.tsx`
- Create: `web/src/app/router.tsx`
- Create: `web/src/app/AppShell.tsx`
- Create: `web/src/styles/theme.css`
- Create: `web/src/test/setup.ts`

- [x] **Step 1: Initialize only the approved frontend dependencies**

Install these runtime packages and generate `pnpm-lock.yaml`:

- `react`, `react-dom`
- `@douyinfe/semi-ui`, `@douyinfe/semi-icons`
- `@tanstack/react-query`
- `react-router-dom`

Install these development packages:

- `typescript` 7+, `@types/node`, `@types/react`, `@types/react-dom`
- `@rspack/core`, `@rspack/cli`, `jsdom`
- `@rstest/core`, `@rstest/adapter-rspack`
- `@testing-library/react`, `@testing-library/jest-dom`, `@testing-library/user-event`
- `msw`
- `@playwright/test`, `@axe-core/playwright`
- `@biomejs/biome`

Do not install shadcn/ui, Radix, Ant Design, Material UI, Redux, Zustand, Tailwind or ECharts.

- [x] **Step 2: Add scripts and strict configuration**

Required pnpm scripts:

- `dev`
- `typecheck`
- `lint`
- `test`
- `build`
- `test:e2e`
- `api:types`
- `api:types:check`

Configure Rspack dev server to proxy `/api` to `http://127.0.0.1:<dashboard-port>`; Rstest uses the same Rspack configuration through its adapter.

- [x] **Step 3: Write a failing shell-render test**

Assert that the app shell renders the four approved navigation items, the local/read-only label, and a mobile navigation trigger.

- [x] **Step 4: Implement the Semi application shell**

Use Semi `Layout`, `Nav`, `Typography` and responsive CSS. Import Semi CSS once at the root. Define Panfeng semantic tokens without cloning Semi component styles.

- [x] **Step 5: Run frontend foundation checks**

```bash
cd web
pnpm run typecheck
pnpm run lint
pnpm run test
pnpm run build
```

Expected: all commands pass and `web/dist` is generated.

---

### Task 7: Generate API Types and Implement the Bounded Client

**Files:**
- Create: `web/openapi.json`
- Create: `web/src/api/schema.d.ts`
- Create: `web/src/api/client.ts`
- Create: `web/src/api/models.ts`
- Create: `web/src/api/queries.ts`
- Create: `web/scripts/check-api-types.mjs`
- Create: `web/src/api/client.test.ts`
- Create: `web/src/test/fixtures.ts`
- Create: `web/src/test/handlers.ts`
- Create: `web/src/test/server.ts`

- [x] **Step 1: Persist the verified OpenAPI document and generate types**

From the repository root, run the tested exporter to write the validated app-factory OpenAPI document to `web/openapi.json`:

```bash
conda run -n panfeng python tools/export_dashboard_openapi.py --output web/openapi.json
```

Then generate types with the checked-in deterministic generator (compatible with TypeScript 7):

```bash
cd web
pnpm run api:types
```

The generation command must consume the checked-in `web/openapi.json`; it must not require a running server.

- [x] **Step 2: Add typed MSW fixtures**

Fixtures must separately cover:

- report `ready` and `blocked` decision statuses;
- source `available`, `unavailable`, `single_source` and `conflict` gate statuses;
- review `pending`, `not_missed` and `review_blocked` results;
- missing report, unsupported artifact and sanitized server error.

- [x] **Step 3: Write failing client tests**

Assert correct decoding of success, stable API error envelope, abort signal handling, cursor forwarding and rejection of malformed success bodies.

- [x] **Step 4: Implement client and query keys**

Keep URL filters serializable. Do not add polling. Provide explicit `refetch` behavior for rereading local files.

- [x] **Step 5: Verify generated types are current**

```bash
cd web
pnpm run api:types
pnpm run typecheck
pnpm run test -- src/api/client.test.ts
```

Implement `api:types:check` through `web/scripts/check-api-types.mjs`: generate to a temporary file and byte-compare it with `src/api/schema.d.ts`. It must fail without relying on Git metadata when types are stale.

---

### Task 8: Implement Exact Status Semantics

**Files:**
- Create: `web/src/components/DecisionStatusTag.tsx`
- Create: `web/src/components/SourceGateBadge.tsx`
- Create: `web/src/components/ReviewResultTag.tsx`
- Create: `web/src/components/EvidencePanel.tsx`
- Create: colocated `*.test.tsx` files

- [x] **Step 1: Write parameterized RED tests**

For every supported enum, assert visible text, semantic icon, accessible name and no color-only meaning. Assert unknown enum values render “未知状态” with the original bounded value and never render as ready/actionable.

- [x] **Step 2: Implement semantic wrappers with Semi components**

Use Semi `Tag`, `Badge`, `Tooltip`, `Descriptions` and `Collapsible`/equivalent primitives. Do not copy basic component behavior.

- [x] **Step 3: Verify accessibility and semantics**

```bash
cd web
pnpm run test -- src/components
pnpm run typecheck
```

---

### Task 9: Implement Overview and Historical Report Navigation

**Files:**
- Create: `web/src/pages/OverviewPage.tsx`
- Create: `web/src/pages/ReportsPage.tsx`
- Create: `web/src/pages/ReportDetailPage.tsx`
- Create: colocated page tests
- Modify: `web/src/app/router.tsx`

- [x] **Step 1: Write RED page tests against MSW**

Cover:

- overview renders latest report decision status, market state and final actions;
- `executable=false` visibly says “不可执行”;
- candidates retain server order and reason codes;
- report filters round-trip through URL search params;
- cursor next/previous navigation does not invent totals;
- candidate SideSheet exposes indicators, frozen gates and T+1 fields;
- loading, empty, missing and conflict states are distinct;
- refresh invokes GET refetch only.

- [x] **Step 2: Implement with Semi primitives**

Use Semi `Card`, `Banner`, `Table`, `Form`, `Select`, `DatePicker`, `Tabs`, `SideSheet`, `Skeleton` and `Empty`. Do not rerank or recompute candidates in React.

- [x] **Step 3: Run focused frontend verification**

```bash
cd web
pnpm run test -- src/pages/OverviewPage.test.tsx src/pages/ReportsPage.test.tsx src/pages/ReportDetailPage.test.tsx
pnpm run typecheck
pnpm run lint
```

---

### Task 10: Implement Reviews and Frozen Data-Quality Views

**Files:**
- Create: `web/src/pages/ReviewsPage.tsx`
- Create: `web/src/pages/ReviewDetailPage.tsx`
- Create: `web/src/pages/DataQualityPage.tsx`
- Create: colocated page tests
- Modify: `web/src/app/router.tsx`

- [x] **Step 1: Write RED tests**

Cover:

- review detail shows window, horizon, summary and exact result enums;
- `pending` explains that the evaluation window is incomplete;
- `review_blocked` displays “复盘阻断” while preserving the API value;
- links return to the exact report and candidate;
- data-quality page requires an explicit or latest `report_id` context;
- filters operate only on frozen report gates;
- page never labels mutable current source status as historical evidence.

- [x] **Step 2: Implement the pages**

Use Semi tables, filters, Descriptions, Banner and Empty states. Represent counts with `Statistic` or textual summaries; do not install ECharts.

- [x] **Step 3: Verify page behavior**

```bash
cd web
pnpm run test -- src/pages/ReviewsPage.test.tsx src/pages/ReviewDetailPage.test.tsx src/pages/DataQualityPage.test.tsx
pnpm run typecheck
```

---

### Task 11: Add Local Launcher and Production SPA Serving

**Files:**
- Create: `tools/dashboard.py`
- Create: `scripts/panfeng-dashboard.sh`
- Create: `tests/test_dashboard_cli.py`
- Modify: `panfeng/dashboard/api.py`
- Modify: `tests/test_dashboard_api.py`

- [x] **Step 1: Write RED launcher and static-routing tests**

Cover:

- default host is exactly `127.0.0.1`;
- CLI rejects non-loopback host overrides;
- wrapper resolves project root independently of cwd and uses fixed argv;
- missing `web/dist` leaves API usable and returns a bounded UI-not-built response;
- built assets are served with correct MIME types;
- SPA fallback never intercepts `/api/v1/*` or turns API 404 into HTML;
- asset traversal and symlink escape are rejected.

- [x] **Step 2: Implement CLI and wrapper**

Start Uvicorn programmatically from parsed, validated configuration. The shell wrapper must use `exec` and quoted fixed arguments; do not use `eval` or concatenate a shell command string.

- [x] **Step 3: Implement production static serving**

Mount hashed assets and add a final SPA fallback only for non-API GET routes. Do not expose the project root or report directory as static mounts.

- [x] **Step 4: Verify launch boundaries**

```bash
bash -n scripts/panfeng-dashboard.sh
conda run -n panfeng pytest -q tests/test_dashboard_cli.py tests/test_dashboard_api.py
rg -n "0\.0\.0\.0|eval|shell=True" tools/dashboard.py scripts/panfeng-dashboard.sh panfeng/dashboard
```

Expected: tests pass; forbidden patterns are absent except explicit negative-test fixtures.

---

### Task 12: Run Real Local End-to-End and Responsive Verification

**Files:**
- Create: `web/playwright.config.ts`
- Create: `web/e2e/dashboard.spec.ts`
- Modify: `web/package.json`
- Modify: `tests/dashboard_fixtures.py`

- [x] **Step 1: Build an isolated end-to-end fixture**

Start FastAPI against a temporary read-only DuckDB and fixture report tree. Never use or mutate `data/panfeng.duckdb` in automated E2E.

- [x] **Step 2: Write Playwright journeys**

Cover desktop and mobile widths:

1. Open latest report and verify decision/action facts.
2. Open a candidate SideSheet and verify T+1 and source evidence.
3. Filter historical reports and reload the URL.
4. Open pending and review-blocked reviews.
5. Open selected-report data quality and filter source gates.
6. Confirm no UI control sends POST/PUT/PATCH/DELETE.
7. Confirm keyboard navigation reaches navigation, filters, table rows and close controls.

- [x] **Step 3: Add path and privacy browser assertions**

Assert visible text and network bodies do not contain the temporary absolute project path, raw provider URL, API key labels or Python traceback.

- [x] **Step 4: Run the built application E2E**

```bash
cd web
pnpm run build
pnpm run test:e2e
```

Expected: all desktop and mobile-width journeys pass against production assets.

---

### Task 13: Documentation, Full Verification and Completion Audit

**Files:**
- Modify: `README.md`
- Modify: `docs/technical-architecture.md`
- Modify: `docs/implementation-roadmap.md`
- Modify: `docs/data-sources-and-interfaces.md`
- Modify: `TODO.md`

- [x] **Step 1: Document exact operator behavior**

Document optional dependency installation, frontend install/build, local startup, loopback-only binding, report/review fact sources, GET-only API, missing-build behavior and test commands.

- [x] **Step 2: Update roadmap and TODO from actual evidence only**

Do not mark Phase 8 complete until all backend, frontend and E2E commands pass. Preserve the market-dependent TODO items unrelated to Phase 8.

- [x] **Step 3: Run full backend verification**

```bash
conda run -n panfeng pytest -q
conda run -n panfeng python -m compileall -q panfeng tools tests
conda run -n panfeng pyflakes panfeng tools tests
```

Expected: all tests pass and static checks are silent. Automated Phase 8 completion must use temporary fixture databases and must not depend on or mutate the current workspace database.

An operator may separately run `conda run -n panfeng hithink-finance data validate --db data/panfeng.duckdb` as a non-mutating environment diagnostic, but its result is not a Phase 8 implementation gate because it reflects live market-data state outside the dashboard change.

- [x] **Step 4: Run full frontend verification**

```bash
cd web
pnpm install --frozen-lockfile
pnpm run api:types
pnpm run typecheck
pnpm run lint
pnpm run test
pnpm run build
pnpm run test:e2e
```

Expected: all commands pass from a clean `pnpm install --frozen-lockfile` install.

- [x] **Step 5: Run boundary audits**

```bash
rg -n "@(app|router)\.(post|put|patch|delete)" panfeng/dashboard
rg -n "DuckDBStore|shell=True|0\.0\.0\.0|broker|place_order|submit_order" panfeng/dashboard tools/dashboard.py web/src
rg -n "shadcn|@radix-ui|antd|@mui|redux|zustand|echarts" web/package.json web/src
```

Expected:

- no business write routes;
- no writable store, remote bind, broker or shell-string path;
- no competing UI library, global state library or premature chart dependency.

- [x] **Step 6: Perform a requirement-by-requirement completion audit**

Completion evidence (2026-09-01): the API contract tests prove GET-only routes,
loopback and privacy boundaries; artifact/repository/service tests prove immutable
identity and fail-closed projections; Rstest proves status, client and page
semantics; the built-app Playwright suite proves desktop/mobile journeys,
keyboard access, URL filter round-trips, frozen evidence and absence of mutation
requests/private facts. The remaining bundle-size warnings are non-failing
performance recommendations and are tracked outside the Phase 8 read-only
contract.

For every acceptance criterion in the approved spec, record the authoritative test, rendered page or API response that proves it. Treat missing evidence as incomplete; do not infer completion from a green subset.

---

## Implementation Stop Conditions

Stop and fix the current task before proceeding if any of these occur:

- a GET request changes the database or any artifact hash/mtime;
- a response or page exposes an absolute path or raw provider response;
- a report/review value is recomputed or renamed in the API;
- an unknown state is displayed as ready, available or executable;
- the UI requires a second component system to complete an approved screen;
- an API route triggers a CLI, refresh, review, configuration change or order path;
- mobile layout hides core state behind hover-only interaction;
- generated OpenAPI types drift from the backend contract.

## Deferred Work

The following require new specs and are not implementation shortcuts:

- heartbeat execution-state monitoring;
- current mutable `source_status` monitoring;
- ECharts price/MA/K-line series;
- in-UI refresh, heartbeat or review execution;
- watchlist/strategy configuration editing;
- LAN access, authentication or multi-user behavior;
- broker or order integration.
