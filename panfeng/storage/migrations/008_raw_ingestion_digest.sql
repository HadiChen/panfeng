-- Reverse index for the raw evidence chain.

-- Every fact already carries ``raw_content_hash``, and every report already
-- cites it as ``raw:sha256:<digest>``.  What was missing is the way back:
-- ``raw_ingestions`` knew the file's path but not its digest, so resolving a
-- report's raw reference meant re-hashing every artifact on disk.  Without
-- that index the citation is only a claim, not a trace.

ALTER TABLE raw_ingestions ADD COLUMN IF NOT EXISTS content_hash VARCHAR;
