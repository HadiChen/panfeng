export const reportId = "report-2026-08-31-close-a";
export const reviewId = "review-2026-09-03-close-a";

export const candidates = [
  {
    code: "600460.SH",
    name: "士兰微",
    signal_stage: "right_side_confirmed",
    action_strength: "actionable",
    classification: "today_actionable",
    entry_band: { low: 24.1, high: 24.5 },
    no_chase: true,
    pressure: 26.8,
    invalidation: 22.7,
    t1_plan: {
      buy_day: "starter_only",
      sell_earliest: "next_trading_day",
      note: "T+1: same-day buys are not eligible for same-day selling",
    },
    market_regime: "trend",
    sector_stage: "right_side_confirmed",
    indicators: { close: 24.3, ma5: 23.9, rsi14: 61.2 },
    source_status: {
      daily: {
        status: "available",
        allowed: true,
        reason: "dual source confirmed",
        observations: [
          {
            source: "tencent",
            status: "available",
            data_date: "2026-08-31",
            checked_at: "2026-08-31T15:05:00+08:00",
          },
        ],
      },
      intraday: {
        status: "single_source",
        allowed: false,
        reason: "intraday confirmation incomplete",
        observations: [],
      },
    },
    reason_codes: ["trend_breakout", "dual_source_confirmed"],
  },
  {
    code: "002185.SZ",
    name: "华天科技",
    signal_stage: "pre_launch",
    action_strength: "small_watch",
    classification: "tomorrow_confirm",
    entry_band: null,
    no_chase: false,
    pressure: 15.2,
    invalidation: 12.8,
    t1_plan: {
      buy_day: "none",
      sell_earliest: "not_applicable",
      note: "wait for required confirmation",
    },
    market_regime: "range",
    sector_stage: "pre_launch",
    indicators: { close: 14.2, ma5: 13.9, rsi14: 55.1 },
    source_status: {
      daily: {
        status: "conflict",
        allowed: false,
        reason: "price mismatch",
        observations: [],
      },
      intraday: {
        status: "unavailable",
        allowed: false,
        reason: "missing",
        observations: [],
      },
    },
    reason_codes: ["intraday_confirmation_missing"],
  },
] as const;

export const reportDetail = {
  report_id: reportId,
  trade_date: "2026-08-31",
  session: "close",
  generated_at: "2026-08-31T15:30:00+08:00",
  decision_status: "partial",
  schema_version: 1,
  input_digest: "digest-31",
  report_type: "daily_decision_report",
  research_only: true,
  offline: true,
  market_state: { regime: "trend", summary: "指数趋势延续" },
  sector_rotation: { leading: ["半导体"] },
  data_integrity: {
    status: "partial",
    reason_codes: ["intraday_confirmation_missing"],
    blocked_sections: ["intraday_confirmation"],
    failed_ingestions: [],
    source_gates: {
      "market:000001.SH:daily": {
        status: "conflict",
        allowed: false,
        reason: "frozen price mismatch",
        observations: [],
      },
    },
  },
  opportunity_pool: {
    candidate_count: 2,
    actionable_count: 1,
    blocked_count: 1,
    candidates: [...candidates],
  },
  final_actions: [
    {
      rank: 1,
      action_type: "watch",
      code: "600460.SH",
      classification: "tomorrow_confirm",
      executable: false,
      reason_codes: ["intraday_confirmation_missing"],
      summary: "等待盘中确认",
      evidence_refs: ["#/opportunity_pool/candidates/0"],
    },
  ],
  fixed_watchlist: [],
  inputs: { probe: "probe.json" },
  review: null,
  warnings: ["使用冻结日报证据"],
};

export const reportSummaries = [
  {
    report_id: reportId,
    trade_date: "2026-08-31",
    session: "close",
    generated_at: "2026-08-31T15:30:00+08:00",
    decision_status: "partial",
    schema_version: 1,
    input_digest: "digest-31",
  },
  {
    report_id: "report-2026-08-30-preopen-a",
    trade_date: "2026-08-30",
    session: "preopen",
    generated_at: "2026-08-30T08:30:00+08:00",
    decision_status: "ready",
    schema_version: 1,
    input_digest: "digest-30",
  },
];

export const reviewSummary = {
  review_id: reviewId,
  report_id: reportId,
  review_date: "2026-09-03",
  evaluation_horizon_trading_days: 3,
  confirmed_count: 1,
  missed_count: 0,
  false_positive_count: 0,
  pending_count: 1,
  ambiguous_count: 0,
  blocked_count: 1,
};

export const reviewDetail = {
  ...reviewSummary,
  report_type: "signal_review",
  signal_trade_date: "2026-08-31",
  generated_at: "2026-09-03T15:30:00+08:00",
  window_start: "2026-09-01",
  window_end: "2026-09-03",
  summary: {
    total_count: 3,
    confirmed_count: 1,
    missed_count: 0,
    not_missed_count: 0,
    false_positive_count: 0,
    pending_count: 1,
    ambiguous_count: 0,
    blocked_count: 1,
    execution_error_count: 0,
  },
  reviewed_signals: [
    {
      code: "600460.SH",
      name: "士兰微",
      signal_classification: "today_actionable",
      signal_reason_codes: ["trend_breakout"],
      review_result: "pending",
      review_reason_codes: ["review_pending_window"],
      evidence_refs: [],
    },
    {
      code: "002185.SZ",
      name: "华天科技",
      signal_classification: "tomorrow_confirm",
      signal_reason_codes: ["intraday_confirmation_missing"],
      review_result: "review_blocked",
      review_reason_codes: ["review_source_blocked"],
      evidence_refs: [],
    },
  ],
};

export const dataQualityRows = [
  {
    gate_key: "market:000001.SH:daily",
    status: "conflict",
    allowed: false,
    reason: "frozen price mismatch",
    observations: [
      {
        source: "tencent",
        status: "available",
        data_date: "2026-08-31",
        checked_at: "2026-08-31T15:05:00+08:00",
        last_success_at: "2026-08-31T15:04:00+08:00",
        provider: "quote",
        adjustment: "none",
        error: null,
      },
      {
        source: "eastmoney",
        status: "conflict",
        data_date: "2026-08-31",
        checked_at: "2026-08-31T15:05:02+08:00",
        last_success_at: "2026-08-31T15:03:00+08:00",
        provider: "quote",
        adjustment: "none",
        error: "controlled mismatch",
      },
    ],
  },
  {
    gate_key: "watchlist:600460.SH:daily",
    status: "available",
    allowed: true,
    reason: "dual source confirmed",
    observations: [
      {
        source: "tencent",
        status: "available",
        data_date: "2026-08-31",
        checked_at: "2026-08-31T15:05:00+08:00",
        last_success_at: "2026-08-31T15:04:00+08:00",
        provider: "quote",
        adjustment: "qfq",
        error: null,
      },
    ],
  },
];
