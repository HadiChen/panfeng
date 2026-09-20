-- Fees are part of the cash contract.
-- A real broker statement settles net of commission, stamp duty and transfer
-- fees, so the ledger must carry the fee of every fill to reconcile cash.
ALTER TABLE portfolio_transactions
    ADD COLUMN IF NOT EXISTS fee DECIMAL(18, 6) DEFAULT 0;
