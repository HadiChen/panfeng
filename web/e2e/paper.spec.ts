import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

// 模拟盘页 e2e：e2e server 注入 paper-account fixture（账户/持仓/成交/撮合工件）。
// 断言结构性内容与 paper 账户过滤；不绑会随真实数据变动的日期。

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

test("paper page shows account, positions, transactions and latest round", async ({
  page,
}) => {
  const mutations: string[] = [];
  page.on("request", (request) => {
    if (["POST", "PUT", "PATCH", "DELETE"].includes(request.method())) {
      mutations.push(`${request.method()} ${request.url()}`);
    }
  });

  await page.goto("/paper");

  await expect(page.getByRole("heading", { name: "模拟盘" })).toBeVisible();
  // 账户概览：总权益 101,000 / 累计盈亏 +1,000（+1.00%）/ 可用现金 90,000。
  await expect(page.getByText("101,000", { exact: true })).toBeVisible();
  await expect(page.getByText("起始资金 100,000 · 峰值 102,000")).toBeVisible();
  await expect(page.getByText("+1,000", { exact: true })).toBeVisible();
  await expect(page.getByText(/\+1\.00% · 回撤 0\.98%/)).toBeVisible();
  await expect(page.getByText("90,000", { exact: true })).toBeVisible();
  await expect(page.getByText("300 / 3,000")).toBeVisible();
  await expect(
    page.getByText("已占用 / 总风险帽 · 单笔上限 2,000"),
  ).toBeVisible();
  await expect(page.getByText(/已对账/)).toBeVisible();

  // 持仓：只展示 paper 账户的 open 批次，带最新收盘/市值/浮盈。
  const positions = page.getByLabel("当前持仓");
  await expect(positions.getByText("600460.SH")).toBeVisible();
  await expect(positions.getByText("500 股")).toBeVisible();
  await expect(positions.getByText("20", { exact: true })).toBeVisible();
  await expect(positions.getByText("区间回踩")).toBeVisible();
  await expect(positions.getByText("2026-09-04 14:57:00")).toBeVisible();
  await expect(positions.getByText("21.00")).toBeVisible();
  await expect(positions.getByText("10,500")).toBeVisible();
  await expect(positions.getByText("+500")).toBeVisible();
  await expect(positions.getByText("+5.00%")).toBeVisible();
  await expect(positions.getByText("600183.SH")).toHaveCount(0);
  await expect(positions.getByText("000426.SZ")).toHaveCount(0);

  // 成交记录：只展示 paper 账户。
  const transactions = page.getByLabel("成交记录");
  await expect(transactions.getByText("600460.SH")).toBeVisible();
  await expect(transactions.getByText("买入")).toBeVisible();
  await expect(transactions.getByText("500 股")).toBeVisible();
  await expect(transactions.getByText("20.02")).toBeVisible();
  await expect(transactions.getByText("601899.SH")).toHaveCount(0);

  // 最近一轮撮合：对账一致 + 计数 + 成交 + 被拒。
  const round = page.getByLabel("最近一轮撮合");
  await expect(round.getByText("2026-09-04", { exact: true })).toBeVisible();
  await expect(round.getByText("对账一致")).toBeVisible();
  const counts = round.locator(".paper-round-count");
  await expect(counts.filter({ hasText: "可执行计划" })).toContainText("3");
  await expect(counts.filter({ hasText: "成交" })).toContainText("1");
  await expect(counts.filter({ hasText: "拒绝" })).toContainText("1");
  const fills = round.getByLabel("本轮成交");
  await expect(fills.getByText("600460.SH")).toBeVisible();
  await expect(fills.getByText("10010.00")).toBeVisible();
  await expect(fills.getByText("收盘")).toBeVisible();
  const refusals = round.getByLabel("被拒委托");
  await expect(refusals.getByText("000426.SZ")).toBeVisible();
  await expect(refusals.getByText("价格高于进场带")).toBeVisible();

  await expectNoSeriousAccessibilityViolations(page);

  await page.waitForLoadState("networkidle");
  expect(mutations, "the paper page must stay GET-only").toEqual([]);
  const text = await page.locator("body").innerText();
  expect(text).not.toMatch(/\/Users\/[^/\s]+\//);
  expect(text).not.toMatch(/panfeng-dashboard-e2e-/);
  expect(text).not.toContain("Traceback");
});
