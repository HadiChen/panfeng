# 批次 56：决策工作台重构（批次 B）

> 依据：`docs/business-review/2026-10-30-ui-overhaul-analysis.md` §四 批次 B。
> 前置：批次 55（`4983f8c`）—— antd 6 迁移完成、验证链全绿。
> 后续：批次 C-1（策略族只读端点）→ C（可视化）→ D（总览收口）。

## 一、范围与问题

当前 DecisionPage 只露出 v2 决策包的一小部分（实测 2026-10-30 intraday
工件对照）：候选只有表格一行（标的/策略/阶段/风险/理由），setup 条件清单、
价格位、阶段流水、风险标记、持仓、预算决策、每标的执行计划、行为纪律提醒、
结构化冲突处置全部沉在 JSON dump 里。

**大部分是纯前端**：候选嵌套（setup_evaluation/risk_overlay/risk_snapshot/
structure_snapshot/transition_history/evidence）与 account_constraints
（positions/budget_decisions）经后端 `dict[str, Any]` 原样透传。
**两个小后端增量**（工件有、DTO 未透传，fail-closed 缺省空，绝不补值）：
`execution_plans`（每标的执行计划）与 `pipeline_stage`。

信息分层按 市场 → 板块 → 候选 → 持仓 → 执行 → 审计 重排。

## 二、页面信息架构（重排后）

1. **Hero 摘要**（保留现有语义，补 `pipeline_stage`、`source_dates`）
2. **市场与板块卡**：market_state + `sector_state.sectors` 逐板块 stage
   徽章（现仅露全局 stage）+ facts `time_context`
3. **候选卡列表**（主菜，替代表格行展开为逐候选卡片）：
   - 身份：code/name/candidate_id、strategy_id@version、role、
     classification（resolved vs 原始并列，不同才双显）
   - **setup 条件清单**：`setup_evaluation.conditions[]`
     （name / state / required / reason_code / evidence_refs 计数）+
     required[]/supporting[]/veto[]/t1_required + setup_status
   - **价格位**：current_price / pressure / invalidation /
     trigger_price / chase_forbidden_above / entry_band（缺失即"未提供"）
     + ma5 / atr / atr_pct / volume_ma5 技术上下文
   - **阶段流水**：candidate.transition_history[]（stage/transition/rule）
     + structure_snapshot（rule/transition/trigger_price）
   - **风险/纪律标记**：risk_overlay（overlay / hard_veto /
     action_before→action_after / reason_codes）+ risk_snapshot
     （top_structure / high_volume_stalling / bearish_divergence /
     acceleration_risk）+ no_chase / missed_low_risk_entry
   - 证据条目：evidence[]（kind/status/confidence/is_hard_constraint）
4. **持仓卡**：`account_constraints.positions[]` 表
   （symbol/role/total_quantity/sellable/locked/strategy_id/lot_ids 计数）
5. **预算决策卡**：`account_constraints.budget_decisions[]` 表
   （symbol/status/proposed_quantity/cash_delta/exposure_delta/
   binding_cap/reason_codes）
6. **执行计划卡**：`execution_plans[]` 每标的 plan 结构化
   （action_type/order_side/size/entry_band/pressure/invalidation/
   trigger_price/no_chase/position_ratio/strategy_conditions 三清单/
   next_day_plan/reason_codes）；顶层全局 execution_plan 保留
7. **T+1 三场景卡**：t1_plan 的 high_open/flat_open/low_open 逐卡
   直显字符串（fail-closed：工件就是简版字符串，不猜结构不美化）
8. **审计区**：
   - conflict_resolutions 结构化卡（symbol/resolution_rule/
     winner.action_type+classification/reconfirmation_conditions/
     suppressed 计数），替换现有 JSON dump
   - behavioral_reminders 卡（kind/trigger/counter_evidence/证据引用）
   - review_hooks 结构化（status/review_id/reason_codes）
   - 全局 transition_history 时间轴（from→to/at）
   - data_integrity.facts（items 计数 / time_context / manifest 与
     universe digest）；canonical_objects 计数与类型分布

## 三、文件清单

| 动作 | 文件 |
|---|---|
| Modify | `panfeng/dashboard/decision_schemas.py`（DecisionDetail 增 `execution_plans`/`pipeline_stage`，缺省空/None） |
| Modify | `panfeng/dashboard/decision_api.py`（`_detail` 透传两字段） |
| Modify | `tests/test_dashboard_decision_api.py`（后端透传测试，红灯→绿灯） |
| Modify | `web/openapi.json`（`tools/export_dashboard_openapi.py` 重导出） |
| Modify | `web/src/api/schema.d.ts`（`pnpm api:types` 重生成） |
| Create | `web/src/components/decision/SetupConditionList.tsx` |
| Create | `web/src/components/decision/PriceLevels.tsx` |
| Create | `web/src/components/decision/StageTimeline.tsx` |
| Create | `web/src/components/decision/ConflictResolutionCard.tsx` |
| Create | `web/src/components/decision/*.test.tsx`（每组件配对） |
| Modify | `web/src/pages/DecisionPage.tsx`（信息架构重排 + 新卡接线） |
| Modify | `web/src/pages/DecisionPage.test.tsx`（新断言，旧断言不放松） |
| Modify | `web/src/test/fixtures.ts`（按真实工件形状**增补**字段：setup_evaluation/positions/budget_decisions/execution_plans/behavioral_reminders/candidate transition_history/sectors/pipeline_stage；现有字段与断言零改动） |
| Modify | `web/src/styles/app.css`（候选卡/价格位/流水/审计样式） |
| Modify | `web/e2e/decision-dashboard.spec.ts`（新增结构化断言） |

纪律：fixture 以 `data/reports/v2/2026-10-30-intraday-*/report.json` 为
真实样本形状，数值期望由测试内独立复算；缺失字段一律渲染"未提供"，
不造兜底语义；状态词表 aria-label 逐字不变。

## 四、验收标准

1. 上述已实现未露出字段全部有结构化展示（不再只有 JSON dump）；
   JSON dump 保留在"原始 DTO"tab 作为审计兜底。
2. fail-closed：任一嵌套字段缺失/类型不符 → "未提供"，页面不崩、
   不猜默认值（测试覆盖：空 candidates、缺 setup_evaluation 的候选）。
3. 后端透传：真实工件含 `execution_plans`/`pipeline_stage` 时 API 返回
   原样内容；缺省工件返回空列表/None（后端 pytest 覆盖）。
4. 验证链全绿：后端 pytest（decision api 相关）→ rspack build →
   rstest（全过）→ tsc -b --noEmit → biome check → playwright 双端
   全过（axe serious/critical 零违规，GET-only 双守卫原样通过）。
5. 现有 e2e/单测语义断言（`决策状态 部分可用`、`不可执行`、候选序等）
   原样通过；新增内容有对应断言（红灯→绿灯）。
6. UI 通过不关闭任何业务待办（TODO:801 纪律）。

## 五、边界

- 价格位**标尺图**、板块热力矩阵等图形化属批次 C，本批只做结构化
  数字/徽章/时间轴（DOM 形式）。
- T+1 三场景只是直显，不做场景推演（无后端字段支撑）。
- 不新增任何 API 请求；不引入新依赖。

## 六、执行记录与验收（2026-10-30）

| # | 验收项 | 结果 |
|---|---|---|
| 1 | 结构化露出（setup 条件/价格位/阶段流水/风险标记/证据/执行计划/T+1/持仓/预算/审计） | ✅ |
| 2 | fail-closed：缺字段渲染"未提供"（单测覆盖空 candidates + 缺 setup_evaluation） | ✅ |
| 3 | 后端透传 execution_plans/pipeline_stage（缺省空/None，红灯→绿灯 2 用例） | ✅ |
| 4 | 验证链：pytest **3464 passed**（8m03s）→ rspack build → rstest **72/72** → tsc → biome → playwright **20/20**（axe serious/critical 零违规，GET-only 双守卫通过） | ✅ |
| 5 | 旧语义断言逐字保留（`决策状态 部分可用`/`不可执行` 等） | ✅ |
| 6 | UI 通过不关闭业务待办 | ✅ |

### 执行中修复的存量缺陷（批次 55 遗留，非本批引入）

批次 55 验收只跑了 dashboard.spec（12 passed），本批跑全量 20 用例后
暴露 5 个存量失败，逐一定位修复：

1. **antd 6 Select 的 ARIA 镜像节点**：可见选项 `.ant-select-item-option`
   不再带 `role="option"`，role 移到 width/height=0 的隐藏镜像 listbox。
   `getByRole("option")` 命中零尺寸节点 → "element is not visible"。
   修复：e2e 改用 `.ant-select-dropdown:not(.ant-select-dropdown-hidden)
   .ant-select-item-option` 按 label 点击（`pickSelectOption` 助手）。
2. **antd 6 Select 选中值不在 input.value**：显示在
   `.ant-select-content` 文本里（input 仅搜索框）。旧断言
   `combobox).toContainText("收盘")` 读 input.value 恒空 → 改对
   `data-testid` 容器断言。功能本身正常（应用筛选 URL 正确）。
3. **DatePicker 聚焦即弹日历**：`.fill()` 弹出的日历面板盖住下方
   Select（拦截 th 表头）→ 测试在填完日期后 Enter 提交并关闭面板
   （Escape 会丢弃未提交文本）。
4. **移动端 page-stack flex 撑破**：`.ant-space-item`（min-width:auto）
   被宽表格内容撑到 568px，整页横向溢出且按钮不可点 → CSS 归零
   `.page-stack > .ant-space-item { min-width: 0 }` + 候选表格包
   `.table-scroll-region`（max-width:100% + overflow-x:auto + tabIndex，
   同批次 56 候选卡滚动模式）。
5. **决策抽屉遮罩拦截 tab 切换**：证据 SideSheet 打开后未关闭 →
   e2e 断言后按 Esc 关闭再切 tab。

### a11y 收口

- 带 aria-label 的区块 div 一律改 `<section>`（有名称即隐式 region，
  `aria-label` 合法，替代 `div role="group"` 被 biome
  useSemanticElements 建议的 fieldset 方案）。
- 冻结工件行 key 从 index 改内容摘要（`JSON.stringify(item)`）：
  内容即身份、永不重排，消除 noArrayIndexKey。
- 新增 4 处 `.decision-candidate-section` 与 `.table-scroll-region`
  的 `tabIndex={0}`（axe scrollable-region-focusable，同批次 55 pre 模式）。
