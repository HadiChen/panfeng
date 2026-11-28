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

    const core = view.getByLabelText("形态条件 core_setup_confirmed");
    expect(core).toBeVisible();
    expect(core).toHaveTextContent("通过");
    expect(core).toHaveTextContent("必选");
    expect(core).toHaveTextContent("条件满足：核心形态确认");
    expect(core).toHaveTextContent("证据 2 条");

    const volume = view.getByLabelText("形态条件 volume_confirm");
    expect(volume).toHaveTextContent("缺失");
    expect(volume).toHaveTextContent("可选");
  });

  it("renders required, supporting and veto lists verbatim", () => {
    const view = render(<SetupConditionList evaluation={evaluation} />);

    expect(view.getByText("必选条件")).toBeVisible();
    expect(view.getAllByText("核心形态确认").length).toBeGreaterThan(0);
    expect(view.getByText("辅助条件")).toBeVisible();
    expect(view.getAllByText("量能确认").length).toBeGreaterThan(0);
    expect(view.getByText("否决规则（触发即拦）")).toBeVisible();
    expect(view.getByText("数据源冲突")).toBeVisible();
    expect(view.getByText("T+1 必需", { exact: false })).toBeVisible();
  });

  it("separates declared veto rules from actually triggered veto reason codes", () => {
    // reason_codes 为空 → 规则清单照常显示，但「已触发否决」必须是「无」。
    const clean = render(<SetupConditionList evaluation={evaluation} />);
    expect(clean.getByText("已触发否决").nextElementSibling).toHaveTextContent(
      "无",
    );
    clean.unmount();

    // 只有 reason_codes 里的 veto:* 才算触发；条件失败不算否决触发。
    const triggered = render(
      <SetupConditionList
        evaluation={{
          ...evaluation,
          reason_codes: [
            "veto:source_conflict",
            "condition_failed:ma10_turn_up",
          ],
        }}
      />,
    );
    const triggeredValue =
      triggered.getByText("已触发否决").nextElementSibling?.textContent;
    expect(triggeredValue).toContain("数据源冲突");
    expect(triggeredValue).not.toContain("MA10 拐头向上");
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
    const row = view.getByLabelText("形态条件 weird_state");
    expect(row).toHaveTextContent("teleported");
    expect(row).not.toHaveTextContent("通过");
  });
});
