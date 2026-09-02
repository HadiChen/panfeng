import type { ApiErrorBody } from "../api/client";
import type {
  DataQualityResponse,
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
