# P2-2 divergence real frozen samples (TODO 473)

Frozen on 2026-10-15 from **real persisted bars**, read-only out of the
production DuckDB (`data/panfeng.duckdb`):

- `p2_2_rsi_divergence_002185.SZ.json` — 120 `daily_bars` forward/hithink closes
  for `002185.SZ` ending `data_date=2026-10-15`, the Wilder RSI-14 value, and the
  `rsi_divergence` producer result.
- `p2_2_relative_strength_divergence_002185.SZ.json` — the same 120 aligned days
  for `002185.SZ` close (`daily_bars`, forward) vs the `000001.SH` market
  benchmark close (`index_daily_bars`, none/hithink), with the excess-return
  relative strength, the audited `relative_strength_indicator`, and the
  `relative_strength_divergence` result.
- `SHA256SUMS` — content digests pinning both artifacts.

Each artifact embeds its `input_slice`, so the replay test rebuilds the frame and
reproduces the producers offline, field-for-field (`calculated_at` is the only
permitted difference).

Replay: `tests/test_p2_2_divergence_frozen_sample.py`.

This closes **TODO 473** (every indicator now has a real, traceable sample).
Action invariants (a single soft divergence only downgrades, never vetoes) are
pinned by `tests/test_risk_overlay.py`.

Still separate / remaining:
- TODO 492 — the four-scenario real samples (only-RSI / only-relative-strength /
  only-MACD / combination) proving a single soft divergence never generates a
  buy/sell action.
- TODO 494 — one real sample running raw response → standardized → RSI/relative
  strength → divergence → risk overlay → final decision end to end.
