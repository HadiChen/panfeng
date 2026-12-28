import { afterAll, afterEach, beforeAll, beforeEach } from "@rstest/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { server } from "../test/server";

if (!("ResizeObserver" in globalThis)) {
  class TestResizeObserver implements ResizeObserver {
    disconnect() {}
    observe() {}
    unobserve() {}
  }
  Object.defineProperty(globalThis, "ResizeObserver", {
    configurable: true,
    value: TestResizeObserver,
  });
}

const originalCreateRange = document.createRange.bind(document);
Object.defineProperty(document, "createRange", {
  configurable: true,
  value: () => {
    const range = originalCreateRange();
    const rect = {
      bottom: 0,
      height: 0,
      left: 0,
      right: 0,
      top: 0,
      width: 0,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    };
    Object.defineProperty(range, "getBoundingClientRect", {
      configurable: true,
      value: () => rect,
    });
    Object.defineProperty(range, "getClientRects", {
      configurable: true,
      value: () => ({
        item: () => null,
        length: 0,
        [Symbol.iterator]: function* () {},
      }),
    });
    return range;
  },
});

export function setupPageServer() {
  beforeAll(() => {
    server.listen({ onUnhandledRequest: "error" });
  });
  beforeEach(() => {
    server.use(
      http.get("*/api/v2/account/pnl-calendar", () =>
        HttpResponse.json({
          month: "2026-12",
          account_id: "paper-account-001",
          calendar_available: true,
          days: [],
          month_total: null,
          max_drawdown: null,
          gap_days: 0,
        }),
      ),
      http.get("*/api/v2/ops/today-runs", () =>
        HttpResponse.json({ date: "2026-12-28", runs: [] }),
      ),
      http.get("*/api/v2/pool/current", () =>
        HttpResponse.json({
          version: null,
          groups: {},
          entries: [],
          sector_by_symbol: {},
          unlabelled_symbols: [],
          config_inconsistent: false,
        }),
      ),
      http.get("*/api/v2/pool/diff", () =>
        HttpResponse.json({
          status: "unavailable",
          reason: "no diff artifact",
          entries_in: [],
          entries_out: [],
          entries_kept: [],
          entries_held_locked: [],
        }),
      ),
      http.get("*/api/v2/pool/versions", () =>
        HttpResponse.json({ versions: [] }),
      ),
    );
  });
  afterEach(() => {
    cleanup();
    server.resetHandlers();
  });
  afterAll(() => {
    server.close();
  });
}

export function renderPage({
  route,
  path,
  element,
}: {
  route: string;
  path: string;
  element: ReactElement;
}) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[route]}>
        <Routes>
          <Route path={path} element={element} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

export function LocationProbe() {
  const location = useLocation();
  return (
    <output data-testid="location">
      {location.pathname}
      {location.search}
      {location.hash}
    </output>
  );
}
