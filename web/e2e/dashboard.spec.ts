import AxeBuilder from "@axe-core/playwright";
import {
  expect,
  type Page,
  type Request,
  type Response,
  test,
} from "@playwright/test";

const latestReportId = "2026-08-29-close-20260829T070000000000Z";
// The v2 fixture writes two bundles; ``latest`` must resolve the newer one.
const latestDecisionId = "2026-09-04-close-20260904T010000000000Z";
const latestReviewId =
  "2026-08-29-close-20260829T070000000000Z-review-2026-09-02-h3-20260902T073000000000Z";
const forbiddenPrivateFacts = [
  /panfeng-dashboard-e2e-/i,
  /\/Users\/[^/\s]+\//,
  /provider\.invalid\/raw/i,
  /RAW_PROVIDER_RESPONSE/i,
  /api[_-]?key/i,
  /Traceback/i,
];

type NetworkAudit = {
  assertReadOnlyAndPrivate: () => Promise<void>;
};

function watchNetwork(page: Page): NetworkAudit {
  const mutationRequests: Request[] = [];
  const responseBodies: string[] = [];
  const pendingBodies = new Set<Promise<void>>();

  page.on("request", (request) => {
    if (["POST", "PUT", "PATCH", "DELETE"].includes(request.method())) {
      mutationRequests.push(request);
    }
  });
  page.on("response", (response) => {
    const pending = captureTextResponse(response, responseBodies).finally(
      () => {
        pendingBodies.delete(pending);
      },
    );
    pendingBodies.add(pending);
  });

  return {
    async assertReadOnlyAndPrivate() {
      await page.waitForLoadState("networkidle");
      await Promise.all([...pendingBodies]);
      expect(
        mutationRequests.map(
          (request) => `${request.method()} ${request.url()}`,
        ),
        "the read-only dashboard must never issue a mutation request",
      ).toEqual([]);
      assertPrivateFactsAbsent(await page.locator("body").innerText());
      assertPrivateFactsAbsent(responseBodies.join("\n"));
    },
  };
}

async function captureTextResponse(response: Response, bodies: string[]) {
  const type = response.headers()["content-type"] ?? "";
  if (!/(?:json|text|javascript|css|html)/i.test(type)) return;
  try {
    bodies.push(await response.text());
  } catch {
    // Redirects and browser-cancelled requests may not expose a response body.
  }
}

function assertPrivateFactsAbsent(value: string) {
  for (const pattern of forbiddenPrivateFacts)
    expect(value).not.toMatch(pattern);
}

async function expectNoSeriousAccessibilityViolations(page: Page) {
  const result = await new AxeBuilder({ page }).analyze();
  const violations = result.violations.filter((violation) =>
    ["serious", "critical"].includes(violation.impact ?? ""),
  );
  expect(
    violations.map(({ id, impact, nodes }) => ({
      id,
      impact,
      nodes: nodes.length,
    })),
  ).toEqual([]);
}

test("reads the latest v2 decision bundle from the overview", async ({
  page,
}) => {
  const audit = watchNetwork(page);
  await page.goto("/");

  await expect(page.getByRole("heading", { name: "研究总览" })).toBeVisible();
  await expect(page.getByText("2026-09-04", { exact: true })).toBeVisible();
  await expect(page.getByLabel("决策状态 部分可用")).toBeVisible();
  await expect(page.getByText("no_action", { exact: true })).toBeVisible();
  await expect(
    page.getByText("不可执行", { exact: true }).first(),
  ).toBeVisible();
  await expect(
    page.getByText("600460.SH", { exact: true }).first(),
  ).toBeVisible();

  await page.getByRole("link", { name: "查看完整决策包" }).click();
  await expect(page).toHaveURL(`/decisions/${latestDecisionId}`);

  await expectNoSeriousAccessibilityViolations(page);
  await audit.assertReadOnlyAndPrivate();
});

test("reads the latest v1 report and its frozen candidate evidence", async ({
  page,
}) => {
  const audit = watchNetwork(page);
  await page.goto(`/reports/${latestReportId}`);
  await page.getByRole("tab", { name: "候选" }).click();
  await page.getByLabel("查看候选 002185.SZ").click();
  await expect(
    page.getByText("候选详情：002185.SZ", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("指标", { exact: true })).toBeVisible();
  await expect(
    page.getByText("冻结 Source Gates", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("T+1 计划", { exact: true })).toBeVisible();
  await expect(
    page.getByText("next_trading_day", { exact: true }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("dialog", { name: "候选详情：002185.SZ" })
      .getByText("dual_source_confirmed", { exact: true }),
  ).toBeVisible();

  await expectNoSeriousAccessibilityViolations(page);
  await audit.assertReadOnlyAndPrivate();
});

test("round-trips historical report filters through a reload", async ({
  page,
}) => {
  const audit = watchNetwork(page);
  await page.goto("/reports");

  await page.getByPlaceholder("开始日期").fill("2026-08-28");
  await page.getByPlaceholder("结束日期").fill("2026-08-28");
  const reportsForm = page.locator('section[aria-label="日报筛选"]');
  await reportsForm.getByRole("combobox", { name: "时段" }).click();
  await page.getByRole("option", { name: /收盘|close/i }).click();
  await expect(
    reportsForm.getByRole("combobox", { name: "时段" }),
  ).toContainText("收盘");
  await reportsForm.getByRole("combobox", { name: "决策状态" }).click();
  await page.getByRole("option", { name: /就绪|ready/i }).click();
  await expect(
    reportsForm.getByRole("combobox", { name: "决策状态" }),
  ).toContainText("就绪");
  await page.getByRole("button", { name: "应用筛选" }).click();

  await expect(page).toHaveURL(/trade_date_from=2026-08-28/);
  await expect(page).toHaveURL(/trade_date_to=2026-08-28/);
  await expect(page).toHaveURL(/session=close/);
  await expect(page).toHaveURL(/decision_status=ready/);
  await expect(
    page.getByRole("link", { name: "report-2026-08-28-close-a" }),
  ).toBeVisible();
  await expect(page.getByText(latestReportId, { exact: true })).toHaveCount(0);

  await page.reload();
  await expect(page.getByPlaceholder("开始日期")).toHaveValue("2026-08-28");
  await expect(page.getByPlaceholder("结束日期")).toHaveValue("2026-08-28");
  await expect(
    page.getByRole("link", { name: "report-2026-08-28-close-a" }),
  ).toBeVisible();
  await audit.assertReadOnlyAndPrivate();
});

test("keeps pending and review-blocked outcomes distinct", async ({ page }) => {
  const audit = watchNetwork(page);
  await page.goto(`/reviews?report_id=${latestReportId}`);

  await page.getByRole("link", { name: "查看复盘详情" }).click();
  await expect(page).toHaveURL(`/reviews/${latestReviewId}`);
  await expect(page.getByLabel("复盘结果 待评价")).toBeVisible();
  await expect(
    page.getByText("评价窗口尚未结束", { exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel("复盘结果 复盘阻断")).toBeVisible();
  await expect(
    page.getByText("API 值：review_blocked", { exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: /返回日报/ })).toHaveAttribute(
    "href",
    `/reports/${latestReportId}`,
  );

  await audit.assertReadOnlyAndPrivate();
});

test("filters only the selected decision's frozen source gates", async ({
  page,
}) => {
  const audit = watchNetwork(page);
  await page.goto(`/data-quality?report_id=${latestDecisionId}`);

  await expect(
    page.getByText("仅展示选中决策包的冻结证据", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("intraday", { exact: true })).toBeVisible();

  await page
    .locator('section[aria-label="冻结数据质量筛选"]')
    .getByRole("combobox")
    .last()
    .click();
  await page.getByRole("option", { name: /冲突|conflict/i }).click();
  await page.getByRole("button", { name: "应用筛选" }).click();

  await expect(page.getByText("intraday", { exact: true })).toHaveCount(0);
  await expect(page.getByText("暂无匹配闸门")).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`report_id=${latestDecisionId}`));

  await audit.assertReadOnlyAndPrivate();
});

test("supports keyboard navigation through navigation, filters, rows and SideSheet", async ({
  page,
}) => {
  const audit = watchNetwork(page);
  await page.goto("/");

  const mobileNavigationButton = page.getByRole("button", { name: "打开导航" });
  if (await mobileNavigationButton.isVisible()) {
    await mobileNavigationButton.focus();
    await expect(mobileNavigationButton).toBeFocused();
    await page.keyboard.press("Enter");
  }
  const reportsNavigation = page.getByRole("menuitem", { name: "历史日报" });
  await reportsNavigation.focus();
  await expect(reportsNavigation).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/reports");

  const startDate = page.getByPlaceholder("开始日期");
  await startDate.focus();
  await expect(startDate).toBeFocused();
  await startDate.fill("2026-08-29");
  const applyFilters = page.getByRole("button", { name: "应用筛选" });
  await applyFilters.focus();
  await page.keyboard.press("Enter");

  const reportLink = page.getByRole("link", { name: latestReportId });
  await expect(reportLink).toBeVisible();
  // The report table briefly replaces its row identities while the filtered
  // query settles, so targeting the live locator (rather than a stale element
  // handle) keeps the keyboard-navigation contract stable in real browsers.
  await page.locator("body").press("End");
  await reportLink.focus();
  await expect(reportLink).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(`/reports/${latestReportId}`);

  await page.getByRole("tab", { name: "候选" }).click();
  const candidateButton = page.getByLabel("查看候选 002185.SZ");
  await candidateButton.focus();
  await page.keyboard.press("Enter");
  const closeCandidate = page.getByRole("button", { name: "关闭候选详情" });
  await closeCandidate.focus();
  await expect(closeCandidate).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(
    page.getByRole("dialog", { name: "候选详情：002185.SZ" }),
  ).toBeHidden();

  const missing = await page.evaluate(async () => {
    const response = await fetch("/api/v1/reports/not-a-real-report");
    return { status: response.status, body: await response.text() };
  });
  expect(missing.status).toBe(404);
  expect(JSON.parse(missing.body).error.code).toBe("report_not_found");
  assertPrivateFactsAbsent(missing.body);
  await audit.assertReadOnlyAndPrivate();
});
