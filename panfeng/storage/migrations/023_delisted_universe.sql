-- 023: delisted-stock universe (data-debt "universe", point-in-time survivorship fix).
--
-- The in-library `daily_bars` covers 5381 symbols that all survive to 2026-10+,
-- i.e. a 2026-12 snapshot replayed backwards: every stock delisted since 2022
-- is missing.  Backtests on that pool overstate winner tiles (momentum) and
-- overstated the cross-section reversal Q1 bound (delisted losers absent).
--
-- These two tables hold the missing tail: the delisting roster (akshare
-- SH/SZ delist lists) and their daily bars (east money kline API, qfq).
-- Deliberately SEPARATE from `daily_bars`: the production decision chain
-- trades live listings only; research tools opt into the union explicitly
-- via the `source` column, so no live pipeline can accidentally consume it.

CREATE TABLE IF NOT EXISTS delisted_stocks (
  thscode VARCHAR NOT NULL,
  name VARCHAR,
  market VARCHAR NOT NULL,
  delist_date DATE,
  listed_date DATE,
  source VARCHAR NOT NULL,
  ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (thscode, source)
);

CREATE TABLE IF NOT EXISTS delisted_daily_bars (
  thscode VARCHAR NOT NULL,
  trade_date DATE NOT NULL,
  open DOUBLE,
  high DOUBLE,
  low DOUBLE,
  close DOUBLE,
  volume BIGINT,
  turnover DOUBLE,
  source VARCHAR NOT NULL,
  adjust VARCHAR,
  timestamp BIGINT,
  ingested_at TIMESTAMP NOT NULL,
  PRIMARY KEY (thscode, trade_date, source, adjust)
);
