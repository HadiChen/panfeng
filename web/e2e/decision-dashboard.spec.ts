import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const partialReportId = "2026-09-04-close-20260904T010000000000Z";
const blockedReportId = "2026-09-03-close-20260903T010000000000Z";

function watchMutations(page: import("@playwright/test").Page) {
  const mutations: string[] = [];
  page.on("request", (request) => {
    if (["POST", "PUT", "PATCH", "DELETE"].includes(request.method())) {
      mutations.push(`${request.method()} ${request.url()}`);
    }
  });
  return async () => {
    await page.waitForLoadState("networkidle");
    expect(mutations, "the v2 dashboard must remain GET-only").toEqual([]);
  };
}

async function expectAccessible(page: import("@playwright/test").Page) {
  const result = await new AxeBuilder({ page }).analyze();
  expect(
    result.violations
      .filter((violation) =>
        ["serious", "critical"].includes(violation.impact ?? ""),
      )
      .map(({ id, impact, nodes }) => ({ id, impact, nodes: nodes.length })),
  ).toEqual([]);
}

test("shows the persisted partial decision and candidate evidence", async ({
  page,
}) => {
  const assertNoMutations = watchMutations(page);
  await page.goto("/decisions");

  await expect(page.getByRole("heading", { name: "决策工作台" })).toBeVisible();
  await expect(
    page.getByText("risk_on", { exact: true }).first(),
  ).toBeVisible();
  await expect(page.getByLabel("决策状态 部分可用")).toBeVisible();
  await expect(
    page.getByText("intraday_confirmation_missing").first(),
  ).toBeVisible();
  await expect(page.getByText("500 股", { exact: true })).toBeVisible();
  await expect(
    page.getByText("downgrade", { exact: true }).first(),
  ).toBeVisible();
  await expect(page.getByText("action-600460", { exact: true })).toBeVisible();
  await expect(
    page.getByText("追踪压力位，不追高", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("等待确认", { exact: true })).toBeVisible();
  await expect(
    page.getByText("跌破失效位则减仓", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("600460.SH", { exact: true }).first(),
  ).toBeVisible();

  await page.getByRole("button", { name: "查看证据" }).click();
  await expect(page.getByRole("heading", { name: "候选证据" })).toBeVisible();
  await expect(
    page.getByText("#/canonical_objects/0", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("candidate-600460", { exact: true }).last(),
  ).toBeVisible();

  await expectAccessible(page);
  await assertNoMutations();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(await page.evaluate(() => window.innerWidth + 1));
});

test("keeps blocked decision status and action state fail-closed", async ({
  page,
}) => {
  const assertNoMutations = watchMutations(page);
  await page.goto(`/decisions/${blockedReportId}`);

  await expect(page.getByLabel("决策状态 阻断")).toBeVisible();
  await expect(
    // The reason appears both in the blocked banner and in the action reason column.
    page.getByText("source_conflict", { exact: true }).first(),
  ).toBeVisible();
  await expect(
    page.getByText("当前决策不可执行", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("不可执行", { exact: true }).first(),
  ).toBeVisible();

  await expectAccessible(page);
  await assertNoMutations();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(await page.evaluate(() => window.innerWidth + 1));
  expect(partialReportId).not.toBe(blockedReportId);
});
