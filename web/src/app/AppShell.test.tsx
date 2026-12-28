import { describe, expect, it } from "@rstest/core";
import { fireEvent, render } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppShell } from "./AppShell";
import { getSelectedNavigationKey } from "./navigation";

describe("AppShell", () => {
  it("shows only the current modules and keeps archived pages out of the menu", () => {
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
    expect(view.getByText("决策工作台")).toBeInTheDocument();
    expect(view.getByText("候选池")).toBeInTheDocument();
    expect(view.getByText("模拟盘")).toBeInTheDocument();
    expect(view.getByText("策略族研究")).toBeInTheDocument();
    expect(view.getByText("数据质量")).toBeInTheDocument();
    // v1 归档页仍可由旧链接直达，但不再作为界面模块展示。
    expect(view.queryByText("历史日报")).toBeNull();
    expect(view.queryByText("复盘")).toBeNull();
    expect(view.getByText("冻结证据 · 仅本地")).toBeInTheDocument();
    expect(view.getByText("本地 · UTC+8")).toBeInTheDocument();
    expect(view.getByRole("button", { name: "打开导航" })).toBeInTheDocument();
  });

  it("keeps the main content in its own scroll container", () => {
    const view = render(
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="/" element={<div>home</div>} />
          </Route>
        </Routes>
      </MemoryRouter>,
    );
    expect(view.container.querySelector(".panfeng-main")).not.toBeNull();
    expect(view.container.querySelector(".panfeng-content")).not.toBeNull();
    expect(view.container.querySelector(".panfeng-sider")).not.toBeNull();
  });

  it("maps nested routes to the expected navigation item", () => {
    expect(getSelectedNavigationKey("/reports/abc")).toBe("/reports");
    expect(getSelectedNavigationKey("/reports/abc/reviews")).toBe("/reviews");
    expect(getSelectedNavigationKey("/reviews/abc")).toBe("/reviews");
    expect(getSelectedNavigationKey("/paper")).toBe("/paper");
    expect(getSelectedNavigationKey("/pool")).toBe("/pool");
    expect(getSelectedNavigationKey("/decisions/abc/data-quality")).toBe(
      "/data-quality",
    );
  });

  it("highlights the decision workbench on nested decision routes", () => {
    const view = render(
      <MemoryRouter initialEntries={["/decisions/2026-09-04/timeseries"]}>
        <Routes>
          <Route element={<AppShell />}>
            <Route
              path="/decisions/:reportId/timeseries"
              element={<div>timeseries</div>}
            />
          </Route>
        </Routes>
      </MemoryRouter>,
    );

    expect(
      view.getByText("决策工作台").closest(".ant-menu-item-selected"),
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
