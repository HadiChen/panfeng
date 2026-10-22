# P2-2 divergence real frozen samples (TODO 473 / 490 / 492)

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
- `p2_2_rsi_bearish_divergence_002185.SZ.json` — frozen on 2026-10-16; 120
  forward/hithink closes for `002185.SZ` ending `data_date=2026-07-27`, the real
  **isolated bearish RSI divergence** (price printed a +13.8% higher swing high
  while RSI-14 failed to confirm; MACD and relative-strength divergences are both
  `none`). Embeds all three producer results, the production divergence mapping
  (`bearish_divergence=True`, `divergence_grade=early_warning`) and the real
  `apply_risk_overlay` outcome in both the watch-only and the confirmed-entry
  scenario: `downgrade/divergence_warning`, single momentum family, no hard veto,
  and the action is never created or destroyed (`no_action→no_action`,
  `open→open`).
- `p2_2_scenario_only_relative_strength_000426.SZ.json` — frozen on 2026-10-17;
  `000426.SZ` ending `2026-08-31`: only the relative-strength divergence is
  bearish, MACD and RSI are both `none`.
- `p2_2_scenario_only_macd_002156.SZ.json` — `002156.SZ` ending `2026-07-28`:
  only the MACD divergence is bearish (graded by the production
  `_divergence_grade`), RSI and relative strength are both `none`.
- `p2_2_scenario_combination_688072.SH.json` — `688072.SH` ending `2026-08-11`:
  **all three** divergences bearish on the same day. The overlay still reports a
  single `momentum` family — concurrent divergences from the same family do not
  stack into a veto.
- `SHA256SUMS` — content digests pinning every artifact.

Each artifact embeds its `input_slice`, so the replay test rebuilds the frame and
reproduces the producers offline, field-for-field (`calculated_at` is the only
permitted difference).

Replay: `tests/test_p2_2_divergence_frozen_sample.py`.

This closes **TODO 473** (every indicator now has a real, traceable sample),
**TODO 490** and **TODO 492**: all four required scenarios (only-RSI,
only-relative-strength, only-MACD, combination) are genuine occurrences from real
persisted bars, and every one of them feeds the real `apply_risk_overlay` to
`downgrade/divergence_warning` with a single `momentum` family, `hard_veto=False`,
and the action never created or destroyed (`no_action→no_action`, `open→open`).
Action invariants are additionally pinned by `tests/test_risk_overlay.py`.

Still separate / remaining:
- TODO 494 — one real sample running raw response → standardized → RSI/relative
  strength → divergence → risk overlay → final decision end to end.
