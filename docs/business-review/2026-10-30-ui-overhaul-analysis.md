# UI 改版分析：换库决策 + 信息/可视化补全（2026-10-30）

> 背景：老大反馈界面丑、可视化弱、信息指标不完整。策略族批次已完成，
> 进入 UI 优化阶段。本文只做分析决策，不动代码；落地批次文档另立。
> 约束来源：批次 35（`09-batch-35-readonly-ui.md`）、TODO:784–801。

## 一、现状盘点（实测）

### 技术栈
| 层 | 现状 |
|---|---|
| 框架 | React 19.2 + react-router 7 + TanStack Query 5 |
| 组件库 | **Semi UI 2.102**（@douyinfe/semi-ui + semi-icons + semi-rspack-plugin）|
| 图表 | ECharts 6.1（echarts/core 按需引入，仅时序图一个组件）|
| 样式 | **手写 CSS 2248 行**（terminal.css 1228 + theme.css 1020）；Tailwind 4 装了但基本没用 |
| 构建 | Rspack + vendor 三分包（semi/react/echarts）+ performance 预算 |
| 测试 | rstest 57 + playwright 桌面/移动 20 + axe 无障碍 |

### 页面（8 个）
Overview（研究总览）、Decision（决策工作台）、DecisionTimeseries、Reports、
ReportDetail、Reviews、ReviewDetail、DataQuality。API 22 个 GET 端点
（v1 兼容 + v2 独立命名空间），前端消费 v1 兼容入口。

### "丑"的根因诊断
1. **两层皮打架**：Semi 默认中后台皮肤 + 2248 行手写 CSS 强行覆盖其内部
   class（`.semi-navigation-item`、`.semi-typography-*` 等）。覆盖越多样式
   越脆，视觉上"既不是 Semi 也不是设计系统"，这是丑的主因——不是 Semi
   库本身弱，也不是 AI 不会用。
2. **信息平铺无层次**：决策页号称全量展示，实际是"字段→Tag 墙"逐条平铺，
   候选的富数据（setup 逐条件、风险覆盖、结构流水）全部埋在「原始 DTO」
   折叠区里，主界面只剩少数标签。
3. **可视化只有 1 张图**：全站唯一图表是时序图（K线+VWAP+MA5/MA20+成交量
   +缺口+动作标记，做得规范），其余全部文字/Tag，零统计图、零状态矩阵、
   零时间轴。

## 二、换不换 UI 库：结论 = 换 antd 6

### 选项对比
| 方案 | 判断 |
|---|---|
| A. 留 Semi + 重做主题 | 成本中、上限低。问题正是"手写覆盖 CSS"，再来一遍主题层只是换一批覆盖规则 |
| **B. 换 antd 6（推荐）** | 见下 |
| C. shadcn/自研轻组件 | 上限最高但工作量大，与"研究终端只读面板"的定位和人手不匹配，不推荐 |

### 推荐 antd 6 的理由
1. **根治两层皮**：antd 6 全组件 CSS Variables + 语义化 classNames/styles，
   ConfigProvider token 一处定义设计系统（纸白底、A股红涨绿跌、等宽数字），
   基本不需要覆盖内部 class。
2. **组件契合信息密集终端**：Table（排序/固定列/合计）、Statistic、
   Descriptions、Timeline、Steps、Segmented、Tag 词表——正是本项目缺的
   数据展示密度。
3. **React 19 原生支持**：antd 6 要求 React ≥18，原生兼容 19，无需
   `@ant-design/v5-patch-for-react-19`（antd 5 才需要该补丁）。
4. **与 ECharts 同语系**：图表和组件视觉天然一致。
5. **AI 开发熟悉度**：antd 训练语料最多，后续 AI 迭代出错率最低（老大的
   直觉有道理）。

### 改造成本（如实列出）
- 换依赖：`antd@6` + `@ant-design/icons@6`（两者必须同版本族），删 Semi 三包；
  rspack cacheGroups `vendor-semi` → `vendor-antd`。
- AppShell + 8 个页面组件替换；terminal.css/theme.css 大部分删除，仅保留
  token 无法表达的少量布局。
- 测试更新：rstest 57 个用例的选择器/快照、playwright 20 个 e2e（现有
  `data-testid`/语义 role 尽量保留，可显著降低 e2e 改动）。
- 包体预算复核：semi css 392KB → antd 6 CSS variables 模式体积待实测，
  300KB/500KB 预算可能需按批次文档流程重新登记。
- 环境备注照旧：构建需 `env -u NODE_OPTIONS`（批次 35 已记录）。

## 三、信息补全：数据侧已经很富，是 UI 没露出

实测 2026-10-28 close 报告（`data/reports/v2/2026-10-28-close-*`），
候选对象直接携带以下**未被可视化**的字段：

| 数据 | 字段（candidate 内） | 建议呈现 |
|---|---|---|
| **setup 逐条件判定** | `setup_evaluation.conditions[]`（state=passed/failed/unknown、required、reason_code、evidence_refs） | 条件清单：三色状态 + 必需/辅助/否决分组 + reason code —— **最高优先级**，这是决策的核心可解释性 |
| 价格位族 | `entry_band`、`invalidation_price`、`trigger_price`、`chase_forbidden_above`、`current_price`、`atr_pct` | 价格位标尺图（横向水平线图，全部来自冻结数值，不重算） |
| 结构与阶段 | `structure_stage`、`signal_stage`、`structure_transition`、`transition_history[]` | Timeline/Steps 阶段流水 |
| 风险覆盖 | `risk_overlay`（action_before/after、evidence_families）、`top_structure`、`pressure`、`bearish_divergence`、`high_volume_stalling`、`acceleration_risk` | 风险卡 + 证据族标记 |
| 冲突裁决 | `conflict_resolutions[]`（winner、suppressed、resolution_rule、reconfirmation_conditions） | 胜出/被压制双列卡 |
| 入场纪律 | `no_chase`、`missed_low_risk_entry`、`starter_confirmation`、`suppressed_setup` | 显式纪律标记 |
| 账户 | `positions[]`（8 只全字段）、`budget_decisions[]`、cash/risk_budget | Statistic 卡 + Table |
| T+1 三场景 | `t1_plan.{high_open,flat_open,low_open}` | 三栏场景卡 |
| 板块 | `sector_state.sectors`（4 板块）+ 候选 `sector_stage` | 板块状态矩阵（色格） |
| 复盘 | ReviewSummaryCounts 七类计数 + 逐信号 review_result | 计数条形图 + 信号表 |
| 数据质量 | `source_gates`、data-quality rows + observations | 门禁状态矩阵（probe × 状态色块） |
| 决策历史 | `/api/v2/decisions` 列表（trade_date、session、status） | 每日决策状态时间轴条图 |

红线不变：以上全部**只消费冻结工件数值**；ECharts 不重算指标、不填补
缺失、不推断动作（TODO:785/798）；状态词表 unknown/partial/blocked/
watch/reject/executable 必须显式区分（TODO:790）。

## 四、落地路线（建议 4 个批次，照批次文档纪律走）

- **批次 A：换库 + 设计系统重建**。antd 6 引入、AppShell 重建、
  ConfigProvider token 定稿（色彩/字体/密度）、删旧 CSS、全页面替换、
  vendor 分包调整。验收：构建链全绿 + 包体报告 + playwright 双端全过。
- **批次 B：决策工作台重构**。候选卡升级（setup 条件清单、价格位、
  阶段流水、风险/冲突/纪律标记）、账户卡、T+1 三场景。信息分层：
  市场→板块→候选→持仓→执行→审计。
- **批次 C：可视化四件**。价格位标尺图、板块状态矩阵、复盘统计图、
  数据质量门禁矩阵、决策历史时间轴。
- **批次 D：总览收口 + 回归**。Overview 重做（真 KPI 语义而非 3 个计数）、
  全站 e2e + axe 复跑、包体与性能预算复核。

每个批次先写批次文档（含文件清单），红灯→绿灯，UI 通过不关闭任何业务待办。

## 补充（2026-10-30 下午，老大追问后实测）：策略族研究层完全没有 UI，也没有 API

### 实测结论
1. **dashboard API 零覆盖**：22 个 GET 端点里没有任何 factor / rotation / ml /
   event-intraday 端点。`panfeng/dashboard/api.py` 无相关引用。
2. **三族候选不进每日决策报告**：2026-10-28 close 报告 8 个候选
   `strategy_id` 全部是 `watch_or_reject`（基线族 1.0.0）。因子/轮动/ML
   是平行观察层，走独立 CLI 工件（`tools/factor_daily_report.py`、
   `rotation_ranking.py`、`rotation_drilldown.py`、`run_ml_readiness.py`、
   `build_event_intraday_plan.py`），落在 `data/reports/factors/<date>/`、
   `data/reports/rotation/<date>/` 和 evidence 目录。换 UI 库解决不了这块
   ——**必须先加后端只读端点**，前端才有东西可画。
3. 工件自带 research_only / offline / content_digest / schema_version，
   与 v2 决策工件同款 fail-closed 纪律，新端点可直接复用批次 35 的
   校验模式（摘要校验、路径约束、GET-only）。

### 工件里有什么（实测 2026-10-21/22 样本）
| 族 | 工件 | 内容 |
|---|---|---|
| 因子族 | `factors/2026-10-21/ranking.json` | **5360 行 × 12 因子**（momentum_20/60/120d、relative_strength_20d、volatility_20d、liquidity_20d、pe_ttm、pb_mrq、ps_ttm、revenue_yoy、net_profit_yoy、roe_weighted）+ 6 因子百分位 + 逐行 evidence_status；rejected_counts（insufficient_history 220）；blocked_reason |
| 轮动族 | `rotation/2026-10-22/industry-ranking.json` | **333 行业 × 维度值/百分位/rank/tier/reason_codes**；coverage（334 指数在库）；rotation_replay：equity_curve 1157 点、trades 530 笔、total_return -47.3%、max_dd 62.6%、调仓 56 次、turnover 96.7；composite_score=None（v2.1 设计）+ scope_note 原文 |
| 事件日内族 | Task 0 硬门判定 + Task 1-6 时间门 | 无日更工件；UI 只适合做"门状态板"（哪些门未开、缺什么数据） |
| ML | ml-readiness json（evidence 内） | 3 折 OOS AUC 0.5155 < 0.52 门、model_status=research-only、registry 永不 eligible |

> ⚠️ 2026-11-14 更正：本行是 22 只样本那次运行的读数。当前端点实际读取的冻结
> 工件为全市场 rank 运行（`ready=true`、`auc_mean=0.563`、AUC 门已过，未过项
> `top_quantile_lift`），`passed=false`、`rows=[]`、research-only 不进决策链的结论
> 不变。详见 `docs/v2/implementation-plan/evidence/batch-50-ml-rank-2026-10-22/report.md`
> 开头「口径更正」。

### 建议新增页面（独立"策略族研究"区块，四 tab）
1. **因子截面**：按日期 top-N 表（因子值 + 百分位热力格）、单因子分布
   直方图、个股 12 因子雷达/横条（percentile 缺失就是缺失，不重算）、
   rejected/blocked 计数与 evidence_status 过滤。5360 行不全推给前端，
   API 支持 top-N / 排序 / 过滤 query 参数。
2. **行业轮动**：tier 热力矩阵（333 行业 × 维度百分位）、tier 分布统计、
   replay 资金曲线 + 回撤、trades 明细表；composite_score=None 与
   scope_note（"行业指数是研究锚不可交易"）**逐字展示**，不做美化。
3. **事件日内**：Task 1-6 门状态板（时间门、缺失数据清单）。
4. **ML 就绪**：状态卡（AUC、门阈值、model_status、registry 状态），
   模型未启用前不做复杂图表，别过度设计。

### 路线修订
- 包体预算复核**从验收中移除**（老大拍板不管包体积）。
- 新增 **批次 C-1（后端）**：dashboard API 增加策略族只读端点
  （factors ranking / rotation ranking+replay / ml readiness / event 门状态），
  复用 fail-closed 校验与 GET-only 守卫，openapi 重导出 + schema 同步 +
  对抗测试（照批次 35 模式：摘要不符 422、路径穿越 422、写拒绝 405）。
- 批次 C（前端可视化）扩容：加入上述四 tab；依赖 C-1 先行。
- 其余批次不变。

## 补充二（2026-10-30，老大追问"走势预测类图表"）：全库可可视化资产总清单 + 对预测图的立场

### 关于"走势预测"：如实说
别的量化平台那种"AI 走势预测曲线"，绝大多数是**不可证伪的营销图**——
画一条未来区间，既没有可复盘的判定标准，也不能审计"上次预测对了没"。
本项目灵魂是 fail-closed + 可审计 + PT-1"不为凑信号放宽任何 gate"，
画一条假预测线等于自砸招牌。但项目里有大量**可证伪的预测力证据**可以
画出来，比预测线有价值：

| 可视化 | 数据源（已实测存在） | 性质 |
|---|---|---|
| **次日三场景推演**（高开/平开/低开各该怎么应对） | `t1_plan.high_open/flat_open/low_open`，逐字文案已在决策包里 | 前瞻推演，条件明确 |
| **到价触发图**：入场带/触发价/失效位/禁追位叠加时序图 | candidate 的 entry_band、trigger_price、invalidation_price、chase_forbidden_above + 时序契约 | "到哪才动手"的可审计前瞻标注 |
| **历史预测力统计**：按结构阶段/setup 统计 1/3/5 日 MFE/MAE、胜率、盈亏比、次日开盘分布 | P2-7 复盘工件（`data/reports/v2/p2-7-scans/` 每日）+ reviews 逐信号判定（confirmed/missed/false_positive） | **可审计版的"走势预测"**：这类 setup 历史上接下来平均怎么走、预测对了多少次 |
| **止损五基线净值对比**（生产策略 vs 固定2%/3%/破MA5/破MA20/纯日线失效） | `stop-baseline-replay-2026-10-22/replay-results.json`（per_baseline_summary + per_position_results，95 笔真实入场） | 回放曲线，直接画 |
| **walk-forward 分段回测**净值曲线 | `walk-forward-2026-10-16/report.json`（五段 2024-01~2026-09） | 回测曲线 |
| **paper 账户净值/成交时间轴** | `data/reports/v2/<date>-paper/paper_round.json`（10-22 起每日） | 逐日累积，样本会越来越有用 |
| **行业指数走势图**（333 个）+ 上证 MA20/MA60 状态带 | `index_daily_bars`（批次 45 已扩到 333）、`daily_bars` | 行情图，数据全在库 |
| **退潮段/沉默期标注** | silence-window 工件口径（收盘<MA20 且 MA20 下行，70 段统计） | 指数走势图上叠退潮段色带 |
| **否决归因/趋势段归因** | rejection-attribution、trend-regime-attribution evidence | 桑基/堆叠条图 |
| **ML 概率 rank 历史输出** | ml-readiness | **如实声明：模型未过 OOS 门（0.5155<0.52），research-only 永不 eligible，没有真实历史输出可画**；过门启用后此图才生效（⚠️ 文案已于 2026-11-14 更正，见下方注记） |

> ⚠️ 2026-11-14 更正：上一行「未过 OOS 门（0.5155<0.52）」是旧运行的表述。
> 当前冻结工件 `auc_mean=0.563`、AUC 门已过，未过的是判别力审查的
> `top_quantile_lift`；**`rows=[]` 没有真实历史输出可画**这一点不变，图仍不生效。
> 前端置顶红字已改为由响应字段驱动（`web/src/pages/ResearchPage.tsx`），不再硬编码
> 会过期的结论；具体读数见 batch-50 report.md 开头「口径更正」。

### 全库资产补遗（除四族外，此前分析漏列的）
- operations_metrics（迁移 017）：运维指标卡
- position_state_history（007）/ stop_state_history（019）：持仓状态机与
  止损状态流水 Timeline（当前 paper 空仓，有持仓后生效）
- 筹码（011，P2-3 已完成）、情绪（015）、研究论点/板块观点（014）：
  库表在，做 UI 前需逐一确认数据面非空再决定上不上卡片

### 修订后批次 C 的可视化总清单
决策链侧（条件清单/价格标尺/阶段流水/风险冲突卡）+ 策略族四 tab
+ 回测回放曲线组（止损五基线、walk-forward、轮动 replay）+ paper 净值
+ 行业指数行情与退潮段标注 + 复盘统计图 + 数据质量矩阵。
每一块都标注数据来源工件与 fail-closed 口径，缺口如实显示 unknown，
不预测、不插值、不重算。

## 补充三（2026-10-30，全库盘点）：已实现但前端无接口的完整清单

### 盘点方法
只读连接 `data/panfeng.duckdb` 列出全部 60 张表及行数；grep dashboard
代码确认其直接读库的表；抽样解析各工件 JSON 字段。只列**有真实数据**
或**工件已存在**的项，空表单独声明。

### 事实：dashboard 直接读库的只有 4 张表
`report_runs`、`minute_bars`、`daily_reviews`、`signals`。
其余全部走 v2 决策工件 JSON。以下是有数据但零暴露的表（实测行数，2026-10-30）：

| 表 | 行数 | 可视化 | 建议端点（GET，全部只读） |
|---|---|---|---|
| daily_bars | 5,771,688 | watchlist 个股日线 K + 库内均线 | `/api/v2/market/daily-bars/{thscode}?limit=` |
| index_daily_bars | 388,313 | 333 行业/宽基指数走势 + 退潮段色带（口径服务端算好或工件透传） | `/api/v2/market/index-bars/{thscode}` |
| fund_daily_bars | 4,666 | ETF 行情（轮动备选） | `/api/v2/market/fund-bars/{thscode}` |
| limit_up_pool / limit_down_pool | 2,195 / 370 | 涨跌停池按日热力/计数 | `/api/v2/market/limit-pools?date=` |
| suspension_events | 41 | 停牌标记（并入行情图/数据质量页） | 同上组 |
| sector_snapshots / sector_memberships / sector_views | 3,205 / 10,282 / 48 | 板块状态、成分映射、板块观点 | `/api/v2/sectors?date=` |
| sentiment_snapshots | 17 | 市场情绪卡 | `/api/v2/market/sentiment?date=` |
| indicator_snapshots | 136 | 候选完整指标卡（布林全族/ATR/量价/VCP/锚定 VWAP/顶部结构，比决策包露出的全） | `/api/v2/indicators/{thscode}?date=` |
| valuation_snapshots | 5,580 | 估值截面（并入因子族页） | 并入 `/api/v2/research/factor-ranking` |
| stock_universe | 5,580 | universe 规模（并入数据质量页） | 并入 `/api/v2/ops` 组 |
| source_status + source_status_history | 735 / 11,808 | **数据源健康时序图**（staleness/失败率历史——数据质量页现在只有当日快照） | `/api/v2/ops/source-status?window=` |
| operations_metrics | 42 | 运维指标卡 | `/api/v2/ops/metrics` |
| report_runs | 136 | 运行史时间轴（轮次状态/耗时） | `/api/v2/ops/runs` |
| holding_accounts / position_lots / portfolio_transactions / lot_consumptions | 2 / 8 / 43 / 21 | **paper 账户交易流水 + 仓位批次表** | `/api/v2/account/transactions`、`/api/v2/account/lots` |
| fact_provenance / raw_ingestions | 655K / 14K | 不上明细 UI；数据质量页可加聚合计数（可选） | （可选聚合） |

### 工件有但零接口的（汇总，含前两节已列）
| 工件 | 位置 | 端点 |
|---|---|---|
| 因子截面排名（5360 行 × 12 因子） | `data/reports/factors/<date>/ranking.json` | `/api/v2/research/factor-ranking?date=&top=` |
| 行业轮动排名 + replay | `data/reports/rotation/<date>/industry-ranking.json` | `/api/v2/research/rotation-ranking?date=` |
| 止损五基线回放 | evidence/stop-baseline-replay-2026-10-22/replay-results.json | `/api/v2/research/stop-baseline-replay` |
| walk-forward 分段回测 | evidence/walk-forward-2026-10-16/report.json | `/api/v2/research/walk-forward` |
| ML 就绪度 | evidence 内 ml-readiness json | `/api/v2/research/ml-readiness` |
| 事件日内族门状态 | event-family/data-feasibility | `/api/v2/research/event-gates` |
| paper 轮报告（fills/pnl/settlement/reconciliation） | `data/reports/v2/<date>-paper/paper_round.json`（10-22 起每日） | `/api/v2/account/paper-round?date=` |
| P2-7 状态抖动扫描 | `data/reports/v2/p2-7-scans/<date>/` | `/api/v2/reviews/anomalies?window=` |
| 否决归因 / 趋势段归因 / 沉默期口径 | evidence 三目录 | `/api/v2/research/attribution/{kind}` |

### 需要新增后端计算的（唯一一项，口径须走批次验收）
- **复盘聚合统计**（1/3/5 日 MFE/MAE、胜率、盈亏比、次日开盘分布）：
  复盘工件有 outcome_close/outcome_date/evaluation_window 但**没有 MFE/MAE
  字段**（实测确认）。需在 C-1 加服务端只读聚合查询（数据源 = 复盘工件
  outcome + daily_bars），口径用测试钉住——这是新计算逻辑，照红灯→绿灯走，
  前端仍不重算。

### 空表如实声明（0 行，不做端点或端点显示"暂无数据"）
research_theses、chip_source_observations、position_state_history、
stop_state_history、position_profiles、industry_index_meta、etf_meta、
industry_etf_map、portfolio_annotation_revisions。其中持仓/止损状态历史、
研究论点、筹码观测在真实持仓/数据接入后自动有数，端点可预留但 UI 显示
空态，不造假。

### C-1 端点批次内的纪律
- 全部 GET-only（client.test.ts 源码级守卫覆盖新端点）；
- 工件端点复用批次 35 fail-closed 校验（sidecar 摘要、路径约束、research_only/
  offline 标志校验，篡改 422）；
- 库表端点强制 limit/date 参数（daily_bars 577 万行绝不全量）；
- 退潮段/结构标记等派生口径在服务端按已冻结定义算好透传，前端零计算；
- openapi 重导出 + schema.d.ts 同步 + 对抗测试（照批次 35 的 22 条模式）。

## 五、一句话结论

丑不是 Semi 弱，是"默认皮肤 + 2200 行覆盖 CSS"两层皮打架 + 信息全平铺；
换 antd 6 顺带重建设计系统（React 19 原生兼容），决策链侧把已冻结的
条件/价格位/阶段/风险数据用条件清单、价格标尺、状态矩阵露出来；
策略族研究层（因子 5360 行截面、轮动 333 行业排名+回放、ML/事件门状态）
目前连 API 都没有，要先补只读端点再上四个研究 tab——这是本次改版里
信息增量最大的一块。
