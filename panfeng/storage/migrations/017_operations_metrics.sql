-- Operations metrics (P3-2 / TODO:754, 767): persisted monitoring series.
--
-- One row per (trade_date, session, metric_key, run_id).  Append-only with
-- idempotent replay: writing the same key with the same value is a no-op; the
-- same key with a different value raises (never overwrite history).  metric_value
-- NULL means "the metric was unknown", never a fabricated zero; detail JSON
-- records where the number came from (or why it is absent).

CREATE TABLE IF NOT EXISTS operations_metrics (
  trade_date VARCHAR NOT NULL,
  session VARCHAR NOT NULL,
  metric_key VARCHAR NOT NULL,
  metric_value DOUBLE,
  detail_json JSON NOT NULL,
  run_id VARCHAR NOT NULL,
  created_at TIMESTAMP WITH TIME ZONE NOT NULL,
  PRIMARY KEY (trade_date, session, metric_key, run_id)
);
