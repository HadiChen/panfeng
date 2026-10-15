import { describe, expect, it } from "@rstest/core";
import { screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { decisionTimeseries } from "../test/fixtures";
import { server } from "../test/server";
import { DecisionTimeseriesPage } from "./DecisionTimeseriesPage";
import { renderPage, setupPageServer } from "./pageTestUtils";

setupPageServer();

const route = `/decisions/${decisionTimeseries.report_id}/timeseries/${decisionTimeseries.thscode}`;
const path = "/decisions/:reportId/timeseries/:thscode";

describe("DecisionTimeseriesPage", () => {
  it("renders the persisted time-series contract verbatim", async () => {
    renderPage({ route, path, element: <DecisionTimeseriesPage /> });

    // Source status is taken from the bundle, not re-derived.
    expect(await screen.findByLabelText("数据门状态 可用")).toBeInTheDocument();
    // The sample count equals the contract's points, no fabrication.
    expect(screen.getByTestId("timeseries-count")).toHaveTextContent("3");
    expect(screen.getByTestId("timeseries-chart")).toBeInTheDocument();
    // The overnight gap is shown as an explicit annotation, never interpolated.
    expect(screen.getByText("5.00%")).toBeInTheDocument();
    // Action annotation surfaced from the bundle candidate.
    expect(screen.getAllByText(/tomorrow_confirm/).length).toBeGreaterThan(0);
  });

  it("reads the series with GET only", async () => {
    const methods: string[] = [];
    server.use(
      http.all(
        "*/api/v1/decisions/:reportId/timeseries/:thscode",
        ({ request }) => {
          methods.push(request.method);
          return HttpResponse.json(decisionTimeseries);
        },
      ),
    );
    renderPage({ route, path, element: <DecisionTimeseriesPage /> });

    await screen.findByTestId("timeseries-chart");
    await waitFor(() => expect(methods.length).toBeGreaterThan(0));
    expect(methods.every((method) => method === "GET")).toBe(true);
  });
});
