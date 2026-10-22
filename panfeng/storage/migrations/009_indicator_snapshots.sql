-- Derived indicator/structure snapshots (P0-5): the daily moving-average
-- features, slope states, crossings, structure classification and
-- acceleration grade are computed by production and persisted here so later
-- runs can read the *previous* trade date's stage (stage_confirmed) and the
-- previous MA60 slope (deceleration) instead of guessing.
--
-- These are derived, recomputable features - not raw facts - so the table is
-- keyed by (thscode, trade_date, algorithm_version) and the writer uses an
-- anti-join: the first computation for a date wins and later refreshes of the
-- same date never rewrite history.
CREATE TABLE IF NOT EXISTS indicator_snapshots (
    thscode VARCHAR NOT NULL,
    trade_date DATE NOT NULL,
    algorithm_version VARCHAR NOT NULL,
    session VARCHAR,
    close DOUBLE,
    ma5 DOUBLE,
    ma10 DOUBLE,
    ma20 DOUBLE,
    ma60 DOUBLE,
    ma5_slope_pct_5d DOUBLE,
    ma20_slope_pct_5d DOUBLE,
    ma60_slope_pct_5d DOUBLE,
    ma5_slope_state VARCHAR,
    ma20_slope_state VARCHAR,
    ma60_slope_state VARCHAR,
    ma5_ma20_cross VARCHAR,
    ma20_ma60_cross VARCHAR,
    ma_convergence_score DOUBLE,
    distance_ma5_pct DOUBLE,
    distance_ma20_pct DOUBLE,
    distance_ma60_pct DOUBLE,
    structure_stage VARCHAR,
    structure_transition VARCHAR,
    structure_rule VARCHAR,
    acceleration_risk VARCHAR,
    computed_at TIMESTAMP NOT NULL,
    PRIMARY KEY (thscode, trade_date, algorithm_version)
);
