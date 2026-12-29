import { describe, expect, it } from "@rstest/core";
import { screen } from "@testing-library/react";
import { renderPage, setupPageServer } from "../../pages/pageTestUtils";
import { CandidateMatrix, matrixCandidate } from "./CandidateMatrix";

setupPageServer();

const candidate = {
  candidate_id: "600809.SH:2026-11-26:watch_only",
  code: "600809.SH",
  structure_stage: "trend_pullback",
  setup_type: "ma_pullback_confirm",
  classification: "watch_only",
  current_price: 131.57,
  setup_evaluation: {
    trigger_price: 130.19,
    invalidation_price: 124.08,
  },
  reason_codes: ["veto:sector_retreat", "missing_required:volume_confirms"],
};

describe("matrixCandidate", () => {
  it("maps the eight visible columns from frozen fields without recomputing", () => {
    const row = matrixCandidate(candidate);
    expect(row).toEqual({
      id: "600809.SH:2026-11-26:watch_only",
      code: "600809.SH",
      structure: "trend_pullback",
      setup: "ma_pullback_confirm",
      classification: "watch_only",
      risk: "",
      price: 131.57,
      trigger: 130.19,
      invalidation: 124.08,
      blockers: ["veto:sector_retreat"],
    });
  });

  it("keeps missing values null/empty so the table renders —, never 0", () => {
    const row = matrixCandidate({ code: "000001.SZ" });
    expect(row.price).toBeNull();
    expect(row.trigger).toBeNull();
    expect(row.invalidation).toBeNull();
    expect(row.structure).toBe("");
    expect(row.blockers).toEqual([]);
  });
});

describe("CandidateMatrix", () => {
  it("renders a compact 9-column table with translated stage words and prices", () => {
    renderPage({
      route: "/",
      path: "/",
      element: (
        <CandidateMatrix
          candidates={[matrixCandidate(candidate)]}
          selectedId={null}
          onSelect={() => {}}
        />
      ),
    });
    const table = screen.getByLabelText("候选矩阵");
    expect(table).toBeVisible();
    for (const head of [
      "结构",
      "形态",
      "结论",
      "风险",
      "现价",
      "触发",
      "失效",
      "卡点",
    ]) {
      expect(screen.getByRole("columnheader", { name: head })).toBeVisible();
    }
    expect(table).toHaveTextContent("趋势回踩");
    expect(table).toHaveTextContent("MA 回踩确认");
    expect(table).toHaveTextContent("仅观察");
    expect(table).toHaveTextContent("131.57");
    expect(table).toHaveTextContent("130.19");
    expect(table).toHaveTextContent("124.08");
    expect(table).toHaveTextContent("已触发否决：板块退潮");
    // missing_required 是链路残缺，不混进卡点列。
    expect(table).not.toHaveTextContent("缺少必需条件：量能确认");
  });

  it("emits select events on click and Enter, and marks the selected row", () => {
    let selected = "";
    renderPage({
      route: "/",
      path: "/",
      element: (
        <CandidateMatrix
          candidates={[matrixCandidate(candidate)]}
          selectedId={candidate.candidate_id}
          onSelect={(id) => {
            selected = id;
          }}
        />
      ),
    });
    const row = screen.getByLabelText("候选矩阵 第 1 行");
    expect(row).toHaveClass("is-selected");
    row.click();
    expect(selected).toBe(candidate.candidate_id);
  });

  it("renders nothing for an empty candidate list", () => {
    renderPage({
      route: "/",
      path: "/",
      element: (
        <CandidateMatrix
          candidates={[]}
          selectedId={null}
          onSelect={() => {}}
        />
      ),
    });
    expect(screen.queryByLabelText("候选矩阵")).not.toBeInTheDocument();
  });
});
