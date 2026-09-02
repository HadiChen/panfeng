import { describe, expect, it } from "@rstest/core";
import { render } from "@testing-library/react";
import { SourceGateBadge } from "./SourceGateBadge";

describe("SourceGateBadge", () => {
  it.each([
    ["available", "可用", "可用图标"],
    ["unavailable", "不可用", "不可用图标"],
    ["stale", "过期", "过期图标"],
    ["conflict", "冲突", "冲突图标"],
    ["single_source", "单源", "单源图标"],
  ])(
    "renders %s with text, icon and an accessible name",
    (value, text, icon) => {
      const view = render(<SourceGateBadge value={value} />);

      expect(view.getByText(text)).toBeVisible();
      expect(view.getByRole("img", { name: icon })).toBeVisible();
      expect(view.getByLabelText(`数据门状态 ${text}`)).toBeVisible();
    },
  );

  it("never upgrades an unknown gate to available or executable", () => {
    const view = render(<SourceGateBadge value="future_gate" />);

    expect(view.getByText("未知状态: future_gate")).toBeVisible();
    expect(view.getByRole("img", { name: "未知状态图标" })).toBeVisible();
    expect(view.queryByText("可用", { exact: true })).not.toBeInTheDocument();
    expect(view.container).not.toHaveTextContent("可执行");
  });
});
