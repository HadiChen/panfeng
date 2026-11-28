# 批次 59：策略族研究可视化（UI 优化批次 C，前端）

> 来源：`docs/business-review/2026-10-30-ui-overhaul-analysis.md` §补充（建议四 tab）、
> §补充二（回测回放曲线组 + 复盘统计图）。前置：批次 57（7 个研究端点）✅、
> 批次 58（16 个库表/复盘端点）✅。
> 纪律：文档先行、红灯→绿灯、**只消费冻结工件数值**（ECharts 不重算指标、
> 不填补缺失、不推断动作；TODO:785/798）、UI 通过不关闭任何业务待办。

## 一、目标

策略族研究层此前**零 UI**：因子 5362 行截面、轮动 333 行业排名+回放、ML/事件门
状态全部只能看 JSON。本批新增 `ResearchPage`（`/research`，导航「策略族研究」），
用 Tabs 消费批次 57/58 的全部 15 个研究/复盘端点。

## 二、Tab 结构（四 tab 按分析文档 + 第五 tab 收纳回放复盘）

| Tab | 数据端点 | 内容 |
|---|---|---|
| 因子截面 | `research/factor-ranking` | 因子排序选择（从工件 factor_names 动态生成，不硬编码白名单）、top-N 表（代码/因子值/百分位/evidence_status）、rejected_counts、truncated 提示 |
| 行业轮动 | `research/rotation-ranking` | tier 计数 Tags、rows 表（rank/name/tier/维度百分位/reason_codes）、**replay 资金曲线**（ECharts 折线，消费服务端抽样后的 equity_curve ≤366 点）+ 回放摘要（total_return/max_dd/调仓/换手）；`composite_score=None` 与 `scope_note` **逐字展示**，不做美化 |
| 回放与复盘 | `stop-baseline-replay` + `walk-forward` + `reviews/mfe-mae` + `reviews/anomalies` | 五基线对比表（净收益/错误退出率/过早卖出率）、walk-forward 段表（收益/回撤/胜率/盈亏比）、**MFE/MAE 分组表**（后端聚合好的统计直显：信号数/MFE/MAE/胜率/次日 gap，skipped 与 result_dist 如实显示）、p2-7 异常扫描计数 |
| 事件日内 | `research/event-gates` | 门状态板（Task 0-6 恒 unknown + missing_artifact_note，**不猜已开/未开**）+ 95 条能力清单表 |
| ML 就绪 | `research/ml-readiness` | 状态卡（ready/failed_gates/model_status/auc_mean）、folds 表、**红字声明：模型未过 OOS 门、research-only 永不 eligible**（⚠️ 2026-11-14 已改为响应字段驱动，见下方更正） |

> ⚠️ 2026-11-14 更正：上表红字文案是批次 59 按当时工件写死的静态声明；工件换版后
> 会变成假事实（batch-50 的 `ready=true`、AUC 0.563 已过门，未过项是 `top_quantile_lift`）。
> 现改为由 `ready` / `failed_gates` / `discrimination.*` 生成，缺字段 fail-closed 走
> unknown，过门也不自动宣称 eligible。单测与 `web/e2e/research.spec.ts` 同步覆盖。

「回放与复盘」超出原四 tab 方案的理由：批次 58 的 mfe-mae/stop-baseline/
walk-forward 端点需要前端消费方（§补充二的可视化总清单本就包含回放曲线组
与复盘统计图），独立 tab 是最小增量。

## 三、文件清单

**新增**
- `web/src/pages/ResearchPage.tsx` — 五 tab 页面
- `web/src/pages/ResearchPage.test.tsx` — rstest（渲染 + fail-closed 空态 + error 态）
- `web/src/components/EChartsLine.tsx` — 通用轻量折线（echarts/core 按需，只画
  传入的 (label, value) 点，零计算）
- `web/e2e/research.spec.ts` — e2e 冒烟（桌面 + 移动 + axe）

**修改**
- `web/src/api/models.ts` — 研究端点响应类型（手写 interface，照现模式）
- `web/src/api/client.ts` — 8 个 GET 方法（factorRanking / rotationRanking /
  stopBaselineReplay / walkForward / mlReadiness / eventGates / reviewAnomalies /
  mfeMae），照现模式手写运行时校验器（形状不符抛 malformed）
- `web/src/api/queries.ts` — `dashboardQueries.research*` 查询组
- `web/src/app/router.tsx`（lazy 路由 `/research`）+ `navigation.ts`（选中键映射）
  + `AppShell.tsx`（导航项「策略族研究」）

**不动**
- 后端（批次 57/58 已全部就绪）；现有 8 页面；`configs/`。

## 四、fail-closed 纪律（前端侧）

1. **零前端计算**：表格/统计直显后端透传值；折线只画传入点（不插值）；
   缺失恒显示 `—`（None/undefined），不填 0。
2. **运行时校验**：每个端点响应形状不符 → `malformed dashboard response`
   （照 client.ts 现模式），页面渲染错误态。
3. **空态/错误态显式**：404 →「暂无工件」；异常 → 错误 Alert。
4. **research_only/offline/composite_note/scope_note/missing_artifact_note**
   逐字展示；ML tab 红字声明永不 eligible。
5. **状态词表显式区分**：unknown/partial/blocked 等用不同 Tag 色，不合并。

## 五、验收

1. rstest 全绿（含 ResearchPage 新用例，红灯先行：先写测试再实现组件）。
2. e2e：`research.spec.ts` 桌面/移动全过 + axe serious/critical 零违规；
   既有 `dashboard.spec.ts` 20 用例不回归（**e2e 验收必须跑全量**——批次 55 教训）。
3. 验证链：build → rstest → tsc → biome 全绿；`pnpm api:types:check` 通过。
4. 真实后端联调冒烟：`/research` 五 tab 对真实数据渲染（playwright 起的
   server 用 `web/dist` + 真实工件根）。
5. 批次文档补执行记录、tracker 追加、memory 落盘、干净 commit。

## 六、边界

- paper 净值时间轴、行业指数行情图（index-bars 消费）、退潮段色带标注：
  留给批次 D（总览收口）按 KPI 需求取用，本批不做。
- ECharts 组件不新增按需注册以外的依赖；不改动 token/设计系统。

## 七、执行记录与验收

**2026-10-31 完成。** 全部验收项通过：

1. **红灯→绿灯**：`ResearchPage.test.tsx` 6 用例先行（因子行透传 / 轮动
   scope_note 逐字 + 曲线 aria / mfe-mae 数值透传 / 事件门 unknown / ML 红字
   声明 / 404 空态）。
2. **验证链全绿**：`pnpm lint`（biome）✅ → `tsc -b --noEmit` ✅ →
   `pnpm build` ✅ → rstest 全量 **18 文件 80 测试全过**（含批次 D 的
   OverviewPage +2）→ `pnpm api:types`（批次 58 schema 曾漏生成，已重跑修复）。
3. **e2e 全量 24/24 通过**（`PANFENG_E2E_PORT=18766`，桌面+移动双项目；
   批次 55 教训：跑全量而非只跑新 spec）。axe serious/critical 零违规。
4. **执行中的真实问题与修复**（全部如实记录）：
   - **ui.tsx shim 缺口**（ResearchPage 用 antd 原生形状，shim 只有 Semi 形状）：
     补 `Alert` 导出（antd 原生 message/description + data-testid 透传）、
     `Typography.Paragraph`（含 type）、`Title level` 别名、`Space style`、
     `Select options` 别名 + onChange 收窄为 `(value: string) => void`、
     `Tabs` antd 原生 `items/activeKey/onChange/destroyOnHidden` 透传模式。
     全部为加性透传，既有页面零改动。
   - **models.ts 漏 3 个 re-export**（AccountSummaryResponse/PaperRoundResponse/
     SourceStatusResponse），`client.ts` import 失败；且发现批次 58 后
     `schema.d.ts` 未重新生成——`pnpm api:types` 重跑修复。
   - **axe color-contrast ×20**：ResearchPage 曾直接从 "antd" import Tag，
     绕过了 shim 的 ≥4.5:1 对比度映射 → 改回 `../ui`，STATUS_TAG_COLOR
     映射到 shim 键（gold→orange、default→grey）。
   - **e2e 预期写错场景（重要发现）**：`research.spec.ts` 原断言
     mfe-mae 显式空态「0 工件 / 0 信号」，实际 e2e fixture 库的
     `daily_reviews.json_path` 指向 fixture 根内文件，而复盘工件按生产契约
     相对仓库根解析 → `FlaggedArtifactStore` fail-closed 404 → 前端区块级
     降级「暂无工件」。**fail-closed 按设计工作**，断言改为
     `getByTestId("research-error-state")`；空态/真实聚合由单测覆盖
     （批次 58 的 15 个 review 用例）。此前该断言从未真正执行过（上一轮
     e2e 在 axe 处提前失败）。
5. **真实数据渲染**：因子截面 5362 行工件、轮动 scope_note 逐字 +
   回放曲线、止损五基线（95 笔）、walk-forward 分段、p2-7 异常扫描、
   事件门 unknown 全部对真实冻结工件渲染通过。
6. 批次 D 的 Overview KPI 区块随本验证链一并验证（同 dist、同 e2e）。
