import { describe, expect, it } from "@rstest/core";
import { render } from "@testing-library/react";
import { SetupConditionList } from "./SetupConditionList";

const evaluation = {
  status: "watch",
  setup_type: "trend_breakout",
  t1_required: true,
  required: ["core_setup_confirmed"],
  supporting: ["volume_confirm"],
  veto: ["source_conflict"],
  conditions: [
    {
      name: "core_setup_confirmed",
      state: "passed",
      required: true,
      reason_code: "condition_passed:core_setup_confirmed",
      evidence_refs: ["fact:600460.SH:2026-09-04", "probe:sha256:abc"],
    },
    {
      name: "volume_confirm",
      state: "missing",
      required: false,
      reason_code: "missing_required:volume_confirm",
      evidence_refs: [],
    },
  ],
};

describe("SetupConditionList", () => {
  it("renders each condition with state, requirement and reason code", () => {
    const view = render(<SetupConditionList evaluation={evaluation} />);

    const core = view.getByLabelText("setup条件 core_setup_confirmed");
    expect(core).toBeVisible();
    expect(core).toHaveTextContent("通过");
    expect(core).toHaveTextContent("必选");
    expect(core).toHaveTextContent("condition_passed:core_setup_confirmed");
    expect(core).toHaveTextContent("证据 2 条");

    const volume = view.getByLabelText("setup条件 volume_confirm");
    expect(volume).toHaveTextContent("缺失");
    expect(volume).toHaveTextContent("可选");
  });

  it("renders required, supporting and veto lists verbatim", () => {
    const view = render(<SetupConditionList evaluation={evaluation} />);

    expect(view.getByText("必选条件")).toBeVisible();
    expect(view.getAllByText("core_setup_confirmed").length).toBeGreaterThan(0);
    expect(view.getByText("辅助条件")).toBeVisible();
    expect(view.getAllByText("volume_confirm").length).toBeGreaterThan(0);
    expect(view.getByText("否决项")).toBeVisible();
    expect(view.getByText("source_conflict")).toBeVisible();
    expect(view.getByText("T+1 必需", { exact: false })).toBeVisible();
  });

  it("does not upgrade a missing evaluation: shows 未提供 without inventing states", () => {
    const view = render(<SetupConditionList evaluation={undefined} />);
    expect(view.getByText("未提供")).toBeVisible();
    expect(view.container).not.toHaveTextContent("通过");
  });

  it("keeps unknown condition states verbatim (never maps them to 通过)", () => {
    const view = render(
      <SetupConditionList
        evaluation={{
          conditions: [
            { name: "weird_state", state: "teleported", required: false },
          ],
        }}
      />,
    );
    const row = view.getByLabelText("setup条件 weird_state");
    expect(row).toHaveTextContent("teleported");
    expect(row).not.toHaveTextContent("通过");
  });
});
