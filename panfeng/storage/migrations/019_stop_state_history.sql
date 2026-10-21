-- Position stop-loss state history (v2.1, design §7.3/§14).
--
-- The stop state machine's judgement is a function of (previous state,
-- completed-window events).  Without persistence every heartbeat would have
-- to start from ``normal``, which breaks three design requirements at once:
--
--   * first-trigger time (§7.3/§14): "持续失守" is unanswerable if every run
--     forgets when the state was first entered;
--   * confirmation windows: a 30-minute window spans many heartbeats;
--   * append-only audit: a stop decision that moved money must be replayable.
--
-- Rows are append-only like position_state_history (007): the current stop
-- state of a (account, symbol, role, stop_policy) is the latest row, and
-- ``first_triggered_at`` is carried forward unchanged across transitions so
-- it is never re-guessed.

CREATE TABLE IF NOT EXISTS stop_state_history (
    record_id VARCHAR PRIMARY KEY,
    account_id VARCHAR NOT NULL,
    symbol VARCHAR NOT NULL,
    position_role VARCHAR NOT NULL,
    stop_policy_id VARCHAR NOT NULL,
    state VARCHAR NOT NULL,
    previous_state VARCHAR NOT NULL,
    confidence VARCHAR,
    first_triggered_at TIMESTAMP WITH TIME ZONE,
    trigger_evidence VARCHAR NOT NULL,
    human_review_required BOOLEAN NOT NULL DEFAULT FALSE,
    recorded_at TIMESTAMP WITH TIME ZONE NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_stop_state_latest
    ON stop_state_history (account_id, symbol, position_role, stop_policy_id, recorded_at);
