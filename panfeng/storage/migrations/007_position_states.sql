-- Position states are recorded, not re-derived from scratch every run (P1-3).
--
-- The state machine is a pure function of (previous state, evidence).  Without
-- a previous state persisted, every run had to start from ``established``,
-- which had two consequences:
--
--   * ``StateTransition.previous`` was an assumption wearing the clothes of a
--     record: it appeared in the report as history while being a constant.
--   * ``reentry`` became unreachable.  That branch requires the position to
--     already be in ``temporary_exit`` or ``reentry``, and nothing ever wrote
--     either down.
--
-- This table is the missing input.  Rows are append-only: a position's history
-- is the sequence, and the state in force is the latest row.  Recording rather
-- than updating means a question like "when did this lot start being treated
-- as damaged" stays answerable.
--
-- ``account_id`` is part of the key because a state only exists for a held
-- position, and a held position only exists inside an account.  Runs with no
-- account bound have no holdings and therefore record nothing.

CREATE TABLE IF NOT EXISTS position_state_history (
    record_id VARCHAR PRIMARY KEY,
    account_id VARCHAR NOT NULL,
    symbol VARCHAR NOT NULL,
    state VARCHAR NOT NULL,
    previous_state VARCHAR NOT NULL,
    trade_date DATE NOT NULL,
    trigger_facts VARCHAR NOT NULL,
    evidence_refs VARCHAR NOT NULL,
    lot_references VARCHAR NOT NULL,
    recorded_at TIMESTAMP WITH TIME ZONE NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_position_state_latest
    ON position_state_history (account_id, symbol, trade_date, recorded_at);
