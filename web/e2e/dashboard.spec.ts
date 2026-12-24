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

/**
 * antd 6 的 Select 把 role="option" 移到了隐藏的 ARIA 镜像节点
 * （width/height 0），可见选项是 .ant-select-item-option（无 role）。
 * 按 label 文本点击可见选项，避免命中不可见镜像。
 */
async function pickSelectOption(page: Page, label: string) {
  await page
    .locator(
      ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option",
    )
    .filter({ hasText: label })
    .click();
}

test("reads the latest v2 decision bundle from the overview", async ({
  page,
}) => {
  const audit = watchNetwork(page);
  await page.goto("/");

  await expect(page.getByRole("heading", { name: "研究总览" })).toBeVisible();
  await expect(
    page.getByLabel("决策包摘要").getByText("2026-09-04", { exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel("决策状态 部分可用")).toBeVisible();
  await expect(page.getByText("不操作", { exact: true })).toBeVisible();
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
  await expect(page.getByText("冻结数据源闸门", { exact: true })).toBeVisible();
  await expect(page.getByText("T+1 计划", { exact: true })).toBeVisible();
  await expect(page.getByText("下一交易日", { exact: true })).toBeVisible();
  await expect(
    page
      .getByRole("dialog", { name: "候选详情：002185.SZ" })
      .getByText("双源确认", { exact: true }),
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
  // antd 6 DatePicker 聚焦即弹出日历面板，会盖住下方的 Select；
  // Enter 提交输入值并关闭面板（Escape 会丢弃未提交的文本）。
  await page.keyboard.press("Enter");
  await expect(
    page.locator(".ant-picker-dropdown:not(.ant-picker-dropdown-hidden)"),
  ).toHaveCount(0);
  const reportsForm = page.locator('section[aria-label="日报筛选"]');
  await reportsForm.getByRole("combobox", { name: "时段" }).click();
  await pickSelectOption(page, "收盘");
  // antd 6 的选中值渲染在 .ant-select-content 文本里，input.value 恒为空，
  // 因此对 Select 容器（data-testid）断言而不是 combobox input。
  await expect(reportsForm.getByTestId("reports-session-filter")).toContainText(
    "收盘",
  );
  await reportsForm.getByRole("combobox", { name: "决策状态" }).click();
  await pickSelectOption(page, "就绪");
  await expect(
    reportsForm.getByTestId("reports-decision-status-filter"),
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
    page.getByText("复盘结果：复盘阻断", { exact: true }),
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
  await pickSelectOption(page, "冲突");
  await page.getByRole("button", { name: "应用筛选" }).click();

  await expect(page.getByText("intraday", { exact: true })).toHaveCount(0);
  await expect(page.getByText("暂无匹配闸门")).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`report_id=${latestDecisionId}`));

  await audit.assertReadOnlyAndPrivate();
});

test("keeps the sidebar pinned while main content owns the scrollbar", async ({
  page,
}) => {
  await page.goto("/decisions");
  const content = page.locator(".panfeng-content");
  const sider = page.locator(".panfeng-sider");
  await expect(content).toBeVisible();
  await expect(sider).toBeVisible();
  await expect(content).toHaveCSS("overflow-y", "auto");

  const metrics = await page.evaluate(() => ({
    pageScrolls: document.documentElement.scrollHeight > window.innerHeight + 1,
    siderHeight:
      document.querySelector(".panfeng-sider")?.getBoundingClientRect()
        .height ?? 0,
    viewportHeight: window.innerHeight,
  }));
  expect(metrics.pageScrolls).toBe(false);
  expect(metrics.siderHeight).toBeGreaterThanOrEqual(
    metrics.viewportHeight - 1,
  );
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
  const decisionsNavigation = page.getByRole("menuitem", {
    name: "决策工作台",
  });
  await decisionsNavigation.focus();
  await expect(decisionsNavigation).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/decisions");
  // 历史归档页已不作为界面模块展示，键盘链路改由旧链接进入后继续验证
  // 筛选、表格行与抽屉。
  await page.goto("/reports");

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
  // 滚动条归右侧主内容容器所有，整页 body 不再滚动。
  await page.locator(".panfeng-content").evaluate((element) => {
    element.scrollTop = element.scrollHeight;
  });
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
