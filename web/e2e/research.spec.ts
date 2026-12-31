import fs from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

// 批次 59：策略族研究页 e2e。e2e server 的 project_root 是仓库根，
// 研究端点读真实冻结工件（因子/轮动 2026-10-22、evidence 四类），
// 因此断言只绑结构性元素与逐字声明，不绑会随新日期变动的具体行。
// 复盘聚合走 fixture 库（无 daily_reviews 表）→ 显式空态 0 工件/0 信号。

function watchMutations(page: Page) {
  const mutations: string[] = [];
  page.on("request", (request) => {
    if (["POST", "PUT", "PATCH", "DELETE"].includes(request.method())) {
      mutations.push(`${request.method()} ${request.url()}`);
    }
  });
  return async () => {
    await page.waitForLoadState("networkidle");
    expect(mutations, "the research page must stay GET-only").toEqual([]);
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

async function activateTab(page: Page, label: string) {
  await page.getByRole("tab", { name: label }).click();
  await expect(page.getByRole("tab", { name: label })).toHaveAttribute(
    "aria-selected",
    "true",
  );
}

test("research page renders frozen evidence verbatim across five tabs", async ({
  page,
}) => {
  const assertNoMutations = watchMutations(page);
  await page.goto("/research");

  // 因子截面：真实工件 5362 行，rejected_counts 结构性断言
  await expect(page.getByRole("heading", { name: "策略族研究" })).toBeVisible();
  await expect(page.getByLabel("排序因子")).toBeVisible();
  await expect(page.getByText(/剔除：历史数据不足/)).toBeVisible({
    timeout: 15_000,
  });
  await expectAccessible(page);

  // 行业轮动：scope_note 逐字 + composite None + 回放曲线
  await activateTab(page, "行业轮动");
  await expect(
    page.getByText("industry indices are a research anchor, not tradable"),
  ).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(/composite_score = None/)).toBeVisible();
  await expect(
    page.getByRole("img", { name: "轮动回放资金曲线（冻结回放数值透传）" }),
  ).toBeVisible();

  // 回放与复盘：fixture 库的 daily_reviews.json_path 按 fixture 根编写，
  // 而复盘工件按生产契约相对仓库根解析 → fail-closed 404 → MFE/MAE 区块
  // 降级为「暂无工件 artifact is unavailable」（空态/真实聚合由单测覆盖）。
  // 止损五基线与 walk-forward 读真实冻结工件（仓库根 data/reports/）。
  await activateTab(page, "回放与复盘");
  // MFE/MAE 与每日复盘两个区块各自 fail-closed 降级，可能有多个空态告警。
  await expect(page.getByTestId("research-error-state").first()).toBeVisible({
    timeout: 15_000,
  });
  await expect(
    page.getByText(/stop-baseline-replay-\d{4}-\d{2}-\d{2}/),
  ).toBeVisible();
  await expect(
    page.getByText(/Walk-forward 分段回测（MA5 回踩右侧/),
  ).toBeVisible();

  // 事件日内：门状态恒 unknown；有日更工件时投影真实攒样进度，
  // 缺工件/校验失败则 fail-closed 保留原警告与 note。
  await activateTab(page, "事件日内");
  const eventRoot = path.resolve(
    import.meta.dirname,
    "../../data/reports/event",
  );
  const hasGateArtifact =
    fs.existsSync(eventRoot) &&
    fs
      .readdirSync(eventRoot)
      .some((day) =>
        /^\d{4}-\d{2}-\d{2}$/.test(day)
          ? fs.existsSync(path.join(eventRoot, day, "gate-status.json"))
          : false,
      );
  if (hasGateArtifact) {
    await expect(page.getByText(/^\d+ \/ 20 交易日$/)).toBeVisible({
      timeout: 15_000,
    });
    await expect(
      page.getByText("事件日内族没有日更工件落盘", { exact: true }),
    ).toHaveCount(0);
  } else {
    // Alert 标题精确等于该串；门状态段落以其为前缀，须 exact 区分。
    await expect(
      page.getByText("事件日内族没有日更工件落盘", { exact: true }),
    ).toBeVisible({ timeout: 15_000 });
    await expect(
      page.getByText(/端点恒报 unknown，不推断已开\/未开/),
    ).toBeVisible();
  }
  await expect(page.getByText("未判定").first()).toBeVisible();

  // ML 观察期：置顶条固定声明观察期不参与决策，判别力事实由真实冻结工件驱动；
  // 观察进度读影子账本 fixture（2 日 4 行，model_version f62bd65bfe523f3a）。
  await activateTab(page, "ML 观察期");
  const mlAlert = page.getByTestId("research-ml-alert");
  await expect(mlAlert).toContainText("ML 观察期 · 不参与任何决策", {
    timeout: 15_000,
  });
  await expect(mlAlert).toContainText(
    "v2 决策链不读取账本，不参与选股、仓位与执行",
  );
  await expect(mlAlert).toContainText("判别力审查未过（未过项：头部分位提升");
  await expect(mlAlert).toContainText("AUC 均值 0.563（门限 0.52）");
  const mlProgress = page.getByTestId("research-ml-observation");
  await expect(mlProgress).toContainText("观察期进度");
  await expect(mlProgress).toContainText("4 / 200");
  await expect(mlProgress).toContainText("2 / 60");
  await expect(mlProgress).toContainText("f62bd65bfe523f3a");
  await expect(mlProgress).toContainText("样本累积中");

  await assertNoMutations();
});

test("research page works on mobile viewport", async ({ page }) => {
  await page.goto("/research");
  await expect(page.getByRole("heading", { name: "策略族研究" })).toBeVisible();
  await expect(page.getByLabel("排序因子")).toBeVisible({
    timeout: 15_000,
  });
});

// 2026-12-31：ML 页签改为「观察期」口径（不参与任何决策、展示影子账本进度），
// 单独起用例，避免其它 tab 的展示文案变动连坐挡住 ML 断言。
test("ML observation tab states observation period and shows ledger progress", async ({
  page,
}) => {
  await page.goto("/research");
  await activateTab(page, "ML 观察期");
  const alert = page.getByTestId("research-ml-alert");
  await expect(alert).toContainText("ML 观察期 · 不参与任何决策", {
    timeout: 15_000,
  });
  await expect(alert).toContainText("判别力审查未过（未过项：头部分位提升");
  await expect(alert).toContainText("AUC 均值 0.563（门限 0.52）");
  await expect(alert).not.toContainText("模型未过 OOS 门");
  const progress = page.getByTestId("research-ml-observation");
  await expect(progress).toContainText("4 / 200");
  await expect(progress).toContainText("达门槛不自动转拦截");
});
