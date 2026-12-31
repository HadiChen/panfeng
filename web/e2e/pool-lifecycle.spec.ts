import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

// 批次 62/63/64 新路径 e2e：候选池页、模拟盘每日盈亏日历、研究总览今日运行卡。
// e2e server 注入独立 fixture 根，三条路径都读确定性工件，不依赖未入库的生产报告。

function watchMutations(page: Page) {
  const mutations: string[] = [];
  page.on("request", (request) => {
    if (["POST", "PUT", "PATCH", "DELETE"].includes(request.method())) {
      mutations.push(`${request.method()} ${request.url()}`);
    }
  });
  return async () => {
    await page.waitForLoadState("networkidle");
    expect(mutations, "the page must stay GET-only").toEqual([]);
  };
}

async function expectAccessible(page: Page) {
  const result = await new AxeBuilder({ page }).analyze();
  expect(
    result.violations
      .filter((violation) =>
        ["serious", "critical"].includes(violation.impact ?? ""),
      )
      .map(({ id, impact, nodes }) => ({ id, impact, nodes: nodes.length })),
  ).toEqual([]);
}

test("pool page shows current pool, rotation diff and version history", async ({
  page,
}) => {
  const assertNoMutations = watchMutations(page);
  await page.goto("/pool");

  await expect(page.getByRole("heading", { name: "候选池" })).toBeVisible();
  await expect(page.getByText("v1", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("个股").locator("..")).toContainText("2");
  // KPI 瓦片用 kpi-note 文本锁定（「板块」子串会同时命中筛选栏等 3 处）。
  await expect(
    page.locator(".kpi-tile").filter({ hasText: "覆盖的行业分组" }),
  ).toContainText("2");
  // 「待补行业标注」包在 HelpTip 里，父级不含数值；同样锁瓦片。
  await expect(
    page.locator(".kpi-tile").filter({ hasText: "待补行业标注" }),
  ).toContainText("1");
  await expect(
    page.getByRole("region", { name: "板块 881141.TI" }),
  ).toContainText("000423.SZ");
  await expect(
    page.getByRole("region", { name: "板块 881155.TI" }),
  ).toContainText("600000.SH");

  await page.getByRole("tab", { name: "重评 diff" }).click();
  await expect(page.getByRole("region", { name: "建议入池" })).toContainText(
    "000423.SZ",
  );
  await expect(page.getByRole("region", { name: "建议淘汰" })).toContainText(
    "000538.SZ",
  );
  await expect(
    page.getByRole("region", { name: "持仓锁定保留" }),
  ).toContainText("601919.SH");
  const applyBlock = page.getByRole("region", { name: "人工确认命令" });
  await expect(applyBlock).toContainText("--apply --confirm");
  await expect(applyBlock).toContainText(
    "--screener docs/v2/implementation-plan/evidence/batch-61-64/pool-screener-2026-09-11.json",
  );

  await page.getByRole("tab", { name: "版本历史" }).click();
  const activePane = page.getByRole("tabpanel", { name: "版本历史" });
  await expect(activePane.getByText("v1", { exact: true })).toBeVisible();
  await expect(
    activePane.getByText("pool-screener-2026-09-04.json"),
  ).toBeVisible();

  await expectAccessible(page);
  await assertNoMutations();
  const text = await page.locator("body").innerText();
  expect(text).not.toMatch(/\/Users\/[^/\s]+\//);
  expect(text).not.toContain("Traceback");
});

test("paper daily P&L calendar shows gap days, monthly total and day detail", async ({
  page,
}) => {
  const assertNoMutations = watchMutations(page);
  await page.goto("/paper");

  const calendar = page.getByRole("region", { name: "每日盈亏日历" });
  await expect(calendar).toBeVisible();
  // 回到 fixture 月份 2026-09。
  for (let i = 0; i < 24; i += 1) {
    const header = calendar.locator(".paper-cal-header strong");
    if ((await header.innerText()) === "2026-09") break;
    await calendar.getByRole("button", { name: "上个月" }).click();
  }
  await expect(calendar.locator(".paper-cal-header strong")).toHaveText(
    "2026-09",
  );
  await expect(calendar.getByText("月度合计").locator("..")).toContainText(
    "+1,000",
  );
  // 缺口日 label 包在 HelpTip 里，其父级不含数值；锁定整段 summary 行。
  await expect(
    calendar.locator(".paper-round-count").filter({ hasText: "缺口日" }),
  ).toContainText("1");
  await expect(page.getByTestId("pnl-calendar-day-2026-09-03")).toHaveText("—");
  await expect(page.getByTestId("pnl-calendar-day-2026-09-04")).toHaveText(
    "+1,000",
  );
  await expect(
    page.getByTestId("pnl-calendar-nontrading-2026-09-05"),
  ).toHaveText("休市");

  await page.getByTestId("pnl-calendar-day-2026-09-04").click();
  const detail = page.getByRole("dialog", { name: "2026-09-04" });
  await expect(detail).toBeVisible();
  await expect(detail).toContainText("+1,000");
  await expect(detail).toContainText("101000");
  await expect(detail).toContainText("成交");
  await expect(detail).toContainText("今日收盘");
  await expect(detail).toContainText("paper_round.md");

  await expectAccessible(page);
  await assertNoMutations();
});

test("overview today-runs card shows persisted runs and action counts", async ({
  page,
}) => {
  const assertNoMutations = watchMutations(page);
  await page.goto("/");

  const card = page.getByRole("region", { name: "今日运行" });
  await expect(card).toBeVisible();
  await expect(card.getByText("运行轮次").locator("..")).toContainText("2");
  await expect(card.getByText("可执行动作").locator("..")).toContainText("1");
  await expect(card.getByText("preopen", { exact: true })).toBeVisible();
  await expect(card.getByText("已完成", { exact: true }).first()).toBeVisible();
  await expect(card.getByText("成交 1", { exact: true })).toBeVisible();

  await expectAccessible(page);
  await assertNoMutations();
});
