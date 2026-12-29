import { describe, expect, it } from "@rstest/core";
import { screen } from "@testing-library/react";
import { renderPage, setupPageServer } from "../../pages/pageTestUtils";
import { CandidateTradingInsights } from "./CandidateTradingInsights";

setupPageServer();

const richCandidate = {
  auxiliary_evidence: {
    anchored_vwap: 53.895886,
    anchored_vwap_date: "2026-12-08",
    anchored_vwap_distance_pct: 1.8259,
    anchored_vwap_kind: "breakout",
    bollinger_bandwidth_state: "squeeze",
    bollinger_outside_band: false,
    bollinger_ride_upper_days: 0,
    chip_dense_zone_high: 51.3855,
    chip_dense_zone_low: 50.242,
    chip_dense_zone_share: 0.1578,
    chip_price_vs_dense_zone: "above",
    intraday_support: {
      levels: [
        {
          name: "vwap",
          reference: 54.602,
          distance_pct: 0.5091,
          state: "confirmed",
        },
        {
          name: "ma5_ma20",
          reference_line: "ma5",
          reference: 54.392,
          distance_pct: 0.8972,
          state: "testing",
        },
      ],
    },
    minute_vwap_bars: 229,
    minute_vwap_last_above: true,
    sector_sync_reason_codes: ["sector_retreat"],
    sector_sync_status: "not_synchronized",
    vcp_clues_met: 1,
    vcp_volume_contraction: true,
    vcp_range_contraction: false,
    volume_price_state: "reclaim_volume_normal",
  },
  execution_risk: {
    board: "main",
    limit_pct: "0.10",
    t1_locked: true,
    worst_case_exceeds_plan: true,
    planned_risk_per_share: "3.80",
    worst_case_risk_per_share: "5.4880",
    worst_case_total_loss: "548.8000",
    quantity: 100,
    limit_moves_to_consume_budget: "1.8713",
    reason_codes: [
      "stop_inside_a_limit_move",
      "t1_locked_blocks_same_day_stop",
      "limit_run_consumes_budget",
    ],
  },
};

describe("CandidateTradingInsights", () => {
  it("extracts chip/support levels, pattern states and A-share T+1 risk from JSON fields", () => {
    renderPage({
      route: "/",
      path: "/",
      element: <CandidateTradingInsights candidate={richCandidate} />,
    });

    const support = screen.getByLabelText("盘中支撑与筹码位");
    expect(support).toHaveTextContent("50.24 – 51.39");
    expect(support).toHaveTextContent("占比 15.78%");
    expect(support).toHaveTextContent("现价在筹码峰上方");
    expect(support).toHaveTextContent("53.90");
    expect(support).toHaveTextContent("突破起算");
    expect(support).toHaveTextContent("+1.83%");
    expect(support).toHaveTextContent("MA5 均线");
    expect(support).toHaveTextContent("已确认");

    const pattern = screen.getByLabelText("量价与波动形态");
    expect(pattern).toHaveTextContent("缩口挤压");
    expect(pattern).toHaveTextContent("1 项线索");
    expect(pattern).toHaveTextContent("量能收缩");
    expect(pattern).toHaveTextContent("分时 229 根");
    expect(pattern).toHaveTextContent("板块退潮");

    const risk = screen.getByLabelText("A 股 T+1 与极端跌停风控");
    expect(risk).toHaveTextContent("主板 ±10%");
    expect(risk).toHaveTextContent("T+1 锁仓 · 当日无法止损");
    expect(risk).toHaveTextContent("跌停亏损超出止损计划");
    expect(risk).toHaveTextContent("3.80 元");
    expect(risk).toHaveTextContent("5.49 元");
    expect(risk).toHaveTextContent("548.80 元");
    expect(risk).toHaveTextContent("1.87 个");
    expect(risk).toHaveTextContent("止损位于单日跌停幅度内");
  });

  it("renders nothing when auxiliary_evidence and execution_risk are missing", () => {
    const { container } = renderPage({
      route: "/",
      path: "/",
      element: (
        <CandidateTradingInsights
          candidate={{ candidate_id: "bare", code: "000001.SZ" }}
        />
      ),
    });
    expect(container.querySelector(".insight-stack")).toBeNull();
  });
});
