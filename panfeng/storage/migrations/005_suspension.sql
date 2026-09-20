-- A suspension is a window in time, not a flag on one day.
--
-- The upstream report cannot be selected by date reliably: asking it for one
-- trading day returns rows for suspensions that start weeks later, and asking
-- for an old date returns hundreds of unrelated rows.  So the row stores the
-- explicit start and end fields and nothing ever infers membership from
-- "which query returned it".
--
-- end_date NULL means "had not resumed as of observed_at" - an open window.
-- A later observation fills it in; nothing is allowed to open it back up.
--
-- expected_resume_date is kept for the record only.  It is an expectation, and
-- an expectation is not evidence that the symbol traded.
CREATE TABLE IF NOT EXISTS suspension_events (
    symbol VARCHAR NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE,
    expected_resume_date DATE,
    duration_kind VARCHAR NOT NULL DEFAULT '',
    reason VARCHAR NOT NULL DEFAULT '',
    source VARCHAR NOT NULL DEFAULT '',
    observed_at TIMESTAMP NOT NULL,
    PRIMARY KEY (symbol, start_date)
);
