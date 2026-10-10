# P0-1 / P0-2 收口审计

老大问「P0-1、P0-2 还有很多没打钩，怎么回事」。这份证据回答两件事：每条到底是
**已实现只是没勾**还是**真缺口**，以及据此勾掉的每一条的依据是什么。

结论先说：**两种都有，而且真缺口比预想的多。** 不是"文档滞后"一句话能盖过去的。

---

## 一、按 TODO 条目逐条审计

### P0-1 打通唯一的 v2 端到端生产链

| TODO 行 | 条目 | 判定 | 依据 |
|---|---|---|---|
| 70 | 唯一编排服务，九层固定顺序 | **部分** | 主链 `v2_pipeline.py:684 run_minimal_v2_pipeline`；缺「指标与状态」层与「复盘与生命周期」层 |
| 71 | 心跳 / CLI / FastAPI 复用同一服务 | **部分** | 心跳 `automation/heartbeat.py:911`、CLI `tools/v2_decision.py:19` 都走 `run_v2_decision`；dashboard 只读工件 ✔；但 `tools/decision_report.py:57` 绕开主链直接从外部 manifest 铸造 bundle |
| 72 | 禁止下游反向修改上游 | **部分** | 未发现写回 market_state / sector_state / structure_stage；但 `v2_pipeline.py:1059`、`1126→921` 由组合层与预算层写回候选字典 |
| 73 | 策略运行时不碰账户 | **已实现** | `panfeng/strategies/` 全部模块零 ledger / account 引用 → 已勾，钉在 `tests/test_p0_1_layer_boundaries.py` |
| 74 | 组合与持仓层是账户动作唯一汇总入口 | **已实现（2026-10-09）** | 行为层面已满足：`position_actions` 是主链唯一账户动作出口、全部经 `ActionPlan` 契约构造，由唯一生成点 `v2_pipeline::_cover_and_resolve_candidates` 汇总；钉死于 `tests/test_p0_1_position_action_single_source.py`；`ActionPlan` 工厂文件级 relocation 至 portfolio 模块为非行为化后续 |
| 75 | 报告层只序列化最终裁决 | **已实现** | `reports/decision_bundle.py:135` 只校验+冻结，`:88-99` 反而收紧；报告层不联网、不反向依赖策略/组合层 → 已勾，钉在同一测试文件 |
| 76 | 运行时状态机覆盖八阶段 | 已勾（**本次发现实际不可达**） | 见第二节 |
| 77 | 阶段失败保留失败位置 / 原因码 / 输入引用 / 已完成事实 | **已实现（2026-10-09）** | 各层失败均降级为 PARTIAL 并显式记录 `failed_stage`、保留候选/证据/阶段历史、不伪造后续阶段；报告层兜底由 #85 的报告阶段 try/except 补上；钉于 `tests/test_p0_1_stage_failure_pinned.py` + `tests/test_p0_1_stage_progression.py` |
| 78 | 四种模式走同一主链 | **部分** | `mode` 在三处校验，但主链内零分支；`offline` / `review` 从任何入口都不可达（`heartbeat.py:42`、`v2_decision.py:21` 只接受 preopen/intraday/close） |
| 79 | 盘前 / 盘中 / 收盘门禁与冻结 | **未实现** | v2 链不产 `CandidateClassification`（全仓除测试外零引用），盘前不要求 intraday 证据，结构上无法阻止盘前输出可执行买入 |
| 83 | 真实工件四 ID 可追踪 | **已实现（2026-10-09）** | `run_heartbeat` 现为 v2 决策层写出显式 step，携带 `report_id`(==run_id) / `candidate_ids` / `action_plan_ids`，四 ID 在工件内自洽可串联；钉于 `tests/test_p0_1_heartbeat_step_traceability.py` |
| 84 | 心跳 / CLI / API 语义一致 | **已实现（2026-10-09）** | 新增 `tests/test_p0_1_three_entry_consistency.py`：CLI 与心跳（offline 回放）经唯一 `run_v2_decision` 产出字节一致 `report.json` 且 `report_id==run_id`；dashboard 只读投影层对同一 `report_id` 投影与主链产物一致且可关联；牙齿测试钉死两入口无并行决策逻辑 |
| 85 | 注入任意阶段异常后停在正确阶段 | **已实现（2026-10-09）** | 新增 `tests/test_p0_1_stage_failure_pinned.py` 补组合/预算/T+1/报告四层注入，钉死 `partial`+`failed_stage`+不伪造后续阶段；报告阶段原整轮崩溃，已加 try/except 降级为 PARTIAL（见 #77）；候选/风险层注入测试已存在 |
| 86 | 离线断网验证 + 报告不联网 | **已实现（2026-10-09）** | 新增 `tests/test_p0_1_offline_no_network.py` 钉住 offline+`refresh="none"` 心跳零网络抓取（执行器调用 0 次）且本地产出 `report.json`；`offline` 入口已于 2026-10-08 放开；报告层不联网由 `tests/test_research_only_invariants.py` 钉住 |

> 注：上表「判定」列为 **2026-10-08 初判快照**。截至 2026-10-09，P0-1 第 70 / 71 / 72 / 78 / 79 行已按**第六节**收口（指标与状态层、复盘与生命周期层、组合/预算层写回候选、offline/review 入口可达、候选时效分类均闭合），其中第 71 行「决策逻辑唯一收敛于主链」亦已成立（closure §6.1）。对应的 TODO.md 勾选已同步更新：第 71 行由 `[ ]` 改为 `[x]`。未勾项（74 / 77 / 83 / 84 / 85 / 86）均为**真实缺口**，非漏勾，每条已在 TODO.md 补「为何未勾」的引用。

### P0-2 建立唯一规范领域契约

| TODO 行 | 条目 | 判定 | 依据 |
|---|---|---|---|
| 92 | 唯一版本化契约模块 + JSON Schema | **部分** | `ActionPlan` / `SignalEvidence` / `SourceGate` / `RiskAssessment` / `ReviewRecord` / `StrategyCandidate` / `PositionLot` 均有 draft-2020-12 schema（`contracts.py`，钉在 `tests/test_p0_2_dto_schemas_and_roundtrip.py::test_all_schemas_present_and_closed`） |
| 93 | 交易设定统一指 `setup` | 待核 | — |
| 94 | 删除或显式适配重复 DTO | 部分 | `ActionDirective = ActionPlan` 已合并（已勾）；v1 适配器仍在 `reports/compat.py` |
| 102 | 统一证据类型 | **本次补上** | 新增 `contracts.py::EvidenceKind`，`SignalEvidence.kind` 从自由字符串收敛为闭合枚举 → 已勾 |
| 105 | `research_thesis` 完整字段 | **已实现** | `research.py:30` 十字段齐全 → 已勾 |
| 106 | `sector_view` 完整字段 | **已实现** | `research.py:97` 齐全且绑定 thesis / 版本 / as_of / generated_at → 已勾 |
| 107 | `strategy_candidate` 完整字段 | **部分（DTO 已落地；主链投影已规范化、分区消费方已迁移，2026-10-10）** | 规范 `StrategyCandidate` 已落地（`contracts.py`，schema + 测试齐全）。主链投影（`build_v2_candidates_from_signal_input`）已补齐规范必需键并完成归位：`object_type` / `symbol` / `strategy_version`（取自 registry，降级哨兵 `watch_or_reject` 无版本记 `0.0.0`）/ `signal_stage` / `trade_date`（行级缺失回退 payload 顶层）/ `generated_at`（新参数，缺省确定性回退 trade_date UTC 午夜，保证回放字节稳定；存 ISO 字符串保证 JSON 可序列化）/ 空 `evidence_refs` 合成可追溯 `fact:signal_input:*` 引用 / `setup` mapping（`setup_type`/`setup_status`/`setup_evaluation`，preregistration 绑定校验已适配从 mapping 取 `setup_type`）/ `structure_snapshot` / `risk_snapshot`（risk 层实际评估的输入字段）。主链候选 dict 现可直接 `StrategyCandidate.from_dict`（dict 是带扁平旧键的运营超集；schema 的 `additionalProperties: False` 描述纯规范投影，主链 dict 不经 schema 校验）。`deserialize_decision_bundle_payload` 已纳入 `strategy_candidates`→`StrategyCandidate`（旧产物按设计拒绝严格解析）。**消费方迁移（批次 3）**：`validation/paper_evidence` 身份读取经规范 DTO（旧产物回退扁平键）、范围回退适配 setup mapping（修复批次 2 引入的静默退化）、`web/e2e` fixture 规范化并修正 `classification` 装时效值的混装（TODO:95 禁止）；dashboard 透传层保持 dict（无键级业务判断）。其余"68 处消费"读的是 signal-scan / opportunity_pool / v1 日报旁路产物（另一种产物形态），其规范接入属 P0-3+ 范畴。**批次 4（2026-10-10，TODO:109 收口）**：候选投影补 `transition_history`（stage/transition/rule）、`action_strength`（无生产信号源，显式 `None` 不伪造）、`source_gate`（`source_gate` 参数入口就绪；run 级 gate 已由 bundle data_integrity 与 `ActionPlan.source_gate` 携带，候选级暂不冗余填）——TODO:109 全字段清单在主链投影上齐备，已勾 |
| 108 | `signal_evidence` 公共字段 | **已实现（DTO 层）** | `contracts.py:345` 十一字段齐全，缺失必须 unknown → 已勾。**但生产零构造点**，见第三节 |
| 109 | `SourceGate` 完整字段 | **已实现** | `contracts.py:416` 十字段齐全 → 已勾。口径说明：TODO 提到的原始 `ok` 在 v2 契约里规范为 `available`，不是缺失 |
| 110 | `holding_account` / `position_lot` | **已实现（DTO 层，2026-10-09）** | 规范 `PositionLot`（统一字段 + transaction_id / source_action_id / reconciliation_source / reconciliation_status 交易与对账追溯，`cost_basis` 仅盈亏管理）与规范 `HoldingAccount`（自 portfolio 层原样搬迁至契约入口，Decimal 金额域，`to_dict` 字节兼容保证持久化 content_hash 不失效）均已落地，schema + 反例测试钉在 `tests/test_p0_2_dto_schemas_and_roundtrip.py`，单一入口断言通过。主链接入（主链持仓分区从 dict 换为规范 DTO）为独立收口 |
| 111 | `review_record` | **部分（DTO 已落地，未接入主链）** | 规范 `ReviewRecord` 已落地（`contracts.py`，含 candidate_id / action_plan_id / review_date / expected_path / actual_path / miss_reason / data_issue / strategy_issue / execution_issue / lessons / bundle_summary / market_source_refs / period / version，schema + 反例测试齐全），`review_lifecycle.make_pending_review_record` 已可携带绑定字段；主链 bundle 仍走 `review_hooks` dict 投影，接入为独立收口 |
| 112 | 规范 `action_plan` 完整字段 | **部分** | TODO 明列字段已齐（2026-10-09：`ActionPlan` 补 `source_gate`（`SourceGate | None`，与 RiskAssessment/StrategyCandidate 同口径）与 `t1_plan`（`{kind: {trigger, wait, cancel, invalidation, becomes_sellable}}`，与 DecisionBundle 分区形状一致）——二者为可选键，不进 schema required、`to_dict` 未设置时不输出，历史产物反序列化字节兼容；钉在 `tests/test_p0_2_dto_schemas_and_roundtrip.py`。主链仍不填这两个字段，接入为独立收口 |
| 114 | `BudgetRequest` 消费规范 action_plan | **已实现** | `budget.py:28` + `propose_budget` 首行 isinstance 硬校验，每条腿显式给 cash_delta / exposure_delta → 已勾 |
| 115 | DecisionBundle 强类型不可变 v2 | **已实现** | `decision_bundle.py:38` frozen dataclass + `schema_version must be 2` → 已勾 |
| 116 | DecisionBundle 扩展字段 | **已实现** | 五个 payload 分区在 `_REQUIRED_PAYLOAD_KEYS`；三个注册字段要么全给要么全无 → 已勾 |
| 117 | 全局不变量 | **已实现（2026-10-09 集中钉死）** | 六条不变量实现散落各层（contracts/portfolio/reports/risk），现集中于 `tests/test_p0_2_global_invariants.py`（20 条正例+反例）逐条固定：日期追溯（ISO data_date + registered bundle 缺 signal fail-closed）、单动作（含正/反 T 互斥拒绝静默裁决）、当日买不可卖（locked_today_buy/T+1 解锁）、阻断与硬否决拒绝 executable（全枚举参数化 + reason_codes fail-closed）、同报告 ID 同内容幂等/异内容 immutable conflict、冲突显式记录（winner/rejected/resolution_rule/被抑制证据不丢失） |
| 121 | 契约单一入口 | **未实现** | DTO 分散在四个模块 |
| 122 | 每个 DTO 的往返 / 时区 / 版本等测试 | **已实现（2026-10-10 收口）** | 8 个规范 DTO × 10 维度矩阵逐格盘点后补钉 21 条缺口于 `tests/test_p0_2_dto_coverage_matrix.py`（ActionPlan 不可变/naive/NaN/executable 空证据/classification 混装对称反例；SignalEvidence naive/非法日期/NaN/空 ID 证据；SourceGate 不可变+digest/naive/非法日期/空 gate_id；RiskAssessment 不可变+digest/object_type；ReviewRecord 不可变/非法日期/空 ID；StrategyCandidate NaN 强度/空 ID；PositionLot 空 lot_id；HoldingAccount 空 account_id）——盘点证实缺口均为「实现已存在、仅缺测试钉住」。其余维度由既有测试钉住：各 DTO 往返/反例文件（`test_p0_2_dto_schemas_and_roundtrip.py`/`test_p0_2_strategy_candidate.py`/`test_p0_2_contract_closure.py`）、schema 闭环（`test_all_schemas_present_and_closed`）、ActionPlan 稳定 ID 与往返（`test_v2_end_to_end_baseline.py`）。设计决定显式标注：ActionPlan 无独立 version 字段（版本由 bundle schema_version 与 transition_history 承载）、ReviewRecord.created_at 透传字符串不做时区校验（时区校验在 signal_at 消费侧） |
| 123 | 反例失败即拒绝 | 部分 | 已覆盖主要反例 |
| 124 | 每个分区反序列化为强类型 DTO | **部分（2026-10-10）** | `position_actions` 已在 `__post_init__` 经 `_normalize_position_actions` 强类型化为 `ActionPlan`；新增 `deserialize_decision_bundle_payload` 统一入口——`review_hooks`→`ReviewRecord`（严格 `from_dict`）。`__post_init__` 不强校验 `review_hooks` 形状（主链历史旧形状 `hook_id`+`forward_window.status` 与 P2-1 后规范形状并存，强制会破坏既有产物）；`strategy_candidates` 仍匿名 dict，待 P2-1c 主链接入后强类型化，为 TODO:126 已知尾部 |

---

## 二、本次修掉的一个真 bug：状态机在生产里走不完

`run_minimal_v2_pipeline` 原来的阶段推进是：

```python
stage = _advance(..., "risk_covered", ...)
if portfolio_snapshot is not None:
    stage = _advance(..., "portfolio_resolved", ...)   # 到此为止，再也不动
elif 全部动作都是 no_action:
    一口气快进到 review_pending
```

双向失真：

- **绑了账户**（生产的唯一形态）时，`plan_published` 和 `review_pending` **永远不可达**。真实工件
  `data/reports/v2/2026-09-23-close-20260923T100557000000Z/report.json` 就是停在
  `portfolio_resolved`，`transition_history` 只有 5 跳。也就是说，TODO 第 76 行声称的状态机
  覆盖，在生产里是不成立的。
- **没绑账户**时反过来凭空快进，把没做的工作记成已完成。

修法（`v2_pipeline.py::_stages_after_risk`）：

- `portfolio_resolved` **只在绑了账户时推进**——没有快照就没有可解析的东西，声称解析过就是
  伪造跳过的阶段，违反第 77 行。
- `plan_published` 和 `review_pending` **无条件推进**——execution_plan、t1_plan、review_hooks
  在风险层之后本来就是无条件产出的。

钉在 `tests/test_p0_1_stage_progression.py`（8 条）。

## 三、本次补上的兜底

风险 / 组合 / 预算层原先只捕获 `(TypeError, ValueError)`。一个 `AttributeError`（例如 sizing
读到形状不对的输入）会一路穿透到心跳层，把当天已经产出的候选、证据引用、阶段历史**全部丢掉**，
只剩一个 failed。第 77 行要求的是降级保留，不是整轮报废。

改动：扩为 `except Exception`，并在 `data_integrity` 新增 `failed_stage` 显式记录失败发生在
哪个阶段（`pipeline_stage` 只说明停在哪，两者语义不同）。

钉在 `tests/test_p0_1_stage_progression.py::test_unexpected_exception_in_coverage_degrades_instead_of_discarding`
等 3 条。

## 四、本次补上的证据类型枚举

`contracts.py::EvidenceKind` 为闭合枚举（market / sector / structure / momentum / divergence /
chip / volatility / intraday），`SignalEvidence.kind` 由自由字符串收敛为枚举，未知值构造即拒绝。

**剩余缺口状态（2026-10-10 更新，接入已启动）**：生产链现在**构造** `SignalEvidence`——
`panfeng/automation/evidence.py::build_signal_evidence` 把信号输入行的真实观测投影为规范对象
（`EvidenceKind` 词表：market/sector/structure/momentum/divergence/volatility/intraday），随候选的
`evidence` 键进入 bundle；投影规则 fail-closed——只产行内真实观测的 kind、structure 置信度取
evaluation 条件通过率、evidence_id 确定性、引用可追溯，绝不伪造。钉在
`tests/test_p0_3_signal_evidence_projection.py` + `test_p0_2_strategy_candidate.py`。
`RiskAssessment.evidence_families` **保留**粗词表——它标记哪些规则族贡献了降级/否决，是规则族
概念而非观测证据类型，与 `EvidenceKind` 是不同维度而非词表冲突（`contracts.py` 注释已改写）。
后续 P0-3 工作：~~bundle 消费侧消费 `candidate["evidence"]`~~（**已完成（同日第二批）**：
`decision_bundle.extract_signal_evidence` 聚合入口——严格 `from_dict`、按确定性 `evidence_id` 去重
（同一观测支撑该行路由出的每个 setup）、无证据旧产物返回空；e2e fixture 证据形状规范化。钉在
`tests/test_p0_3_evidence_consumers.py`）；证据引用与 `evidence_families` 的关联**维持现状即为正解**：
两者共享同一 provenance 引用空间（`RiskAssessment.evidence_refs` 即行 provenance，与
`SignalEvidence.evidence_refs` 同源），evidence_families 是规则族标记、evidence 是观测记录，
不强行发明新引用关系。

## 五、测试与辨别力

新增 / 修改：

- `tests/test_p0_2_contract_closure.py`（19 条）——钉住 P0-2 的 102 / 105 / 106 / 108 / 109 / 114 / 115 / 116
- `tests/test_p0_1_stage_progression.py`（11 条）——钉住阶段推进与失败兜底
- `tests/test_p0_1_layer_boundaries.py`（4 条）——钉住第 73 / 75 行的层职责边界
- 更新 4 条既有断言（`test_v2_setup_integration.py` 3 处、`test_portfolio_resolution.py` 1 处）：
  它们固化的是「绑账户停在 portfolio_resolved」「未绑账户停在 risk_covered」这个 bug 行为，
  按「新约束让旧测试变红就更新用例」处理，改动方向是**更强**（要求走完），不是放松。

变异测试（改生产代码看测试是否变红）：

| 变异 | 结果 |
|---|---|
| 去掉 confidence 上下界校验 | caught |
| 去掉 SectorView 的 source_gate 类型校验 | caught |
| 去掉 BudgetRequest 的规范 ActionPlan 校验 | caught |
| 买入腿现金影响符号翻转 | caught |
| 去掉 schema_version 必须为 2 | caught |
| 从必需分区删掉 t1_plan | caught |
| 去掉注册绑定残缺检查 | caught |
| 去掉 canonical object 身份一致性检查 | caught |
| 绑账户只推进到 portfolio_resolved（旧行为） | caught |
| 未绑账户也声称 portfolio_resolved | caught |
| 异常捕获收窄回 (TypeError, ValueError) | caught |
| 不记录失败位置 | caught |
| kind 退回自由字符串 | caught |
| strategies/ 注入 ledger import | caught |
| reports/ 注入 requests import | caught |

15/15 全捕获。全量回归通过。

## 六、仍然没做的部分（不是漏勾）

按优先级排：

1. **`tools/decision_report.py` 绕链铸造 bundle** —— **2026-10-08 收口（按设计）**：
   `decision_report` 不是决策逻辑旁路，而是「冻结/定稿」工具——它读取一份预计算的
   manifest，经与主链**同一个** `build_decision_bundle` 构造器（见 `panfeng/reports/decision_bundle.py`，
   主链 `_payload` 同样调用）定稿为不可变 bundle 并重验证据引用（`_verify_evidence_refs`），
   但**不重算**任何决策。所谓"外部预制载荷注入面"是**有意为之**（定稿预计算/冻结决策），
   不是绕开主链决策逻辑——决策逻辑只在主链 `run_v2_decision` 里。TODO 第 58 行那条
   "走 `run_minimal_v2_pipeline`、无注入面"的 `[x]` 断言与代码矛盾，已改正。钉在
   `tests/test_decision_report_shared_builder.py`（断言 decision_report 产物与主链
   `build_decision_bundle` 同构、payload 原样透传、未重算）。
2. **主链缺「指标与状态」层** —— **2026-10-08 已收口**：`run_v2_decision` 从冻结 signal-input
   的 `market_regime` / `sector_stage` 聚合出 `market_state` / `sector_state`
   （`_aggregate_market_state` / `_aggregate_sector_state`），经 `run_frozen_v2_pipeline`
   → `run_minimal_v2_pipeline` → `_payload` 进入 bundle；缺省值仍 fail-closed 为 `unknown`。
   候选字典也携带 `market_regime` / `sector_stage`。钉在
   `tests/test_p0_1_indicator_state_and_preopen_gate.py`。
3. **主链缺「复盘与生命周期」层** —— **2026-10-08 已收口**：新增
   `panfeng/automation/review_lifecycle.py` 作为主链第九层，编排器经 `_payload` 显式调用
   `build_review_lifecycle` / `review_hook_object` 产出 `review_hooks` 与 `review_hook`
   规范对象（不再是 `_payload` 里的匿名字面量）；并补齐规范 `ReviewRecord` DTO
   （`contracts.py`，收口 TODO 111）。复盘*分析*仍需事后 `tools/review_signals.py` 填
   `outcome`（因需事后实现价格），但生命周期钩子现在由主链拥有。钉在
   `tests/test_p0_1_review_lifecycle_and_mode_entry.py`。
4. **组合 / 预算层写回候选字典**（`v2_pipeline.py:1059 / 1126`）—— 应改为出参回传。**2026-10-09 复核：已于当前代码闭合。** `_cover_and_resolve_candidates` 在 `v2_pipeline.py:1361` 以 `normalized = dict(candidate)` 对输入候选做副本，规模/风险/预算/仓位状态/tradability/T-腿等所有派生字段写回都落在副本上，函数返回 `processed`（增强后的副本列表）作为出参；输入候选列表保持原样，未被任何下游层修改（TODO 第 72 行"禁止下游反向修改上游"不变量成立）。实证钉在 `tests/test_p0_1_no_downstream_candidate_mutation.py`（平账户 open 与持仓 T 两条写回路径均断言上游候选字节不变）。原 README 引用的 `1059 / 1126` 行号对应当时版本，重构后已对不上。
5. **`mode` 在主链内无语义，`offline` / `review` 不可达** —— **2026-10-08 已收口**：
   `offline` / `review` 从入口与 id 契约全部可达——`tools/heartbeat.py` 的 `RUN_ID_RE` 与
   `--session`、`tools/v2_decision.py` 的 `SESSIONS`（该入口读冻结输入，正是 offline/review
   的天然入口）均放开；`REPORT_SESSIONS`（`artifacts` / `dashboard/repository` /
   `storage/duckdb_store` 三处拷贝）、`_REPORT_ID_RE`、`REPORT_SESSION_ORDER` 同步放开，使
   offline/review 工件可被 dashboard 追踪、不被排序/枚举拒绝。离线/复盘模式下主链跑通且产物为
   研究态、不可执行、带复盘钩子（候选时效维度降级为 `tomorrow_confirm`）。钉在同一测试文件。
   注：`run_heartbeat` 对 offline/review 现已显式跳过抓取并要求 run 目录里已有冻结的
   `signal-input-final.json`（2026-10-08 跟进）。但回放路径本身还曾因 `run_v2_decision` /
   `frozen_v2_fact_input_from_payload` 强制 `run_id == run_dir.name` 与 `payload_mode ==
   runtime_mode` 而失败——offline/review 回放的是**别的会话**的冻结输入，二者本就不同，强校验会令
   整个离线回放 DEGRADE。该强校验已于 2026-10-08 放宽（仅保留 `trade_date` 校验、按**原始** mode
   回放），offline/review 回放才真正可用。钉在 `tests/test_frozen_replay_mode.py`。
6. **候选时效分类维度缺失** —— **2026-10-08 已收口**：主链引入 `CandidateClassification`
   （`today_actionable` / `tomorrow_confirm` / `watch_only` / `reject`）作为与账户动作
   `classification` 分离的时效维度；`build_v2_candidates_from_signal_input` 按 `mode` 计算
   `candidate_classification`，盘前 / offline / review 一律降级为 `tomorrow_confirm`，硬失效为
   `reject`；`build_action_plan` 据此对 `today_actionable` 之外的候选拒绝 `executable`
   （`candidate_not_today_actionable`），使"盘前没有当日分时证据不得输出今天可试"在主链内成立。
   钉在 `tests/test_p0_1_indicator_state_and_preopen_gate.py`（含 `build_action_plan` 门禁）。
7. ~~**契约单一入口（121）**~~ —— **2026-09-24 已收口**（见第七节）。
8. **规范 DTO 剩余缺口** —— **2026-10-10 更新（批次 3，候选分区接入收口）**：规范 DTO + JSON Schema + 往返/反例测试已全部落地：`StrategyCandidate`、`ReviewRecord`、`PositionLot`、`HoldingAccount`（自 portfolio 层原样迁移，`to_dict` 字节兼容保证持久化 content_hash 不失效）、`ActionPlan`（补 `source_gate`/`t1_plan` 可选键）。**主链接入已完成**：① `review_hooks` 分区已改产规范 `ReviewRecord` 序列化（含 decision_run_id/version，可往返）；② `ActionPlan` 工厂与主链构造点已填 `source_gate`（规范 SourceGate）与 `t1_plan`（与 bundle t1_plan 分区同形状）；③ 候选投影（`build_v2_candidates_from_signal_input`）已补齐 `StrategyCandidate` 规范必需键并归位 `setup` mapping / `structure_snapshot` / `risk_snapshot`——主链候选 dict 可直接 `StrategyCandidate.from_dict`；④ `deserialize_decision_bundle_payload` 统一强类型反序列化入口覆盖 `position_actions`→`ActionPlan`、`review_hooks`→`ReviewRecord`、`strategy_candidates`→`StrategyCandidate` 三分区；⑤ 消费方迁移：`validation/paper_evidence` 经规范 DTO（旧产物扁平键回退）+ scope 适配 setup mapping（修复批次 2 静默退化）、`web/e2e` fixture 规范化 + `classification`/`candidate_classification` 混装修正；dashboard 透传层保持 dict（无键级业务判断）。**说明**：早前记录的"68 处消费"经逐点核对，其中 bundle `strategy_candidates` 分区的生产代码消费方仅 3 处（已全部处理）；其余消费的是 signal-scan / opportunity_pool / v1 日报旁路产物（另一种产物形态），其规范接入属 P0-3+ 范畴，不阻塞 P0-2。

## 七、契约单一入口收口（2026-09-24 补记）

批次 15~21 完成后重新取证，发现 121 的真实问题不是「DTO 分散在四个文件」——
批次 1 文档的口径是「领域模块可以返回领域结果，但**不得重新定义同名动作、风险
和状态 DTO**」，验收方式是 rg 证明唯一性。按这个口径查到了三处真违规：

| 重复定义 | 处置 |
|---|---|
| `DecisionStatus` 在 `dashboard/schemas.py` 重新定义（与 `contracts.py` 同名同值） | 删除本地定义，改为引用规范枚举；API schema 名与值不变，前端零影响 |
| `SourceGate` 三处同名：规范契约（`contracts.py`）+ 采集侧判定（`data/source_status.py`）+ 展示投影（`dashboard/schemas.py`） | 后两者分别更名 `SourceGateVerdict` / `SourceGateView`；`signal_input.py` 里被迫存在的 `SourceGate as CanonicalSourceGate` 别名随之删除 |
| 5 处 re-export 转发（dashboard 4 处 + `reports/action_plan.py`） | 改为直连 `panfeng.contracts` |

`dashboard.schemas.SourceGate` 更名牵动 API schema：`export_dashboard_openapi.py`
→ `generate-api-types.mjs` → biome format 全链重跑，`schema.d.ts` 中引用自动更新
为 `SourceGateView`，`tsc -b --noEmit` 通过。

结构断言：`tests/test_p0_2_contract_single_entry.py`。两条核心断言——
① AST 扫描证明每个规范类型（`contracts.__all__` 中的类）在生产代码里只有一个
定义且定义处是 `contracts.py`；② 生产模块导入规范类型只允许来自
`panfeng.contracts`。辨别力经变异验证：

| 变异 | 结果 |
|---|---|
| 在 `schemas.py` 注入第二个 `DecisionStatus` 类定义 | caught |
| 注入「从 schemas 导入 DecisionStatus」违规 | caught |

已知保留项：`ActionDirective` 按批次 1 文档保留为 `ActionPlan` 的弃用别名
（"只能作为别名，不得形成第二个类"），结构测试通过 `__name__` 判定将其排除。
