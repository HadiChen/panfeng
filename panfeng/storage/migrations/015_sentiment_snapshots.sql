-- Sentiment snapshots (P2-5 timed production): one row per observation run.
--
-- Append-only: (trade_date, computed_at) is the identity, so an intraday and a
-- close observation of the same day coexist, and an identical re-run is
-- idempotent.  The three pool payloads are kept as JSON so every count is
-- reconstructable from the persisted snapshot; the upstream raw responses stay
-- in the raw cache via HithinkClient.  NULL counts mean "that pool was
-- unknown", never a fabricated zero.

CREATE TABLE IF NOT EXISTS sentiment_snapshots (
  trade_date VARCHAR NOT NULL,
  status VARCHAR NOT NULL,
  limit_up_count INTEGER,
  limit_down_count INTEGER,
  limit_break_count INTEGER,
  break_rate_pct DOUBLE,
  max_ladder_days INTEGER,
  ladder_ge_2 INTEGER,
  ladder_ge_3 INTEGER,
  seal_money_total DOUBLE,
  errors_json JSON NOT NULL,
  algorithm VARCHAR NOT NULL,
  algorithm_version VARCHAR NOT NULL,
  pools_json JSON NOT NULL,
  computed_at TIMESTAMP WITH TIME ZONE NOT NULL,
  PRIMARY KEY (trade_date, computed_at)
);
