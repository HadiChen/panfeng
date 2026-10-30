import { describe, expect, it } from "@rstest/core";
import { render } from "@testing-library/react";
import { StageTimeline } from "./StageTimeline";

describe("StageTimeline", () => {
  it("renders candidate-style entries (stage/transition/rule)", () => {
    const view = render(
      <StageTimeline
        history={[
          {
            stage: "pre_launch",
            transition: "stage_confirmed",
            rule: "trend_reclaim",
          },
          {
            stage: "trend_reclaim",
            transition: "entered",
            rule: "trend_reclaim",
          },
        ]}
      />,
    );

    const timeline = view.getByLabelText("阶段流水");
    expect(timeline).toHaveTextContent("pre_launch");
    expect(timeline).toHaveTextContent("stage_confirmed");
    expect(timeline).toHaveTextContent("trend_reclaim");
  });

  it("renders bundle-style entries (from/to/at)", () => {
    const view = render(
      <StageTimeline
        history={[
          { from: "candidate", to: "setup_confirmed", at: "2026-09-04" },
        ]}
      />,
    );

    const timeline = view.getByLabelText("阶段流水");
    expect(timeline).toHaveTextContent("candidate");
    expect(timeline).toHaveTextContent("setup_confirmed");
    expect(timeline).toHaveTextContent("2026-09-04");
  });

  it("shows 未提供 for missing or malformed history (fail-closed)", () => {
    for (const history of [undefined, "not-a-list", []]) {
      const view = render(<StageTimeline history={history} />);
      expect(view.getByText("未提供")).toBeVisible();
      view.unmount();
    }
  });
});
