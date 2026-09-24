-- Business annotations get their own revision channel (P1-1).
--
-- A trade has two kinds of information that were previously hashed together
-- into one digest:
--
--   * the facts - what was traded, when, how much, at what price, for which
--     account.  These must never change under a given transaction_id.
--   * the annotations - which role the lot plays, which horizon it is held
--     for, which strategy it belongs to, which action produced it.  These are
--     judgements, and judgements get corrected.
--
-- Hashing them together meant correcting a role was indistinguishable from
-- falsifying a fill, so the only way to fix a mislabelled lot was to rebuild
-- the database (which actually happened on 2026-09-22 for 588060.SH).
--
-- This table is append-only: a correction adds a row, it does not overwrite
-- the transaction.  The trade facts stay exactly as recorded, and every
-- annotation change keeps its previous value, its new value, why it changed
-- and when - so "why does this lot say core" always has an answer.

CREATE TABLE IF NOT EXISTS portfolio_annotation_revisions (
    revision_id VARCHAR PRIMARY KEY,
    account_id VARCHAR NOT NULL,
    transaction_id VARCHAR NOT NULL,
    field VARCHAR NOT NULL,
    previous_value VARCHAR,
    new_value VARCHAR,
    reason VARCHAR NOT NULL,
    revised_at TIMESTAMP WITH TIME ZONE NOT NULL,
    revised_by VARCHAR
);

CREATE INDEX IF NOT EXISTS idx_annotation_revisions_transaction
    ON portfolio_annotation_revisions (account_id, transaction_id, revised_at);
