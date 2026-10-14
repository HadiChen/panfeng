-- Research-layer persistence (P2-5): research theses and sector views.
--
-- Research-only artifacts: they record "what to look at and for how long" and
-- the sector trading-window evidence.  They never carry actions, stops, sizes
-- or account moves -- that boundary is enforced by the contracts themselves
-- (research_only must stay true) and by the layer-boundary tests.
--
-- theses are versioned artifacts: (thesis_id, version) is the identity and a
-- conflicting rewrite of the same version must fail (plain PK insert), while
-- sector views are identified by view_id.  Both keep their evidence as JSON so
-- the audit trail stays reconstructable.

CREATE TABLE IF NOT EXISTS research_theses (
  thesis_id VARCHAR NOT NULL,
  version INTEGER NOT NULL,
  title VARCHAR NOT NULL,
  scope VARCHAR NOT NULL,
  horizon VARCHAR NOT NULL,
  assumptions_json JSON NOT NULL,
  invalidation_conditions_json JSON NOT NULL,
  status VARCHAR NOT NULL,
  created_at TIMESTAMP WITH TIME ZONE NOT NULL,
  evidence_refs_json JSON NOT NULL,
  research_only BOOLEAN NOT NULL,
  computed_at TIMESTAMP WITH TIME ZONE NOT NULL,
  PRIMARY KEY (thesis_id, version)
);

CREATE TABLE IF NOT EXISTS sector_views (
  view_id VARCHAR NOT NULL,
  thesis_id VARCHAR NOT NULL,
  sector_id VARCHAR NOT NULL,
  version INTEGER NOT NULL,
  trade_date VARCHAR NOT NULL,
  market_regime VARCHAR NOT NULL,
  sector_stage VARCHAR NOT NULL,
  relative_strength DOUBLE,
  breadth_evidence_json JSON NOT NULL,
  core_symbols_json JSON NOT NULL,
  source_gate_json JSON NOT NULL,
  evidence_refs_json JSON NOT NULL,
  status VARCHAR NOT NULL,
  as_of TIMESTAMP WITH TIME ZONE NOT NULL,
  generated_at TIMESTAMP WITH TIME ZONE NOT NULL,
  research_only BOOLEAN NOT NULL,
  computed_at TIMESTAMP WITH TIME ZONE NOT NULL,
  PRIMARY KEY (view_id)
);
