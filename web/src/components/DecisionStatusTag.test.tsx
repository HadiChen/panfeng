import { describe, expect, it } from "@rstest/core";
import { render } from "@testing-library/react";
import { DecisionStatusTag } from "./DecisionStatusTag";

describe("DecisionStatusTag", () => {
  it.each([
    ["ready", "就绪", "就绪图标"],
    ["partial", "部分可用", "部分可用图标"],
    ["blocked", "阻断", "阻断图标"],
  ])(
    "renders %s with text, icon and an accessible name",
    (value, text, icon) => {
      const view = render(<DecisionStatusTag value={value} />);

      expect(view.getByText(text)).toBeVisible();
      expect(view.getByRole("img", { name: icon })).toBeVisible();
      expect(view.getByLabelText(`决策状态 ${text}`)).toBeVisible();
    },
  );

  it("fails closed for an unknown value and bounds the displayed original", () => {
    const value = `future-${"x".repeat(80)}`;
    const bounded = `${value.slice(0, 61)}...`;
    const view = render(<DecisionStatusTag value={value} />);

    expect(view.getByText(`未知状态: ${bounded}`)).toBeVisible();
    expect(view.getByRole("img", { name: "未知状态图标" })).toBeVisible();
    expect(view.queryByText("就绪")).not.toBeInTheDocument();
    expect(view.container).not.toHaveTextContent("可执行");
    expect(view.container).not.toHaveTextContent(value);
  });
});
