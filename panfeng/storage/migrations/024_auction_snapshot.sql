-- 024: call-auction snapshot (data-debt "竞价快照源", event-family Task 2).
--
-- hithink `market auction-snapshot` is window=today-only: no history exists
-- before the first ingest day, so this table only ever accumulates FORWARD.
-- Rows are written solely from `data_status=final` payloads; `trade_date` is
-- derived from the upstream timestamp and must equal the requested session on
-- a trading day — any misdated or placeholder payload is refused at parse
-- time (see panfeng/data/auction.py).  `ingested_at` is the first time the
-- row became visible to us and is the earliest point-in-time claim allowed.

CREATE TABLE IF NOT EXISTS auction_snapshot (
  thscode VARCHAR NOT NULL,
  trade_date DATE NOT NULL,
  name VARCHAR,
  auction_price DOUBLE,
  auction_pct DOUBLE,
  auction_volume DOUBLE,
  auction_amount DOUBLE,
  auction_unmatched DOUBLE,
  auction_turnover_pct DOUBLE,
  auction_yesterday_ratio_pct DOUBLE,
  auction_volume_ratio DOUBLE,
  pre_close_price DOUBLE,
  open_price DOUBLE,
  last_price DOUBLE,
  float_market_cap DOUBLE,
  auction_phase VARCHAR,
  data_status VARCHAR,
  timestamp BIGINT,
  source VARCHAR NOT NULL,
  ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (thscode, trade_date, source)
);
