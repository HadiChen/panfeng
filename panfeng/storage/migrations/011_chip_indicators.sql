-- Chip distribution + context persistence (P2-3).
--
-- The chip producers (`panfeng.data.chip_distribution`, `panfeng.indicators.chip_context`)
-- are derived, recomputable facts computed from the same daily OHLCV that already flows
-- through the production chain, with a frozen-traceable identity (source / algorithm /
-- algorithm_version / adjustment_mode / input_digest).  They share the indicator_snapshots
-- key and the same first-write-wins discipline as the MA/structure columns (009) and the
-- P2-2 extended indicators (010): a later refresh of the same trade date must not rewrite
-- the stage a previous run recorded, because downstream reads "the previous trade date's
-- classification" against this table.
--
-- `chip_context_json` carries the full chip provenance blob the production chain already
-- builds (`chip_distribution` + `chip_context`), so every value above is reconstructable
-- and auditable.  Adding columns is non-destructive: rows written before this migration
-- simply read NULL for the new fields.

ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS chip_status VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS chip_source VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS chip_adjustment_mode VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS chip_algorithm_version VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS chip_input_digest VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS chip_price_low DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS chip_price_high DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS chip_dense_zone_low DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS chip_dense_zone_high DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS chip_dense_zone_share DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS chip_dense_zone_shift VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS chip_price_vs_dense_zone VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS chip_context_json JSON;
