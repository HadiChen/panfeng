import { describe, expect, it } from "@rstest/core";
import { render } from "@testing-library/react";
import { ConflictResolutionCard } from "./ConflictResolutionCard";

describe("ConflictResolutionCard", () => {
  it("renders the pipeline shape (symbol / rule / winner / reconfirmation) verbatim", () => {
    const view = render(
      <ConflictResolutionCard
        resolutions={[
          {
            symbol: "000426.SZ",
            resolution_rule: "priority:watch_only",
            winner: {
              action_type: "no_action",
              classification: "watch_only",
              reason_codes: ["high_volume_stalling"],
            },
            reconfirmation_conditions: ["confirm_required_setup_evidence"],
            suppressed: [],
          },
        ]}
      />,
    );

    const card = view.getByLabelText("冲突处置 000426.SZ");
    expect(card).toBeVisible();
    expect(card).toHaveTextContent("priority:watch_only");
    expect(card).toHaveTextContent("no_action");
    expect(card).toHaveTextContent("watch_only");
    expect(card).toHaveTextContent("high_volume_stalling");
    expect(card).toHaveTextContent("confirm_required_setup_evidence");
  });

  it("renders the legacy shape (conflict / resolution / reason) verbatim", () => {
    const view = render(
      <ConflictResolutionCard
        resolutions={[
          {
            conflict: "intraday_vs_daily",
            resolution: "prefer_daily",
            reason: "intraday single_source",
          },
        ]}
      />,
    );

    const card = view.getByLabelText("冲突处置 intraday_vs_daily");
    expect(card).toHaveTextContent("prefer_daily");
    expect(card).toHaveTextContent("intraday single_source");
  });

  it("shows 未提供 when there are no resolutions", () => {
    const view = render(<ConflictResolutionCard resolutions={[]} />);
    expect(view.getByText("未提供")).toBeVisible();
  });
});
