# P2-2 RSI-divergence real frozen sample (TODO 473)

Frozen on 2026-10-15 from **real persisted daily bars** (hithink, forward adjust),
read-only out of the production DuckDB (`data/panfeng.duckdb`).

- `p2_2_rsi_divergence_002185.SZ.json` — 120 forward/hithink daily bars for
  `002185.SZ` ending `data_date=2026-10-15`, the Wilder RSI-14 value at that date,
  and the `rsi_divergence` producer result (status/values/input_digest/
  algorithm_version). The artifact embeds its `input_slice`, so the replay test
  reproduces the producers offline.
- `SHA256SUMS` — content digest pinning the artifact.

Replay: `tests/test_p2_2_divergence_frozen_sample.py` rebuilds the frame from
`input_slice`, recomputes `rsi` + `rsi_divergence`, and demands field-for-field
reproduction (`calculated_at` is the only permitted difference).

Scope / remaining:
- This closes the **RSI-divergence** half of TODO 473.
- The **relative-strength-divergence** half still needs its `000001.SH` benchmark
  series persisted into `daily_bars` first (it is currently only reachable via
  `signal_input._history_frame`), then frozen the same way.
- TODO 492 (only-RSI / only-relative-strength / only-MACD / combination real
  samples) and 494 (raw → … → final decision end-to-end) remain.
