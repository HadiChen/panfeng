import { describe, expect, it } from "@rstest/core";
import { render } from "@testing-library/react";
import { ReviewResultTag } from "./ReviewResultTag";

describe("ReviewResultTag", () => {
  it.each([
    ["confirmed", "已确认", "已确认图标"],
    ["missed", "遗漏", "遗漏图标"],
    ["not_missed", "未遗漏", "未遗漏图标"],
    ["false_positive", "误报", "误报图标"],
    ["pending", "待评价", "待评价图标"],
    ["ambiguous", "有歧义", "有歧义图标"],
    ["review_blocked", "复盘阻断", "复盘阻断图标"],
  ])(
    "renders %s with text, icon and an accessible name",
    (value, text, icon) => {
      const view = render(<ReviewResultTag value={value} />);

      expect(view.getByText(text)).toBeVisible();
      expect(view.getByRole("img", { name: icon })).toBeVisible();
      expect(view.getByLabelText(`复盘结果 ${text}`)).toBeVisible();
    },
  );

  it("preserves pending and review-blocked as distinct non-actionable states", () => {
    const pending = render(<ReviewResultTag value="pending" />);
    expect(pending.getByText("待评价")).toBeVisible();
    expect(pending.container).not.toHaveTextContent("复盘阻断");
    expect(pending.container).not.toHaveTextContent("可执行");
    pending.unmount();

    const blocked = render(<ReviewResultTag value="review_blocked" />);
    expect(blocked.getByText("复盘阻断")).toBeVisible();
    expect(blocked.container).not.toHaveTextContent("待评价");
    expect(blocked.container).not.toHaveTextContent("可执行");
  });

  it("fails closed for an unknown result", () => {
    const view = render(<ReviewResultTag value="future_result" />);

    expect(view.getByText("未知状态: future_result")).toBeVisible();
    expect(view.getByRole("img", { name: "未知状态图标" })).toBeVisible();
    expect(view.queryByText("已确认")).not.toBeInTheDocument();
    expect(view.container).not.toHaveTextContent("可执行");
  });
});
