-- v2 portfolio persistence is append-only; runtime ledger remains offline-first.
CREATE TABLE IF NOT EXISTS portfolio_transactions (
    transaction_id VARCHAR PRIMARY KEY,
    symbol VARCHAR NOT NULL,
    side VARCHAR NOT NULL,
    quantity BIGINT NOT NULL,
    price DECIMAL(18, 6) NOT NULL,
    executed_at TIMESTAMP WITH TIME ZONE NOT NULL,
    role VARCHAR NOT NULL,
    strategy_id VARCHAR NOT NULL,
    reconciliation_source VARCHAR NOT NULL
);
