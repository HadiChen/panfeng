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
    expect(timeline).toHaveTextContent("启动前");
    expect(timeline).toHaveTextContent("阶段确认");
    expect(timeline).toHaveTextContent("趋势收复");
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
    expect(timeline).toHaveTextContent("候选");
    expect(timeline).toHaveTextContent("形态确认");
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
