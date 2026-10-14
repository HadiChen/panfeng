-- Extended indicator producers (P2-2): MACD DIF/DEA/histogram + axis/cross state,
-- RSI (14) + state, relative sector strength, and the three independent divergence
-- kinds (MACD / RSI / relative strength).  These are derived, recomputable facts, so
-- they share the indicator_snapshots key and the same first-write-wins discipline as
-- the MA/structure columns added in 009.
--
-- `extended_indicators_json` carries the full per-producer provenance blob the
-- production chain already builds (`extended_indicators`), so every value above is
-- reconstructable and auditable.  Adding columns is non-destructive: rows written
-- before this migration simply read NULL for the new fields.

ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS macd_dif DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS macd_dea DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS macd_histogram DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS macd_cross VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS macd_above_zero_axis BOOLEAN;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS macd_histogram_state VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS rsi6 DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS rsi14 DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS rsi_state VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS relative_strength DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS macd_divergence_kind VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS rsi_divergence_kind VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS relative_strength_divergence_kind VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS extended_indicators_json JSON;
