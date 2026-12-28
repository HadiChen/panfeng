import { describe, expect, it } from "@rstest/core";
import { fireEvent, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { server } from "../test/server";
import { PoolPage } from "./PoolPage";
import { renderPage, setupPageServer } from "./pageTestUtils";

setupPageServer();

describe("PoolPage", () => {
  it("shows grouped current pool, diff and version history", async () => {
    server.use(
      http.get("*/api/v2/pool/current", () =>
        HttpResponse.json({
          version: 2,
          groups: {
            "881133.TI": ["600887.SH"],
            "881148.TI": ["601919.SH"],
          },
          entries: [
            {
              symbol: "600887.SH",
              group: "881133.TI",
              added_on: "2026-12-14",
              reason: "规则入选",
              sector: "881133.TI",
            },
            {
              symbol: "601919.SH",
              group: "881148.TI",
              added_on: "2026-12-28",
              reason: "持仓锁定保留",
              sector: "881148.TI",
            },
          ],
          sector_by_symbol: {
            "600887.SH": "881133.TI",
            "601919.SH": "881148.TI",
          },
          unlabelled_symbols: ["601919.SH"],
          config_inconsistent: false,
        }),
      ),
      http.get("*/api/v2/pool/diff", () =>
        HttpResponse.json({
          status: "available",
          as_of: "2026-12-28",
          source:
            "docs/v2/implementation-plan/evidence/batch-61-64/pool-rotation-diff-2026-12-28.json",
          entries_in: [{ symbol: "600519.SH", sector: "881273.TI" }],
          entries_out: [{ symbol: "000538.SZ", reason: "达标但排名未进前N" }],
          entries_kept: [{ symbol: "600887.SH", sector: "881133.TI" }],
          entries_held_locked: [
            {
              symbol: "601919.SH",
              sector: "881148.TI",
              reason: "达标但排名未进前N",
            },
          ],
          new_industry_unlabelled: ["600519.SH"],
          applied: false,
          applied_version: null,
          apply_command:
            "python -m tools.pool_rotation --screener docs/v2/implementation-plan/evidence/batch-61-64/pool-screener-2026-12-28.json --watchlist configs/watchlist.yaml --automation configs/automation.yaml --rule-snapshot docs/v2/implementation-plan/evidence/batch-61-64/pool-screener-2026-12-28.json --apply --confirm",
        }),
      ),
      http.get("*/api/v2/pool/versions", () =>
        HttpResponse.json({
          versions: [
            {
              version: 2,
              as_of: "2026-12-28",
              entries_in: ["600519.SH"],
              entries_out: ["000538.SZ"],
              entries_held_locked: ["601919.SH"],
              rule_snapshot: "pool-screener-2026-12-28.json",
            },
          ],
        }),
      ),
    );
    renderPage({ route: "/pool", path: "/pool", element: <PoolPage /> });

    expect(await screen.findByText("候选池")).toBeInTheDocument();
    expect(screen.getByText("饮料制造（881133.TI）")).toBeInTheDocument();
    expect(screen.getByText("600887.SH")).toBeInTheDocument();
    expect(screen.getByText("持仓锁定保留")).toBeInTheDocument();

    fireEvent.click(screen.getByText("重评 diff"));
    expect(await screen.findByText("建议入池")).toBeInTheDocument();
    expect(screen.getByText("600519.SH")).toBeInTheDocument();
    expect(screen.getByText("人工确认命令")).toBeInTheDocument();
    expect(
      screen.getByText(/--screener .*pool-screener-2026-12-28\.json/),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("pool-apply-applied")).toBeNull();

    fireEvent.click(screen.getByText("版本历史"));
    expect((await screen.findAllByText("v2")).length).toBeGreaterThanOrEqual(2);
    expect(
      screen.getByText("pool-screener-2026-12-28.json"),
    ).toBeInTheDocument();
  });

  it("shows unavailable diff without inventing entries", async () => {
    renderPage({ route: "/pool", path: "/pool", element: <PoolPage /> });
    fireEvent.click(await screen.findByText("重评 diff"));
    expect(await screen.findByText("no diff artifact")).toBeInTheDocument();
  });

  it("shows applied rotation without an apply command", async () => {
    server.use(
      http.get("*/api/v2/pool/diff", () =>
        HttpResponse.json({
          status: "available",
          as_of: "2026-12-28",
          source:
            "docs/v2/implementation-plan/evidence/batch-61-64/pool-rotation-diff-2026-12-28.json",
          entries_in: [],
          entries_out: [],
          entries_kept: [],
          entries_held_locked: [],
          applied: true,
          applied_version: 1,
          apply_command: null,
        }),
      ),
    );
    renderPage({ route: "/pool", path: "/pool", element: <PoolPage /> });
    fireEvent.click(await screen.findByText("重评 diff"));
    expect(await screen.findByTestId("pool-apply-applied")).toHaveTextContent(
      "已应用（v1）",
    );
    expect(screen.queryByText("人工确认命令")).toBeNull();
  });
});
