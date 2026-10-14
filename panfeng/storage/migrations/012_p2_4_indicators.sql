-- P2-4 indicator producers: bollinger band states (squeeze / expansion /
-- ride-upper facts), VWAP(20), top structure / high-volume stalling, ATR,
-- the refined volume-price states, the VCP five-clue context, and the
-- anchored VWAP reference level.
--
-- Same discipline as 009/010/011: these are derived, recomputable facts sharing
-- the indicator_snapshots key with first-write-wins per (symbol, date, version).
-- `extended_indicators_json` already carries the full per-producer provenance,
-- so every column below is reconstructable and auditable.  Adding columns is
-- non-destructive: older rows simply read NULL.

ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS bollinger_upper DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS bollinger_lower DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS bollinger_percent_b DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS bollinger_middle DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS bollinger_bandwidth DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS bollinger_bandwidth_state VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS bollinger_ride_upper_days INTEGER;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS bollinger_outside_band BOOLEAN;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS vwap_20 DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS vwap_distance_pct DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS top_structure VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS top_structure_position VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS top_structure_volume_ratio DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS high_volume_stalling BOOLEAN;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS atr DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS atr_pct DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS volume_price_state VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS vcp_clues_met INTEGER;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS vcp_ma_convergence BOOLEAN;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS vcp_bollinger_squeeze BOOLEAN;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS vcp_range_contraction BOOLEAN;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS vcp_volume_contraction BOOLEAN;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS vcp_breakout_moderate_volume BOOLEAN;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS anchored_vwap DOUBLE;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS anchored_vwap_kind VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS anchored_vwap_date VARCHAR;
ALTER TABLE indicator_snapshots ADD COLUMN IF NOT EXISTS anchored_vwap_distance_pct DOUBLE;
