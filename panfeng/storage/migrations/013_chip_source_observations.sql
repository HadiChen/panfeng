-- Chip source observations (P2-3): standardized AKShare stock_cyq_em readings.
--
-- Append-only observation log, not a derived-indicator table: each fetch is one
-- upstream observation with its own identity (source / endpoint / algorithm
-- version / adjustment mode) and immutable raw reference (raw_path +
-- content_hash into raw_ingestions).  Cross-caliber comparison is rejected at
-- the adapter layer, so rows from different identities coexist here without
-- being stitched into a trend.  The interface estimates stored here are never
-- "holder costs"; interpretation stays "interface_estimate_not_holder_cost".

CREATE TABLE IF NOT EXISTS chip_source_observations (
  thscode VARCHAR NOT NULL,
  source VARCHAR NOT NULL,
  algorithm_or_endpoint VARCHAR NOT NULL,
  algorithm_version VARCHAR NOT NULL,
  adjustment_mode VARCHAR NOT NULL,
  data_date VARCHAR,
  status VARCHAR NOT NULL,
  profit_ratio DOUBLE,
  avg_cost DOUBLE,
  cost_90_low DOUBLE,
  cost_90_high DOUBLE,
  concentration_90 DOUBLE,
  raw_path VARCHAR,
  content_hash VARCHAR,
  fetched_at TIMESTAMP WITH TIME ZONE,
  error VARCHAR,
  computed_at TIMESTAMP WITH TIME ZONE NOT NULL
);
