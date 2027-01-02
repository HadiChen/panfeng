/** Generated from openapi.json by scripts/generate-api-types.mjs. */

export interface components {
  schemas: {
    AccountSummaryResponse: {
      accounts: Array<components["schemas"]["AccountSummaryRow"]>;
      row_count: number;
    };
    AccountSummaryRow: {
      account_id: string;
      cash_available: number | null;
      cash_reserved: number | null;
      peak_equity?: number | null;
      reconciliation_status: string | null;
      risk_budget: number | null;
      snapshot_at: string | null;
      starting_cash: number | null;
      total_equity: number | null;
      total_risk_budget?: number | null;
      used_risk_budget: number | null;
      version: number | null;
    };
    AnomaliesResponse: {
      artifact: { [key: string]: unknown };
      date: string;
    };
    AttributionResponse: {
      artifact_dir: string;
      kind: string;
      record_count?: number;
      records?: Array<{ [key: string]: unknown }> | null;
      records_key?: string | null;
      source: string;
      summary?: { [key: string]: unknown };
      [key: string]: unknown;
    };
    BarRow: {
      adjust: string | null;
      close: number | null;
      high: number | null;
      low: number | null;
      open: number | null;
      source: string | null;
      trade_date: string;
      turnover: number | null;
      volume: number | null;
    };
    BarsResponse: {
      bars: Array<components["schemas"]["BarRow"]>;
      row_count: number;
      table: string;
      thscode: string;
      truncated: boolean;
    };
    BaselineSummary: {
      avg_extra_loss_vs_fixed2_bps?: number | null;
      execution_failures?: number | null;
      exit_signals?: number | null;
      horizon_exits?: number | null;
      key: string;
      net_pnl?: number | null;
      positions?: number | null;
      sold_too_early_count?: number | null;
      sold_too_early_fraction?: number | null;
      wrong_exit_count?: number | null;
      wrong_exit_fraction?: number | null;
      [key: string]: unknown;
    };
    Blocker: {
      affected: number;
      current: string;
      derived?: boolean;
      layer: string;
      required: string;
      rule: string;
      scope?: string;
      [key: string]: unknown;
    };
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
      blockers?: Array<components["schemas"]["Blocker"]>;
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
      verdict?: components["schemas"]["Verdict"] | null;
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
    DecisionMarketContextResponse: {
      benchmarks?: Array<components["schemas"]["MarketBenchmarkContext"]>;
      report_id: string;
      trade_date: string | null;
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
    DecisionSummaryResponse: {
      candidates?: Array<components["schemas"]["SummaryCandidate"]>;
      gates?: Array<{ [key: string]: unknown }>;
      market?: { [key: string]: unknown };
      positions?: Array<{ [key: string]: unknown }>;
      report_id: string;
      sectors?: Array<{ [key: string]: unknown }>;
      verdict?: components["schemas"]["Verdict"] | null;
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
    EventAuctionProgress: {
      accumulated_days: number;
      coverage_ratio?: number | null;
      first_date?: string | null;
      history_backfill_days?: number | null;
      last_date?: string | null;
      latest_day_rows?: number | null;
      null_rates?: { [key: string]: number | null };
      remaining_days?: number | null;
      required_days?: number | null;
      time_gate_passed?: boolean | null;
      total_rows?: number | null;
      universe_size?: number | null;
      [key: string]: unknown;
    };
    EventCapability: {
      command?: string | null;
      id: string;
      paging?: string | null;
      window?: string | null;
      [key: string]: unknown;
    };
    EventGateStatusArtifact: {
      as_of_date: string;
      auction_progress?: components["schemas"]["EventAuctionProgress"] | null;
      execution_binding?: string | null;
      generated_at?: string | null;
      limit_up_observation?:
        | components["schemas"]["EventLimitUpObservation"]
        | null;
      offline?: boolean | null;
      research_only?: boolean | null;
      schema_version?: number | string | null;
      task0?: components["schemas"]["EventTask0Decision"] | null;
      [key: string]: unknown;
    };
    EventGatesResponse: {
      capabilities?: Array<components["schemas"]["EventCapability"]>;
      capability_count?: number;
      gate_status?: components["schemas"]["EventGateStatusArtifact"] | null;
      note?: string | null;
      source: string;
      task_gate_status: components["schemas"]["EventTaskGateStatus"];
      [key: string]: unknown;
    };
    EventLimitUpObservation: {
      consecutive_board_distribution?: { [key: string]: number };
      limit_up_count: number;
      limit_up_time_null_rate?: number | null;
      seal_money_null_rate?: number | null;
      trade_date: string;
      [key: string]: unknown;
    };
    EventTask0Decision: {
      decided_on?: string | null;
      decision?: string | null;
      note?: string | null;
      [key: string]: unknown;
    };
    EventTaskGate: {
      label?: string | null;
      required_data?: Array<string>;
      status?: string;
      task: string;
      [key: string]: unknown;
    };
    EventTaskGateStatus: {
      missing_artifact_note?: string;
      status?: string;
      tasks?: Array<components["schemas"]["EventTaskGate"]>;
      [key: string]: unknown;
    };
    FactorRankingResponse: {
      as_of_date?: string | null;
      blocked_reason?: string | null;
      factor_names?: Array<string>;
      family?: string | null;
      fundamentals_asof_note?: string | null;
      fundamentals_source?: string | null;
      rejected_counts?: { [key: string]: unknown };
      returned_rows?: number;
      rows?: Array<components["schemas"]["FactorRankingRow"]>;
      schema_version?: number | string | null;
      sort_by?: string | null;
      sort_direction?: string;
      status?: string | null;
      total_rows?: number;
      truncated?: boolean;
      [key: string]: unknown;
    };
    FactorRankingRow: {
      evidence_status?: string | null;
      factor_percentiles?: { [key: string]: number | null };
      factor_values?: { [key: string]: number | null };
      thscode: string;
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
    IndicatorResponse: {
      row_count: number;
      snapshot: { [key: string]: unknown } | null;
      thscode: string;
    };
    LimitPoolRow: {
      continue_day_cnt: number | null;
      last_price: number | null;
      limit_time: string | null;
      name: string | null;
      seal_money: number | null;
      thscode: string;
    };
    LimitPoolsResponse: {
      counts?: { [key: string]: number };
      limit_down: Array<components["schemas"]["LimitPoolRow"]>;
      limit_up: Array<components["schemas"]["LimitPoolRow"]>;
      null_code_rows_skipped: number;
      trade_date: string;
    };
    LotRow: {
      account_id: string | null;
      available_on: string | null;
      cost_basis: number | null;
      holding_horizon: string | null;
      lot_id: string;
      opened_at: string | null;
      opened_quantity: number | null;
      remaining_quantity: number | null;
      role: string | null;
      sellability: string | null;
      status: string | null;
      strategy_id: string | null;
      symbol: string;
      transaction_id: string | null;
    };
    LotsResponse: {
      lots: Array<components["schemas"]["LotRow"]>;
      row_count: number;
      truncated: boolean;
    };
    MarketBenchmarkContext: {
      bar_count: number;
      close: number | null;
      ma20: number | null;
      ma60: number | null;
      status: string;
      thscode: string;
      trade_date: string | null;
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
    MfeMaeGroup: {
      classification: string;
      gap_mean: number | null;
      gap_median: number | null;
      gap_samples: number;
      incomplete_window_count: number;
      mae_mean: number | null;
      mae_median: number | null;
      mae_samples: number;
      mfe_mean: number | null;
      mfe_median: number | null;
      mfe_samples: number;
      outcome_samples: number;
      signal_count: number;
      win_count: number;
      win_rate_pct: number | null;
    };
    MfeMaeResponse: {
      artifact_count: number;
      groups: Array<components["schemas"]["MfeMaeGroup"]>;
      review_result_dist: { [key: string]: number };
      signal_count: number;
      skipped_counts: { [key: string]: number };
      window: components["schemas"]["MfeMaeWindow"];
    };
    MfeMaeWindow: {
      from?: string | null;
      to?: string | null;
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
    MlDiscrimination: {
      auc_mean?: number | null;
      auc_min?: number | null;
      aucs?: Array<number>;
      failed_checks?: Array<string>;
      lift_mean?: number | null;
      lift_min?: number | null;
      passed?: boolean | null;
      permutation_verdict?: string | null;
      top_quantile_lift?: Array<number>;
      verdict?: string | null;
      [key: string]: unknown;
    };
    MlFold: {
      embargo_days?: number | null;
      fold?: number | null;
      n_test?: number | null;
      n_test_positives?: number | null;
      n_train?: number | null;
      n_train_positives?: number | null;
      purge_days?: number | null;
      test_end?: string | null;
      test_start?: string | null;
      train_end?: string | null;
      train_start?: string | null;
      [key: string]: unknown;
    };
    MlObservationResponse: {
      available?: boolean;
      blocked_rows?: number;
      candidate_rows?: number;
      executable_rows?: number;
      first_trade_date?: string | null;
      last_trade_date?: string | null;
      mode?: string;
      model_version?: string | null;
      participates_in_decisions?: boolean;
      pending_outcome_rows?: number;
      regimes?: number;
      scored_rows?: number;
      thresholds: components["schemas"]["MlObservationThresholds"];
      thresholds_met?: boolean;
      trade_days?: number;
      unscored_rows?: number;
      [key: string]: unknown;
    };
    MlObservationThresholds: {
      candidate_rows: number;
      regimes: number;
      trade_days: number;
      [key: string]: unknown;
    };
    MlReadinessResponse: {
      as_of_date?: string | null;
      constraint_boundaries?: { [key: string]: unknown };
      discrimination?: components["schemas"]["MlDiscrimination"] | null;
      failed_gates?: Array<string>;
      feature_mode?: string | null;
      features?: Array<string>;
      folds?: Array<components["schemas"]["MlFold"]>;
      future_leakage?: { [key: string]: unknown };
      generated_at?: string | null;
      label_definition?: { [key: string]: unknown };
      model_status?: string | null;
      offline?: boolean | null;
      overfit?: { [key: string]: unknown };
      ready?: boolean | null;
      research_only?: boolean | null;
      run_id?: string | null;
      schema_version?: number | string | null;
      [key: string]: unknown;
    };
    OperationMetricRow: {
      detail?: unknown;
      metric_key: string;
      metric_value: number | null;
      run_id: string | null;
      session: string | null;
      trade_date: string;
    };
    OperationMetricsResponse: {
      metrics: Array<components["schemas"]["OperationMetricRow"]>;
      row_count: number;
      trade_date: string;
    };
    OpportunityPool: {
      actionable_count?: number;
      blocked_count?: number;
      candidate_count?: number;
      candidates?: Array<{ [key: string]: unknown }>;
      [key: string]: unknown;
    };
    PaperRoundResponse: {
      artifact: { [key: string]: unknown };
      available_dates: Array<string>;
      date: string;
    };
    PnlCalendarDay: {
      artifact?: string | null;
      daily_realized_pnl?: number | null;
      daily_unrealized_pnl?: number | null;
      date: string;
      equity?: number | null;
      fees?: number | null;
      fill_items?: Array<components["schemas"]["PnlCalendarFill"]>;
      fills?: number;
      gap?: boolean;
      has_snapshot?: boolean;
      markdown_artifact?: string | null;
      pnl?: number | null;
      realized_pnl?: number | null;
      trading_day?: boolean | null;
      violations?: Array<unknown>;
    };
    PnlCalendarFill: {
      executed_at?: string | null;
      fee?: number | null;
      fill_basis?: string | null;
      price?: number | null;
      quantity: number;
      side: string;
      symbol: string;
    };
    PnlCalendarResponse: {
      account_id?: string | null;
      calendar_available?: boolean;
      days?: Array<components["schemas"]["PnlCalendarDay"]>;
      gap_days?: number;
      max_drawdown?: number | null;
      month: string;
      month_total?: number | null;
      non_trading_days?: Array<string>;
    };
    PoolCurrentResponse: {
      config_inconsistent?: boolean;
      entries?: Array<components["schemas"]["PoolEntry"]>;
      groups?: { [key: string]: Array<string> };
      sector_by_symbol?: { [key: string]: string };
      unlabelled_symbols?: Array<string>;
      version?: number | null;
    };
    PoolDiffResponse: {
      applied?: boolean;
      applied_version?: number | null;
      apply_command?: string | null;
      as_of?: string | null;
      entries_held_locked?: Array<{ [key: string]: unknown }>;
      entries_in?: Array<{ [key: string]: unknown }>;
      entries_kept?: Array<{ [key: string]: unknown }>;
      entries_out?: Array<{ [key: string]: unknown }>;
      new_industry_unlabelled?: Array<string>;
      reason?: string | null;
      rules?: { [key: string]: unknown };
      source?: string | null;
      status: string;
    };
    PoolEntry: {
      added_on?: string | null;
      group: string;
      reason?: string | null;
      rule_snapshot?: string | null;
      sector?: string | null;
      symbol: string;
    };
    PoolVersion: {
      as_of?: string | null;
      entries_held_locked?: Array<string>;
      entries_in?: Array<string>;
      entries_out?: Array<string>;
      rule_snapshot?: string | null;
      version: number;
    };
    PoolVersionsResponse: {
      versions?: Array<components["schemas"]["PoolVersion"]>;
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
    ReportRunRow: {
      decision_status: string;
      generated_at: string;
      report_id: string;
      schema_version: number;
      session: string;
      trade_date: string;
    };
    ReportRunsResponse: {
      row_count: number;
      runs: Array<components["schemas"]["ReportRunRow"]>;
      truncated: boolean;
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
    RotationRankingResponse: {
      as_of_date?: string | null;
      blocked_reason?: string | null;
      composite_note?: string | null;
      composite_score?: number | null;
      coverage?: { [key: string]: unknown };
      family?: string | null;
      offline?: boolean | null;
      replay?: components["schemas"]["RotationReplaySummary"] | null;
      research_only?: boolean | null;
      returned_rows?: number;
      rows?: Array<components["schemas"]["RotationRankingRow"]>;
      run_id?: string | null;
      schema_version?: number | string | null;
      scope_note?: string | null;
      status?: string | null;
      tier_counts?: { [key: string]: number };
      total_rows?: number;
      truncated?: boolean;
      [key: string]: unknown;
    };
    RotationRankingRow: {
      dimension_percentiles?: { [key: string]: number | null };
      dimension_values?: { [key: string]: number | null };
      evidence_status?: string | null;
      name?: string | null;
      rank?: number | null;
      reason_codes?: Array<string>;
      thscode: string;
      tier?: string | null;
      [key: string]: unknown;
    };
    RotationReplaySummary: {
      equity_curve?: Array<Array<unknown>>;
      equity_curve_sampled?: boolean;
      equity_curve_total_points?: number;
      max_drawdown?: number | null;
      rebalance_count?: number | null;
      scope_note?: string | null;
      skipped_count?: number | null;
      total_return?: number | null;
      trade_count?: number | null;
      turnover?: number | null;
      [key: string]: unknown;
    };
    SectorRow: {
      last_price: number | null;
      name: string | null;
      price_change_ratio_pct: number | null;
      source: string | null;
      thscode: string;
    };
    SectorsResponse: {
      row_count: number;
      rows: Array<components["schemas"]["SectorRow"]>;
      trade_date: string;
    };
    SentimentResponse: {
      algorithm?: string | null;
      algorithm_version?: string | null;
      break_rate_pct: number | null;
      errors?: unknown;
      ladder_ge_2: number | null;
      ladder_ge_3: number | null;
      limit_break_count: number | null;
      limit_down_count: number | null;
      limit_up_count: number | null;
      max_ladder_days: number | null;
      pools?: unknown;
      seal_money_total: number | null;
      status: string | null;
      trade_date: string;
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
    SourceStatusHistoryRow: {
      by_status: Array<{ [key: string]: unknown }>;
      date: string;
    };
    SourceStatusResponse: {
      current: Array<components["schemas"]["SourceStatusRow"]>;
      current_row_count: number;
      history_daily: Array<components["schemas"]["SourceStatusHistoryRow"]>;
      window_days: number;
    };
    SourceStatusRow: {
      checked_at: string | null;
      data_date: string | null;
      data_kind: string | null;
      error_message: string | null;
      last_success_at: string | null;
      source: string | null;
      status: string | null;
      thscode: string | null;
    };
    StopAdjustmentRow: {
      account_id: string;
      adjusted_at: string | null;
      adjustment_id: string;
      field: string;
      new_value: number | null;
      position_role: string;
      previous_value: number | null;
      reason: string;
      stop_policy_id: string;
      symbol: string;
    };
    StopAdjustmentsResponse: {
      adjustments: Array<components["schemas"]["StopAdjustmentRow"]>;
      row_count: number;
      truncated: boolean;
    };
    StopBaselinePosition: {
      baseline: string;
      entry_date?: string | null;
      entry_price?: number | null;
      entry_regime?: string | null;
      exit_date?: string | null;
      exit_price?: number | null;
      exit_reason?: string | null;
      group?: string | null;
      net_pnl?: number | null;
      post_exit_min_low_10d?: number | null;
      segment?: string | null;
      size?: number | null;
      sold_too_early?: boolean | null;
      symbol?: string | null;
      wrong_exit?: boolean | null;
      [key: string]: unknown;
    };
    StopBaselineReplayResponse: {
      baseline_keys?: Array<string>;
      baselines?: Array<components["schemas"]["BaselineSummary"]>;
      date_range?: Array<string>;
      entries_replayed?: number | null;
      experiment_id?: string | null;
      market_regime?: string | null;
      positions?: Array<components["schemas"]["StopBaselinePosition"]> | null;
      symbols?: Array<string>;
      [key: string]: unknown;
    };
    SummaryCandidate: {
      blockers?: Array<string>;
      classification?: string | null;
      code: string;
      executable?: boolean | null;
      invalidation?: number | null;
      name?: string | null;
      price?: number | null;
      setup?: string | null;
      structure?: string | null;
      trigger?: number | null;
      [key: string]: unknown;
    };
    SymbolDirectoryResponse: {
      count: number;
      items: Array<components["schemas"]["SymbolNameRow"]>;
    };
    SymbolNameRow: {
      name: string;
      thscode: string;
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
    TodayRun: {
      artifact?: string | null;
      fills?: number | null;
      final_actions?: number | null;
      kind: string;
      run_id: string;
      status: string;
    };
    TodayRunsResponse: {
      date: string;
      runs?: Array<components["schemas"]["TodayRun"]>;
    };
    TransactionRow: {
      account_id: string | null;
      executed_at: string | null;
      fee: number | null;
      holding_horizon: string | null;
      price: number | null;
      quantity: number | null;
      reconciliation_source: string | null;
      role: string | null;
      side: string;
      source_action_id: string | null;
      strategy_id: string | null;
      symbol: string;
      transaction_id: string;
    };
    TransactionsResponse: {
      row_count: number;
      transactions: Array<components["schemas"]["TransactionRow"]>;
      truncated: boolean;
    };
    ValidationError: {
      ctx?: Record<string, never>;
      input?: unknown;
      loc: Array<string | number>;
      msg: string;
      type: string;
    };
    Verdict: {
      counts: components["schemas"]["VerdictCounts"];
      headline: string;
      primary_blocker?: string | null;
      [key: string]: unknown;
    };
    VerdictCounts: {
      confirmed_entry?: number;
      rejected?: number;
      watch_only?: number;
      [key: string]: unknown;
    };
    WalkForwardResponse: {
      aggregate?: { [key: string]: unknown };
      benchmark_symbol?: string | null;
      groups_by_symbol?: { [key: string]: string };
      mode?: string | null;
      research_only?: boolean | null;
      schema_version?: number | string | null;
      segments?: Array<components["schemas"]["WalkForwardSegment"]>;
      selection?: { [key: string]: unknown };
      strategy?: string | null;
      strategy_version?: string | null;
      tradable_symbols?: Array<string>;
      [key: string]: unknown;
    };
    WalkForwardSegment: {
      data_limitations?: Array<string>;
      end?: string | null;
      label?: string | null;
      max_drawdown_pct?: number | null;
      net_pnl?: number | null;
      profit_factor?: number | null;
      start?: string | null;
      strategy_params?: { [key: string]: unknown };
      total_return_pct?: number | null;
      trade_count?: number | null;
      win_rate_pct?: number | null;
      [key: string]: unknown;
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
  "/api/v2/account/lots": { get: unknown };
  "/api/v2/account/paper-round": { get: unknown };
  "/api/v2/account/pnl-calendar": { get: unknown };
  "/api/v2/account/stop-adjustments": { get: unknown };
  "/api/v2/account/summary": { get: unknown };
  "/api/v2/account/transactions": { get: unknown };
  "/api/v2/decisions": { get: unknown };
  "/api/v2/decisions/latest": { get: unknown };
  "/api/v2/decisions/{report_id}": { get: unknown };
  "/api/v2/decisions/{report_id}/account": { get: unknown };
  "/api/v2/decisions/{report_id}/candidates/{candidate_id}": { get: unknown };
  "/api/v2/decisions/{report_id}/data-quality": { get: unknown };
  "/api/v2/decisions/{report_id}/evidence": { get: unknown };
  "/api/v2/decisions/{report_id}/market-context": { get: unknown };
  "/api/v2/decisions/{report_id}/review": { get: unknown };
  "/api/v2/decisions/{report_id}/summary": { get: unknown };
  "/api/v2/decisions/{report_id}/timeseries/{thscode}": { get: unknown };
  "/api/v2/indicators/{thscode}": { get: unknown };
  "/api/v2/market/daily-bars/{thscode}": { get: unknown };
  "/api/v2/market/fund-bars/{thscode}": { get: unknown };
  "/api/v2/market/index-bars/{thscode}": { get: unknown };
  "/api/v2/market/limit-pools": { get: unknown };
  "/api/v2/market/sentiment": { get: unknown };
  "/api/v2/market/symbols": { get: unknown };
  "/api/v2/ops/metrics": { get: unknown };
  "/api/v2/ops/runs": { get: unknown };
  "/api/v2/ops/source-status": { get: unknown };
  "/api/v2/ops/today-runs": { get: unknown };
  "/api/v2/pool/current": { get: unknown };
  "/api/v2/pool/diff": { get: unknown };
  "/api/v2/pool/versions": { get: unknown };
  "/api/v2/research/attribution/{kind}": { get: unknown };
  "/api/v2/research/event-gates": { get: unknown };
  "/api/v2/research/factor-ranking": { get: unknown };
  "/api/v2/research/ml-observation": { get: unknown };
  "/api/v2/research/ml-readiness": { get: unknown };
  "/api/v2/research/rotation-ranking": { get: unknown };
  "/api/v2/research/stop-baseline-replay": { get: unknown };
  "/api/v2/research/walk-forward": { get: unknown };
  "/api/v2/reviews/anomalies": { get: unknown };
  "/api/v2/reviews/mfe-mae": { get: unknown };
  "/api/v2/sectors": { get: unknown };
}
