-- v2 account and lot persistence is offline, append-only and replayable.
CREATE TABLE IF NOT EXISTS holding_accounts (
    account_id VARCHAR PRIMARY KEY,
    starting_cash DECIMAL(18, 6) NOT NULL,
    cash_available DECIMAL(18, 6) NOT NULL,
    cash_reserved DECIMAL(18, 6) NOT NULL,
    total_equity DECIMAL(18, 6) NOT NULL,
    risk_budget DECIMAL(18, 6) NOT NULL,
    used_risk_budget DECIMAL(18, 6) NOT NULL,
    snapshot_at TIMESTAMP WITH TIME ZONE NOT NULL,
    version BIGINT NOT NULL,
    reconciliation_status VARCHAR NOT NULL,
    content_hash VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS portfolio_transactions (
    transaction_id VARCHAR PRIMARY KEY,
    symbol VARCHAR NOT NULL,
    side VARCHAR NOT NULL,
    quantity BIGINT NOT NULL,
    price DECIMAL(18, 6) NOT NULL,
    executed_at TIMESTAMP WITH TIME ZONE NOT NULL,
    role VARCHAR NOT NULL,
    strategy_id VARCHAR NOT NULL,
    reconciliation_source VARCHAR NOT NULL,
    account_id VARCHAR DEFAULT 'default',
    holding_horizon VARCHAR DEFAULT 'swing_position',
    source_action_id VARCHAR,
    content_hash VARCHAR,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT current_timestamp
);

ALTER TABLE portfolio_transactions
    ADD COLUMN IF NOT EXISTS account_id VARCHAR DEFAULT 'default';
ALTER TABLE portfolio_transactions
    ADD COLUMN IF NOT EXISTS holding_horizon VARCHAR DEFAULT 'swing_position';
ALTER TABLE portfolio_transactions
    ADD COLUMN IF NOT EXISTS source_action_id VARCHAR;
ALTER TABLE portfolio_transactions
    ADD COLUMN IF NOT EXISTS content_hash VARCHAR;
ALTER TABLE portfolio_transactions
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMP WITH TIME ZONE DEFAULT current_timestamp;

CREATE TABLE IF NOT EXISTS position_lots (
    lot_id VARCHAR PRIMARY KEY,
    account_id VARCHAR NOT NULL,
    symbol VARCHAR NOT NULL,
    transaction_id VARCHAR NOT NULL,
    opened_at TIMESTAMP WITH TIME ZONE NOT NULL,
    opened_quantity BIGINT NOT NULL,
    remaining_quantity BIGINT NOT NULL,
    cost_basis DECIMAL(18, 6) NOT NULL,
    available_on DATE NOT NULL,
    sellability VARCHAR NOT NULL,
    role VARCHAR NOT NULL,
    holding_horizon VARCHAR NOT NULL,
    strategy_id VARCHAR NOT NULL,
    source_action_id VARCHAR,
    reconciliation_source VARCHAR NOT NULL,
    status VARCHAR NOT NULL,
    snapshot_at TIMESTAMP WITH TIME ZONE NOT NULL
);

ALTER TABLE position_lots
    ADD COLUMN IF NOT EXISTS sellability VARCHAR DEFAULT 'unknown';

CREATE TABLE IF NOT EXISTS lot_consumptions (
    consumption_id VARCHAR PRIMARY KEY,
    account_id VARCHAR NOT NULL,
    sell_transaction_id VARCHAR NOT NULL,
    lot_id VARCHAR NOT NULL,
    quantity BIGINT NOT NULL,
    cost_basis DECIMAL(18, 6) NOT NULL,
    consumed_at TIMESTAMP WITH TIME ZONE NOT NULL,
    role VARCHAR NOT NULL,
    strategy_id VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS portfolio_transaction_conflicts (
    conflict_id VARCHAR PRIMARY KEY,
    transaction_id VARCHAR NOT NULL,
    account_id VARCHAR NOT NULL,
    existing_digest VARCHAR NOT NULL,
    incoming_digest VARCHAR NOT NULL,
    incoming_payload_json VARCHAR NOT NULL,
    detected_at TIMESTAMP WITH TIME ZONE NOT NULL
);
