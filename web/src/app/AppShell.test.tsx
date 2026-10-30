import { describe, expect, it } from "@rstest/core";
import { fireEvent, render } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppShell } from "./AppShell";
import { getSelectedNavigationKey } from "./navigation";

describe("AppShell", () => {
  it("shows the four read-only dashboard modules and mobile navigation control", () => {
    const view = render(
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="/" element={<div>home</div>} />
          </Route>
        </Routes>
      </MemoryRouter>,
    );
    expect(view.getByText("研究总览")).toBeInTheDocument();
    expect(view.getByText("历史日报")).toBeInTheDocument();
    expect(view.getByText("复盘")).toBeInTheDocument();
    expect(view.getByText("数据质量")).toBeInTheDocument();
    expect(view.getByText("FROZEN EVIDENCE / LOCAL ONLY")).toBeInTheDocument();
    expect(view.getByRole("button", { name: "打开导航" })).toBeInTheDocument();
  });

  it("maps nested routes to the expected navigation item", () => {
    expect(getSelectedNavigationKey("/reports/abc")).toBe("/reports");
    expect(getSelectedNavigationKey("/reports/abc/reviews")).toBe("/reviews");
    expect(getSelectedNavigationKey("/reviews/abc")).toBe("/reviews");
    expect(getSelectedNavigationKey("/decisions/abc/data-quality")).toBe(
      "/data-quality",
    );
  });

  it("highlights the reviews item on nested review routes", () => {
    const view = render(
      <MemoryRouter initialEntries={["/reports/2026-08-31/reviews"]}>
        <Routes>
          <Route element={<AppShell />}>
            <Route
              path="/reports/:reportId/reviews"
              element={<div>reviews</div>}
            />
          </Route>
        </Routes>
      </MemoryRouter>,
    );

    expect(
      view.getByText("复盘").closest(".ant-menu-item-selected"),
    ).not.toBeNull();
  });

  it("toggles the desktop sidebar collapsed state", () => {
    const view = render(
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="/" element={<div>home</div>} />
          </Route>
        </Routes>
      </MemoryRouter>,
    );

    const shell = view.container.querySelector(".panfeng-sider");
    expect(shell).not.toHaveClass("is-collapsed");

    fireEvent.click(view.getByRole("button", { name: /收起侧边栏/ }));
    expect(shell).toHaveClass("is-collapsed");
  });
});
