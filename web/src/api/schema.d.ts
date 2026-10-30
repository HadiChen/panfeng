/** Generated from openapi.json by scripts/generate-api-types.mjs. */

export interface components {
  schemas: {
    CandidateDetail: {
      candidate: { [key: string]: unknown };
      candidate_id: string;
      evidence_refs?: Array<string>;
      index: number;
      report_id: string;
      [key: string]: unknown;
    };
    DataIntegrity: {
      blocked_sections?: Array<string>;
      failed_ingestions?: Array<{ [key: string]: unknown }>;
      reason_codes?: Array<string>;
      source_gates?: { [key: string]: components["schemas"]["SourceGateView"] };
      status: string;
      [key: string]: unknown;
    };
    DataQualityResponse: {
      report_id: string;
      rows: Array<components["schemas"]["DataQualityRow"]>;
      [key: string]: unknown;
    };
    DataQualityRow: {
      allowed: boolean;
      gate_key: string;
      observations?: Array<components["schemas"]["SourceObservation"]>;
      reason?: string | null;
      status: components["schemas"]["SourceGateStatus"];
      [key: string]: unknown;
    };
    DecisionAccountSnapshot: {
      account_constraints: { [key: string]: unknown };
      position_actions: Array<{ [key: string]: unknown }>;
      report_id: string;
      t1_plan: { [key: string]: unknown };
      [key: string]: unknown;
    };
    DecisionDataQualityResponse: {
      observations?: Array<components["schemas"]["DecisionQualityObservation"]>;
      reason_codes?: Array<string>;
      report_id: string;
      rows?: Array<components["schemas"]["DecisionDataQualityRow"]>;
      status: string;
      [key: string]: unknown;
    };
    DecisionDataQualityRow: {
      allowed: boolean;
      data_date?: string | null;
      error_count?: number;
      evidence_count?: number;
      gate_key: string;
      last_success_at?: string | null;
      reason?: string | null;
      reason_codes?: Array<string>;
      source_identity?: Array<string>;
      status: string;
      [key: string]: unknown;
    };
    DecisionDetail: {
      account_constraints: { [key: string]: unknown };
      behavioral_reminders?: Array<{ [key: string]: unknown }>;
      canonical_objects: Array<{ [key: string]: unknown }>;
      conflict_resolutions?: Array<{ [key: string]: unknown }>;
      content_sha256?: string;
      data_integrity: { [key: string]: unknown };
      evidence_refs: Array<string>;
      execution_plan: { [key: string]: unknown };
      execution_plans?: Array<{ [key: string]: unknown }>;
      generated_at?: string | null;
      input_manifest_hash: string;
      lifecycle_scope?: { [key: string]: unknown };
      market_state: { [key: string]: unknown };
      offline: boolean;
      pipeline_stage?: string | null;
      position_actions: Array<{ [key: string]: unknown }>;
      report_id: string;
      research_only: boolean;
      review_hooks: { [key: string]: unknown } | Array<unknown>;
      schema_version: number;
      sector_state: { [key: string]: unknown };
      session?: string | null;
      source_dates: { [key: string]: unknown };
      status: components["schemas"]["DecisionStatus"];
      strategy_candidates: Array<{ [key: string]: unknown }>;
      t1_plan: { [key: string]: unknown };
      trade_date?: string | null;
      transition_history: Array<{ [key: string]: unknown }>;
      [key: string]: unknown;
    };
    DecisionEvidence: {
      data_integrity: { [key: string]: unknown };
      evidence_refs: Array<string>;
      report_id: string;
      source_dates: { [key: string]: unknown };
      [key: string]: unknown;
    };
    DecisionListResponse: {
      items?: Array<components["schemas"]["DecisionSummary"]>;
      next_cursor?: string | null;
      [key: string]: unknown;
    };
    DecisionQualityObservation: {
      adjustment?: string | null;
      checked_at?: string | null;
      data_date?: string | null;
      data_kind?: string | null;
      fact_key?: string | null;
      reason_codes?: Array<string>;
      source: string;
      thscode?: string | null;
      [key: string]: unknown;
    };
    DecisionReviewHooks: {
      report_id: string;
      review_hooks: { [key: string]: unknown } | Array<unknown>;
      transition_history: Array<{ [key: string]: unknown }>;
      [key: string]: unknown;
    };
    DecisionStatus: "ready" | "partial" | "blocked";
    DecisionSummary: {
      content_sha256?: string;
      generated_at?: string | null;
      input_manifest_hash: string;
      offline: boolean;
      report_id: string;
      research_only: boolean;
      schema_version: number;
      session?: string | null;
      status: components["schemas"]["DecisionStatus"];
      trade_date?: string | null;
      [key: string]: unknown;
    };
    DecisionTimeSeriesResponse: {
      actions?: Array<components["schemas"]["TimeSeriesAction"]>;
      gaps?: Array<components["schemas"]["TimeSeriesGap"]>;
      points?: Array<components["schemas"]["TimeSeriesPoint"]>;
      report_id: string;
      source_status: string;
      thscode: string;
      trade_date?: string | null;
      [key: string]: unknown;
    };
    FinalAction: {
      action_type: string;
      classification?: string | null;
      code?: string | null;
      evidence_refs?: Array<string>;
      executable: boolean;
      rank: number;
      reason_codes?: Array<string>;
      summary?: string | null;
      [key: string]: unknown;
    };
    HTTPValidationError: {
      detail?: Array<components["schemas"]["ValidationError"]>;
    };
    HealthResponse: {
      database_readable: boolean;
      local_mode?: boolean;
      read_only?: boolean;
      reports_readable: boolean;
      status: string;
      [key: string]: unknown;
    };
    MetaResponse: {
      api_version: string;
      local_mode?: boolean;
      read_only?: boolean;
      supported_report_schemas: Array<number>;
      supported_review_schemas: Array<number>;
      [key: string]: unknown;
    };
    MinuteBar: {
      close?: number | null;
      high?: number | null;
      low?: number | null;
      open?: number | null;
      source?: string | null;
      timestamp?: string | null;
      turnover?: number | null;
      volume?: number | null;
      [key: string]: unknown;
    };
    MinuteBarListResponse: {
      bars?: Array<components["schemas"]["MinuteBar"]>;
      count: number;
      thscode: string;
      trade_date: string;
      [key: string]: unknown;
    };
    OpportunityPool: {
      actionable_count?: number;
      blocked_count?: number;
      candidate_count?: number;
      candidates?: Array<{ [key: string]: unknown }>;
      [key: string]: unknown;
    };
    ReportDetail: {
      data_integrity: components["schemas"]["DataIntegrity"];
      decision_status: components["schemas"]["DecisionStatus"];
      final_actions?: Array<components["schemas"]["FinalAction"]>;
      fixed_watchlist?: Array<{ [key: string]: unknown }>;
      generated_at: string;
      input_digest: string;
      inputs?: { [key: string]: unknown };
      market_state?: { [key: string]: unknown };
      offline: boolean;
      opportunity_pool: components["schemas"]["OpportunityPool"];
      report_id: string;
      report_type: string;
      research_only: boolean;
      review?: { [key: string]: unknown } | null;
      schema_version: number;
      sector_rotation?: { [key: string]: unknown };
      session: string;
      trade_date: string;
      warnings?: Array<unknown>;
      [key: string]: unknown;
    };
    ReportListResponse: {
      items: Array<components["schemas"]["ReportSummary"]>;
      next_cursor?: string | null;
      [key: string]: unknown;
    };
    ReportSummary: {
      decision_status: components["schemas"]["DecisionStatus"];
      generated_at: string;
      input_digest: string;
      report_id: string;
      schema_version: number;
      session: string;
      trade_date: string;
      [key: string]: unknown;
    };
    ReviewDetail: {
      ambiguous_count: number;
      blocked_count: number;
      confirmed_count: number;
      evaluation_horizon_trading_days: number;
      false_positive_count: number;
      generated_at: string;
      missed_count: number;
      pending_count: number;
      report_id: string;
      report_type: string;
      review_date: string;
      review_id: string;
      reviewed_signals?: Array<components["schemas"]["ReviewSignal"]>;
      signal_trade_date: string;
      summary: components["schemas"]["ReviewSummaryCounts"];
      window_end: string;
      window_start: string;
      [key: string]: unknown;
    };
    ReviewListResponse: {
      items: Array<components["schemas"]["ReviewSummary"]>;
      [key: string]: unknown;
    };
    ReviewResult:
      | "confirmed"
      | "missed"
      | "not_missed"
      | "false_positive"
      | "pending"
      | "ambiguous"
      | "review_blocked";
    ReviewSignal: {
      code: string;
      evidence_refs?: Array<string>;
      name?: string | null;
      review_reason_codes?: Array<string>;
      review_result: components["schemas"]["ReviewResult"];
      signal_classification?: string | null;
      signal_reason_codes?: Array<string>;
      [key: string]: unknown;
    };
    ReviewSummary: {
      ambiguous_count: number;
      blocked_count: number;
      confirmed_count: number;
      evaluation_horizon_trading_days: number;
      false_positive_count: number;
      missed_count: number;
      pending_count: number;
      report_id: string;
      review_date: string;
      review_id: string;
      [key: string]: unknown;
    };
    ReviewSummaryCounts: {
      ambiguous_count: number;
      blocked_count: number;
      confirmed_count: number;
      execution_error_count?: number;
      false_positive_count: number;
      missed_count: number;
      not_missed_count?: number;
      pending_count: number;
      total_count?: number;
      [key: string]: unknown;
    };
    SourceGateStatus:
      | "available"
      | "unavailable"
      | "stale"
      | "conflict"
      | "single_source";
    SourceGateView: {
      allowed: boolean;
      observations?: Array<components["schemas"]["SourceObservation"]>;
      reason?: string | null;
      status: components["schemas"]["SourceGateStatus"];
      [key: string]: unknown;
    };
    SourceObservation: {
      adjustment?: string | null;
      checked_at?: string | null;
      data_date?: string | null;
      error?: string | null;
      last_success_at?: string | null;
      provider?: string | null;
      source: string;
      status: string;
      [key: string]: unknown;
    };
    TimeSeriesAction: {
      action_type: string;
      label: string;
      time?: string | null;
      [key: string]: unknown;
    };
    TimeSeriesGap: {
      gap_type: string;
      pct?: number | null;
      time: string;
      [key: string]: unknown;
    };
    TimeSeriesPoint: {
      close?: number | null;
      high?: number | null;
      low?: number | null;
      ma20?: number | null;
      ma5?: number | null;
      open?: number | null;
      price?: number | null;
      time: string;
      turnover?: number | null;
      volume?: number | null;
      vwap?: number | null;
      [key: string]: unknown;
    };
    ValidationError: {
      ctx?: Record<string, never>;
      input?: unknown;
      loc: Array<string | number>;
      msg: string;
      type: string;
    };
  };
}

export interface paths {
  "/api/v1/decisions": { get: unknown };
  "/api/v1/decisions/latest": { get: unknown };
  "/api/v1/decisions/{report_id}": { get: unknown };
  "/api/v1/decisions/{report_id}/account": { get: unknown };
  "/api/v1/decisions/{report_id}/candidates/{candidate_id}": { get: unknown };
  "/api/v1/decisions/{report_id}/data-quality": { get: unknown };
  "/api/v1/decisions/{report_id}/evidence": { get: unknown };
  "/api/v1/decisions/{report_id}/review": { get: unknown };
  "/api/v1/decisions/{report_id}/timeseries/{thscode}": { get: unknown };
  "/api/v1/health": { get: unknown };
  "/api/v1/market/minute-bars/{thscode}": { get: unknown };
  "/api/v1/meta": { get: unknown };
  "/api/v1/reports": { get: unknown };
  "/api/v1/reports/latest": { get: unknown };
  "/api/v1/reports/{report_id}": { get: unknown };
  "/api/v1/reports/{report_id}/data-quality": { get: unknown };
  "/api/v1/reports/{report_id}/reviews": { get: unknown };
  "/api/v1/reviews/{review_id}": { get: unknown };
  "/api/v2/decisions": { get: unknown };
  "/api/v2/decisions/latest": { get: unknown };
  "/api/v2/decisions/{report_id}": { get: unknown };
  "/api/v2/decisions/{report_id}/account": { get: unknown };
  "/api/v2/decisions/{report_id}/candidates/{candidate_id}": { get: unknown };
  "/api/v2/decisions/{report_id}/data-quality": { get: unknown };
  "/api/v2/decisions/{report_id}/evidence": { get: unknown };
  "/api/v2/decisions/{report_id}/review": { get: unknown };
  "/api/v2/decisions/{report_id}/timeseries/{thscode}": { get: unknown };
}
