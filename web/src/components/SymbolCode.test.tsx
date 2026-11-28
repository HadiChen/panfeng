import { describe, expect, it } from "@rstest/core";
import { screen } from "@testing-library/react";
import { renderPage, setupPageServer } from "../pages/pageTestUtils";
import { SymbolCode, SymbolName } from "./SymbolCode";

setupPageServer();

describe("SymbolCode", () => {
  it("puts the resolved name next to the code once the directory loads", async () => {
    renderPage({
      route: "/",
      path: "/",
      element: <SymbolCode code="600460.SH" />,
    });

    // 名称来自 /api/v2/market/symbols 目录，代码仍是独立节点便于核对标识符。
    expect(await screen.findByText("士兰微")).toBeInTheDocument();
    expect(screen.getByText("600460.SH")).toBeInTheDocument();
  });

  it("falls back to the bare code when the directory has no entry", async () => {
    renderPage({
      route: "/",
      path: "/",
      element: <SymbolCode code="999999.SZ" />,
    });

    // 未收录的代码只显示代码本身，不编造名称。
    expect(await screen.findByText("999999.SZ")).toBeInTheDocument();
    expect(screen.queryByText("士兰微")).not.toBeInTheDocument();
  });

  it("renders an explicitly supplied name without querying", () => {
    renderPage({
      route: "/",
      path: "/",
      element: <SymbolName code="600460.SH" name="士兰微" />,
    });

    expect(screen.getByText("士兰微")).toBeInTheDocument();
    expect(screen.getByText("600460.SH")).toBeInTheDocument();
  });
});
