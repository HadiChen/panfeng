-- Factor family (P2-1): full-universe snapshots and as-of fundamentals.
--
-- as-of visibility rule: a fundamentals row is considered "visible" for a
-- trade date D iff as_of_date <= D. as_of_date is the first date Panfeng
-- observed the snapshot (first-fetch), never a back-dated disclosure date —
-- we cannot reconstruct historical disclosure calendars without fabricating
-- evidence, so historical backfill of fundamentals is prohibited by schema
-- review and documented in the factor family plan.

CREATE TABLE IF NOT EXISTS stock_universe (
  thscode VARCHAR NOT NULL,
  as_of_date DATE NOT NULL,
  name VARCHAR NOT NULL,
  asset_type VARCHAR NOT NULL,
  exchange VARCHAR,
  list_date DATE,
  is_st BOOLEAN NOT NULL,
  is_recent_listing BOOLEAN NOT NULL,
  source VARCHAR NOT NULL,
  ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (thscode, as_of_date, source)
);

CREATE TABLE IF NOT EXISTS valuation_snapshots (
  thscode VARCHAR NOT NULL,
  as_of_date DATE NOT NULL,
  pe_ttm DOUBLE,
  pe_mrq DOUBLE,
  pb_mrq DOUBLE,
  ps_ttm DOUBLE,
  pcf_ttm DOUBLE,
  source VARCHAR NOT NULL,
  ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (thscode, as_of_date, source)
);

CREATE TABLE IF NOT EXISTS fundamentals_snapshots (
  thscode VARCHAR NOT NULL,
  report_period VARCHAR NOT NULL,
  as_of_date DATE NOT NULL,
  roe_weighted DOUBLE,
  net_profit_yoy DOUBLE,
  revenue_yoy DOUBLE,
  source VARCHAR NOT NULL,
  ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (thscode, report_period, as_of_date, source)
);
