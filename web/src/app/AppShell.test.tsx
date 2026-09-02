import { describe, expect, it } from "@rstest/core";
import { render } from "@testing-library/react";
import { BrowserRouter } from "react-router-dom";
import { AppShell } from "./AppShell";

describe("AppShell", () => {
  it("shows the four read-only dashboard modules and mobile navigation control", () => {
    const view = render(
      <BrowserRouter>
        <AppShell />
      </BrowserRouter>,
    );
    expect(view.getByText("概览")).toBeInTheDocument();
    expect(view.getByText("历史日报")).toBeInTheDocument();
    expect(view.getByText("复盘")).toBeInTheDocument();
    expect(view.getByText("数据质量")).toBeInTheDocument();
    expect(view.getByText("只读 · 本机模式")).toBeInTheDocument();
    expect(view.getByRole("button", { name: "打开导航" })).toBeInTheDocument();
  });
});
