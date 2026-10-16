# P2-4 intraday VWAP on real minute bars (TODO 552)

TODO 552: VWAP bound to **real minute data, the window, the trade date and the
source status**, outputting the day VWAP, the window VWAP, whether price left the
session low, and whether the tail repaired.

## Producer

`panfeng/indicators/intraday_vwap.py::intraday_vwap` follows the P2-1 unified
protocol (`IndicatorResult`, `input_digest`, `confidence`, `unknown` on missing
input).

| Reading | Definition |
|---|---|
| `day_vwap` | cumulative session VWAP, `sum(turnover) / sum(volume)` |
| `window_vwap` | the same ratio over the trailing `window` minutes |
| `vwap_basis` | `turnover` (traded value) or `typical_price` (fallback when turnover is absent) — the basis is reported, never hidden |
| `left_low` | price left the session low (last close above the low by more than `epsilon_pct`); `False` means it is sitting on the low, not "unknown" |
| `tail_repaired` | the tail window opened below the session VWAP and closed at or above it; a tail that never slipped below has nothing to repair, so `False` |
| `last_above_vwap` | last close against the session VWAP (the field `position_gate` already consumes) |
| `source_status` | `single_source` / `unknown`; a slice mixing two sources is fail-closed |

Fail-closed: empty slice, zero/missing volume weight, bars outside `data_date`,
fewer than two usable bars, and **a slice mixing two sources** are all `unknown`.
The diverged case names the offending sources in `error` — mixing two providers
would both double-count every minute and hide a coverage gap, so the caller must
pass one source's bars.

## Frozen real session

`p2_4_intraday_vwap_002185.SZ_2026-10-16.json` — 238 real `minute_bars` rows for
`002185.SZ` on `2026-10-16`, single source `akshare`, `window=30`. The artifact
also records the divergent attempt (both providers) as evidence of the guard.

### Why akshare, and what that says about the minute pipeline (TODO 581)

The two providers in `minute_bars` do **not** cover the same fields:

| source | rows | `high` / `low` |
|---|---|---|
| `akshare` | 14,146 | present on every row |
| `tencent` | 14,520 | **NULL on every row** (only close / volume / turnover) |

`left_low` needs the session low, so it can only rest on `akshare`. This is the
concrete form of TODO 581's "depends on intraday probe artifact quality": the
minute pipeline's provider coverage is uneven, and any low-based intraday reading
is only as good as the one provider that carries `low`.

## Tests

`tests/test_intraday_vwap.py` (17): semantics on deterministic bars (day/window
VWAP arithmetic, typical-price fallback, `left_low` on and off the low,
`tail_repaired` only when the tail actually recovers, facts not verdicts), every
fail-closed path, and the frozen session replayed field-for-field with its
window / trade date / source status bindings and the divergent guard.

## Status

Producer + real frozen sample + tests are delivered. The readings are **not yet
wired into `signal_input`** — that production wiring (feeding them into
candidates, at minimum as report-only auxiliary evidence) remains the open part
of TODO 552 and is recorded in the item text.
