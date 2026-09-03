CREATE TABLE IF NOT EXISTS schema_migrations (
  name VARCHAR PRIMARY KEY,
  applied_at TIMESTAMP NOT NULL
);

ALTER TABLE source_status ADD COLUMN IF NOT EXISTS content_hash VARCHAR;

CREATE TABLE IF NOT EXISTS fact_provenance (
  run_id VARCHAR NOT NULL,
  manifest_digest VARCHAR NOT NULL,
  fact_key VARCHAR NOT NULL,
  thscode VARCHAR NOT NULL,
  asset_type VARCHAR NOT NULL,
  data_kind VARCHAR NOT NULL,
  source VARCHAR NOT NULL,
  requested_at TIMESTAMP,
  checked_at TIMESTAMP,
  as_of TIMESTAMP,
  data_date DATE,
  timezone VARCHAR NOT NULL,
  requested_adjust VARCHAR,
  effective_adjust VARCHAR,
  raw_path VARCHAR,
  raw_content_hash VARCHAR,
  reason_codes_json VARCHAR NOT NULL,
  open DOUBLE,
  high DOUBLE,
  low DOUBLE,
  close DOUBLE,
  volume BIGINT,
  turnover DOUBLE,
  timestamp_ms BIGINT,
  created_at TIMESTAMP NOT NULL,
  PRIMARY KEY (run_id, fact_key)
);
