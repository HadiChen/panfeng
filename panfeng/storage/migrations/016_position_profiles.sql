-- Per-position profiles: why a position is held, what would falsify it, and
-- what was last done to it (P1-1, TODO.md:303).
--
-- The lot ledger already persists quantities, costs, sellability, role and
-- horizon per lot. What it does not carry is the position's *file*: the
-- research thesis the position answers to, the planned invalidation level,
-- and the last action taken with its date. Without those, "why is this still
-- held" is answered from memory, and a stale invalidation is indistinguishable
-- from a fresh one.
--
-- Every judgement field is nullable on purpose: an unbound thesis is absent,
-- never defaulted. The last-action pair is the only field the ledger itself
-- derives (each transaction is an action); the thesis and the invalidation
-- are judgements that only an explicit call may write.
--
-- One row per (account_id, symbol): a profile describes the current position,
-- so updating in place is correct. The history of *states* lives in
-- position_state_history (007) and the history of *annotation corrections* in
-- portfolio_annotation_revisions (006) - this table is the current value, not
-- a log.

CREATE TABLE IF NOT EXISTS position_profiles (
    account_id VARCHAR NOT NULL,
    symbol VARCHAR NOT NULL,
    thesis_id VARCHAR,
    planned_invalidation VARCHAR,
    last_action VARCHAR,
    last_action_date VARCHAR,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (account_id, symbol)
);
