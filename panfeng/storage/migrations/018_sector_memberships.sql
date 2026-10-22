-- Sector memberships (batch 36 / v2.1 Step 2): thscode -> standard index
-- sectors, reverse-built from `index catalog` + `index constituents`.
--
-- Append-only per (as_of_date, source index).  This closes the P2-5 residual:
-- watchlist/config symbols gain a queryable industry annotation without
-- touching configs/watchlist.yaml.

CREATE TABLE IF NOT EXISTS sector_memberships (
  as_of_date DATE NOT NULL,
  thscode VARCHAR NOT NULL,
  sector_type VARCHAR NOT NULL,
  sector_code VARCHAR NOT NULL,
  sector_name VARCHAR,
  source VARCHAR NOT NULL,
  created_at TIMESTAMP NOT NULL,
  PRIMARY KEY (as_of_date, thscode, sector_type, sector_code)
);
