# 批次 35：P3-3 只读产品输出 UI（UI 不得替代业务验收）

> 对应 TODO.md:778–801；tracker `07-hard-work-progress-tracker.md` 批次 35。
> 开工日期：2026-10-18。前置：批次 32（契约单点化）已完成。
> 侦察结论：v2 投影层已具备 fail-closed 工件校验（research_only/offline/必需段/sidecar
> 摘要/路径约束）、强类型响应模型、逐字一致 digest 测试、路由级代码分割；本批做真缺口。

## 一、范围与落地

### 35a API 层
- 独立 `/api/v2` 只读命名空间（`panfeng/dashboard/api.py`）：decisions 列表/latest/
  detail/candidate/evidence/account/data-quality/review/timeseries 共 9 条 GET 路由，
  与 v1 共享同一 fail-closed `DecisionProjectionService` 与 v2 强类型模型（v1 不覆盖降级）。
- 写方法显式拒绝：POST/PUT/PATCH/DELETE → 405 `v2_read_only`，零写入副作用。
- 对抗测试（tests/test_dashboard_v2_api.py，22 条）：v1/v2 同工件响应逐字一致、
  标志篡改 fail-closed（research_only=false → 422）、sidecar 摘要不符 → 422、
  符号链接逃逸 → 422、路径穿越 → 422、请求处理期间禁 writer lease / HithinkClient、
  回环绑定由 config 强制（host≠127.0.0.1 即 ValueError）、v1 路由不受影响。
- 既有事实：v1 decision 路由本就服务 v2 投影（保留兼容，TODO:784/797）。

### 35b 前端页面
- 侦察确认 DecisionPage 已全量展示：数据完整性/来源门/市场板块/结构（候选 stage）/
  交易设定（执行计划）/风险覆盖/冲突/账户+预算+可卖锁定/T+1 次日三场景/复盘钩子/
  生命周期/原始 DTO；DecisionStatusTag + SourceGateBadge 区分状态词表（:787/:788）。
- 本批新增：UI 无写入口守卫——`client.test.ts` 源码级断言 client.ts 不得出现
  POST/PUT/PATCH/DELETE（:789）。
- 桌面+移动真实浏览器验证：playwright 双 project 全过（20/20，:800）。

### 35c ECharts 时序契约
- 新组件 `web/src/components/EChartsTimeSeries.tsx`：echarts/core 按需引入
  （Line/Bar/Grid/Tooltip/MarkLine/MarkPoint + SVGRenderer），只消费契约
  `points/gaps/actions`：null 样本 `connectNulls:false` 断线不插值；成交量副图
  （缺失留空）；缺口 markLine 显式标注 + 缺口表格逐字一致；动作 markPoint +
  标签（:785/:798）。
- 契约本身已含 volume（TimeSeriesPoint），时序数据来自持久化 minute_bars 证据；
  openapi 重新导出（9 条 v2 路径入库），`api:types` 同步 schema.d.ts，前后端
  schema 同源校验通过（:793）。

### 35d 包体优化（:786/:799）
- `rspack.config.ts` 新增 splitChunks cacheGroups：echarts/zrender、@douyinfe semi、
  react 全家桶三组 vendor 分包；performance 预算保持 300KB/500KB 开启。
- 产物大小对比（字节）：

| 工件 | 优化前 | 优化后 |
|---|---|---|
| main.js（业务主入口） | 1,012,165 | 10,593 |
| main.css | 418,754 | 26,052 |
| vendor-semi.js | —（打进 main） | 559,610 |
| vendor-semi.css | —（打进 main） | 392,787 |
| vendor-react.js | —（打进 main） | 261,128 |
| vendor-echarts.js | —（未引入） | 566,630（仅时序页按需加载，不在入口图） |
| 路由级 async chunks | 10 块 5–16KB | 11 块 5–19KB（+1 为 e2e 图表懒块） |

- 复跑链：tsc -b --noEmit、biome check（0 错误）、rstest 57 全过、rspack build、
  playwright 桌面+移动 20/20 全过（:799）。

## 二、文件清单

| 动作 | 文件 |
|---|---|
| Modify | `panfeng/dashboard/api.py`（v2 命名空间 + 写拒绝） |
| Create | `tests/test_dashboard_v2_api.py` |
| Create | `web/src/components/EChartsTimeSeries.tsx` |
| Modify | `web/src/pages/DecisionTimeseriesPage.tsx`（换 ECharts，删手写 SVG） |
| Modify | `web/src/pages/DecisionTimeseriesPage.test.tsx`（jsdom mock 图组件） |
| Modify | `web/src/api/client.test.ts`（GET-only 守卫） |
| Modify | `web/rspack.config.ts`（splitChunks + performance） |
| Modify | `web/openapi.json`、`web/src/api/schema.d.ts`（v2 路径重导出） |
| Modify | `web/e2e/decision-timeseries.spec.ts`（缺口断言兼容图表+表格双渲染） |
| Modify | `web/package.json`、`pnpm-lock.yaml`（+echarts 6.1.0） |

## 三、边界与声明

- UI 通过不用于关闭任何未过业务验收的待办（:801）——本批不改任何业务判定。
- 前端消费路径保持 `/api/v1/decisions...`（v2 投影的既有兼容入口）；`/api/v2` 为
  API 消费者提供独立命名空间，前端迁移不属本批 TODO 要求。
- echarts 在 jsdom 不可初始化：单测 mock 图组件（页面层契约消费仍被验证），
  真实渲染由 playwright 真浏览器覆盖。
- WorkBuddy 环境 `NODE_OPTIONS` 注入的 node shim 会拦截 rspack 的输出清理，
  构建需 `env -u NODE_OPTIONS`（环境备注，非代码问题）。
