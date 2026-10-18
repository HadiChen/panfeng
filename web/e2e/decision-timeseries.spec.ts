import { expect, test } from "@playwright/test";

// P3-3 / 797, 799: the read-only time-series page must render the persisted
// contract verbatim (points, source status, gap, action annotation) and stay
// GET-only, on desktop and mobile viewports.

const reportId = "2026-09-04-close-20260904T010000000000Z";
const route = `/decisions/${reportId}/timeseries?symbol=600460.SH`;

function watchMutations(page: import("@playwright/test").Page) {
  const mutations: string[] = [];
  page.on("request", (request) => {
    if (["POST", "PUT", "PATCH", "DELETE"].includes(request.method())) {
      mutations.push(`${request.method()} ${request.url()}`);
    }
  });
  return async () => {
    await page.waitForLoadState("networkidle");
    expect(mutations, "the time-series view must remain GET-only").toEqual([]);
  };
}

test("renders the persisted time-series contract verbatim", async ({
  page,
}) => {
  const assertNoMutations = watchMutations(page);
  await page.goto(route);

  // The chart and the sample count come straight from the contract.
  await expect(page.getByTestId("timeseries-chart")).toBeVisible();
  await expect(page.getByTestId("timeseries-count")).toHaveText("3");

  // Source status is surfaced from the bundle, not re-derived.
  await expect(page.getByText(/partial/).first()).toBeVisible();

  // The overnight gap is an explicit annotation (open 10.5 vs prior 10.0):
  // it appears both in the ECharts markLine label and the gap table, so
  // assert at least one rendering is visible (chart + table agree verbatim).
  await expect(page.getByText("5.00%").first()).toBeVisible();

  // The decision action annotation rides the series.
  await expect(page.getByText(/watch_only/).first()).toBeVisible();

  await assertNoMutations();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(await page.evaluate(() => window.innerWidth + 1));
});

test("keeps the time-series view GET-only on a mobile viewport", async ({
  page,
}) => {
  const assertNoMutations = watchMutations(page);
  await page.setViewportSize({ width: 393, height: 851 });
  await page.goto(route);

  await expect(page.getByTestId("timeseries-chart")).toBeVisible();
  await expect(page.getByTestId("timeseries-count")).toHaveText("3");

  await assertNoMutations();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(await page.evaluate(() => window.innerWidth + 1));
});
