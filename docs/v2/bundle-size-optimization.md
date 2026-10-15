# 前端生产包体优化记录（P3-3 / 785）

> 状态：2026-10-15 完成路由级代码拆分 + 懒加载 + 依赖审计；未删除任何审计字段、未改变动作顺序、未引入第二套业务计算逻辑。

## 1. 变更

- `web/src/app/router.tsx`：所有页面组件由静态 `import` 改为 `React.lazy(() => import(...))`，`<Routes>` 外层包 `<Suspense fallback={<Spin/>}>`。Rspack 据此把每个页面拆成独立异步 chunk，按路由按需加载。

## 2. 优化前后体积（生产构建）

| 指标 | 优化前 | 优化后 |
|---|---|---|
| 入口 `main.*.js` | 1,081,599 B | 1,011,913 B（−69,686 B / −6.4%） |
| `main.*.css` | 418,742 B | 418,761 B |
| 路由异步 chunk | 0 | 9 个，合计 ≈ 88,553 B |

优化后新增路由 chunk（按体积）：477(15,112)、752(14,162)、917(11,411)、64(11,148)、982(9,333)、586(8,952)、128(8,139)、222(5,159)、510(5,137) 字节。

> 说明：入口降幅有限是因为页面业务代码本身很小（5–15 KB/页），绝大部分体积是共享 vendor（见依赖审计）。路由拆分的核心收益是：后续导航只加载目标页 chunk，入口不随页面增长而膨胀。

## 3. 体积告警量化处理

Rspack 报告（优化后仍存在，属 vendor 固有）：

- `assets/main.*.js` 988.196 KiB、`assets/main.*.css` 408.946 KiB，均超 300 KiB 推荐阈值。
- 入口合计 1.364 MiB，超 500 KiB 阈值。

## 4. 依赖审计（体积贡献 Top）

- `@douyinfe/semi-ui` / `@douyinfe/semi-icons`：**最大单项**，编译后 CSS ≈ 409 KiB。Semi Design 是 Phase 8 固定的 UI 基础库，属硬性技术栈，不能移除；后续如需继续压降，方向是按 Semi 组件按需引入与主题裁剪，而非删除。
- `react` / `react-dom` (19)、`@tanstack/react-query`、`react-router-dom` (v7)：共享运行时，随入口加载。
- 各页面业务代码 5–15 KB。

结论：剩余体积告警由 Semi Design 与 React 运行时主导，非本项目业务代码；按需引入 Semi 组件留作后续独立优化项，不阻塞 P3-3。

## 5. 复跑检查（优化后）

- `tsc -b --noEmit`：通过（含在 `pnpm build`）。
- `biome check .`：通过（54 files）。
- `rstest`：54 passed / 12 files。
- `rspack build`：通过（2 条体积告警，非错误）。
- Playwright 桌面/移动端 E2E：留待 P3-3 验收 #7 统一执行（需本地 dev server）。
