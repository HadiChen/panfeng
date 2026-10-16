# P2-2 end-to-end chain trace (TODO 494)

TODO 494 requires at least one real sample running

raw response -> standardized bars -> RSI / relative strength -> divergence
evidence -> risk overlay -> final decision

with **all paths, digests, source times and computation times saved**.

`p2_2_e2e_000426.SZ_2026-10-16.json` traces a decision the production chain
actually produced: `000426.SZ`, `2026-10-16`, close session
(`2026-10-16-close-20261016T093240000000Z`).

## Why a trace and not a replay

Re-running the pipeline for a past date is *correctly* refused by the
point-in-time guard (`checked_at ≤ generated_at`). So this is a trace of a real
decision rather than a re-run: every derived stage is nevertheless recomputed
from the real frozen bars, so the replay test re-derives the chain offline.

## What each stage records

| Stage | Path | Digest | Source time | Computation time |
|---|---|---|---|---|
| raw response | `raw_path` (raw hithink JSON) | `provenance_raw_content_hash`, `fact_raw_content_hash` (verified equal to the file's own SHA-256) | `requested_at`, `checked_at`, `as_of` | — |
| standardized bars | `daily_bars` (hithink/forward) | — | `fact_checked_at`, `fact_as_of` | — |
| RSI / relative strength | `indicator_snapshots` | — | — | `snapshot_computed_at` |
| divergence evidence | three producers on the real slice | producer `input_digest` | — | producer `calculated_at` |
| risk overlay | `candidate.risk_overlay` | — | — | `generated_at` |
| final decision | `report.json` (relative path) | `report_sha256` (sidecar), `input_manifest_hash`, `run_id` | — | `generated_at` |

## What the replay test proves

`tests/test_p2_2_e2e_chain.py` (8 tests), fully offline from the embedded input
slice:

- the raw file's digest equals the digest provenance recorded for it;
- RSI-14 and relative strength reproduce field-for-field;
- the three divergence kinds reproduce **and** agree with the persisted
  production snapshot (values may drift between sessions, verdicts must not);
- `apply_risk_overlay` on the real candidate fields reproduces the production
  overlay exactly (status / overlay / reason codes / families / veto / action);
- the overlay never vetoes and never changes the action;
- the final decision agrees with the overlay (`resolved_action_type ==
  overlay.action_after`, `resolved_classification == watch_only`);
- the point-in-time guard holds on the real times: `fact_checked_at ≤
  generated_at`.

The day's real divergence evidence was `none` on all three producers, so the
overlay outcome is `none` — the chain is proven traceable and consistent, not
that a divergence fired. The "divergence fires and still only downgrades"
behaviour is pinned separately by the scenario samples under
`../p2-2-divergence-real-data/` (TODO 490 / 492).
