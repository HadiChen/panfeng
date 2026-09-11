CREATE TABLE IF NOT EXISTS source_status_history (
  observation_id VARCHAR PRIMARY KEY,
  thscode VARCHAR NOT NULL,
  data_kind VARCHAR NOT NULL,
  source VARCHAR NOT NULL,
  status VARCHAR NOT NULL,
  checked_at TIMESTAMP NOT NULL,
  last_success_at TIMESTAMP,
  provider VARCHAR,
  requested_adjust VARCHAR,
  effective_adjust VARCHAR,
  error_message VARCHAR,
  data_date DATE,
  content_hash VARCHAR,
  created_at TIMESTAMP NOT NULL
);

CREATE INDEX IF NOT EXISTS source_status_history_lookup
ON source_status_history (thscode, data_kind, checked_at, source);

CREATE UNIQUE INDEX IF NOT EXISTS source_status_history_temporal_identity
ON source_status_history (thscode, data_kind, source, checked_at);

CREATE TABLE IF NOT EXISTS universe_snapshots (
  as_of_date DATE PRIMARY KEY,
  manifest_digest VARCHAR NOT NULL,
  manifest_json VARCHAR NOT NULL,
  created_at TIMESTAMP NOT NULL
);
