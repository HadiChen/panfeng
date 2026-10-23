-- Rotation family (P2-1): industry index catalog metadata and ETF trading map.
--
-- Task 0 calibres (registered in the 2026-10-22 business evaluation P2-1):
--   1. Industry calibre: THS industry indices (881xxx L1 / 884xxx L2, hithink
--      primary source, SW sampling for dual-source reconciliation).
--   2. Industry indices are the ranking anchor; ETFs are only a tradability
--      map, so no ETF liquidity can distort the industry ordering.
--   3. ETF coverage: industry/theme + broad-based first; cross-border and
--      commodity ETFs deferred.
--
-- Index daily bars reuse the existing ``index_daily_bars`` table
-- (thscode/trade_date/source/adjust PK); ETF daily bars reuse
-- ``fund_daily_bars``.  This migration only adds the metadata tables.

CREATE TABLE IF NOT EXISTS industry_index_meta (
  thscode VARCHAR NOT NULL,
  name VARCHAR NOT NULL,
  level VARCHAR NOT NULL,            -- 'l1' (881xxx) | 'l2' (884xxx)
  tag VARCHAR NOT NULL,              -- hithink catalog tag, 'industry'
  source VARCHAR NOT NULL,
  ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (thscode, source)
);

CREATE TABLE IF NOT EXISTS etf_meta (
  thscode VARCHAR NOT NULL,
  name VARCHAR NOT NULL,
  fund_type VARCHAR NOT NULL,        -- 'industry' | 'theme' | 'broad_based'
  tracking_index VARCHAR,            -- tracked index code when disclosed
  fund_company VARCHAR,
  list_date DATE,
  is_t0 BOOLEAN NOT NULL,            -- A-share spot ETFs are T+1; cross-border/bond/commodity may be T+0
  source VARCHAR NOT NULL,
  ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (thscode, source)
);

CREATE TABLE IF NOT EXISTS industry_etf_map (
  industry_thscode VARCHAR NOT NULL, -- industry_index_meta.thscode
  etf_thscode VARCHAR NOT NULL,      -- etf_meta.thscode
  confidence VARCHAR NOT NULL,       -- 'high' | 'medium' | 'low'
  manually_verified BOOLEAN NOT NULL DEFAULT FALSE,
  note VARCHAR,
  source VARCHAR NOT NULL,
  ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (industry_thscode, etf_thscode, source)
);
