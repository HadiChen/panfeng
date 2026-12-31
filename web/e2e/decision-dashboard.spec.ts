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
    page.getByText("风险偏好", { exact: true }).first(),
  ).toBeVisible();
  await expect(page.getByLabel("决策状态 部分可用")).toBeVisible();
  await expect(page.getByText("缺盘中确认").first()).toBeVisible();
  await expect(page.getByText("降级", { exact: true }).first()).toBeVisible();
  await expect(
    page.getByText("600460.SH", { exact: true }).first(),
  ).toBeVisible();
  // 代码旁边要带中文名（名称来自 /api/v2/market/symbols 目录）。
  await expect(page.getByText("士兰微", { exact: true }).first()).toBeVisible();

  // 批次 56 信息架构：全局执行计划与 T+1 场景在"执行与 T+1"tab。
  await page.getByRole("tab", { name: "执行与 T+1" }).click();
  await expect(page.getByText("500 股", { exact: true })).toBeVisible();
  await expect(page.getByText("action-600460", { exact: true })).toBeVisible();
  await expect(
    page.getByText("追踪压力位，不追高", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("等待确认", { exact: true })).toBeVisible();
  await expect(
    page.getByText("跌破失效位则减仓", { exact: true }),
  ).toBeVisible();

  // 回到候选 tab 打开证据抽屉。
  await page.getByRole("tab", { name: "候选" }).click();
  await page.getByRole("button", { name: "查看证据" }).click();
  await expect(page.getByRole("heading", { name: "候选证据" })).toBeVisible();
  await expect(
    page.getByText("#/canonical_objects/0", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("candidate-600460", { exact: true }).last(),
  ).toBeVisible();

  // 批次 56：结构化露出（不再只沉在 JSON dump）。
  const coreCondition = page.getByLabel("形态条件 core_setup_confirmed");
  await expect(coreCondition).toBeVisible();
  await expect(coreCondition).toContainText("通过");
  await expect(coreCondition).toContainText("必选");
  await expect(
    page.getByText("缺少必需条件：量能确认", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("否决规则（触发即拦）", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("已触发否决", { exact: true })).toBeVisible();
  await expect(
    page.getByText("数据源冲突", { exact: true }).first(),
  ).toBeVisible();

  const levels = page.getByLabel("价格位").first();
  await expect(levels).toContainText("24.30");
  await expect(levels).toContainText("26.80");
  await expect(levels).toContainText("22.70");
  await expect(levels).toContainText("24.10 – 24.50");

  // R-2：逐只详情已进抽屉，明确限定作用域，避免命中 tab 里的 pipeline 时间线。
  await expect(
    page.getByLabel("候选证据").getByLabel("阶段流水"),
  ).toContainText("启动前");
  await expect(page.getByText("待复盘", { exact: true }).first()).toBeVisible();

  // 抽屉遮罩会拦截后续 tab 点击，先按 Esc 关闭再继续（antd Drawer 默认 keyboard）。
  await page.keyboard.press("Escape");
  await expect(page.getByLabel("候选证据")).toBeHidden();

  // inactive tab 的 pane 默认 CSS 隐藏，按用户路径切 tab 后断言。
  await page.getByRole("tab", { name: "执行与 T+1" }).click();
  await expect(page.getByLabel("每标的执行计划")).toBeVisible();
  await expect(page.getByText("方向", { exact: true })).toBeVisible();

  await page.getByRole("tab", { name: "持仓与预算" }).click();
  await expect(page.getByLabel("持仓明细")).toBeVisible();
  await expect(
    page.getByText("交易持仓", { exact: true }).first(),
  ).toBeVisible();
  await expect(page.getByLabel("预算决策")).toBeVisible();
  await expect(
    page.getByText("无预算腿", { exact: true }).first(),
  ).toBeVisible();

  // mobile 视口下「审计」是最后一个 tab,横向溢出 tab 栏(antd nav 用
  // transform 平移,scrollIntoView 拉不回来,坐标点击命中不了);改走
  // 键盘路径聚焦激活,与真实键盘用户一致。
  const auditTab = page.getByRole("tab", { name: "审计" });
  await auditTab.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("行为纪律提醒")).toBeVisible();
  await expect(
    page.getByText("确认偏误", { exact: true }).first(),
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
    page.getByText("数据源冲突", { exact: true }).first(),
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
