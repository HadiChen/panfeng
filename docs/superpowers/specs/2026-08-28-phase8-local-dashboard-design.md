# Phase 8 本地只读仪表盘设计规格

日期：2026-08-28  
状态：技术方向已批准，待实施  
范围：本机单人使用的只读研究仪表盘

## 1. 已批准决策

- 运行形态：仅供本机单人使用，不设计账号、角色、租户或局域网访问。
- Web 架构：FastAPI + React + TypeScript 7 + Rspack。
- UI 基础：Semi Design，不引入 shadcn/ui 或第二套通用组件库。
- 图表：Apache ECharts 作为后续有明确时间序列 DTO 时的唯一图表库；首期不安装、不渲染伪造序列。
- 部署：开发时 Rspack Dev Server 与 FastAPI 分开运行；生产态由 FastAPI 托管前端构建产物，仅监听 `127.0.0.1`。
- 产品边界：Phase 8 首期只读，不刷新行情、不运行 heartbeat、不修改配置、不连接券商、不创建订单。

## 2. 目标

Phase 8 将已有 CLI 和不可变报告工件变成一个更容易阅读、追溯和比较的本地界面，但不改变任何交易规则或事实来源。

首期需要完成四项用户任务：

1. 打开页面后看见最新一次日报的决策状态、市场状态和最终动作。
2. 查看候选的分类、理由、指标、source gate、盘中确认状态和 T+1 计划。
3. 浏览历史日报及其 review，区分 `pending`、`confirmed`、`missed`、`not_missed`、`false_positive`、`ambiguous` 和 `review_blocked`。
4. 查看选中日报冻结的数据完整性和来源证据，明确知道为什么决策是 `ready`、`partial` 或 `blocked`。

## 3. 非目标

- 不在浏览器内执行数据抓取、信号扫描、heartbeat 或 review CLI。
- 不提供 watchlist、策略、风险参数或数据源配置编辑器。
- 不提供登录、权限、远程访问、云同步或多人协作。
- 不重新计算信号，不根据前端状态升级 `executable`。
- 不提供自动下单、模拟下单、券商连接或交易执行按钮。
- 不把 DuckDB 作为动作事实源；它仍然只承担窄索引和查询定位职责。
- 不为 Phase 8 改写 Phase 3-7 的规则与报告生成逻辑。
- 不在首期读取或解释 `heartbeat.json`；`completed`、`degraded`、`failed` 等运行状态留待独立的运行监控规格。
- 不在首期提供价格、均线或 K 线图；现有报告只有标量指标，没有可验证的连续时间序列 DTO。

## 4. 总体架构

```text
React + TypeScript + Semi Design
              |
              | HTTP /api/v1, read only
              v
FastAPI application bound to 127.0.0.1
              |
       +------+------+
       |             |
       v             v
DuckDB narrow     immutable JSON
indexes           report/review bundles
```

后端按以下边界拆分：

- `schemas`：稳定、显式的 API DTO，不直接向前端暴露任意数据库行或任意 JSON。
- `repository`：使用独立的只读 DuckDB 连接查询索引，按 ID 定位工件；不得实例化现有会初始化 schema 的 `DuckDBStore`。
- `artifacts`：在配置的报告根目录内安全加载和校验不可变 JSON。
- `service`：组合索引与工件，生成列表摘要和详情 DTO；不包含交易规则。
- `api`：路由、参数校验、错误映射和静态前端托管。

前端按用户任务拆分：

- `overview`：最新日报和最终动作。
- `reports`：日报列表、筛选和详情。
- `candidates`：候选证据、指标、source gate 和 T+1 计划。
- `reviews`：review 摘要与样本结果。
- `data-quality`：数据完整性、来源状态和失败原因。

## 5. 事实源和数据读取规则

### 5.1 事实优先级

1. `report.json` 是最终动作、候选、市场状态和数据完整性的唯一事实源。
2. `reviews/*.json` 是复盘结果的唯一事实源。
3. `report_runs`、`signals` 和 `daily_reviews` 只用于列表、筛选、分页和定位文件。
4. Markdown 只用于下载或原文查看，不参与 UI 结论计算。
5. `heartbeat.json` 不属于首期 Dashboard 输入；UI 不展示或推导 heartbeat 运行状态。

### 5.2 只读规则

- API 必须使用 `duckdb.connect(database_path, read_only=True)` 或经过测试的等价连接，不执行建表、迁移、插入、更新或删除。
- Web 读取路径不得实例化当前 `DuckDBStore`，因为其构造和初始化路径可能创建目录、执行 `SCHEMA_SQL` 或迁移表；只有未来提供独立、已验证的只读接口后才能复用。
- API 不调用 `ensure()`，不自动创建数据目录，也不修改缺失工件。
- 请求中只接受经过格式校验的 `report_id`、`review_id`、日期、session、状态和分页参数。
- API 不接受客户端提供的文件路径。
- 所有工件路径必须来自索引。现有 writer 将索引路径保存为 project-relative locator，加载器必须先相对 `project_root` 解析，再确认 real path 仍位于配置的 `data/reports/daily` 根目录内；不得直接把 locator 拼到 `daily_reports_root` 后面。
- 如果报告目录位于 `project_root` 外，现有 `external/<digest>` locator 不可逆；在引入可逆且版本化的外部根目录 locator 合同前，Dashboard 必须 fail closed，不得猜测或搜索替代文件。
- 工件缺失、越界、身份不一致或 JSON 无效时返回受控错误，不回退到其他相似文件。

### 5.3 一致性规则

- `report_id`、`trade_date`、`session` 必须同时与索引和报告内容一致。
- `review_id`、`report_id`、`review_date` 必须同时与索引、目录和 review 内容一致。
- 前端只展示 API 返回的 `executable`；不得根据候选分类、颜色或按钮状态推导。
- 未识别的 schema version 返回 `unsupported_artifact_schema`，不做宽松解析。

## 6. API 合同

所有业务接口使用 `/api/v1` 前缀，JSON 使用稳定的错误 envelope。

### 6.1 基础接口

- `GET /api/v1/health`
  - 返回服务状态、数据库是否可读、报告根目录是否可读。
  - 不返回绝对路径、环境变量或密钥。
- `GET /api/v1/meta`
  - 返回 API 版本、支持的报告 schema、只读标志和本地模式标志。

### 6.2 日报接口

- `GET /api/v1/reports`
  - 参数：`trade_date_from`、`trade_date_to`、`session`、`decision_status`、`limit`、`cursor`。
  - 默认按 `generated_at DESC, report_id DESC` 排序。
  - 返回窄摘要，不把完整报告装入列表响应。
- `GET /api/v1/reports/latest`
  - 解析索引中按 `generated_at DESC, report_id DESC` 排序的第一条日报，并返回其摘要和详情。
  - 如果该最新索引项的工件缺失、无效或身份冲突，返回对应受控错误；不得静默跳到更旧日报。
  - 没有日报时返回 `404 report_not_found`，不生成占位报告。
- `GET /api/v1/reports/{report_id}`
  - 返回经过校验的完整日报 DTO。
- `GET /api/v1/reports/{report_id}/data-quality`
  - 只扁平化该日报中冻结的 `data_integrity.source_gates`，用于按 gate key、symbol、data kind、source 和状态筛选。
  - 不读取当前可变的 `source_status` 表，也不把后续刷新状态回写到历史日报视图。
- `GET /api/v1/reports/{report_id}/reviews`
  - 返回该日报的 review 摘要列表。

### 6.3 Review 接口

- `GET /api/v1/reviews/{review_id}`
  - 返回经过校验的完整 review DTO。

### 6.4 错误 envelope

```json
{
  "error": {
    "code": "artifact_missing",
    "message": "The indexed report artifact is unavailable.",
    "request_id": "local-request-id"
  }
}
```

错误信息不得包含绝对路径、SQL、原始 provider response、API key 或堆栈。

## 7. 页面和交互

### 7.1 应用外壳

- 左侧导航：概览、历史日报、复盘、数据质量。
- 顶部上下文：当前日报日期、session、生成时间和只读状态。
- 小屏幕将侧栏收为抽屉，信息卡改为单列；核心事实不得依赖 hover 才能读取。

### 7.2 概览页

- 首屏先显示 `decision_status`、市场状态和最终动作；不把 heartbeat 运行状态混入日报语义。
- `executable=false` 必须显示文字标签“不可执行”，不能只使用灰色或禁用样式。
- 数据不足时直接显示阻断原因和证据缺口，不展示伪造的推荐卡。
- 候选摘要按报告固化顺序显示，不在前端重新排名。

### 7.3 日报详情

- 使用 Semi `Tabs` 或分区导航展示：动作、候选、市场、板块、数据证据、输入工件。
- 候选表使用 Semi `Table`，支持按固化字段筛选，不改变事实顺序的默认展示。
- 候选详情使用 `SideSheet`，展示指标、理由码、source gate、入场/压力/失效信息和 T+1 计划。
- 原始大对象默认折叠；用户可以查看格式化 JSON，但页面不得把绝对 raw error path 暴露出来。

### 7.4 复盘页

- 显示 review window、horizon、汇总计数和每个样本的结论；API 保留 `review_blocked` 原枚举，界面可显示中文“复盘阻断”，但不得改写返回值。
- `pending` 必须说明评价窗口未结束；不得与失败状态合并。
- 支持从 review 跳回对应日报和候选。

### 7.5 数据质量页

- 页面始终绑定一个明确的 `report_id`，展示该报告冻结的 source gate、`data_date`、`checked_at`、`last_success_at`、adjust 和受控错误摘要。
- 使用状态标签加文字说明区分 `available`、`unavailable`、`stale`、`conflict` 和 `single_source`。
- 支持按 gate key、symbol、data kind、source 和状态筛选；这些筛选只作用于选中报告的冻结证据。
- 当前可变的 DuckDB `source_status` 诊断页明确延后，不与历史证据混合。

## 8. Semi Design 使用约束

- UI 统一使用 `@douyinfe/semi-ui` 和 `@douyinfe/semi-icons`。
- 表格、筛选、Tabs、SideSheet、Tag、Banner、Empty、Skeleton、Toast 优先使用 Semi 组件。
- 不同时引入 shadcn/ui、Ant Design、Material UI 或另一套通用组件库。
- 只建立少量 Panfeng 语义组件，例如 `DecisionStatusTag`、`SourceGateBadge`、`EvidencePanel`；它们封装业务语义而不是复制 Semi 基础能力。
- 主题只覆盖品牌色、状态色、字体层级、圆角和密度 token，不大规模重写组件 CSS。
- 涨跌色必须配合正负号和文字，不能只靠红绿区分。

## 9. 前端状态和缓存

- 使用 TanStack Query 管理服务器数据、加载、错误、重试和缓存。
- 使用 React Router 管理 URL，使日报和 review 详情可直接定位。
- 不在首期加入 Redux、Zustand 或其他全局状态库；筛选条件进入 URL search params。
- 查询默认不做轮询。页面提供只读“重新读取本地工件”操作，只触发 GET 请求。
- API 返回不可变报告时可使用 ETag；相同工件允许浏览器缓存，列表接口使用短缓存或不缓存。

## 10. 图表延后规则

首期不引入 ECharts。当前 `report.json` 只包含市场和候选的标量指标，无法构造可审计的价格、均线或 K 线序列；计数信息优先使用 Semi `Statistic`、`Progress` 或表格直接表达。

未来只有在单独规格定义以下内容后才能引入 ECharts：

- 明确的只读时间序列 API 和 DTO。
- 序列来源、日期范围、adjustment、缺口和 source gate 规则。
- 禁止未来数据和跨报告证据污染的测试。
- 图表与原始 DTO 数值一致的验收用例。

## 11. 错误处理

- 页面级 API 失败使用 Semi `Banner` 或 `Empty`，保留重试入口。
- 非阻断的交互反馈使用 `Toast`。
- 工件缺失、schema 不支持和身份冲突分别显示，不统一成“加载失败”。
- 前端遇到未知枚举时显示“未知状态”及原值，不把它映射成 `ready`。
- FastAPI 记录本地结构化日志，但用户响应只包含受控错误码和 request ID。

## 12. 安全和本地运行边界

- 默认只绑定 `127.0.0.1`，CLI 不提供隐式 `0.0.0.0` 默认值。
- 生产态同源托管，不开启宽泛 CORS；开发态由 Rspack Dev Server 仅代理本机 `/api` 请求。
- 静态文件和工件加载都防止路径穿越与符号链接越界。
- OpenAPI 文档可以在本地开发模式启用；生产本地模式可以保留，但不得暴露敏感路径或调试异常。
- 不读取或返回 `.env`、API key、完整 provider error 或 raw response。

## 13. 测试策略

### 13.1 后端

- pytest 覆盖 repository 只读查询、游标分页、路径约束、schema/身份校验和错误脱敏。
- 使用临时 DuckDB 和最小不可变工件 fixture，不依赖生产数据库。
- 合同测试锁定 OpenAPI 关键 schema、枚举和错误 envelope。
- 回归测试证明 API 请求不会修改数据库或报告工件。

### 13.2 前端

- Rstest + Testing Library 覆盖状态语义、错误展示、筛选参数和候选详情。
- Mock Service Worker 提供固定 API fixture，覆盖 `ready`、`blocked`、`available`、`single_source`、`conflict`、`pending`、`review_blocked` 和空状态；fixture 必须注明字段所属 DTO，不能混用决策、source gate 和 review 枚举。
- Playwright 覆盖：打开最新日报、查看候选证据、切换历史日报、打开 review、查看数据质量、刷新页面保持 URL 状态。
- axe 或等价检查覆盖键盘操作、名称、对比度和非颜色状态表达。

### 13.3 端到端

- 使用临时数据库和 fixture 报告启动 FastAPI，再由构建后的前端访问。
- 验证服务仅监听 loopback、未知 report ID 返回受控 404、绝对路径不出现在响应中。
- Phase 3-7 的 Python 全量测试必须继续通过。

## 14. 交付与启动

- Python Web 依赖放入独立可选依赖组，避免核心 CLI 用户被迫安装 Web 依赖。
- 前端独立使用 `web/package.json` 和 lockfile。
- 开发入口分别启动 FastAPI 与 Rspack Dev Server；Rspack 将 `/api` 代理到本地 FastAPI。
- 生产构建生成 `web/dist`，FastAPI 从固定目录提供 SPA 静态文件。
- 提供项目自有启动脚本，使用固定 argv，不使用 shell 字符串拼接。

## 15. 验收标准

- 本机启动后可以浏览最新及历史日报、候选、review 和数据质量。
- 页面展示与对应 `report.json` / review JSON 在动作、状态、原因码和 T+1 字段上完全一致。
- 所有写操作接口均不存在，OpenAPI 中没有 POST/PUT/PATCH/DELETE 业务路由。
- 缺失、不可用、过期、冲突、单源、日期不一致和 pending/review-blocked 状态保持 fail-closed，不出现可执行动作升级或复盘提前结算。
- API 响应和 UI 不泄露绝对路径、密钥或完整 raw provider error。
- 后端、前端和端到端测试通过，现有 Python 全量测试无回归。
- 桌面和移动宽度均可读取核心状态，关键操作可用键盘完成。

## 16. 明确延后事项

- 在页面内触发 heartbeat、数据刷新或 review。
- heartbeat 运行状态和当前可变 source-status 监控。
- 价格、均线、K 线及其他依赖连续时间序列的 ECharts 图表。
- watchlist 和策略配置编辑。
- 局域网访问、认证和权限。
- 实时推送、轮询和通知。
- broker、订单或任何自动交易路径。

这些能力如需引入，必须单独设计权限、并发、幂等、审计和失败恢复合同，不能作为 Phase 8 首期的隐式扩展。
