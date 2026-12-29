CREATE TABLE IF NOT EXISTS stop_policy_adjustments (
    adjustment_id VARCHAR PRIMARY KEY,
    account_id VARCHAR NOT NULL,
    symbol VARCHAR NOT NULL,
    position_role VARCHAR NOT NULL,
    stop_policy_id VARCHAR NOT NULL,
    field VARCHAR NOT NULL,
    previous_value VARCHAR NOT NULL,
    new_value VARCHAR NOT NULL,
    reason VARCHAR NOT NULL,
    adjusted_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_stop_policy_adjustments_lookup
    ON stop_policy_adjustments (account_id, symbol, position_role, adjusted_at);
