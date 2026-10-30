import type { ApiErrorBody } from "../api/client";
import type {
  CandidateDetail,
  DataQualityResponse,
  DecisionAccountSnapshot,
  DecisionDataQualityResponse,
  DecisionDetail,
  DecisionEvidence,
  DecisionListResponse,
  DecisionReviewHooks,
  DecisionTimeSeriesResponse,
  HealthResponse,
  MetaResponse,
  ReportDetail,
  ReportListResponse,
  ReviewDetail,
  ReviewListResponse,
} from "../api/models";

export const readyReport: ReportDetail = {
  report_id: "2026-08-31-close-20260831T070000000000Z",
  trade_date: "2026-08-31",
  session: "close",
  generated_at: "2026-08-31T15:05:00+08:00",
  decision_status: "ready",
  schema_version: 1,
  input_digest: "sha256:ready",
  report_type: "daily_decision_report",
  research_only: true,
  offline: true,
  data_integrity: {
    status: "ready",
    source_gates: {
      "market:000001.SH:daily": {
        status: "available",
        allowed: true,
        reason: null,
        observations: [
          {
            source: "tencent",
            status: "available",
            data_date: "2026-08-31",
          },
        ],
      },
      "market:600460.SH:daily": {
        status: "single_source",
        allowed: false,
        reason: "dual-source confirmation is incomplete",
      },
    },
  },
  market_state: { regime: "risk_on" },
  opportunity_pool: {
    candidate_count: 2,
    actionable_count: 1,
    blocked_count: 1,
    candidates: [
      {
        code: "600460.SH",
        classification: "today_actionable",
        executable: true,
      },
      {
        code: "000001.SH",
        classification: "watch_only",
        executable: false,
      },
    ],
  },
  final_actions: [
    {
      rank: 1,
      action_type: "actionable",
      code: "600460.SH",
      classification: "today_actionable",
      executable: true,
      reason_codes: ["dual_source_confirmed"],
      summary: "right-side setup",
      evidence_refs: ["#/opportunity_pool/candidates/0"],
    },
    {
      rank: 2,
      action_type: "watch",
      code: "000001.SH",
      classification: "watch_only",
      executable: false,
      reason_codes: ["review_pending_window"],
      summary: "watch only",
      evidence_refs: ["#/opportunity_pool/candidates/1"],
    },
  ],
};

export const blockedReport: ReportDetail = {
  ...readyReport,
  report_id: "2026-08-30-preopen-20260830T003000000000Z",
  trade_date: "2026-08-30",
  session: "preopen",
  generated_at: "2026-08-30T08:30:00+08:00",
  decision_status: "blocked",
  input_digest: "sha256:blocked",
  data_integrity: {
    status: "blocked",
    reason_codes: ["source_conflict"],
    blocked_sections: ["final_actions"],
    source_gates: {
      "market:000001.SH:daily": {
        status: "conflict",
        allowed: false,
        reason: "providers disagree",
      },
      "market:600460.SH:daily": {
        status: "unavailable",
        allowed: false,
        reason: "source unavailable",
      },
    },
  },
  opportunity_pool: {
    candidate_count: 0,
    actionable_count: 0,
    blocked_count: 0,
    candidates: [],
  },
  final_actions: [],
};

export const reportListResponse: ReportListResponse = {
  items: [readyReport, blockedReport],
  next_cursor: "cursor:page-2",
};

export const cursorReportListResponse: ReportListResponse = {
  items: [blockedReport],
  next_cursor: null,
};

export const reviewDetail: ReviewDetail = {
  review_id:
    "2026-08-31-close-20260831T070000000000Z-review-2026-09-03-h3-20260903T073000000000Z",
  report_id: readyReport.report_id,
  review_date: "2026-09-03",
  evaluation_horizon_trading_days: 3,
  confirmed_count: 0,
  missed_count: 0,
  false_positive_count: 0,
  pending_count: 1,
  ambiguous_count: 0,
  blocked_count: 1,
  report_type: "signal_review",
  signal_trade_date: "2026-08-31",
  generated_at: "2026-09-03T15:30:00+08:00",
  window_start: "2026-08-31",
  window_end: "2026-09-03",
  summary: {
    confirmed_count: 0,
    missed_count: 0,
    false_positive_count: 0,
    pending_count: 1,
    ambiguous_count: 0,
    blocked_count: 1,
    not_missed_count: 1,
    total_count: 3,
  },
  reviewed_signals: [
    {
      code: "600460.SH",
      name: "Test A",
      signal_classification: "today_actionable",
      review_result: "pending",
      review_reason_codes: ["review_pending_window"],
    },
    {
      code: "000001.SH",
      name: "Test B",
      signal_classification: "watch_only",
      review_result: "not_missed",
      review_reason_codes: ["review_non_actionable_by_design"],
    },
    {
      code: "002185.SZ",
      name: "Test C",
      signal_classification: "today_actionable",
      review_result: "review_blocked",
      review_reason_codes: ["review_source_blocked"],
    },
  ],
};

export const reviewListResponse: ReviewListResponse = {
  items: [
    {
      review_id: reviewDetail.review_id,
      report_id: reviewDetail.report_id,
      review_date: reviewDetail.review_date,
      evaluation_horizon_trading_days:
        reviewDetail.evaluation_horizon_trading_days,
      confirmed_count: reviewDetail.confirmed_count,
      missed_count: reviewDetail.missed_count,
      false_positive_count: reviewDetail.false_positive_count,
      pending_count: reviewDetail.pending_count,
      ambiguous_count: reviewDetail.ambiguous_count,
      blocked_count: reviewDetail.blocked_count,
    },
  ],
};

export const dataQualityResponse: DataQualityResponse = {
  report_id: readyReport.report_id,
  rows: [
    {
      gate_key: "market:000001.SH:available",
      status: "available",
      allowed: true,
      reason: null,
    },
    {
      gate_key: "market:000001.SH:unavailable",
      status: "unavailable",
      allowed: false,
      reason: "source unavailable",
    },
    {
      gate_key: "market:000001.SH:stale",
      status: "stale",
      allowed: false,
      reason: "source is stale",
    },
    {
      gate_key: "market:000001.SH:single_source",
      status: "single_source",
      allowed: false,
      reason: "dual-source confirmation is incomplete",
    },
    {
      gate_key: "market:000001.SH:conflict",
      status: "conflict",
      allowed: false,
      reason: "providers disagree",
    },
  ],
};

export const decisionDetail: DecisionDetail = {
  report_id: "decision-2026-09-04-close",
  schema_version: 2,
  input_manifest_hash: "sha256:decision",
  status: "partial",
  research_only: true,
  offline: true,
  trade_date: "2026-09-04",
  session: "close",
  generated_at: "2026-09-04T16:00:00+08:00",
  data_integrity: {
    status: "partial",
    source_gates: {
      intraday: { status: "single_source", allowed: false },
    },
    reason_codes: ["intraday_confirmation_missing"],
  },
  // v2 的 market_state 只有 status 和 trade_date。这里曾经写着 regime:
  // "risk_on"，一个 v2 工件里从来不存在的字段 —— 它让 DecisionPage 读
  // 空值的问题在测试里看不出来。
  market_state: { status: "unknown", trade_date: "2026-09-04" },
  sector_state: { stage: "rotation" },
  strategy_candidates: [
    {
      candidate_id: "candidate-600460",
      code: "600460.SH",
      strategy_id: "trend_breakout_pullback",
      signal_stage: "trend_reclaim",
      classification: "tomorrow_confirm",
      reason_codes: ["intraday_confirmation_missing"],
      evidence_refs: ["#/canonical_objects/0"],
      risk_overlay: {
        status: "downgrade",
        reason_codes: ["divergence_warning"],
      },
    },
  ],
  position_actions: [
    {
      action_type: "hold",
      code: "600460.SH",
      executable: false,
      reason_codes: ["intraday_confirmation_missing"],
    },
  ],
  execution_plan: {
    action_type: "no_action",
    entry_band: null,
    no_chase: true,
    pressure: null,
    invalidation: null,
    size: 0,
    sellable_quantity: 500,
    locked_quantity: 100,
    intraday_evidence_status: "single_source",
    next_day_plan: "flat_open",
    // No ``next_day_paths``: no backend path emits it.  The fixture used to
    // supply it, which is how the page kept reading a field the real payload
    // never carries.  The next-day detail lives in ``t1_plan`` instead.
    canonical_action: "no_action",
    executable: false,
    reason_codes: ["intraday_confirmation_missing"],
  },
  t1_plan: {
    high_open: {
      trigger: "追踪压力位，不追高",
      wait: "等待换手确认",
      cancel: "跌回区间内取消",
      invalidation: "跌破失效位",
      becomes_sellable: "次日可卖",
    },
    flat_open: {
      trigger: "等待确认",
      wait: "观察 VWAP 与 MA5",
      cancel: "失守则取消",
      invalidation: "跌破失效位",
      becomes_sellable: "次日可卖",
    },
    low_open: {
      trigger: "跌破失效位则减仓",
      wait: "等待企稳",
      cancel: "站回失效位上方",
      invalidation: "继续新低",
      becomes_sellable: "次日可卖",
    },
  },
  review_hooks: { review_due: "2026-09-08", horizon: 3 },
  canonical_objects: [
    { object_type: "action_plan", object_id: "action-600460" },
  ],
  source_dates: { daily: "2026-09-04", intraday: "2026-09-04" },
  evidence_refs: ["#/strategy_candidates/0"],
  transition_history: [
    { from: "candidate", to: "setup_confirmed", at: "2026-09-04" },
  ],
  account_constraints: {
    cash_available: 100000,
    sellable_quantity: 500,
    locked_quantity: 100,
  },
  conflict_resolutions: [
    {
      conflict: "intraday_vs_daily",
      resolution: "prefer_daily",
      reason: "intraday single_source",
    },
  ],
  lifecycle_scope: {
    market_regime: "trend",
    sector_stage: "rotation",
    setup: "trend_reclaim_vwap",
    position: "core",
  },
};

export const decisionListResponse: DecisionListResponse = {
  items: [
    {
      report_id: decisionDetail.report_id,
      schema_version: decisionDetail.schema_version,
      input_manifest_hash: decisionDetail.input_manifest_hash,
      status: decisionDetail.status,
      research_only: true,
      offline: true,
      trade_date: decisionDetail.trade_date,
      session: decisionDetail.session,
      generated_at: decisionDetail.generated_at,
    },
  ],
};

export const decisionDataQuality: DecisionDataQualityResponse = {
  report_id: decisionDetail.report_id,
  status: "blocked",
  reason_codes: ["source_gate_conflict"],
  rows: [
    {
      gate_key: "v2-point-in-time-source:2026-09-04:close",
      status: "conflict",
      allowed: false,
      reason: "point-in-time source status is conflict",
      reason_codes: ["source_gate_conflict"],
      data_date: "2026-09-04",
      last_success_at: "2026-09-04T01:48:13.669447Z",
      source_identity: ["hithink:hithink-finance:forward"],
      evidence_count: 3,
      error_count: 0,
    },
  ],
  observations: [
    {
      source: "hithink",
      thscode: "600460.SH",
      data_kind: "daily_history",
      data_date: "2026-09-04",
      checked_at: "2026-09-04T01:47:34.681920Z",
      adjustment: "forward",
      fact_key: "600460.SH:hithink:daily_history:2026-09-04:forward",
      reason_codes: [],
    },
  ],
};

export const decisionCandidate: CandidateDetail = {
  report_id: decisionDetail.report_id,
  candidate_id: "candidate-600460",
  index: 0,
  candidate: decisionDetail.strategy_candidates[0],
  evidence_refs: ["#/canonical_objects/0"],
};

export const decisionEvidence: DecisionEvidence = {
  report_id: decisionDetail.report_id,
  data_integrity: decisionDetail.data_integrity,
  source_dates: decisionDetail.source_dates,
  evidence_refs: decisionDetail.evidence_refs,
};

export const decisionAccount: DecisionAccountSnapshot = {
  report_id: decisionDetail.report_id,
  account_constraints: decisionDetail.account_constraints,
  position_actions: decisionDetail.position_actions,
  t1_plan: decisionDetail.t1_plan,
};

export const decisionReview: DecisionReviewHooks = {
  report_id: decisionDetail.report_id,
  review_hooks: decisionDetail.review_hooks,
  transition_history: decisionDetail.transition_history,
};

export const decisionTimeseries: DecisionTimeSeriesResponse = {
  report_id: decisionDetail.report_id,
  thscode: "600460.SH",
  trade_date: "2026-09-04",
  source_status: "available",
  points: [
    {
      time: "2026-09-04T02:00:00",
      open: 10.4,
      high: 10.6,
      low: 10.3,
      close: 10.5,
      price: 10.5,
      vwap: 10.5,
      ma5: 10.5,
      ma20: 10.5,
      volume: 1000,
      turnover: 10500,
    },
    {
      time: "2026-09-04T02:01:00",
      open: 10.5,
      high: 10.7,
      low: 10.4,
      close: 10.6,
      price: 10.6,
      vwap: 10.55,
      ma5: 10.55,
      ma20: 10.55,
      volume: 1000,
      turnover: 10600,
    },
    {
      time: "2026-09-04T02:02:00",
      open: 10.6,
      high: 10.8,
      low: 10.5,
      close: 10.7,
      price: 10.7,
      vwap: 10.6,
      ma5: 10.6,
      ma20: 10.6,
      volume: 1000,
      turnover: 10700,
    },
  ],
  actions: [
    { time: null, label: "tomorrow_confirm", action_type: "tomorrow_confirm" },
  ],
  gaps: [
    { time: "2026-09-04T02:00:00", gap_type: "overnight_open", pct: 0.05 },
  ],
};

export const healthResponse: HealthResponse = {
  status: "ok",
  database_readable: true,
  reports_readable: true,
  read_only: true,
  local_mode: true,
};

export const metaResponse: MetaResponse = {
  api_version: "v1",
  supported_report_schemas: [1],
  supported_review_schemas: [1],
  read_only: true,
  local_mode: true,
};

export type ErrorResponseFixture = { error: ApiErrorBody };

export const missingReportError: ErrorResponseFixture = {
  error: {
    code: "report_not_found",
    message: "report not found",
    request_id: "request-missing",
  },
};

export const unsupportedArtifactError: ErrorResponseFixture = {
  error: {
    code: "unsupported_artifact_schema",
    message: "artifact schema is unsupported",
    request_id: "request-unsupported",
  },
};

export const sanitizedServerError: ErrorResponseFixture = {
  error: {
    code: "internal_error",
    message: "dashboard request failed",
    request_id: "request-server-error",
  },
};
