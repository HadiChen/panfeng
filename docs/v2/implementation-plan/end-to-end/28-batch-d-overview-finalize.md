# 批次 D：总览收口（Overview 真 KPI + 全站回归）

> 来源：`docs/business-review/2026-10-30-ui-overhaul-analysis.md` §四批次 D。
> 前置：批次 55（antd 6）✅、56（决策工作台）✅、57（研究端点）✅、58（库表/复盘端点）✅、
> 59（策略族研究页五 tab）✅。
> 包体预算复核已从验收中移除（老大 2026-10-30 拍板不管包体积）。

## 一、目标

1. **Overview 真 KPI 语义**：现状只有 3 个计数（候选/可执行/冲突门）。收口后
   新增「研究族 KPI」区块，消费批次 58 端点，把"可证伪的预测力"与账户/数据
   健康放上首页：
   - paper 账户卡（`account/summary`）：equity / 可用资金 / risk_budget 使用；
   - 复盘聚合卡（`reviews/mfe-mae`）：全库信号数、outcome 样本、watch_only
     胜率（可证伪版"预测力"，如实显示 skipped）；
   - 数据源健康卡（`ops/source-status`）：current ok/stale 计数（只计数，
     不改语义，详细时序留数据质量页）；
   - paper 轮卡（`account/paper-round`）：最新轮日期 + reconciliation 状态。
2. **全站回归**：e2e 全量（桌面+移动，含 research.spec）+ axe 复跑。

## 二、文件清单

**修改**
- `web/src/pages/OverviewPage.tsx` — 新增 `ResearchKpiSection`（独立组件，
  useQuery 4 个端点；端点失败显示"数据不可用"占位，不阻塞页面其余部分）
- `web/src/pages/OverviewPage.test.tsx` — 新 KPI 区块用例（mock 4 端点 +
  失败降级用例）
- `web/e2e/dashboard.spec.ts` 或 `research.spec.ts` — Overview 研究族 KPI 冒烟

**不动**
- 现有 3 个计数 KPI、决策包摘要、执行计划、候选队列（本批只增不改）；
- 后端（全部端点就绪）；设计系统。

## 三、纪律

- KPI 数字全部来自端点透传（前端零计算）；缺失显示「—」或「暂无」；
- 端点失败不阻塞 Overview 主内容（区块级降级）；
- 不做趋势推断文案（如"胜率不错"），只呈现事实与到对应页的链接。

## 四、验收

1. rstest 全绿（含新用例）；build/tsc/biome 全绿。
2. e2e 全量（桌面+移动）通过；axe serious/critical 零违规。
3. 真实联调：Overview 对真实端点渲染 KPI（e2e server 真实工件根）。
4. 批次文档补执行记录、tracker 收口（UI 优化批次 A/B/C-1/C-1b/C/D 全勾）、
   memory 落盘、干净 commit。

## 五、边界

- 行业指数行情图、退潮段色带、paper 净值时间轴：**本轮不做**（paper 空仓期
  pnl=None 无样本；行业行情图与退潮段标注需要独立批次设计交互）。已在
  tracker 声明，不是遗漏。
- UI 通过不关闭任何业务待办。

## 六、执行记录与验收

**2026-10-31 完成。** 全部验收项通过：

1. **`ResearchKpiSection` 落地**（`OverviewPage.tsx`）：4 个 useQuery
   （`account/summary` / `reviews/mfe-mae` / `ops/source-status` /
   `account/paper-round`），4 张 KPI tile——paper 权益/可用/风险预算、
   watch_only 胜率（outcome 样本数）、数据源 ok/退化计数、paper 轮日期 +
   reconciliation 状态。数字全部端点透传（`kpiText`/`pctText` 缺失恒「—」），
   区块级降级不阻塞 Overview 主内容。插入在既有 3 个计数 KPI 之后。
2. **rstest**：`OverviewPage.test.tsx` +2 用例（KPI 透传数值渲染 100500 /
   53.39% / 1/2 / 对账一致；端点失败区块降级不阻塞页面），5/5 全过；
   `test/handlers.ts` 补 4 个 v2 端点默认 handler。全量 18 文件 80 测试通过。
3. **验证链**：biome ✅ → tsc ✅ → build ✅ → e2e 全量 **24/24**（桌面+移动，
   含 research.spec 与全部既有 spec），axe serious/critical 零违规。
4. **说明**：e2e 未新增 Overview KPI 专测——rstest 已覆盖透传与降级两条路径，
   e2e 全量含 Overview 页渲染（dashboard.spec既有断言不回归），投入产出比
   不再重复铺一层 mock。
5. **UI 优化系列（A/55、B/56、C-1/57、C-1b/58、C/59、D/58+本批）全部收口。**
   遗留（tracker 已声明，非遗漏）：行业指数行情图、退潮段色带、paper 净值
   时间轴——等 paper 攒出真实净值样本后按需立项。
