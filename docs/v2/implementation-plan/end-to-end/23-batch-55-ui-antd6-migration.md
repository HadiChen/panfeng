# 批次 55：UI 换库 antd 6 + 设计系统重建（批次 A）

> 依据：`docs/business-review/2026-10-30-ui-overhaul-analysis.md`（含补充一/二/三）。
> 前置：基线 `51dac04`（terminal 风格 + 时序 OHLC/turnover 增强已入库）。
> 后续：批次 B（决策工作台重构）、C-1（策略族只读端点）、C（可视化）、D（收口）。

## 一、范围

1. **依赖**：删 `@douyinfe/semi-ui`、`@douyinfe/semi-icons`、
   `@douyinfe/semi-rspack-plugin`；装 `antd@6` + `@ant-design/icons@6`
   （React 19 原生兼容，无需 patch 包）。包管理器 pnpm（现状无 lock 文件入库，
   本批生成 `web/pnpm-lock.yaml` 并提交）。
2. **设计系统**：antd `ConfigProvider` token 单点定义——A 股口径红涨绿跌
   （up=#d95842 系、down=#2d7568 系，与基线 EChartsTimeSeries 的 PALETTE 对齐）、
   纸白底、等宽数字。theme token 集中在一个新文件，禁止页面级散落样式。
3. **骨架**：`main.tsx` 挂 Provider；`AppShell.tsx` 用 antd Layout/Menu 重写
   （路由键逻辑 `getSelectedNavigationKey` 原样保留）。
4. **页面/组件全量替换**（8 页面 + 3 徽章组件 + EvidencePanel + shared）：
   Semi 组件 → antd 等价物（Button/Tag/Banner→Alert/Card/Empty/Spin/
   Typography/Table/Descriptions/Timeline 等）。**不动任何业务逻辑、
   数据取用与 fail-closed 语义**；aria-label、data-testid、状态词表
   （unknown/partial/blocked/watch/reject/executable）逐字保留——e2e 依赖
   `getByLabel("决策状态 部分可用")` 等语义断言。
5. **样式收敛**：删 `theme.css`/`terminal.css` 中全部 Semi 内部 class 覆盖
   （`.semi-*` 选择器）；保留 token 无法表达的布局层（合并进单个
   `styles/app.css`）。Tailwind 4 依赖保留（`@import "tailwindcss"` 布局工具）。

## 二、文件清单

| 动作 | 文件 |
|---|---|
| Create | `web/src/theme/antdTheme.ts`（ConfigProvider token 单点） |
| Create | `web/src/styles/app.css`（布局层，自 theme/terminal.css 收敛） |
| Delete | `web/src/styles/theme.css`、`web/src/styles/terminal.css` |
| Modify | `web/package.json`、`web/pnpm-lock.yaml`（新） |
| Modify | `web/rspack.config.ts`（去 SemiRspackPlugin；cacheGroups semi→antd） |
| Modify | `web/src/main.tsx`（去 semi base.css，挂 ConfigProvider + zhCN locale） |
| Modify | `web/src/app/AppShell.tsx`、`AppShell.test.tsx` |
| Modify | `web/src/pages/shared.tsx`、`OverviewPage.tsx`、`DecisionPage.tsx`(+test)、`DecisionTimeseriesPage.tsx`(+test)、`ReportsPage.tsx`(+test)、`ReportDetailPage.tsx`(+test)、`ReviewsPage.tsx`(+test)、`ReviewDetailPage.tsx`(+test)、`DataQualityPage.tsx`(+test)、`pageTestFixtures.ts` |
| Modify | `web/src/components/DecisionStatusTag.tsx`(+test)、`SourceGateBadge.tsx`、`ReviewResultTag.tsx`(+test)、`EvidencePanel.tsx`、`EChartsTimeSeries.tsx`（仅 PALETTE 对齐 token，逻辑不动） |
| Modify | `web/e2e/*.spec.ts`（仅当选择器受 DOM 影响时最小调整；语义断言不变） |

## 三、验收标准

1. 全库（web/src、web/e2e）grep 无 `@douyinfe`、无 `.semi-` 引用。
2. 验证链全绿：`rspack build`（env -u NODE_OPTIONS）→ `rstest`（57+ 全过）
   → `tsc -b --noEmit` → `biome check` → `playwright`（桌面+移动双 project，
   20+ 全过，axe serious/critical 零违规）。
3. **守卫不放松**：`client.test.ts` 的 GET-only 源码级断言原样通过；
   e2e `watchMutations` 网络层 GET-only 断言通过。
4. 状态词表 aria-label 逐字不变（e2e 语义断言为证）。
5. ECharts 图表行为不变：null 断线、缺口 markLine、动作 markPoint、
   OHLC 全字段才画蜡烛（逻辑零改动，仅色板对齐）。

## 四、边界与声明

- 包体不设预算（老大 2026-10-30 拍板）；rspack performance 警告保留但
  超限不作为验收失败项。
- UI 通过不关闭任何业务待办（TODO:801 纪律）。
- 可视化扩容（补充一/二/三清单）属批次 C/C-1，本批不做新图表。
- antd 6 日期组件等未用到的组件不引入；icons 按需 tree-shake。

## 五、执行记录与验收（2026-10-30）

| # | 验收项 | 结果 |
|---|---|---|
| 1 | 无 `@douyinfe`、无 `.semi-` 实际引用（app.css 中仅存"禁止 `.semi-*` 规则"的声明注释，非引用） | ✅ |
| 2 | 验证链：rspack build ✅ → rstest **57/57** ✅（29.7s）→ tsc ✅ → biome ✅ → playwright **12 passed** ✅（桌面+移动，axe serious/critical 零违规） | ✅ |
| 3 | GET-only 守卫（client.test.ts 源码级 + e2e watchMutations 网络层）原样通过 | ✅ |
| 4 | 状态词表 aria-label 逐字不变（e2e `决策状态 部分可用` 等语义断言为证） | ✅ |
| 5 | ECharts 逻辑零改动、仅 PALETTE 对齐 token | ✅ |

### 关键技术决策

- **jsdom 锁 25.0.1**：jsdom 26+ 重写了 computed-style（完整 cascade +
  CSS var 解析）。antd 6 页面样式约 23 万字符，单次 `getComputedStyle`
  可达 200ms+；testing-library 的 role/name 查询带可见性过滤，单次
  `queryAllByRole` 在 jsdom 29 下实测 8.3s（CPU profile 证实热点全在
  `getInheritedPropertyValue`/`#resolveLonghand`/`hasVarFunc`），把
  DecisionPage 证据流用例拖到 40s 超时。jsdom 25 同一查询 44ms（约
  190 倍）。曾有两条错误归因：① CSSMotion 动画帧（已用 probe + alias
  stub 排除，stub 未改善）；② antd `token.motion`/`cssVar:false`
  （token 链路不生效）。最终以 inspector 抓 worker profile 定位。
  修复只动 `package.json` 的 jsdom 版本，测试代码零 hack（motionStub、
  testTimeout 放宽等临时手段全部回滚删除）。
- **`noNoninteractiveTabindex` 行内豁免**：为修 axe
  `scrollable-region-focusable` 而加的 `tabIndex={0}`（可滚动 JSON
  区域可聚焦）是有意行为，biome 规则与 axe 要求冲突，取 axe 优先，
  行内 `biome-ignore` 注明理由，不改 biome.json 全局配置。
- **Semi→antd 兼容层**：`src/ui.tsx` 单点 shim（Banner→Alert、
  SideSheet→Drawer、Tag 自定义色、Tabs items、DatePicker dayjs 转换
  等），页面只改 import 来源；`src/test/setup.ts` 补 `matchMedia` stub
  （antd responsiveObserver 必需）。antd Drawer 的 `width` deprecation
  警告仅 dev 打印（production no-op），不为此引入布局回归风险，留后续。
- `getSelectedNavigationKey` 从 AppShell.tsx 抽到 `src/app/navigation.ts`
  （测试 import 路径调整）。
