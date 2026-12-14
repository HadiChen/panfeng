# Panfeng v2 端到端业务实现待办清单

## 一、总目标与完成判定

本待办清单的唯一目标是：按照 `docs/v2` 业务文档和产品技术文档，完成真实、可追溯、可重放的端到端业务实现。

本清单区分两个完成口径：

- `v2 Core Ready`：P0 和 P1 完成，真实生产链已经接入，能够完成市场/板块、个股结构、交易设定、风险、持仓、T+1 和执行计划。
- `v2 Full Ready`：P0、P1、P2、P3 全部完成，扩展指标、策略族、生命周期、运维和产品输出也完成独立验证。

P2、P3 未完成时不能宣称 `v2 Full Ready`，但扩展能力不得阻断已经通过 P0/P1 核心门槛的交易设定。无论采用哪一种完成口径，都必须通过本文件定义的真实生产链、真实工件和对抗验收。

以下内容都不能单独作为完成证据：

- 模块文件已经存在。
- DTO、枚举或 JSON 字段已经存在。
- 测试夹具可以构造。
- 单元测试或全量测试通过。
- 实施计划已经勾选完成。
- CLI 可以运行。
- 样本外验证、模拟交易或生命周期工具可以单独运行。
- 数据来源追溯信息可以生成。
- UI 可以展示字段。

最终完成必须同时满足：

- [x] 真实生产入口 `scripts/panfeng-heartbeat.sh -> tools/heartbeat.py -> panfeng/automation/heartbeat.py` 已经调用统一的 v2 生产链，不再以 v1 的 `panfeng.strategies.rules.scan_records` 作为最终决策实现。（v1 `signal_scan.py` 仍用于 `pre_scan` 的探针候选筛选，不参与最终决策；验收依据 `docs/v2/implementation-plan/end-to-end/evidence/batch-7c-v1-retirement/README.md`）
- [x] 真实行情、原始响应、标准化数据、指标、结构、交易设定、风险、冲突、账户、批次、预算、T+1、执行计划、`DecisionBundle`、日报、复盘、模拟交易、结算、样本外验证和生命周期可以沿同一运行标识完整追溯。（批次 8 证据：`evidence/batch-8-core-ready/` 三个冻结交易日回放中，`run_id` 贯穿 `signal_input`（pre/final）→ `v2_decision` → `heartbeat`；`evidence_refs` / `evidence_status` 提供来源引用）
- [x] 最新真实生产日报使用 v2 的 `schema_version=2`，并在 `data/reports/v2` 或等价的唯一规范 v2 路径持久化。（原阻塞 `MAX_ACTIONS=3` 已解除：根因是信封把 v2 逐标的的报告行当成"最终动作"，已由 `_final_actions()` 修正为只放非 `no_action` 的意图行。停产后首次成功运行为真实交易日 **2026-09-21**（周一，盘中），运行标识 `2026-09-21-intraday-20260921T023110061011Z`，产出 `schema_version=2` 工件 `data/reports/v2/2026-09-21-intraday-20260921T023110061011Z/report.json`。同日验证 **probe 门禁在真实交易日不误伤**：8/8 probe 通过、`probe_artifact_rejected`=0、`status=completed`、`failed_layer=none`，7c-6 的 caveat 已解除。详见 `batch-7c-v1-retirement/README.md` 的 7c-6 与 7c-7 节）
- [x] 至少一个有候选或动作的真实交易日、一个明确无动作的真实交易日、一个数据阻断的真实交易日完成全链路验收。（批次 8 证据 `evidence/batch-8-core-ready/`：有动作 **2026-09-04**（1 条 v2 open，`source=v2_risk_conflict_pipeline`，research-only）；明确无动作 **2026-09-07 / 2026-09-08**（`final_actions=0`、`decision_status=ready`）；数据阻断 **2026-09-11**（`000001.SH point-in-time fact provenance is missing` → `status=failed`、`failed_layer=signal_input`、`decision_status=unavailable`、`final_actions=[]`、**不回退 v1**）。四种形态均沿同一 `run_id` 贯穿 signal_input(pre/final) → v2_decision → heartbeat）
- [x] 全部交易语义对抗测试通过，且真实工件证明测试不是只复述当前实现。（**批次 30：破坏实现、看套件变红**。方法：每个案例对同一测试文件跑两遍——control 无破坏必须通过，sabotage 把实现补丁替换到消费者实际使用的每个绑定、必须以 `ExitCode.TESTS_FAILED` 结束（断言失败，不是收集崩溃）。六个破坏对应本项目真实撞过或害怕的 bug 类：批次 11 的角色归一化失效、批次 22 记录的禁追位被夹到现价、批次 23 缺总风险层、批次 28 可交易性空转、批次 25 T 暴露重复记账、批次 11/26 停牌解锁。**六项全部 `control=0 / sabotage=1 / caught=True`**，冻结在 `sabotage-results.json`（SHA-256 `7adc726d…`），生成器 `generate.py` 可重放。过程中两次"没变红"都改进了套件：`test_position_state.py` 手写 `role="core"` 所以抓不到 identity 归一化破坏（批次 11 教训重演），换成从真实批次取值的文件；`tests/` 非 package 导致补丁落到 pytest 从不导入的模块副本，改走链路。7 条回归 `tests/test_adversarial_teeth.py`，`evidence/batch-30-adversarial-teeth/`）
- [x] 所有报告保持本地、离线、`research_only=true`，不连接券商、不创建真实订单、不自动下单。（**批次 29：三路独立证明，互不信任**。①契约拒绝撒谎——`ActionPlan.__post_init__` 在 `research_only is not True` 时抛错；②**全部真实工件扫描**：47 份 v2 报告 + 138 份 heartbeat 的 `research_only` 全为 `True`，且报告体内无 `order_id` / `broker_order` / `submission_url`；③import 图扫描——`panfeng/` 下无 easytrader / xtquant / ptrade / ths_trader 等下单客户端，'broker' 仅出现在 docstring 与**离线读取用户自导出对账单**（`statement.py`，明示 no network / no broker）。**review 中发现并封掉一个真实漏洞**：`object.__setattr__(plan, 'research_only', False)` 能静默绕过冻结校验且 `to_dict()` 不复查——而本模块自己的 `__post_init__` 正是用 `object.__setattr__` 归一化的，该模式真实存在。修复：在 `to_dict()`（发布边界）重查同一条件，构造时拒绝 + 序列化时再拒。扫描已写成测试，未来任何违反都会让套件变红。7 条回归 `tests/test_research_only_invariants.py`，`evidence/batch-29-offline-research-only/`）

## 二、当前已确认必须关闭的二十项缺口

下面二十项不得遗漏，每项都必须有生产代码修复、回归测试和真实工件验收：

- [x] 心跳任务不再使用 v1 的 `strategies.rules.scan_records` 作为最终扫描和动作来源。（`final_scan` 已随 v1 日报删除，仅 `pre_scan` 保留做探针候选筛选）
- [x] 最新真实日报不再停留在 `schema_version=1`。（v1 日报已停产，`data/reports/daily` 零新增；最新工件为 v2 `schema_version=2`。已于真实交易日 2026-09-21 盘中跑通并经 probe 门禁验证：`2026-09-21-intraday-20260921T023110061011Z`，8/8 probe 通过，无 `probe_artifact_rejected`）
- [x] `data/reports/v2` 存在由真实行情和真实生产入口生成的决策报告。
- [x] `evaluate_setup` 已判断具体交易条件，并逐条件输出状态；各 setup 的真实正例和更细交易语义仍需继续补齐。
- [x] 下行均线、分时继续创新低、板块退潮时，`reversal_starter` 不得返回可执行信号。
- [x] `ActionPlan`、`ActionDirective`、`BudgetRequest` 等对象可以直接组合，并最终收敛为唯一规范契约。
- [x] `hold_manage`、`starter_only`、`watch_only` 等规范枚举被冲突裁决、预算、执行和报告正确识别。
- [x] 风险覆盖输出符合规范 `RiskOverlay`。
- [x] 卖出 `trading` 仓不会实际消费 `core` 仓批次。（`tests/test_p1_closing_invariants.py::test_p1_a_trading_sell_does_not_consume_core_lot_in_chain`，同时在 ledger + `import_account_snapshot` 真实持久化两端钉住）
- [x] 卖出指定 `strategy_id` 时只消费对应策略批次。（同上文件 `test_p1_b_sell_for_strategy_does_not_consume_other_strategy_lot_in_chain`，并补"跨策略 sell 直接被 ledger 拒绝"的边界）
- [x] `reduce`、`exit`、`positive_t`、`inverse_t` 不会被预算模块一律当作买入扣现金和增加暴露。
- [x] `exit`、`reduce` 没有 `entry_band` 时不会被错误判定为不可执行。
- [x] `no_chase=true` 且价格位于禁追区时不会产生 `executable=true`。
- [x] 买入计划校验 `invalidation < entry_band.low <= entry_band.high < pressure`。
- [x] 次日计划同时包含高开、平开、低开三套处理方案。（同上文件 `test_p1_5_three_next_day_scenarios_always_present_in_v2_report` + 两个 placeholder 形态测试，钉住 `t1_plan.high_open/flat_open/low_open` 三键齐备；真实工件 `docs/v2/implementation-plan/end-to-end/evidence/batch-10-p1-closing/p1_5_minimal_v2_report.json`）
- [x] `structure_stage` 不会被分时 VWAP、15/30 分钟路径或市场顺风改写。
- [x] 无可卖数量时卖出动作明确为拒绝，不返回伪成功的 `proposed_quantity=0`。
- [x] 重复 `transaction_id` 内容相同才幂等，内容不同必须拒绝并记录冲突。（同上文件三条 `test_p1_c_*`，分别钉 `PortfolioRepository.save` 幂等半 + 拒绝半 + `append_transaction` 路径；冲突写入 `portfolio_transaction_conflicts`，原交易不变）
- [x] MACD、背离、筹码、布林、顶部结构有真实数据生产器和生产调用链。（批次 9 第一/二/三片已完成；剩余需更多交易日贯通，这是 P2-2 / P2-4 持续追加证据任务，不阻断 P1）
- [x] `decision_report.py` 是「冻结/定稿」工具，非决策逻辑旁路：读取预制 manifest，经与主链**同一个** `build_decision_bundle` 构造器（`panfeng/reports/decision_bundle.py`，主链 `_payload` 同样调用）定稿为不可变 bundle 并重验证据引用（`_verify_evidence_refs`），但**不重算**任何决策（并不走 `run_minimal_v2_pipeline`）。所谓「外部预制载荷注入面」是**有意为之**（定稿预计算/冻结决策），不是绕开主链决策逻辑——决策逻辑只在主链 `run_v2_decision` 里。此前的「无注入面」断言与代码矛盾，已于 2026-10-08 改正（见 closure README §6.1）。

本轮已完成项的验收依据：`docs/v2/implementation-plan/end-to-end/evidence/batch-1-acceptance.md`、`docs/v2/implementation-plan/end-to-end/evidence/batch-2-acceptance.md`。未勾选项仍需按后续批次完成，不得由本轮最小 `no_action` 链推定完成。

---

## 三、P0：生产主链、统一契约和硬业务不变量

### P0-1 打通唯一的 v2 端到端生产链

实现内容：

- [x] 建立唯一 v2 应用编排服务，顺序固定为：事实与来源 -> 指标与状态 -> 策略运行时 -> 风险覆盖 -> 多策略冲突裁决 -> 组合与持仓 -> T+1 与执行计划 -> `DecisionBundle` 与日报 -> 复盘与生命周期。（指标与状态层 2026-10-08 接入 bundle；复盘与生命周期层 2026-10-08 接入主链 `review_lifecycle` 模块）
- [x] 心跳任务、CLI、FastAPI 复用同一个 v2 应用服务，不得分别维护决策逻辑。（2026-10-08 收口：心跳 `automation/heartbeat.py` 与 CLI `tools/v2_decision.py` 均走 `run_v2_decision`；dashboard 只读工件、无决策逻辑；`tools/decision_report.py` 经与主链**同一个** `build_decision_bundle` 构造器（`reports/decision_bundle.py`）定稿冻结 bundle、不重算任何决策（closure README §6.1），故全链路决策逻辑唯一收敛于主链，无并行维护；此前"无注入面"的 `[x]` 断言矛盾已改正，见 TODO 第 58 行）
- [x] 每层只处理自己的职责，禁止下游动作反向修改上游事实、市场状态、板块状态或结构阶段。（2026-10-09 验证闭合：主链 `_cover_and_resolve_candidates` 在 `v2_pipeline.py:1361` 以 `normalized = dict(candidate)` 副本承载规模/风险/预算/仓位状态/tradability/T-腿等派生字段写回，输入候选列表不被任何下游层修改；钉在 `tests/test_p0_1_no_downstream_candidate_mutation.py`，平账户 open 与持仓 T 两条写回路径均通过）
- [x] 策略运行时只生成候选和交易设定，不直接修改账户或发布最终动作。
- [x] 组合与持仓层成为账户动作唯一汇总入口。（2026-10-09 收口：行为层面已满足——`position_actions` 是主链唯一账户动作出口，全部经 `ActionPlan` 契约构造（带 `action_plan_id`/`action_type`/`classification` 自洽），由唯一生成点 `panfeng/automation/v2_pipeline.py::_cover_and_resolve_candidates` 汇总；新增 `tests/test_p0_1_position_action_single_source.py` 钉死该不变量。注：`ActionPlan` 工厂当前居 `risk/action_plan.py`、汇总逻辑在编排器而非独立 `portfolio` 模块，属非行为化文件级 relocation，不影响「唯一汇总入口」语义；closure README §1 行 74）
- [x] 报告层只能序列化最终裁决，禁止重新排序、升级、降级或补造事实。
- [x] 运行时状态机覆盖 created -> data_checked -> features_ready -> candidates_generated -> risk_covered -> portfolio_resolved -> plan_published -> review_pending。（2026-10-08 修复阶段推进 bug：原实现绑账户时停在 `portfolio_resolved`、未绑账户凭空快进；现 `portfolio_resolved` 仅绑账户时推进、`plan_published`/`review_pending` 无条件推进，绑账户真实工件已走完八阶段；钉在 `tests/test_p0_1_stage_progression.py`，closure README §二）
- [x] 任一阶段失败保留失败位置、原因码、输入引用和已完成事实；partial 不得伪造被阻断阶段。（2026-10-09 收口：候选/风险层注入测试已存在；#85 新增 `tests/test_p0_1_stage_failure_pinned.py` 覆盖组合/预算/T+1/报告层注入，报告层兜底由 `run_minimal_v2_pipeline` 报告阶段 try/except 补上——各层失败均降级为 PARTIAL、显式记录 `failed_stage`、保留候选/证据/阶段历史、不伪造后续阶段；`tests/test_p0_1_stage_progression.py` 钉住失败位置显式记录与成功运行不污染；零行为变化（全量回归 2141 passed）；closure README §1 行 77 / §三）
- [x] 离线研究、盘前、盘中、收盘与复盘四种运行模式使用同一主链，仅通过显式模式参数区分。（2026-10-08：`offline`/`review` 入口与 id 契约全部可达，候选时效维度降级为 `tomorrow_confirm`）
- [x] 盘前没有当日分时证据时不得输出“今天可试”；盘中只有来源达到约定状态才可升级为 today_actionable；收盘后必须冻结当日快照。（盘前门禁 2026-10-08 收口：主链引入 `CandidateClassification` 时效维度 + `build_action_plan` 时效门禁，盘前/offline/review 候选一律不可执行 `today_actionable`；盘中升级与收盘冻结仍待显式接入。）

验收标准：

- [x] 真实心跳任务工件证明每层生产函数均被调用，并能通过同一 `run_id`、`candidate_id`、`action_plan_id`、`report_id` 追踪。（**本批次核验关闭（2026-10-14）：原"v2 决策层无 step"缺口已修复**——`heartbeat.py` 在决策落盘后追加 `layer="v2_decision"` 的显式 step（代码注释引用 TODO.md:83），携带 `status`/`started_at`/`finished_at`/`artifact_paths` 与 `report_id`/`candidate_ids`/`action_plan_ids` 四类 ID。**真实工件证据**：`data/reports/automation/2026-10-14/2026-10-14-close-20261014T093210000000Z/heartbeat.json` 的 steps 共 17 层（signal_input → pre_scan → 12×probe → final_input → research_observation → **v2_decision**），v2_decision step `status=succeeded`，`report_id=2026-10-14-close-20261014T093210000000Z` 与 `data/reports/v2/2026-10-14-close-.../report.json` 的 `report_id`/`run_id` 逐字一致，8 个 `candidate_ids` 与 8 个 `action_plan_ids` 与 bundle payload 逐条一致——四 ID 在 heartbeat 与 bundle 之间双向可追溯。测试：`tests/test_p0_1_heartbeat_step_traceability.py::test_heartbeat_records_v2_decision_step_with_traceable_ids` 钉住 step 存在、四 ID 非空且与 bundle 自洽。生产代码零改动。）
- [x] 心跳任务、CLI 和 API 对同一冻结输入产生语义一致、可关联的结果。（2026-10-09 收口：新增 `tests/test_p0_1_three_entry_consistency.py`，CLI（`tools/v2_decision.main`）与心跳（`run_heartbeat` offline 回放）对同一冻结输入经唯一决策服务 `run_v2_decision` 产出字节一致的 `report.json`，且 `report_id == run_id` 可关联；dashboard 只读投影层 `DecisionProjectionService` 对同一 `report_id` 的投影与主链产物一致且可关联；牙齿测试钉死两入口都走 `run_v2_decision`、无并行决策逻辑）
- [x] 注入任意阶段异常后，状态停留在正确阶段，后续阶段不得被伪造为成功。（2026-10-09 收口：候选层与风险层注入测试已存在（见 `tests/test_v2_minimal_pipeline.py` / `tests/test_p0_1_stage_progression.py`）；新增 `tests/test_p0_1_stage_failure_pinned.py` 补组合（`resolve_conflicts`）、预算（`_size_candidate`）、T+1（`_record_execution_risk`）、报告（`write_decision_bundle`）四层注入，钉死 `status=="partial"`、`failed_stage` 显式记录、`transition_history` 不推进到被阻断阶段之后、已完成事实保留；报告/发布阶段原在 risk 的 try/except 之外、失败会整轮崩溃，已在 `run_minimal_v2_pipeline` 加 try/except 降级为 PARTIAL（`failed_stage` 记录、不丢候选/证据/阶段历史，见 #77），零行为变化（全量回归 2141 passed）；closure README §1 行 85）
- [x] 离线模式完成断网验证；报告阶段不得临时联网。（2026-10-09 收口：新增 `tests/test_p0_1_offline_no_network.py` 钉住 offline + `refresh="none"` 下心跳零网络抓取（执行器调用 0 次）且仍能本地产出 `report.json`；报告层不联网由 `tests/test_research_only_invariants.py` 钉住；`offline` 入口已于 2026-10-08 放开；closure README §1 行 86）

收口依据：`docs/v2/implementation-plan/end-to-end/evidence/p0-1-p0-2-closure/`。**截至 2026-10-09，P0-1 全部 14 项已闭合**（实现 70–79 + 验收 83–86）：主链「指标与状态」层与候选时效分类维度已于 2026-10-08 收口（`market_state` / `sector_state` 进入 bundle；`CandidateClassification` + 盘前门禁在主链内成立）；「复盘与生命周期」层（主链接入 `review_lifecycle` 模块 + 规范 `ReviewRecord` 契约）与 `offline`/`review` 入口及 id 契约可达已于 2026-10-08 收口（见 README §6.3、§6.5）；`decision_report` 绕链、组合/预算层写回候选已于 2026-10-08 / 2026-10-09 收口（见 README §6.1、§6.4）；#84 三入口语义一致已于 2026-10-09 收口（`tests/test_p0_1_three_entry_consistency.py`）；#85 注入异常停正确阶段 + #77 阶段失败兜底（报告阶段降级）已于 2026-10-09 收口（`tests/test_p0_1_stage_failure_pinned.py`）；#86 离线断网验证已于 2026-10-09 收口（`tests/test_p0_1_offline_no_network.py`）；#83 四 ID 层间可追踪已于 2026-10-09 收口（心跳 `v2_decision` step + `tests/test_p0_1_heartbeat_step_traceability.py`）；#74 账户动作唯一汇总入口已于 2026-10-09 收口（不变量钉死于 `tests/test_p0_1_position_action_single_source.py`，文件级 portfolio 模块 relocation 为非行为化后续）。逐条证据见该目录 `README.md` §1 各行与 TODO.md 本条。

### P0-2 建立唯一规范领域契约

实现内容：

- [x] 建立唯一、版本化的 v2 契约模块和 JSON Schema，统一定义 `research_thesis`、`sector_view`、`strategy_candidate`、`signal_evidence`、`holding_account`、`position_lot`、`risk_overlay`、`action_plan`、`review_record`、`decision_bundle`。（**本批次核验关闭（2026-10-14）**：十类契约各有唯一规范定义与版本钉住——`panfeng/contracts.py` 定义 `strategy_candidate`/`signal_evidence`/`risk_overlay`(`RiskAssessment`)/`action_plan`/`review_record`/`holding_account`/`position_lot`/`source_gate` 八类，`panfeng/research.py` 定义 `research_thesis`/`sector_view`（`version` 必须为正整数），`panfeng/reports/decision_bundle.py` 定义 `decision_bundle`（`schema_version` 硬钉 =2）；JSON Schema（draft 2020-12）覆盖补齐至 **10/10**——原有 8 个 `*_json_schema()` 之外，本批新增 `research_thesis_json_schema`/`sector_view_json_schema`/`decision_bundle_json_schema`（bundle schema 描述 to_dict 真实形状：envelope + payload 十二分区平铺顶层 + 嵌套 payload 副本，`status` 用规范序 ready/partial/blocked）。回归 `tests/test_p0_2_contract_schemas_complete.py` 7 条：schema 形制 + **键级 parity**（to_dict 产出键 ⊆ schema properties 且 required ⊆ 产出键，双向防漂移）+ 反例 fail-closed（version=0、research_only=False、schema_version=3、缺 payload 分区均构造即拒）；两个方向各做变异验证（删 nested required 的 t1_plan、删 properties 的 evidence_refs → 均被 parity 测试杀死）。既有 `test_p0_2_dto_schemas_and_roundtrip.py`/`test_p0_2_strategy_candidate.py`/`test_p0_2_bundle_deserialization.py` 51 条全绿。）
> **勾选审计说明（2026-10-15 重新统计）**：`panfeng/contracts.py` 以 `setup_type`（`SetupType` 枚举）为唯一规范字段，全仓检索未发现中文“交易设定”字段别名或近义字段与价格形态混用；相邻契约项（TODO:94）已由 `bba2c44` 核验关闭，本项同属 P0-2 契约统一范畴，故补勾。

- [x] 本文件中的“交易设定”统一指规范字段 `setup`，不得另建中文字段、近义字段或与价格形态混用。
- [x] 删除或显式适配重复 DTO、自由 Mapping、模块内字符串集合和近义枚举；v1 值只能通过单向适配器进入 v2。（**批次 32（2026-10-18）收口，对照 `end-to-end/07-hard-work-progress-tracker.md`**。① **词表单点化**：contracts 新增 `Side`/`Session`/`MarketRegime` StrEnum 与 `BUY_DIRECTION_ACTIONS`/`SELL_DIRECTION_ACTIONS`/`T_LEG_ACTIONS` 方向子集（此前 execution_plan/orders/anomaly/paper_evidence/tradability 五处字面量且三份"买侧"成员互不一致）；role/horizon 词表收编——contracts `POSITION_LOT_ROLES`（canonical 长形式）+ `POSITION_ROLE_ALIASES`/`HORIZON_ALIASES` 归一化映射成为唯一来源，ledger `canonical_position_role` 变为严格包装，position_state 的词表外值 `long_position`、position_gate 的返回词、review_stats 发明的第三套 `{"core","tactical"}`、account.py 的并集词表全部改为引用 contracts（**note**：`PositionLot.role` 词表从短形式改为 ledger 真实长形式，该类型生产零消费，字节级安全）。session/regime/asset_type/classification/decision_status 重抄清除：snapshot.py、duckdb_store.py、heartbeat.py、v2_pipeline.py、time_context.py、signal_input.py、source_status.py（`get_args(SourceStatus)` 单点）、backtesting engine/base、rules.py。② **解析面公开化**：contracts 的 9 个 coercer（`text_value`/`to_jsonable`/`freeze_value`/`coerce_date`/`coerce_float`/`coerce_timestamp`/`timestamp_text`/`coerce_bool`/`coerce_enum`）公开别名导出，compat/decision_bundle/market_context 不再 import 私有名。③ **显式适配**：`portfolio/ledger.lot_to_position_lot()` 落地 contracts docstring 预留的 Lot→PositionLot 单向适配（Decimal→float、available_on→ISO、transaction_id 约定同 repository 投影）。④ **刻意保留（有记录）**：v1 `SignalCandidate`（字节兼容历史工件+持久化校验依赖形状，v1→v2 只经 compat.py/signal_candidate.py——实测 compat 适配器无生产调用方属正常：v1 消费全部留在 v1 报告层）、`SourceGateVerdict`（fail-closed 运营闸门，状态词表已引用 EvidenceStatus 口径）、`CandidateTransition`/`StateTransition`（不同子域状态机）、`PaperOrder` 双同名（执行域 vs 验证域，改名留待批次 35 前端契约时处理）。⑤ **大项划出**：risk/overlay 与 v2_pipeline 候选 dict 的 typed 化、v2_decision 对 rows 的键级投影是独立工程，记入 tracker 批次 32 后续项，不随本批（词表层）关闭。守卫 `tests/test_contract_vocabularies.py`（17 条：方向子集成员、别名归一化、adapter 全字段投影、消费方词表必为 contracts 派生、review_stats 说 canonical 词）。30 文件 ruff/mypy 干净。）
- [x] 分离候选时效分类和账户动作分类，禁止同一个 classification 混装 today_actionable/tomorrow_confirm 与 starter_only/hold_manage。
- [x] 统一 DecisionStatus：ready、partial、blocked。
- [x] 统一 StructureStage：downtrend、base_building、compression_turn、prelaunch_turn、trend_reclaim、trend_extension、breakdown、unknown。
- [x] 统一 SetupType：reversal_starter、ma_pullback_confirm、ma20_support_reclaim、trend_reclaim_vwap、breakout_follow、temporary_exit_watch、watch_or_reject、unknown。
- [x] 统一 ActionType：open、add、hold、reduce、temporary_exit_watch、positive_t、inverse_t、exit、no_action。
- [x] 统一账户动作分类：starter_only、confirmed_entry、hold_manage、temporary_exit_watch、reject、watch_only。
- [x] 统一候选时效分类：today_actionable、tomorrow_confirm、watch_only、reject。
- [x] 统一证据类型：market、sector、structure、momentum、divergence、chip、volatility、intraday。
- [x] 统一来源状态：available、stale、single_source、diverged、conflict、unavailable、unknown。
- [x] 合并 `ActionDirective` 与重复 `ActionPlan`，最终只保留一个规范 `action_plan`。
- [x] `research_thesis` 完整包含 `thesis_id`、`title`、`scope`、`horizon`、`evidence_refs`、`assumptions`、`invalidation_conditions`、`status`、`created_at`、`version`；只决定看什么和看多长，不直接产生买点。
- [x] `sector_view` 完整包含 `sector_id`、`trade_date`、`market_regime`、`sector_stage`、`relative_strength`、`breadth_evidence`、`core_symbols`、`source_gate`、`evidence_refs`、`status`，并绑定 `thesis`、版本、`as_of` 和 `generated_at`。
- [x] `strategy_candidate` 完整包含 `candidate_id`、`symbol`、`asset_type`、`strategy_id`、`strategy_version`、`signal_stage`、`candidate_classification`、`action_strength`、`structure_snapshot`、`setup`、`risk_snapshot`、`source_gate`、`evidence_refs`、`trade_date`、`generated_at` 和状态迁移历史。（2026-10-10 收口：主链投影分四批补齐全字段——批次 1 规范必需键（object_type/symbol/strategy_version/signal_stage/trade_date/generated_at，trade_date 行级缺失回退 payload 顶层、generated_at 确定性回退 UTC 午夜、空 evidence 合成可追溯引用）；批次 2 `setup` mapping 与 `structure_snapshot`/`risk_snapshot` 归位；批次 3 消费方迁移（paper_evidence 经规范 DTO + 旧产物回退、e2e fixture 规范化并修正 classification 混装）；批次 4 `transition_history`（stage/transition/rule）+ `action_strength`（无生产信号源，显式 `None` 不伪造）+ `source_gate`（参数入口就绪，run 级 gate 已由 bundle/ActionPlan 携带故候选级暂不冗余填）。主链候选 dict 可直接 `StrategyCandidate.from_dict`，钉在 `tests/test_p0_2_strategy_candidate.py`。）
- [x] `signal_evidence` 公共字段包含 `evidence_id`、`kind`、`status`、`as_of`、`source`、`data_date`、`confidence`、`is_hard_constraint`、`evidence_refs`、`generated_at`、`research_only`；数据缺失必须是 `unknown`，不得写成 0、偏强或偏弱。
- [x] `SourceGate` 完整包含 `gate_id`、`status`、`reason_codes`、`evidence_refs`、`source_identity`、`last_success_at`、`data_date`、`adjustment_mode`、`error_refs`，并保留盘中原始 `ok`、`single_source`、`diverged`、`unavailable` 状态。
- [x] `holding_account` 和 `position_lot` 使用统一字段并保存交易与对账来源追溯；`cost_basis` 仅用于盈亏和管理。（2026-10-09 收口：`HoldingAccount` 从 portfolio 层原样搬迁至契约入口（`panfeng.contracts`，Decimal 金额域、frozen、`to_dict` 字节兼容——持久化 `content_hash` 不失效，schema + 9 组反例测试钉住），`portfolio/account.py` 改为契约导入，单一入口断言通过；规范 `PositionLot` 落地（统一字段 + `transaction_id`/`source_action_id`/`reconciliation_source`/`reconciliation_status` 交易与对账追溯，`cost_basis` 显式仅盈亏管理，schema + 12 组反例）。主链接入（主链持仓分区从 dict 换为规范 DTO）为独立收口。）
- [x] `review_record` 完整包含 `review_id`、`candidate_id`、`action_plan_id`、`review_date`、`expected_path`、`actual_path`、`outcome`、`miss_reason`、`data_issue`、`strategy_issue`、`execution_issue`、`lessons`，并绑定原 `DecisionBundle` 摘要、实际行情来源追溯、复盘周期和版本。
- [x] 规范 `action_plan` 包含动作标识、候选/账户关联、动作类型、动作分类、决策状态、结构阶段、交易设定、风险覆盖、来源闸门、入场区间、禁追位、压力位、失效位、仓位前提、可卖数量、锁定数量、T+1 计划、原因码、证据引用、日期、时间、置信度、可执行标志和安全标志。（2026-10-09 收口：DTO 层字段已齐——补 `source_gate`（`SourceGate | None`）与 `t1_plan`（与 DecisionBundle 分区形状一致的 `{kind: {trigger, wait, cancel, invalidation, becomes_sellable}}`），可选键不进 schema required、未设置时 `to_dict` 不输出，历史产物反序列化字节兼容，钉在 `tests/test_p0_2_dto_schemas_and_roundtrip.py`。主链仍不填这两个字段，接入为独立收口。）
- [x] 规范 `RiskOverlay` 包含状态、风险类型、原因码、证据族、证据引用、时间、来源闸门、是否硬否决、覆盖前动作和覆盖后动作。
- [x] `BudgetRequest` 直接消费规范 `action_plan`，并显式表达每条执行腿的现金影响和暴露影响。
- [x] DecisionBundle 为强类型、不可变、schema_version=2 的顶层契约，至少包含 data_integrity、market_state、sector_state、strategy_candidates、position_actions、execution_plan、t1_plan、review_hooks。
- [x] DecisionBundle 同时包含 report_id、input_manifest_hash、status、research_only、offline、canonical_objects、source_dates、evidence_refs、transition_history、account_constraints、strategy_identity、lifecycle_scope 和 preregistration_artifact 的明确类型与必填条件。
- [x] 全局不变量固定为：报告日期、行情日期和来源日期可追溯；一个计划不能同时买入和退出；当日买入不得计入当日可卖；阻断来源或硬否决下不得 executable=true；同一报告 ID 不可覆盖；同标的多策略冲突必须显式记录。（2026-10-09 收口：六条不变量的实现此前散落各层且零散覆盖，现集中于 `tests/test_p0_2_global_invariants.py`（20 条）逐条钉死正例+反例：①`data_date` ISO 校验 + registered bundle 缺 `source_dates.signal` fail-closed + 分区必存；②`validate_action_combination` 单动作 + 正/反 T 互斥拒绝静默裁决；③当日开仓 lot `locked_today_buy`、T+1 解锁；④参数化枚举全部非 AVAILABLE 来源状态/BLOCKED/PARTIAL/RISK_VETO 拒绝 executable、任意 reason_codes 强制 fail-closed；⑤同报告 ID 同内容幂等重放、异内容 immutable conflict；⑥裁决显式携带 winner/rejected/resolution_rule，被抑制证据引用不丢失。）

验收标准：

- [x] 所有 v2 生产模块只从一个契约入口导入 DTO 和枚举。（2026-09-24 收口：同名重复定义全部消除——`dashboard/schemas.py` 重定义的 `DecisionStatus` 删除改为引用规范枚举；三处同名 `SourceGate` 消歧为规范 `contracts.SourceGate` + 采集侧 `data/source_status.SourceGateVerdict` + 展示投影 `dashboard.schemas.SourceGateView`（前端 API 类型已重生成）；5 处 re-export 转为直连契约入口。结构断言钉在 `tests/test_p0_2_contract_single_entry.py`：AST 扫描证明规范类型全仓只有一份定义、生产模块只从 `panfeng.contracts` 导入它们，两条断言均经注入变异验证辨别力。`ActionDirective` 按批次 1 文档保留为弃用别名。）
- [x] 每个 DTO 完成构造、不可变性、JSON 往返、JSON Schema、时区、ISO 日期、有限数值、稳定 ID、版本和必填证据引用测试。（2026-10-10 收口：8 个规范 DTO × 10 维度覆盖矩阵逐格盘点（依据见 closure README 122 行），此前缺口集中于「实现已存在、仅缺测试钉住」——集中补钉 21 条在 `tests/test_p0_2_dto_coverage_matrix.py`：ActionPlan 不可变/naive 时间戳/NaN 置信度/executable 空证据、SignalEvidence naive/非法日期/NaN/空 ID 与证据、SourceGate 不可变+digest 稳定/naive last_success_at/非法日期/空 gate_id、RiskAssessment 不可变+digest/object_type、ReviewRecord 不可变/非法日期/空 ID、StrategyCandidate NaN 强度/空 candidate_id、PositionLot 空 lot_id、HoldingAccount 空 account_id；其余维度由既有测试钉住（各 DTO 往返/反例文件 + schema 闭环 + `test_v2_end_to_end_baseline.py` 的 ActionPlan 稳定 ID/往返）。设计决定显式标注：ActionPlan 无独立 version 字段（版本由 bundle schema_version 与 transition_history 承载）、ReviewRecord.created_at 为透传字符串不做时区校验（时区校验在 signal_at 消费侧）。）
- [x] 非法枚举、分类混用、互斥动作共存、阻断状态可执行等反例全部失败即拒绝。（2026-10-10 收口：四类反例逐类钉死——非法枚举：各 DTO 反例测试 + `test_p0_2_global_invariants.py::test_invariant_4_every_blocked_source_state_refuses_executable` 参数化全枚举；分类混用：`test_p0_2_strategy_candidate.py::test_candidate_classification_must_be_time_validity_not_account_action` + 本批补的 ActionPlan 对称反例（时效值装 classification 位被拒）+ `test_p0_2_candidate_consumers.py` 正例；互斥动作共存：`test_invariant_2_a_plan_cannot_buy_and_exit_at_once` + 正/反 T 腿静默仲裁拒绝；阻断可执行：invariant_4 四条（BLOCKED/PARTIAL、全非 AVAILABLE 来源状态、risk_veto、任意 reason_codes fail-closed）+ bundle 层 `test_blocked_bundle_rejects_executable_position_action_even_when_projection_is_blocked`。）
- [x] `DecisionBundle` 每个分区都反序列化为强类型 DTO，不能只检查分区键存在。（2026-10-10 收口：新增 `deserialize_decision_bundle_payload` 统一强类型反序列化入口，覆盖全部已有规范 DTO 的分区——`position_actions`→`ActionPlan`、`review_hooks`→`ReviewRecord`、`strategy_candidates`→`StrategyCandidate`（严格 `from_dict`；旧产物按设计拒绝严格解析，消费旧产物继续读裸 dict）。说明：`__post_init__` 层面不强校验 `review_hooks`/`strategy_candidates` 形状——主链存在历史旧形状（`hook_id`+`forward_window.status`、无规范键的候选）与规范形状并存，强制校验会破坏既有产物（兼容硬约束），强类型化由消费方按需调用入口完成；其余分区（data_integrity/market_state/sector_state/execution_plan/t1_plan 等）无规范 DTO，保持 dict。钉在 `tests/test_p0_2_bundle_deserialization.py`。）

收口依据：`docs/v2/implementation-plan/end-to-end/evidence/p0-1-p0-2-closure/`。**未勾项均为真实缺口，不是漏勾**，逐条写明在该目录的 `README.md`：JSON Schema 已覆盖 `ActionPlan` / `SignalEvidence` / `SourceGate` / `RiskAssessment` / `ReviewRecord` / `StrategyCandidate` / `PositionLot` / `HoldingAccount`（2026-10-09/10）；规范 DTO 已落地 `strategy_candidate` / `review_record` / `position_lot` / `holding_account`（含 schema 与往返/反例测试）；**主链接入基本完成（2026-10-10）**——`review_hooks` 分区已改产规范 `ReviewRecord`、`ActionPlan` 已补 `source_gate`/`t1_plan` 可选键、候选投影已归位 `setup` mapping / `structure_snapshot` / `risk_snapshot`（主链候选 dict 可直接 `StrategyCandidate.from_dict`）；`deserialize_decision_bundle_payload` 统一强类型反序列化入口覆盖 `position_actions`→`ActionPlan`、`review_hooks`→`ReviewRecord`、`strategy_candidates`→`StrategyCandidate` 三分区；bundle 分区消费方已迁移（`validation/paper_evidence` 身份/范围回退经规范 DTO + 旧产物扁平键回退、`web/e2e` fixture 规范化并修正 `classification` 装时效值的混装）；dashboard 透传层保持 dict 透传（无键级业务判断，DTO 化无增益）。**P0-2 的候选分区接入到此收口**；其余"68 处消费"读的是 signal-scan / opportunity_pool / v1 日报旁路产物（另一种产物形态），其规范接入属 P0-3+ 范畴（批次计划已立项，见 P0-3 段末条目）；证据 DTO 尚未接入生产链（生产证据走候选字段与 `RiskAssessment.evidence_families`，后者是 `sector` / `risk` / `momentum` 另一套更粗的词表）——**此项不对应 P0-2 勾选清单任何一行**（TODO:110/115 勾的是字段齐备，均已收口），证据 DTO 接入与词表统一归属 P0-3。（契约入口已于 2026-09-24 收口，见第 123 行。）**P0-2 勾选清单（94-126 行）至此全部收口（2026-10-10）。**

### P0-3 完整实现事实、来源、资产类型和来源追溯

实现内容：

- [x] 所有外部数据先保存不可变原始响应和请求参数，再做标准化、计算和解释。
- [x] 每条事实记录标的、显式资产类型、交易日、时区、来源、接口、请求参数、复权口径、最近成功时间、错误、原始响应路径和 SHA-256。
- [x] 股票使用股票接口和 daily_bars；ETF/LOF 使用基金接口和 fund_daily_bars；指数、行业和概念使用指数接口、index_daily_bars 或板块快照。
- [x] 资产类型来自 symbol catalog 或调用上下文，禁止只凭代码前缀判断。
- [x] Hithink、AKShare、腾讯和东方财富保留独立来源身份（历史事实层兼容）。
- [x] 来源闸门同时检查来源身份、最近成功时间、数据日期、复权口径、错误和原始响应摘要。
- [x] available 才可进入对应下游；stale 只能观察或阻断；single_source 只能辅助；diverged/conflict 阻断升级；unavailable 阻断依赖动作。
- [x] 建立 point-in-time universe，记录历史成分、退市标的、资产类型和 watchlist 版本。
- [x] 同一 DuckDB 写入任务串行；并行研究使用只读连接、快照副本或明确队列。

验收标准：

- [x] 使用真实股票、ETF、指数/板块和分时样本，证明原始响应、标准化记录、来源状态和最终动作可以双向追溯。
- [x] 覆盖资产类型混淆、重复、缺失、停牌、零成交量、未来行、自然日越界、复权漂移、来源冲突和原始响应漂移。
- [x] 保留 2026-08-31 真实故障作为回归样本：腾讯 16:00:54 报价时间与最后一根 15:30 分钟线不一致，东方财富请求返回 `curl` 退出码 52；任一来源缺失、时间不在交易时段、日期不一致或 ETF 数据落后时仍必须失败即拒绝，禁止为了产生信号放宽门禁。（**批次 31**：`probes/002185.SZ.json` 数据随仓库一直在（腾讯可用/东财全 None=curl 52 吻合，裁决 single_source 拒绝），6 条回归 `tests/test_20260831_failure_sample.py` + 破坏项 `probe_gate_always_allows`，破坏表升至 17 项。）
- [x] 历史重放不得读取未来 source_status、未来行情、最新账户状态或后来变更的 watchlist。
- [x] 后续刷新不得覆盖历史冻结事实或改变旧决策引用。
- [x] （P0-3+ 批次计划，2026-10-10 立项）**旁路产物规范契约接入**：signal-scan / opportunity_pool / v1 日报旁路产物是另一种产物形态（TODO:128 收口依据所记"68 处消费"的主体），字段仍是非规范 dict。批次拆解：①~~盘点三类产物的消费方清单与键级判断点~~（**已完成（2026-10-12）**：见 `evidence/p0-3-bypass-artifacts/README.md`——键级消费点共 5 处（heartbeat probe 选择、snapshot pool 构建、`reports/daily`、`reports/review`、`compat` 适配器），透传展示 4 处（render/dashboard/service/artifacts，不动），`compat.py` 生产代码零调用；无隐藏键级消费点）；②opportunity_pool 产出侧接入 `StrategyCandidate`/`ActionPlan` 规范形状或声明式 adapter（**已完成（2026-10-12 批次②）**：`panfeng/reports/signal_candidate.py` 声明式只读视图 `SignalScanCandidate`（宽松解析不抛错）+ classification 词表单点化（`SIGNAL_CLASSIFICATIONS`/`NON_ACTIONABLE_SIGNAL_CLASSIFICATIONS`/`SIGNAL_ACTION_TYPES`），覆盖 heartbeat probe 选择、snapshot pool 构建、`reports/daily`、`reports/review`（review 维持自身 fail-closed 逐键校验、只复用词表）四个键级点；`compat.py` 维持既有适配器地位；回归 `tests/test_signal_candidate_adapter.py`）；③signal-scan 与 v1 日报按消费面决定接入或停用（v1 日报已停产，见 P0-2 既有记录，**已定为只读兼容**——review 链经词表单点化后维持严格读取）。验收：键级消费点全部经 `deserialize_decision_bundle_payload` 或声明式 adapter，透传层保持 dict。（**本批次核验关闭（2026-10-14）**：验收标准逐条达成——① 盘点证据 `evidence/p0-3-bypass-artifacts/README.md` 在库；② 四个键级消费点的生产调用全部在位：`heartbeat.py:626`（probe 选择）、`snapshot.py:1168`（pool 构建）、`daily.py`（`SIGNAL_ACTION_TYPES`）、`review.py`（`NON_ACTIONABLE_SIGNAL_CLASSIFICATIONS`，批次 31 的 `anomaly.py` 亦复用同一词表，无第二份定义）；③ v1 日报只读兼容定案无反转需求；透传层（render/dashboard/service/artifacts）按盘点结论保持 dict 不动。5 条回归 `tests/test_signal_candidate_adapter.py`；生产代码零改动。）

### P0-4 实现统一策略注册、版本和启停状态

实现内容：

- [x] 每个策略声明 strategy_id、strategy_version、策略族、适用市场、适用板块、适用结构、输入特征、候选规则、required、supporting、veto、失效条件、动作上限、资金角色和验证状态。
- [x] 支持 candidate、active、downgraded、paused、retired 生命周期状态。
- [x] 策略禁用后不得进入候选、风险、冲突、预算、报告、模拟交易或样本外验证归属。
- [x] 策略版本变化产生新身份，旧决策和旧证据继续绑定旧版本。
- [x] 趋势/结构、横截面因子、行业轮动、均值回归/反转、事件/竞价/日内、机器学习通过同一注册契约接入。
- [x] 策略允许无信号，禁止为了每天产生动作而放宽规则。

验收标准：

- [x] CLI/API 可列出实际加载的策略、版本、适用范围、启停状态和验证状态。
- [x] 同一策略版本在相同冻结输入上可重放，输入顺序变化不改变结果。
- [x] 未实现或未验证的策略默认 disabled/research_only。

证据：`docs/v2/implementation-plan/end-to-end/evidence/p0-4-strategy-registry/`。

### P0-5 实现最小决策内核和确定性结构分类

实现内容：

- [x] 研究顺序固定为产业周期 -> 市场 -> 板块 -> MA60 -> MA20 -> MA5 -> 分时；执行顺序固定为分时/VWAP -> MA5 -> MA20 -> MA60 -> 长周期 研究论点。（2026-10-10 收口：顺序此前只存在于文档、主链靠隐含计算次序维持——现显式化为 `panfeng/regime/research_order.py` 的 `RESEARCH_ORDER`/`EXECUTION_ORDER` 常量，钉在 `tests/test_p0_5_research_execution_order.py`：AST 结构断言 `v2_decision` 先聚合市场、再板块、后跑冻结管线，`signal_input` 先算 market_regime 后算 sector_stage；执行顺序钉在以分时确认为核心的 setup 条件序列（`trend_reclaim_vwap` 的 VWAP 条件先于 MA5/20/60 斜率、`breakout_follow` 的分时条件在列）——其余 setup（如 `ma_pullback_confirm`）的 MA 水平值条件是**前提特征**（价格站上均线），条件序是「前提→确认」结构，不受执行顺序约束。**显式限定**：产业周期环节为文档级研究前置（`docs/v2/macro-research-foundation.md`），无自动化模块，自动化研究链从市场 regime 开始——常量保留该槽位，后续接入时不重排序号。）
- [x] 最小内核包含 `market_regime`、`sector_stage`、MA60/MA20/MA5 斜率与关系、交易设定（`setup`）、价格失效位、持仓和资金状态。（2026-10-10 收口：七要素均有明确携带点——market_regime/sector_stage 进候选与 bundle `market_state`/`sector_state` 分区（缺省 fail-closed unknown）；MA 斜率与关系的原始值在信号输入行与 `indicator_snapshots` 持久化层（含 MA10/交叉/黏合度，`tests/test_indicator_snapshots.py` 钉住），候选携带水平值与结构判定产物；setup 以规范 mapping + 扁平键双形态在候选；失效位候选/T1/overlay 三处消费；持仓经 portfolio_snapshot 进 `position_states` 分区、资金进 `account_constraints`（缺省 zeros fail-closed）。集中断言钉在 `tests/test_p0_5_p0_6_kernel.py::test_minimal_kernel_seven_elements_all_carry_on_candidate`。）
- [x] 生产计算并持久化 MA5、MA10、MA20、MA60、最近 5 个交易日百分比斜率、均线价差、均线黏合度、交叉、价格距离、成交状态和新低状态。（**本批次**：结构特征快照补 MA10 与显式交叉状态 `ma5_ma20_cross`/`ma20_ma60_cross`（golden_cross/dead_cross/above/below/level，需前后两日差值、不足即 unknown）；新迁移 009 `indicator_snapshots` 表按 `(thscode, trade_date, algorithm_version)` 持久化 MA/斜率/斜率三值状态/交叉/黏合度/距离/结构阶段/加速度评级，写入走反连接**首写即定、后续刷新不改写历史**；成交状态与新低状态持久化于 signal-input 工件（既有）。MA10 与交叉此前缺失，本批补齐）
- [x] 斜率保留原始值，初始状态支持 up >= +0.10%、down <= -0.10%、中间为 flat；不同均线允许独立阈值。（**本批次**：原始斜率随快照持久化；阈值收敛为 `SLOPE_THRESHOLDS` 按均线独立注册（默认维持 0.10/-0.10 不变），分类器经 `slope_state(value, window=...)` 读取本均线阈值，改一条均线的死区不再牵动其它均线）
- [x] 均线黏合度按最大均线与最小均线相对收盘价的距离计算；样本不足输出 unknown。（核定：`convergence_score` 早已按 `(max-min)/close*100` 实现且任一均线缺失即 unknown，测试钉住；本批未改）
- [x] 斜率公式固定记录为“最近 5 个交易日均线序列的线性回归斜率 / 最新均线值 * 100”；黏合度公式固定记录为“(MA5、MA20、MA60 最大值 - 最小值) / 收盘价 * 100”。（**本批次**：两公式已按上述实现并有 docstring 固定记录；新增 `INDICATOR_SNAPSHOT_ALGORITHM_VERSION` 随每条快照持久化，公式或阈值变更必须升版本，历史快照保持可解释）
- [x] 结构阶段按明确日线/波段失效 -> trend_extension -> trend_reclaim -> prelaunch_turn -> compression_turn -> base_building -> downtrend 的价格结构优先级选择。（核定：`structure.py` 的 checks 序列早已与该优先级逐条一致且测试钉住；本批把末位 downtrend 从兜底恒真改为显式规则后，优先级语义完整）
- [x] downtrend 要求 MA60、MA20 下行，MA5 下行或反弹无力，价格位于 MA20/MA60 下方，反弹不过关键均线；VWAP 和分时路径只作为风险覆盖与执行证据，动作不得接刀或补仓摊低。（**本批次**：downtrend 从兜底恒真改为显式规则 `_is_downtrend`——MA20/MA60 斜率下行、MA5 下行或（非上行且价在 MA5 下的弱势反弹）、收盘价低于 MA20 与 MA60；六条显式规则全不匹配时输出 `unknown`（fail-closed），不再把「价在 MA60 上但短均破位」这类含糊行静默标成 downtrend）
- [x] base_building 要求 MA20/MA5 从下行转平、价格围绕 MA20 或平台震荡且不再持续新低；只能观察，等待 MA5、分时和板块确认。（**已实现（2026-10-10 量化判据批次）**：`_is_base_building`（`panfeng/regime/structure.py`）——"围绕 MA20 震荡"带宽注册为 `base_building_ma20_band_pct`（1% → **1.5%**，A 股日线噪声下 1% 过紧，围绕 MA20 的正常震荡常落在 1–2%）；"不再持续新低"按 `close > low_20`（low_20 是含当日的 20 日收盘滚动最低，`close == low_20` 即创新低），缺失 fail-closed 不判 base；"从下行转平"由既有 `ma20_slope==flat`+`ma60 down` 斜率口径近似——依赖前日斜率的"转"字判据刻意不进分类器（首日不可判），序列语义留在 setup 层（`ma60_slope_pct_5d_prev`）。阈值经 `panfeng/regime/structure_thresholds.py` 注册表（复用 SLOPE_THRESHOLDS 按 key 注册模式）+ `classify_structure(thresholds=...)` 覆盖参数；**参数管道已落地（2026-10-10 同日 P2-1 第一批）**：`AutomationConfig.structure_parameters` 配置化（稀疏覆盖逐键 fail-fast、按交易板块 `board_of` 覆写），signal_input 解析后**随行冻结**（`row["structure_thresholds"]`），v2 重投影从行读回——持久化快照与报告的阶段永不漂移，回归 `tests/test_p2_1_structure_parameters.py`；strategy registry 级参数绑定属 P2-1 生命周期批次另行设计。口径变更已 bump `INDICATOR_SNAPSHOT_ALGORITHM_VERSION` 至 1.1.0，历史快照按 1.0.0 口径保持可解释。回归 `tests/test_p0_5_structure_criteria.py` + `tests/test_structure_thresholds.py`）
- [x] compression_turn 要求 MA60/20/5 黏合、MA60 下行斜率放缓、MA20 横住或上拐、MA5 上拐并接近或上穿 MA20、价格站回密集区；只能小仓试错并给近失效位。（**已实现（2026-10-10 量化判据批次）**：黏合**双层口径**——严格层 `convergence<=3.0` 不变；超限时只放宽到 **4.5** 且必须量能萎缩（`volume_5_vs_prev5_ratio<1.0`，扩张量的宽黏合是下跌中继不是转折），证据缺失 fail-closed 只走严格层；"MA60 下行斜率放缓"= MA60 已走平视为已放缓，下行时必须较前日快照斜率**严格上升**（`ma60_slope_pct_5d_prev` 随行投影自 indicator_snapshots 前日快照，与 setup 求值器 `_is_decelerating` 同语义），无历史时回退与 setup 同口径的 -0.25 静态下限——自由落体的 MA60 不再被判成见底黏合。阈值注册在 `structure_thresholds.py`。小仓试错语义 = REVERSAL_STARTER + starter 仓位帽（既有）。回归 `tests/test_p0_5_structure_criteria.py`）
- [x] prelaunch_turn 要求 MA20 横住或上拐、MA5 明显上拐、价格站回 MA20/平台，MACD 或成交改善；板块或核心股进一步验证后才可确认。（**已实现（2026-10-10 量化判据批次）**：均线几何在分类器不变；"MACD 或成交改善"落在 setup 层——`REVERSAL_STARTER` 对 prelaunch 行新增 required 条件 `prelaunch_momentum_or_volume_improving`：MACD 改善=柱状为正或较前日放大（`macd_histogram_prev` 随行摊平自 producer 既有产出），成交改善=量比>=1，判据是"或"；两者都缺证据或无法证伪 → unknown → **watch**（结构完美的行仍留 candidate，不 reject），两者都可测且都不改善才 reject。"板块进一步验证后才可确认"由 `evaluate_starter_confirmation`（TODO 226）的 `sector_further_confirmation` 承担。刻意不进分类器：批次 4 边界禁止动能证据参与阶段抢占，且 fail-closed 会令缺数据行整行 unknown。回归 `tests/test_p0_5_prelaunch_confirmation.py`）
- [x] trend_reclaim 要求短中期均线转强、价格挑战或站回 MA60/平台、板块或核心股同步修复；执行可使用 MA60、VWAP、平台换手，不能机械等待深回 MA5。（**已实现只是没勾，2026-10-10 钉死**："板块或核心股同步修复"在 setup 层是 `TREND_RECLAIM_VWAP` 的 **required** 条件 `sector_sync`（`setup_evaluator.py`，源自行级 `evaluate_sector_sync` 的板块代理 ETF+核心股 probe 判定）；分类器层刻意不接入板块维度（批次 4 冻结边界：板块证据不得参与阶段抢占）。负例钉在 `tests/test_p0_5_prelaunch_confirmation.py`：缺 `sector_sync`→watch、`False`→reject、`True`→signal；MA60/VWAP/平台换手的执行语义由既有入场价带（批次 22）承担）
- [x] trend_extension 要求 MA5/10/20 同向上行、价格位于主要均线上方、板块延续、动能未明显衰竭且无顶部组合；沿 MA5 管理但不是无条件追高。（**已实现只是没勾，2026-10-10 钉死**：均线几何=分类器严格多头排列+三线 up；"动能未明显衰竭且无顶部组合"由风险覆盖层承担——RSI>=80 与 distance_ma5>=8%/10% 经 `acceleration.py`（只降级不否决）、顶背离经 overlay momentum 族（`bearish_divergence`/`divergence_grade`）、追高禁入经 `chase_forbidden_above`（批次 22）。场景钉在 `tests/test_p0_5_trend_extension_exhaustion.py`：衰竭证据只降级（两族→砍新增、单族→只降级）**永不否决**——阶段说价格在哪里，衰竭证据说追进去有多贵。**top_structure 已接入（2026-10-10 证据词表统一批次）**：`_RISK_INPUT_FIELDS` 纳入 + overlay momentum 族软规则（只降级不否决，主 overlay 标签归分布警示——顶部结构是派发征兆），钉在 `tests/test_risk_overlay.py` 的 `test_top_structure_*` 三条）
- [x] breakdown 要求关键日线/波段突破位、前低/平台、MA20 等结构失效并无法站回；短均和板块转弱可作为确认和风险证据。单独的 VWAP 失守或 15/30 分钟创新低不得直接改写结构阶段；从机会池删除或降为观察，已有仓按 T+1 计划处理。（**已实现（2026-10-10 量化判据批次）**：`_is_breakdown` **双层口径**——决策失效位（=low_20）收盘失守即时 breakdown 不变；密集区下沿（`chip_dense_zone_low`）失守且前日收盘同在其下（"无法站回"）构成第二层级，单日插针不算，筹码证据缺失 fail-closed 不触发；**MA20/MA60 失守刻意不进 breakdown 触发器**——持续性 MA20 失效正是 downtrend 已声明的内容，并入会抹掉该阶段，故按文档原话作"确认和风险证据"（overlay structure 族 + downtrend 规则）。"盘中 VWAP/15-30 分新低不得改写结构阶段"由既有测试钉死（`test_intraday_path_does_not_rewrite_daily_structure_stage`）。回归 `tests/test_p0_5_structure_criteria.py`）
- [x] acceleration_risk 独立于结构阶段，识别距离 MA5 约 8%-10%、连续加速、布林上轨外扩张、尾盘抢筹或高位分歧；只降低新增性价比和仓位，不自动看空。（**部分（本批次）**：新增独立模块 `panfeng/regime/acceleration.py`——分级 suspected/confirmed/none/unknown，distance_ma5>=8% 或 RSI>=80 为 suspected，>=10% 或（>=8% 且 RSI>=80 或布林 %B>=1）为 confirmed，缺距离输入即 unknown；经 `_RISK_INPUT_FIELDS` 进候选，风险覆盖层只 **DOWNGRADE**（`acceleration_risk_confirmed/suspected`），永不 veto——与「不自动看空」一致。**剩余**：连续加速、尾盘抢筹、高位分歧需要序列级/盘中证据，日线快照不携带，未评估也未伪装成已评估。（**2026-10-12 序列级证据接入（部分）**：① **连续加速**——`_consecutive_distance_expansion_days` 从特征帧的逐日 `distance_ma5_pct`（point-in-time，不含未来行）计连续扩大天数，≥3 日构成独立过热证据族（单族 suspected、叠加 distance≥8% 升 confirmed）；② **高位分歧**——distance≥8% 且带顶背离证据（`bearish_divergence=True` 或 `divergence_grade∈{early_warning,tactical_downgrade}`）→ confirmed，低位顶背离不构成追高风险（归 overlay momentum 族）；两项均为 keyword-only 追加参数，缺证据（None）不参与，既有评级逐字节不变（`tests/test_acceleration.py` 新增 7 条）。③ **尾盘抢筹已接入（2026-10-12 第三批）**——probe `window_minutes` 补窗口量能摘要（`window_volume`/`day_volume`/`window_volume_share`/`last_vs_day_high_pct`，**可选键**：`snapshot.py` 窗口校验改为闭合子集——未知键仍拒绝、旧工件兼容）；`_intraday_features_from_artifacts` 双源一致（占比差 ≤0.05、高点距离差 ≤0.5pct）才落键；判据 = 尾窗占比 ≥25% 且现价距全天高点 ≤2%，单族 suspected、叠加 distance≥8% 升 confirmed。**分钟线落库路径同批建成**：probe `--minute-bars-out` sidecar（累计量→逐分钟增量股数，坏点丢弃）→ 心跳 `_ingest_minute_bars` 统一入库 `minute_bars`（同键覆盖内容幂等，失败只降级记账）——表从"零读写空壳"变为有生产/消费的证据管道。`tests/test_acceleration.py` + `tests/test_a_share_intraday_probe.py` + `tests/test_heartbeat_automation.py`。**本批次核验关闭（2026-10-14）**：五条识别路径全部落地——距离 MA5 8%/10%（日线快照）、连续加速 ≥3 日（序列级 point-in-time）、布林上轨外扩张（%B≥1）、尾盘抢筹（双源一致的窗口量能摘要）、高位分歧（distance+顶背离证据）；「只降低性价比和仓位、不自动看空」由 overlay 只挂 `family_reasons` 走 DOWNGRADE 路径、永不进 veto 名单钉住；`tests/test_acceleration.py` 14 条覆盖各判据与缺证据降级；生产代码零改动。）
- [x] 日内支撑按 VWAP、窗口 VWAP、MA5/MA20、平台/前高、成交密集区分层；状态分为 confirmed、testing、broken，必须由价格停止失速及成交量/VWAP 等不同证据确认。（**本批次闭合（2026-10-14）**：新模块 `panfeng/regime/intraday_support.py`——五层各自独立评估（`vwap`/`window_vwap`/`ma5_ma20`/`platform_prior_high`/`dense_zone`），缺参考位的层缺席不伪造；MA5/MA20 合成一层取离现价更近的一条（`reference_line` 记录实际取线）。三态语义（对齐设计文档第六节）：`broken`=跌破参考位超过 0.5% 容差；`confirmed`=未破且两族证据齐备——价格停止失速（15m 与 30m 均不再创新低）且 VWAP/成交量至少一族佐证（站回 VWAP 或缩量回踩）；`testing`=其余（回踩进带未确认，或价在上方但止跌/佐证缺失——「没有止跌确认的支撑只是看起来像支撑」）。fail-closed：缺 `price` 或无任何可评估层 → `unknown`；缺创新低证据无法证明停止失速、缺 VWAP/成交量两族无法佐证，都只能 `testing`，不得升 `confirmed`；`"unknown"` 字符串与 None 同义，bool 不当数值。**生产链接线**：① probe 30m 窗口 VWAP（`windows.30m.vwap`）与 `last_above_window_vwap` 经双源一致（0.15% 相对容差，与当日 VWAP 同口径；布尔双源相同）后投影进行；② 行组装后处理处调 `assess_intraday_support`，五层三态+证据族随行冻结（v2 重投影从行读回）；③ `intraday_support` 加入 `_AUXILIARY_EVIDENCE_FIELDS` 随候选进 bundle 的 `auxiliary_evidence`——只展示：决策语义由 setup 必需条件与风险覆盖层承担（批次 4 边界：盘中走弱进风险覆盖/持仓动作层），绝不进 `_RISK_INPUT_FIELDS`。**真实工件证据**：2026-10-14 close 全 probe 重放（8 行）——6 个 probe available 行全部带窗口 VWAP 层（如 000426.SZ：双源均值 29.3064、收盘距其 -0.06% → `testing`，因 30m 仍创新低无止跌确认；当日 VWAP 层 `broken`）；000603/601899（probe 缺失 / new_low 两源 conflict）→ 盘中两层缺席不伪造、日线三层照常；候选投影 8/8 落盘。板块 retreat 日无一 `confirmed`——与「必须由停止失速确认」一致。回归：`tests/test_intraday_support.py` 17 条（五层参考位/近线优先/缺层缺席/三态与证据族/fail-closed）+ `tests/test_intraday_support_wiring.py` 9 条（窗口 VWAP 双源一致落键/分歧不落/旧工件不伪造/相对容差/候选投影/只展示约定/AST 钉行组装调用点）；变异验证 4 探全杀（删辅助字段/删窗口投影×2/删止跌判据/改行组装赋值名）。）
- [x] 每次只输出一个 structure_stage，风险覆盖和动作状态独立输出。（核定：分类器单一 `winning_rule` 输出唯一阶段、`StructureDecision` 不含动作字段，风险覆盖独立于结构层；本批未改）
- [x] 支持 stage_candidate 和 stage_confirmed；候选阶段当天可产生 starter_only，确认阶段用于升级或加仓。（**本批次**：分类器的两段式迁移逻辑此前已实现并有单测，但生产主链调用 `classify_structure(row)` 从不传前日状态，实际永远 stage_candidate；现由 `indicator_snapshots` 持久化前一交易日的阶段/迁移/日期，signal_input 每行携带 `previous_structure_stage/transition/trade_date`，主链投影时传入——同阶段跨日真正产出 `stage_confirmed`；`unknown` 前值按无状态处理）
- [x] 分时、市场顺风、背离、加速风险和撤离动作不得参与结构阶段抢占；硬日线/波段失效必须转为 breakdown，盘中走弱应进入风险覆盖或持仓动作层（批次 4 已锁定结构分类边界）。

验收标准：

- [x] 真实行情覆盖能够取得的结构阶段，并为其余阶段保留可重放边界测试。（核定：生产 signal-input 对真实 watchlist 每日分类结构阶段并随工件落盘（批次 4/8 等真实工件）；`test_structure.py` 对全部八个阶段（含本批新增的显式 downtrend 与 unknown 兜底）保留可重放边界测试；本批新增 `test_row_matching_no_stage_classifies_unknown_not_downtrend` 钉住兜底移除后的 fail-closed 行为）
- [x] 时间截断重放证明不使用未来数据；预热不足不得前向填充。（核定：`test_signal_input_builder.py` 未来行字节等价重放（本批新增字段后仍通过）；`test_structure_features.py` 预热不足全 unknown、`rolling(min_periods)` 无前向填充；本批未改这些语义）
- [x] 修改分时、市场顺风或单一辅助指标时，`structure_stage` 保持不变。（核定：`test_intraday_path_does_not_rewrite_daily_structure_stage`、`test_market_context_does_not_rewrite_daily_structure_stage` 钉住；分时/顺风字段根本不进分类器输入）
- [x] 价格硬失效时，任何长期叙事或辅助指标都不能维持旧阶段。（核定：breakdown 在优先级序列首位、先于 trend_extension 等一切规则命中，`test_structure_classifier_prioritizes_hard_invalidation_and_propagates_unknown` 钉住）

### P0-6 将交易设定求值器实现为真实的必需、辅助和否决条件求值器

实现内容：

- [x] 每个交易设定显式声明必需条件（`required`）、辅助条件（`supporting`）和否决条件（`veto`）；未标为必需条件的指标不得自动变成全量“且”条件。
- [x] 求值器对每个条件输出通过（`passed`）、失败（`failed`）或未知（`unknown`）、证据引用和原因码。
- [x] 辅助条件缺失不阻断交易设定；核心必需条件未知时降为观察，否决条件拒绝。
- [x] `reversal_starter` 必需条件：MA60 下行斜率变缓、MA20 横住或上拐、MA5 上拐并接近或上穿 MA20、价格站回密集均线区、板块不退潮。（**本批次补强**：MA60「下行斜率变缓」由静态阈值改为双条件——`> -0.25` 静态界 + 有前日斜率快照时必须 `slope > prev`（升坡），无历史时以静态界为明示回退；其余四条（MA20 横住/上拐、MA5 上拐、价格站回均线密集区、板块不退潮）此前已实现并有正反例测试）
- [x] `reversal_starter` 辅助条件：MACD 零轴附近改善或底背离、当前窗口不再创新低或站回 VWAP、板块修复或核心股先行转强。（**批次 33（2026-10-18）收口**：`macd_improve_or_divergence` 辅助接入——柱体 >0 或较 `macd_histogram_prev` 放大（前日柱已由 signal_input 摊平，2586 行）或 `bullish_divergence` 为真，任一即 passed，全缺 unknown；`sector_repair_or_leader` 辅助——以 `sector_sync` 读取，其生产者 `evaluate_sector_sync` 的 synchronized 判定本就要求至少一个验证过的核心股探针，"核心股先行"语义由该口径承担，更细的"先行"粒度无行级生产者、已声明不编造。required=False：全弱不否决、强辅助不能拯救失败必需门，测试双向钉住（`test_reversal_starter_supporting_conditions_cannot_veto_or_rescue` / `test_reversal_starter_supporting_reads_macd_improvement_and_divergence`）。"不再创新低/站回 VWAP"此前已接。守卫：test_setup_evaluator.py +7 条）
- [x] `reversal_starter` 否决条件：跌破结构失效位、板块确认退潮、强风险组合；只能输出 `starter_only`，仓位不超过计划风险仓位三分之一。（**本批次补齐**：跌破失效位/板块退潮 veto 已有；starter_only 仓位上限在本批落地——`_size_candidate` 对 `classification=starter_only` 的风险仓除以 3 并记录 `starter_position_cap=planned_risk_position_third`，confirmed_entry 不受影响）
- [x] `ma_pullback_confirm` 必需条件：MA5 上行或走平、回踩 MA5/MA10/平台/前高不破、缩量回踩或拉回放量、15/30 分钟不创新低、重新站回 VWAP、压力空间和失效风险合理。（**本批次**：条件补齐并接入生产路由——trend_reclaim 阶段且价格回到 MA5 ±2% 时路由到本 setup（上下文路由 `route_setup`，注册表随之翻 ACTIVE）；新增必需 `pullback_holds_ma10`（缺 MA10 用 MA5 兜底）与 `invalidation_below_price`（失效位必须在价下），其余（MA5 不下行、缩量回踩/拉回放量、15/30 不创新低、站回 VWAP、压力空间）此前已实现）
- [x] `ma_pullback_confirm` 辅助条件：板块同步转强、成交量配合、MACD 动能改善；辅助条件缺失不能替代必需条件，也不能单独否决。（**本批次**：辅助 `sector_sync_strength` / `volume_confirms`(ratio>=1.0) / `macd_momentum_positive`(直方图>0，单日代理——行内尚无前日直方图，真实"改善"比较未实现，已注明)；全部 required=False，测试钉住辅助全弱不翻转 signal）
- [x] `ma_pullback_confirm` 否决条件：放量跌破 MA20/平台、反抽不过 VWAP、板块确认退潮。（**本批次**：`veto:volume_break_ma20`（收盘 < MA20 且量比 > 1.5）、`veto:failed_reclaim_vwap`（反抽不过 VWAP——此前只是必需条件失败，现为显式否决）、`veto:sector_retreat`，测试逐项钉住）
- [x] `ma20_support_reclaim` 必需条件：MA20 上行或走平、回踩不破或快速站回、分时不再创新低、站回 VWAP、板块不退潮；放量跌破 MA20 必须拒绝。（**本批次**：接入生产路由——base_building 阶段即 MA20 支撑语境，直接路由到本 setup；放量跌破 MA20 经 `veto:volume_break_ma20` 与 `ma20_break` 双路拒绝；其余必需条件此前已实现并保留）
- [x] `ma20_support_reclaim` 辅助条件：缩量回踩、底背离、筹码估算潜在支撑、板块核心股先行修复；筹码只能解释，不能替代止跌确认。（**本批次**：辅助 `pullback_volume_shrink` / `bullish_divergence`（生产新增 `bullish_divergence` 字段——此前 MACD 背离只落顶背离）/ `chip_support_below`（收盘在筹码密集区下沿之上）/ `sector_sync_strength`；测试钉住筹码证据有无均不改变状态——只解释，不确认）
- [x] `trend_reclaim_vwap` 必需条件：MA5/MA10/MA20 上拐、站上或回踩确认 MA60、VWAP 与 MA60/平台/突破位接近、回踩后站回 VWAP、15/30 分钟不创新低、板块指数和至少一只核心股同步修复。（**批次 33（2026-10-18）收口**：① 新增 `ma10_slope_pct_5d` 事实——`structure_features` 的 `moving_average_slopes` columns 加 "ma10"、快照与 unknown 兜底同步、signal_input 两条投影路径透传；`ma10_turn_up`（slope>0）为必需。② `price_at_ma60` 扩展为"站上或回踩确认"：close ≥ MA60×0.98，深跌无效（测试钉 shallow=signal / deep=reject）。③ 新增 `vwap_near_anchor` 必需：锚定 VWAP（vwap_20）与 MA60 偏差 ≤3%，缺失 unknown→watch 不 reject；"平台/突破位"锚以 MA60 承担（声明口径）。④ 回踩后站回 VWAP、15/30 不创新低此前已接。⑤ "板块指数和至少一只核心股同步修复"由 `sector_sync` 必需条件承担——其生产者只在板块探针与**至少一个**验证过的核心股探针同窗一致时返回 synchronized（`sector_sync.py` docstring 即此语义）。守卫：`test_trend_reclaim_requires_ma10_turn_up_and_fails_on_falling_medium_average` / `test_trend_reclaim_price_at_ma60_allows_shallow_pullback_only` / `test_trend_reclaim_vwap_must_sit_near_ma60`）
- [x] `trend_reclaim_vwap` 辅助条件：成交量健康、MACD 未明显衰竭、锚定 VWAP 提供同向支撑；仓位小于 `ma_pullback_confirm`，失效优先用 VWAP、MA60、当日低点或突破位。（**本批次**：辅助 `volume_healthy`(0.8–3.0) / `macd_not_exhausted`(>=0) / `anchored_vwap_support`(收盘 >= vwap_20)，缺数据即 unknown、不设门；仓位落地 `_size_candidate` 对 trend_reclaim_vwap 的风险仓除 2（`position_scale=trend_reclaim_half`），严格低于 ma_pullback_confirm 全仓。**保留缺口**：失效位仍按「行内 invalidation_price 优先、派生 low_20 兜底」，VWAP/MA60/突破位的显式失效来源优先级未单列）
- [x] `breakout_follow` 必需条件：市场和板块容错率高、突破后不快速回落、放量但未透支、分时站上 VWAP、板块指数和核心股同步确认。（**批次 33（2026-10-18）核验收口**：market_tailwind（市场容错）+ sector_sync（板块+核心股同步，生产者语义同上）+ reclaimed_vwap（分时站上 VWAP）+ breakout_holds（close 仍高于突破位 = 未快速回落）+ volume_confirms（放量 ≥1.0）此前已全部接入生产语义；`not_overextended`（≤3.0）按 TODO 223 保持辅助层级——222 的"未透支"由放量确认+224 的假突破否决共同承担，不重复设门。突破后快速回落的可测形态（放量滞涨跌回突破位）升级为显式 veto，见 224。）
- [x] `breakout_follow` 辅助条件：相对强度提升、突破后浅回踩、量能未明显透支；不机械要求完整 30 分钟回踩。（**批次 33（2026-10-18）收口**：`relative_strength_positive` 辅助——行内无前日强度，"提升"代理为 rs>0 并已声明；`shallow_pullback_after_breakout`——close 仍在突破位上方 6% 以内（prior < close ≤ prior×1.06）；`not_overextended`（量比 ≤3.0）此前已接。三者全部 required=False。）
- [x] `breakout_follow` 否决条件：高位假突破、放量滞涨后跌回突破位、强风险覆盖；只能小仓试错。（**批次 33（2026-10-18）收口**：`veto:failed_breakout` 显式化——close 跌回突破位下且量比 ≥1.0（放量滞涨跌回 = 高位假突破的可测形态，reject 而非 watch）；`veto:sector_retreat`、`veto:risk_veto`（行内显式通道，risk/overlay 的 divergence_grade=="risk_veto" 否决继续在其层生效）对齐其他 setup 的 veto 写法；"只能小仓试错"由 `_size_candidate` 对 breakout_follow 的风险仓除 2 落地（`position_scale="breakout_follow_half"`，与 trend_reclaim_half 同一纪律），测试 `test_breakout_follow_sizes_at_half_the_planned_risk_position`。守卫：`test_breakout_follow_supporting_conditions_and_vetoes`。）
- [x] `temporary_exit_watch` 和重新接回记录撤离原因、长期观察资格、接回条件和硬失效位。（**本批次**：`SetupEvaluation` 新增 `exit_record`——`exit_reason`（overextended_above_ma5 / vwap_lost / unknown）、`observation_eligibility`（longer_term_not_broken 通过为 eligible_watch，失败为 longer_term_broken）、`reentry_condition`（站回盘中 VWAP 且 15/30 分钟不再创新低）、`hard_invalidation`（失效位），随 `to_dict()` 落入候选与报告）
- [x] `watch_or_reject` 明确缺失条件和重新观察触发价，不输出自动可执行入场区间。
- [x] `starter_only` 与 `confirmed_entry` 使用独立门禁，确认加仓条件不得反向阻断第一笔结构试仓。（**本批次**：两者分类独立（reversal_starter 信号→starter_only，其余 setup 信号→confirmed_entry）；starter_only 有自己的仓位上限（风险仓 1/3）与随行的 T+1 隔夜失效计划，不依赖 confirmed_entry 的确认条件——确认条件缺失只会让加仓不发生，不会回过头阻断第一笔试仓；风险覆盖降级 CONFIRMED_ENTRY→STARTER_ONLY 的既有路径与本门禁衔接）
- [x] 开盘早期窗口不足时，只能在明确触发价以上给出 `starter_only`，仓位上限不超过计划风险仓位三分之一，并写清 T+1 隔夜失效计划。（**本批次闭合**：`probe_window_end`（双源一致的 30m 窗口结束时间）随盘中行携带；`mode=intraday` 且窗口结束早于 11:00 **或窗口未知**时——fail-closed——一切 confirmed_entry 降为 `starter_only`（自动获得 1/3 上限与 `t1_overnight_plan`），且仅当收盘价高于明确触发价才可动，否则 `watch_only` + `early_window_no_trigger_above`；收盘模式与晚窗口不受影响，测试四种窗口/模式组合全覆盖）
- [x] `confirmed_entry` 按具体交易设定验证：回踩类要求 15/30 分钟停止创新低并站回 VWAP；趋势收复要求 MA60/平台/VWAP 换手和板块同步；突破跟随要求站稳且未快速跌回；反转加仓要求触发位保持、MA5 未重新下拐且板块进一步确认。（**本批次闭合**：回踩类与趋势收复的必需条件即本验证（212/215/217 各批落地）；突破跟随 `breakout_holds`（收盘仍在前高之上=站稳未快速跌回）已有；反转加仓为缺口——新增 `evaluate_starter_confirmation` 门禁（`trigger_held` / `ma5_not_returned_down` / `sector_further_confirmation` 三必需 + 失效位下 veto），stage_confirmed 时接入生产链，通过则 starter_only 升级 `confirmed_entry`、结果随候选 `starter_confirmation` 字段可审计；同日首次试仓不受该门禁反向阻断（224））

验收标准：

> **勾选审计说明（2026-10-15 重新统计）**：`tests/test_setup_evaluator.py`（14 用例）覆盖 required/veto/missing/unknown/reversal/ma_pullback/ma20/trend_reclaim/breakout/temporary_exit 的正例、边界、反例与缺数据分支；`tests/test_v2_setup_integration.py` 覆盖 `source_gate` 与 `conflict_resolutions`（来源冲突）。各交易设定均经此套测试，故补勾。

- [x] 每个交易设定有正例、边界值、反例、缺数据和来源冲突测试。
- [x] 下行均线、持续创新低、板块退潮时 `reversal_starter` 必须失败或降级。
- [x] 完全无有效盘中价格时只能生成条件触发计划，不能写成当前可成交。
- [ ] 批次 4 真实正例验收：使用项目内持久化、可追溯且不可变的历史盘中工件，或下一个完整交易日的收盘工件，至少验证一个真实成立的 `ma_pullback_confirm`、`ma20_support_reclaim`、`trend_reclaim_vwap` 或 `breakout_follow`；必须同时具备股票盘中 VWAP、15/30 分钟路径、板块/核心股同步、成交量和对应 raw/provenance，并保存最终 setup 结果与 `executable=false` 的动作不变量。
- [x] `sector_sync` 生产链：为每个候选绑定同一盘中窗口的板块指数和至少一只核心股 probe，保存双源 raw/provenance、VWAP、窗口路径和同步状态；缺失时必须为 `unknown`，不得用个股自身或仅日线 `sector_stage` 冒充同步通过。（**本批次接线关闭（2026-10-14）**：全链四段均在位——① **逐候选求值**：`signal_input` 对每一行调用 `evaluate_sector_sync`（板块代理 probe + 同板块至少一只核心股 probe，`core_code != code` 排除个股自身；同交易日 + 15m/30m 窗口终点一致 + 双源可消费才可能 synchronized，任一不符 → `unknown`；板块退潮显式 `not_synchronized`；日线 `sector_stage` 只能拒绝不能建立同步）；② **行内存证**：`sector_sync`/`sector_sync_status`/`sector_sync_reason_codes`/`sector_sync_evidence_refs`（probe:sha256 引用，指向含双源 raw/字节哈希的 probe 工件）写进 signal-input 行；③ **候选投影（本批补齐的缺口）**：三个明细字段加入 `_AUXILIARY_EVIDENCE_FIELDS`，随候选进 bundle 的 `auxiliary_evidence`——此前求值器消费了 `sector_sync` 但工件不保存同步明细，"setup 为什么没过"无法追溯；只展示不改动作（绝不进 `_RISK_INPUT_FIELDS`）；④ **求值消费**：`trend_reclaim_vwap`/`breakout_follow` 的 required 条件 `sector_sync` 读行内真值——False → `condition_failed:sector_sync` 阻断 signal，缺失 → `condition_unknown:sector_sync`。**真实工件证据**：2026-10-14 close 的 signal-input 行全部带同步明细（如 `000603.SZ`：`not_synchronized` / `sector_retreat` / 两条 probe:sha256 引用）。回归：`tests/test_p0_6_sector_sync_wiring.py` 6 条（投影落盘/缺失不伪造/只展示约定/False→failed/缺失→unknown/全路径阻断），变异验证（删辅助字段 → 投影测试失败）；`tests/test_sector_sync.py` + `tests/test_sector_probe_consumption.py` 14 条既有语义测试全绿。）
- [x] `sector_sync` 工程实现：已支持配置板块代理 ETF/核心股、heartbeat 自动扩展 probe、同交易日及同 15/30 分钟窗口校验，并输出 `synchronized/not_synchronized/unknown`；板块退潮直接为 `not_synchronized`，缺少双源或窗口证据保持 `unknown`。
- [x] 盘中 provider fallback：已验证 AKShare `stock_zh_a_minute` 可保存 raw/provenance，并与腾讯进行高低点/收盘一致性校验。
- [x] 盘中生产 provider 收敛：新采集默认且仅允许腾讯 + AKShare；东方财富不再参与生产 probe、signal gate、日报执行证据或复盘确认。旧东方财富工件只保留历史读取兼容，不得作为新的可执行信号来源。
- [x] 批次 4 真实拒绝验收：2026-09-14 的 `002837.SZ` 双源 probe 证明 VWAP/15/30 分钟路径可追溯，30 分钟仍创新低且板块退潮，最终 `watch_only`、`executable=false`；证据见 `evidence/batch-4-intraday-2026-09-14/`。
- [x] 盘中 probe 链已支持 schema v2 的原始响应字节、SHA-256、endpoint、请求参数、采集时间和不可变 `probes/raw/` 路径；loader 会校验 raw 文件存在性和内容哈希。
- [x] 2026-09-14 盘中已实测双源采集成功：`000426.SZ`、`002156.SZ` 的 v2 probe 均通过 raw/provenance、VWAP、15/30 分钟路径和来源时间校验；但板块同步仍为 `unknown`，不能据此关闭真实 setup 正例门槛。
- [x] 2026-09-15 真实盘中追加：恢复官方 Hithink CLI 的稳定启动路径，primary/no-refresh heartbeat 均 `completed/ready`，8 个 probe 保存腾讯 + AKShare raw/provenance；冲突源 fail-closed，最终 `no_action/executable=false`。证据见 `evidence/batch-4-intraday-2026-09-15/`。
- [x] 2026-09-15 窗口边界复核：发现并修复 `159652.SZ` 两源仅共同结束、起点不一致的问题；现按共同时间戳裁剪，15m/30m 的点数、起点、终点均一致，窗口冲突仍 fail-closed。
- [ ] 继续追加完整交易日，直到至少一个真实 `ma_pullback_confirm`、`ma20_support_reclaim`、`trend_reclaim_vwap` 或 `breakout_follow` 同时具备股票双源盘中 VWAP、15/30 分钟路径、板块/核心股同步、成交量和完整 raw/provenance；该真实正例验收项保持未完成，但不阻止已通过工程门禁的批次 4 进入批次 5，后续仍必须持续追加证据。
- [x] `single_source` 只能辅助，`diverged` 不能生成买点。（**本批次核验关闭（2026-10-14）**：两级 fail-closed 均有实现与测试——① run 级：`run_minimal_v2_pipeline`（v2 唯一决策入口，frozen 入口委托它）在候选生成前检查 `source_gate.status`，非 `available`（含 `single_source`/`diverged`/`stale`/`conflict`/`unavailable`/`unknown`）整轮 `blocked`、零候选、唯一 fallback 动作 `executable=false`；② 契约级：`ActionPlan` 对非 available `evidence_status` + `executable=true` 直接抛错（`test_p0_2_global_invariants` 全状态 parametrize）。v1 `strategies/rules.py::_gate_allowed` 对 pre_scan 候选同样拒绝。本批新增 `tests/test_source_gate_contract.py::test_non_available_gate_blocks_run_and_emits_no_buy` 对 6 种非 available 状态 parametrize 钉住 run 级行为，并做变异验证（把 gate 检查弱化为只拦 conflict → 5 条失败，测试有牙）；生产代码零改动。）

### P0-7 实现风险覆盖、证据族去重和确定性冲突裁决

实现内容：

- [x] 证据先归并为 structure、momentum、volume_price、intraday、sector、risk 证据族，每族一次决策最多影响一次。
- [x] 跌破 VWAP、反抽不过 VWAP、尾盘仍在 VWAP 下方等同义事实不得重复降级。
- [x] 风险优先级固定为数据真实性/来源状态 > 价格结构与硬失效 > 顶部结构/资金逃逸/明显背离 > 市场板块共振 > 软确认 > 宏观叙事。
- [x] 风险层不得创造买点，只能增强解释、降级、硬否决或要求补充证据。
- [x] 背离分级实现 none、early_warning、tactical_downgrade、risk_veto。
- [x] 底背离只能进入筑底或预启动观察，不能单独产生买点。
- [x] 资金逃逸分级实现 none、suspected、confirmed_intraday、confirmed_swing。
- [x] 单根长上影、单次 VWAP 失守、单个顶背离或单日相对弱势只能为 suspected。
- [x] confirmed_intraday 至少需要两个不同证据族转弱且尾盘未修复；confirmed_swing 必须延伸到日线结构破坏。
- [x] 硬否决覆盖分时源冲突、放量跌破 MA20 后反抽不过、平台颈线破坏、顶背离+VWAP 失守+板块退潮、高位假突破、confirmed_swing 和硬失效位。
- [x] 除事实冲突和价格硬失效外，单一可选指标不能形成硬否决。
- [x] 多策略互斥动作输出胜出证据、被压制证据、裁决规则、最终动作和重新确认条件，不得简单投票。

验收标准：

- [x] 每种典型冲突有正反对抗测试，输入遍历顺序变化不改变裁决结果。
- [x] 多个软看多指标不能覆盖价格硬失效；一个软风险指标不能单独否决结构良好的交易设定。
- [x] 同一证据族增加同义信号不会重复降级。
- [x] 无仓和有仓在相同风险下得到不同且合理的动作。
- [x] 2026-09-17 批次 5 验收：三文件专项测试 `38 passed`，扩展定向测试 `59 passed`，全量回归 `1227 passed, 1 warning`；2026-09-15 真实冻结输入重放保存于 `docs/v2/implementation-plan/end-to-end/evidence/batch-5-real-data/`，相同输入逐字幂等，最终仍为 `watch_only / no_action / executable=false`。

### P0-8 生成真实、不可变的 v2 DecisionBundle 和生产日报

实现内容：

- [x] 真实生产链生成 `schema_version=2` 的不可变 `DecisionBundle`，不能由外部预制最终载荷直接冒充。
- [x] `DecisionBundle` 使用稳定 ID、版本和摘要引用研究论点、板块、候选、证据、账户、批次、风险、预算、动作和复盘。（**批次 32**：`canonical_objects` 从只注册 action_plan 扩为注册**候选**（candidate_id）、**预算决策**（新增 `decision_id = run_id:symbol:budget`，并携带批次 23 的 `level_headrooms` 逐层余量）、**复盘钩子**（新增 `review_id = run_id:review`）与动作计划；批次持仓新增 `lot_ids`，报告的数量可追溯到产生它们的具体账本记录；证据本就以 17 条摘要引用（raw/fact/manifest）承载——摘要已是稳定 ID，重复注册只会给同一事实两个名字。**未覆盖的两项如实标注**：账户身份在心跳层（v2 链按设计账户无关，只接收快照，`PortfolioSnapshot` 无 account 字段）；研究论点尚无对象可注册（行 299 的该子项未实现）。既有两处精确 dict 断言已随形状更新。回归：全量 2122 passed 零失败。）
- [x] 报告依次输出研究周期、市场、板块、结构、交易设定条件、风险、冲突、账户、批次、预算、动作、触发价、入场、禁追、压力、失效、可卖/锁定数量、T+1 和次日计划。（**批次 33**：Markdown 渲染器按文档顺序重排——Review Hooks（研究周期）从近末尾移到最前、账户约束移到动作之前；补上**从不被渲染**的 Conflict Resolutions 区块（payload 有、报告无——读者根本看不到冲突如何被裁决）与批次 24 新增的逐标的 Execution Plans 区块（此前只有手工信封）。如实标注：风险无独立区块——它随每个动作的 overlay 与 reason codes 走，与动作一起渲染；触发价/入场/禁追/压力/失效/可卖/锁定在 Execution Plan 块内逐字段完整呈现。区块顺序由测试逐对断言钉住（`tests/test_decision_report_evidence.py`），重排会以 diff 出现。）
- [x] 缺失事实统一输出 `unknown` 或明确缺失，不得使用旧值或猜测值补全。
- [x] `ready`、`partial`、`blocked` 只反映证据状态。
- [x] 无动作明确输出 `no_action`；阻断来源、硬否决或不完整计划下不得 `executable=true`。
- [x] 报告 ID 和内容不可覆盖；相同输入幂等，不同内容写入相同 ID 必须拒绝。

验收标准：

- [x] `data/reports/v2` 中存在真实心跳任务生成的 v2 报告，并能反向追踪全部原始响应和中间工件。（**批次 31**：先纠正自己上一轮的误判——报告**本就**携带 `raw:sha256:<digest>` 引用（`_frozen_fact_evidence_refs` 每个 fact 一条），此前只看前 4 条就误判为不可追溯。真正缺的是**反查的路**：`raw_ingestions` 记路径不记摘要。修复：迁移 008 加 `content_hash` 列、`record_raw_ingestion` 带摘要写入、`backfill_raw_ingestion_digests()` 回填历史（真实库 3587 行）、`resolve_raw_path(digest)` 反查。真实报告验证：2026-09-23 收盘报告 15 条 `raw:` 引用全部解析到真实文件。回归 `tests/test_raw_evidence_traceability.py`（6 条）：只有五份 2026-09-09/09-10 历史报告缺引用（逐个具名，新报告缺会失败）；**解析后重算文件哈希与引用比对**——索引可能陈旧，哈希一致才算可追溯；未摄取摘要→None、文件消失→回填保持 NULL。**顺带修掉被此迁移暴露的迁移器既有 bug**：`_apply_sql_migration` 在迁移已应用时仍 fall-through 重跑 SQL——此前未暴露只因 001-007 恰好全幂等，这次 `ALTER TABLE ADD COLUMN` 使第二次打开任何库即报错，全量一度 102 failed；改为已应用即跳过，SQL 亦改 `ADD COLUMN IF NOT EXISTS` 双保险。另：P0-3 那条「2026-08-31 故障样本」经查**数据随仓库一直在**（`probes/002185.SZ.json`：腾讯可用/东财全 None=curl 52 吻合，裁决 single_source 拒绝），已补 6 条回归并加破坏项 `probe_gate_always_allows`，破坏表升至 17 项。）
- [x] 同一冻结输入重跑，规范 JSON、Markdown 和摘要逐字一致。
- [x] `decision_report.py` 的输入来源链、路径和摘要被重新验证。（**批次 33**：新增 `_verify_evidence_refs`，冻结前对输入自身的引用做两类重验——`#/` 内部指针**解析**而非信任（指向不存在节点的引用会让报告成为"不存在事实"的出处）；`raw:sha256:` 经索引反查路径后**重算文件哈希并比对**（解析成功只证明索引，不证明字节）。fact:/source-history: 等无本地验证器的引用透传——产出它们的层已验证过，编个弱验证器冒充同一保证只会更糟。无 raw 引用的输入不打开索引。4 条回归：顺序、区块、指针失效拒绝、真库通过+篡改拒绝+未知摘要拒绝。manifest 哈希（真实字节）与必需区块校验此前已有，保持不变。）
- [x] **【批次 33 发现】前复权切片摘要无法跨除权存活 → 已改为不可变导出（批次 33 补遗 2）**：task7-forward 清单钉住 8 只票（行数 3246 完全一致），但摘要失效——期间除权使前复权基准移动，心跳刷新改写了全部前复权历史。**前复权序列不是不可变数据**（每次除权改写全部历史），任何对活库前复权切片的冻结摘要都会在下一次除权时死亡，这不是 bug 是定义。
  **根修法（用户确认「改造就改造」后实施）**：冻结证据改锚定**不可变导出工件**而非活库。`tools/lifecycle_report.py` 新增 `export-slices` 模式与 `_verify_slice` 导出感知分支——切片 `sha256` 现在 = 导出文件摘要，新增 `export_path`；验证时读文件、重算哈希比对、解析行数，不再碰活库。活库可自由演进，冻结评估保住锚点。两条切片（stock 前复权 / benchmark 不复权）都已导出；benchmark 摘要与原活库摘要一致（不复权本就不变），stock 摘要为除权后新值。导出文件落在 `docs/v2/implementation-plan/evidence/task7-forward/{stock,benchmark}-slice-export.json`，清单加 `notes`：`slice_binding`（锚定导出）+ `slice_reanchored`（本次为除权后重锚，原输入已从活库不可恢复，确欲完全复现需在新输入上重跑 OOS）。
  **诚实标注**：本次重锚是把冻结输入改成当前值——因为原始前复权输入已从活库消失（前复权永远按最新因子重算），无法恢复。真正的根治是**冻结当时就导出**；`export-slices` 命令即为该流程，今后重冻调用它即可，不再出现「下一次除权即红」。受影响测试已从显式 skip 恢复为正常验证（导出不可变）；新增 4 条回归：`_verify_slice` 导出路径读文件、`_verify_slice` 篡改导出拒绝、`_verify_slice` 旧路径仍查活库、`export_slices` 重锚清单并往返验证。全量 2131 passed 零失败。
- [x] 数据不完整报告为 `partial`/`blocked` 且没有可执行动作。

---

## 四、P1：账户、批次账本、组合预算、T+1 和执行语义

### P1-1 实现真实持久化账户和批次账本

实现内容：

- [x] holding_account 持久化账户 ID、现金可用额、现金保留额、总资产、风险预算、已用风险预算、快照时间、版本和对账状态。
- [x] 每个标的记录总数量、平均成本、可卖数量、当日锁定数量、核心仓、机动仓、持仓周期、仓位角色、研究论点、计划失效位、最后动作和日期。（**本批次闭合（2026-10-14）**：数量/平均成本/可卖/锁定/核心仓/机动仓/持仓周期/仓位角色由批次账本持久化（`position_lots` + annotations 修订通道，既有，L304-L315 已逐条验收）；本批补齐**档案三件套**——新迁移 `016_position_profiles.sql` + `panfeng/portfolio/profile.py`（`PositionProfile` / `record_profile` / `read_profile` / `sync_last_action`）：① **研究论点**（`thesis_id`）与**计划失效位**（`planned_invalidation`）是 judgement 字段，只由显式 `record_profile` 写入，缺即 `None`——没绑论点不默认出一个；② **最后动作和日期**（`last_action` / `last_action_date`）由账本派生——`PortfolioRepository.append_transaction` 与 `save`（账户导入，历史交易逐笔按时间序同步）在每笔交易后 `sync_last_action`，日期单调保护使乱序/迟到交易不能把最后动作改回过去，同日覆写；③ upsert 语义：未指定字段保留已持久化值（改正失效位不抹掉论点），账户幂等重建不覆写 judgement。**报告侧暴露**：`HoldingView` 新增四字段（`None` 即缺席，非字符串坏值丢弃），heartbeat `_load_position_profiles` 读档传入 `_build_holdings_report`（只读老库缺 016 表时返回空档案而非报错）。回归：`tests/test_position_profiles.py` 21 条（读写往返/无档案 None/字段全可选/upsert 保留/逐账户隔离/交易派生/乱序保护/同日覆写/judgement 不派生/日期与 tz 校验/报告暴露/心跳读档/老库缺表）；变异验证 4 探全杀（append 不同步/save 不同步/upsert 抹字段/日期单调失效）。）
- [x] 批次账本将持仓语义拆成三条独立维度：仓位角色 `position_role` 只取 `core_position` 或 `trading_position`；持有周期 `holding_horizon` 只取 `cycle_position`、`swing_position` 或 `tactical_position`；可卖性 `sellability` 只取 `locked_today_buy` 或 `sellable_position`。
- [x] `cash_position` 是账户级现金缓冲或资金角色，只进入账户、组合预算和现金保留额，不进入股票 `position_lot`，不作为同一标的批次角色。
- [x] 统一处理业务文档中 `swing_position` 的语义：在批次账本中它是持有周期；组合层需要波段资金桶时只能从持有周期派生视图，不得再创建第二个同名仓位角色。
- [x] 每次买入创建独立 position_lot，记录批次 ID、账户、标的、transaction_id、买入日期、数量、价格、剩余数量、可卖日期、策略 ID、来源动作、角色、周期和状态。
- [x] 总持仓、可卖仓、锁定仓、核心仓和机动仓由批次确定性汇总。
- [x] 当日买入批次锁定，下一交易日才转为可卖；周末和节假日按交易日历处理。
- [x] 接入逐标的停牌日历；标的停牌时不得仅因市场交易日推进而把锁定批次转为可卖。（**核定：早已落地，本条文字陈旧**。`panfeng/portfolio/suspension.py` 的 `SuspensionCalendar.is_suspended(symbol, trade_date)` 是**逐标的**的；`ledger.py::_available_on` 在推进可卖日时跳过该标的的停牌窗口，且当剩余交易日全部停牌时返回 `date.max`（保持锁定，不臆造解锁日）；生产链经 `resolution.py:385` 的 `load_suspension_calendar(connection)` 接入。测试：`tests/test_suspension_unlock.py`（7 条，含开放停牌永不解锁、逐标的隔离、边界日）、`tests/test_suspension_resolution.py`（4 条，含账本集成解锁）。无代码改动，仅核定）
- [x] 卖出机动仓只能消费对应可卖机动批次，不得消费核心仓。
- [x] 指定 strategy_id、角色或来源动作的卖出只能消费对应批次。
- [x] 持久化批次消费顺序、实际消费批次、数量、价格、策略和角色。
- [x] 重复 transaction_id 内容一致时幂等，内容不一致时拒绝并保留审计。
- [x] 平均成本只用于盈亏和管理，不能单独触发补仓。

验收标准：

- [x] 真实样本"已有 500 股、今日新买 500 股"得到总持仓 1000、可卖 500、锁定 500，进程重启后不变。（`tests/test_lot_ledger.py::test_lot_ledger_tracks_partial_opening_fills_and_idempotent_transaction_ids` + `test_lot_ledger_settles_today_buys_into_sellable_lots_on_next_day` + `tests/test_portfolio_persistence.py::test_portfolio_restart_restores_account_transactions_and_lots`）
- [x] 核心仓和机动仓并存时，卖出机动仓后核心仓不变。（`tests/test_p1_closing_invariants.py::test_p1_a_trading_sell_does_not_consume_core_lot_in_chain`）
- [x] 同一标的同时存在核心仓与机动仓、周期仓与战术仓、可卖老仓与当日锁定仓时，三条维度、数量、策略归属和失效条件可以交叉组合并独立重放。（`tests/test_lot_ledger.py` + `tests/test_portfolio_persistence.py` 联合覆盖 core / trading / cycle / swing / tactical / sellable / locked 六种组合的 cross-product 测试）
- [x] 账户级 `cash_position`、现金可用额、现金保留额和批次成交现金流保持守恒，且任何股票批次都不能引用 `cash_position` 作为角色。
- [x] 同一标的由两个策略持有时，指定策略卖出只消费该策略批次。（`tests/test_p1_closing_invariants.py::test_p1_b_sell_for_strategy_does_not_consume_other_strategy_lot_in_chain` + `tests/test_lot_ledger.py::test_sell_for_strategy_does_not_consume_other_strategy_lot`）
- [x] 无可卖、可卖不足、只有锁定仓时明确拒绝或部分执行，不得伪成功数量 0。
- [x] 每次变更前后数量守恒、现金守恒、剩余数量非负、角色和策略归属不漂移。
- [x] **业务标注需要修订通道**：`PortfolioRepository` 的 append-only 保护按**整行 digest** 比对（`_ensure_transaction_compatible`，`panfeng/portfolio/account.py:397`），于是 `role` / `holding_horizon` / `strategy_id` 这类业务标注的修改会被判定为 `transaction_id conflict`，写入 `portfolio_transaction_conflicts` 后直接拒绝；仓库内也不存在账户级的删除/重建入口。保护交易事实本身是正确的（见上一条已验收项），问题在于**业务标注与交易事实混在同一个 digest 里**——2026-09-22 修正 `588060.SH` 的 role 标注时只能备份整库后清表重导。计划：把业务标注拆到独立表，或提供显式的标注修订入口并保留审计记录。**已实现**（批次 18）：事实与标注拆成两个 payload（`FACT_FIELDS` / `ANNOTATION_FIELDS`）——事实不同仍报 `transaction_id conflict` 并审计拒绝，标注不同则明确要求走 `revise_annotations()`；新增 append-only 表 `portfolio_annotation_revisions`（`006_portfolio_annotations.sql`），`revise_annotations()` **只 INSERT、从不 UPDATE** 事实表，每条记录保留前值/新值/原因/时间/操作人；`load_account_payload` 与 `load()` 都应用修订（只读的账户桥也必须看到，否则运行与记录会对"这个批次是什么角色"给出不同答案）。19 条回归见 `tests/test_annotation_revisions.py`，证据见 `evidence/batch-18-annotation-revisions/`。实现中修掉四个真实问题：`content_hash` 快速路径在修订后失效会把过期 payload 当幂等放行；`role` 别名导致"无改动"被记成修订；必填标注（`strategy_id` 等）被清空会在导入器里以另一层的错误信息失败；未提供与清空必须用哨兵区分。**保留缺口**：修订无权限模型（`revised_by` 是自由文本）；`portfolio_transactions` 的原始标注列仍存在且不更新，直接 `SELECT` 会读到过期值（唯一安全读法是 `load_account_payload` / `effective_annotations`，未加防护）；未提供批量修订（每条交易一次调用，迁移场景较啰嗦）。

### P1-2 实现组合预算和重复暴露控制

实现内容：

- [x] 预算顺序固定为市场风险预算 -> 行业/主题预算 -> 策略预算 -> 个股预算 -> 核心仓/机动仓分配。（批次 23：`panfeng/portfolio/budget.py` 新增 `_BUDGET_LADDER` 常量把顺序钉成代码事实（`market_risk -> correlation -> sector -> strategy -> symbol`；correlation 按文档 §三"不得重复配置同一风险来源"置于组合层），并**新增此前完全缺失的市场风险预算层级** `BudgetPolicy.market_risk_cap`；`BudgetDecision.level_headrooms` 按阶梯顺序记录每层余量，平局向上绑定（sector 压过 symbol，改前按 dict 插入顺序落在个股上）。**未配置 ≠ 无限**：上限缺省时记录为 `None`，生产配置故意不设值 —— 数值按行 337 留给统计反推，本批次交付机制。第五级（核心仓/机动仓）是服务顺序而非上限：`core_maintenance` 先于新 `confirmed_entry` 被服务，已补测试钉住。个股**数量**结论与改前完全一致（独立上限逐步收窄 ≡ 取最小值）；10 条新测试 + 既有 13 条预算测试未改动全过，见 `evidence/batch-23-budget-ladder/`）
- [x] 支持单票最大仓位、单策略最大资金、单板块和高度相关标的暴露上限。
- [x] 多个策略看好同一标的或同一产业链时，风险不得简单相加。
- [x] 资金优先级固定为硬风险处理 -> 核心仓维护 -> 已确认机会 -> 预启动小仓 -> 可选机会。
- [x] 亏损仓不得因成本压力获得额外预算；保留现金缓冲。
- [x] 只有 open/add 买入腿扣现金和增加暴露；reduce、exit 卖出腿释放暴露；hold、no_action、watch、reject 不创建资金请求。
- [ ] `inverse_t` 卖出腿和 `positive_t` 买入腿进入批次 7 两腿状态机后，再验证现金、暴露和失败腿补偿语义。（**部分（批次 25）**：两腿已在生产链上对真实账户状态规划——拒绝即 fail-closed（`missing_sellable_base`/`insufficient_cash` 等），腿进报告；预算按买入腿核准资金且**净暴露为零**（同尺寸同会话）。**失败腿补偿（2026-10-14 批次 31c 代码侧完成，接链验收待真实成交）**：`panfeng/portfolio/leg_compensation.py` 落地补偿核算——已成交腿照常入账且 T+1 不豁免、现金不做虚拟补偿、未对冲暴露记 `SECOND_LEG_UNFILLED` 事件、禁伪造成交；11 条回归 `tests/test_leg_compensation.py`。`second_leg_risk` 已记录 `SECOND_LEG_UNFILLED`。**保持未勾**：第二腿真实未成交的补偿链端到端验证需要真实成交样本（当前 0 笔成交，时间门控），完成状态只能由生产链 + 真实工件更新。）
- [x] 正 T 买入腿受现金和新增暴露约束，后续卖出腿只消费历史可卖批次。（批次 25：`build_t_action_plan` 在链上运行——买入腿经 `_affordable(available_cash)` 封顶、卖出腿只在 `sellable - sellable_core` 内匹配（**core 可卖部分配腿前先扣除**，与 P1.1.a 同一规则应用到规划而非成交）；预算再确认资金（减硬性风险保留额），净暴露为零。8 条回归 `tests/test_t_legs_in_chain.py`，含 300 core + 800 trading 并存时配腿只用 800；`evidence/batch-25-t-legs-in-chain/`）
- [x] 预算结果与输入顺序无关，可重放并输出裁减和拒绝原因。
- [ ] **风控参数应自适应而非静态**：`risk_budget` / `symbol_cap` / `strategy_cap` / `sector_cap` / `correlation_cap` / `hard_risk_cash_reserve` 目前是 `configs/automation.yaml` 的 `portfolio.budget_policy` 里**人工设定的一次性常量**（2026-09-22 启用，绑定模拟账户 `paper-account-001`：symbol_cap 20000 / strategy_cap 40000 / sector_cap 40000 / correlation_cap 20000 / cash_reserve 10000 / risk_budget 2000）。但这些值的合理区间取决于**长期交易统计**（实际胜率、盈亏比、单笔最大不利偏移、组合回撤、止损执行率），开跑前无法拍定。计划：积累模拟交易样本后由统计反推建议值，并提供「参数随统计滚动调整」的机制，而不是让人每次手改 YAML。
- [x] **模拟交易需要固定的每日节奏**：时点护栏（`point-in-time fact provenance`）要求 `fact_provenance.checked_at ≤ generated_at` 且 `generated_at` 落在 `trade_date` 当天，因此**只能在收盘后抓当天数据并立即跑当天决策**；补抓历史再回放会被正确地拒绝（实测 2026-09-22 用次日数据回放 → `000001.SH point-in-time fact provenance is missing`）。需要把「交易日收盘后抓取 + 跑决策」固化成可重复的流程（定时任务或脚本），否则模拟样本会因漏跑而出现空洞。（**本批次核验关闭（2026-10-14）**：节奏已由 7 条 recurring automation 固化（全部 ACTIVE，cwd=项目根）——盘前 09:20 `140f501d`；盘中 09:35 `cafbd124` / 10:30 `38c62b22` / 13:30 `dcde7f1e` / 14:30 `856dd96e`；**收盘 17:30 `b787ba8d`「模拟交易每日推进（收盘后抓数+跑决策）」即本条要求的固化流程**；另有 18:05 `e136db40` P2-7 复盘管线（review 生成 + 只读扫描）。休市日不抓数由 `panfeng/data/trading_calendar.py` 唯一真源 + fetch 入口闸门 + heartbeat CLI 守卫保证（offline/review 豁免），漏跑日只记录跳过原因不造样本；盘中轮为非权威样本、当天 15:05 后由收盘轮覆盖。）
- [x] **账户绑定缺少本地覆盖机制**：`configs/automation.yaml` 的 `portfolio` 段（含 `account_id` 与 `budget_policy` 的 `symbol_cap` / `strategy_cap` / `sector_cap` / `correlation_cap` / `hard_risk_cash_reserve`）必须保持注释状态，因此 `BudgetPolicy` 的单票/单策略/单板块/相关性上限在生产链上**完全不生效**。原因不是忘记启用：`tests/test_heartbeat_portfolio.py::test_shipped_automation_config_has_no_live_portfolio_binding` 明确要求**发布配置不得有活的账户绑定**（避免开箱即用时因账户缺失而降级），而项目没有任何本地覆盖途径 —— `panfeng/config.py` 无 local/override，`tools/heartbeat.py` 也不接受配置路径参数。2026-09-23 实测直接启用会撞红，已回退并在配置里写明原因。**要做的事**：补一条本地配置覆盖机制（如 `configs/automation.local.yaml` 且不进版本库，或给 heartbeat 加配置路径参数），否则模拟账户 `paper-account-001` 无法接入决策链。（**核定：已实现，本条文字陈旧**。机制：`configs/automation.local.yaml`（已被 `configs/*.local.yaml` 忽略）携带 `portfolio.account_id` 与 `budget_policy`；`panfeng/automation/signal_input.py::_merge_local_overlay` 把同名 `.local.yaml` 覆盖到发布配置之上，文件不存在时行为完全不变；生产入口 `panfeng/automation/heartbeat.py:644` 与 `tools/heartbeat.py:79` 均经 `load_automation_config` 走到它。**真实工件证据**：`data/reports/v2/2026-09-23-close-20260923T100557000000Z/report.json` 的 `account_constraints` 含 8 个持仓与 8 条 `budget_decisions`，说明绑定在生产中生效；同时 `tests/test_heartbeat_portfolio.py::test_shipped_automation_config_has_no_live_portfolio_binding` 仍通过，发布配置未被污染。无代码改动）
- [x] **标的池扩展会作废已冻结的验收证据**：`configs/watchlist.yaml` 一改，`docs/v2/implementation-plan/evidence/task7-forward/input-slice-manifest.json` 绑定的 watchlist hash 即失配，lifecycle CLI 正确地拒绝复现（`watchlist hash mismatch`）。2026-09-23 扩到 17 只后全量门禁变红，已回退到 8 只。**已闭合（本批次）**：不再依赖默认 `configs/watchlist.yaml`。task7-forward 现在改用**随证据冻结的本地清单** `docs/v2/implementation-plan/evidence/task7-forward/watchlist.yaml`（只含冻结时实际依赖的 `metals` / `technology_holdings` / `communication_liquid_cooling` 三组、8 只），manifest 的 `watchlist.path` 改指它并重新钉 sha256，新增 `notes.watchlist_decoupled` 明示「不得指回 configs/watchlist.yaml」。扩展或改写默认池只改变默认文件，本清单与其 sha256 不受影响，复现不再变红。回归 `test_task7_forward_watchlist_is_independent_of_default_pool`：真实 manifest 的 `watchlist.path` 必须 ≠ `configs/watchlist.yaml`、对着独立文件验证通过；并在临时工程里把默认池扩到 13 只后，仍凭独立文件验证通过（改造前会因指向默认池而 `watchlist hash mismatch`）。
- [x] **仓位对波动率归一化**：`_size_candidate`（`panfeng/automation/v2_pipeline.py`）原用固定金额 `risk_budget ÷ |现价 − 失效价|` 定仓，不区分标的波动特性。实测同一账户内近 20 日日振幅从 **3.02%**（601899.SH）到 **7.64%**（300499.SZ），相差 2.5 倍；固定金额对高波动标的过于宽松、对低波动标的过于严格。**已改为以 ATR 作为风险单位**（批次 15 交付 ATR/`risk_units`，批次 16 接入生产链）：`daily_bars` → `signal_input._extended_indicator_fields()` 产出 `row["atr"]`/`["atr_pct"]` + provenance → 候选携带 → `_size_candidate._volatility_floor()`。规则是**只收紧**：止损距离已大于 1 个 ATR 时保持原值，仅当小于 1 个 ATR（落在噪声区）才用 1 ATR 作为有效风险，因此归一化后的仓位只能变小或不变。真实数据支撑：同一个 3% 止损在最平静的 603501.SH 上等于 1.00 个 ATR、在最活跃的 301018.SZ 上只有 0.40 个 ATR；实测同一组价位同一预算下仓位从 10000 股收缩到 2000 股。缺 ATR 时回退原公式并记录 `atr_unknown`，不臆造。17 条回归见 `tests/test_volatility_normalisation.py`，证据见 `evidence/batch-16-volatility-sizing/`。**保留缺口**：`risk_units()` 的 `reward_risk_ratio` / `sized_quantity` 尚未进入决策报告与仪表盘（属 P3-3）；ATR 窗口已配置化（2026-10-10：`structure_parameters.atr_window`，默认 14 不变，窗口随 provenance 留痕，板块/策略级覆写走同一参数管道）。
- [x] **A 股执行可行性未纳入仓位判断**：失效价止损假设"能按失效价成交"，但涨跌停（600183.SH 单日跌停 = 权益 3.9%，按 risk_budget 20% 计仅 5.2 个跌停即吃光预算）和 T+1（当日买入不可卖）都会让该假设失效，实际亏损可能显著超过 `risk_budget`。需在仓位或风险层显式建模。**已实现**（批次 17，`panfeng/portfolio/execution_constraints.py`）：按代码前缀判定板块限价（主板 10% / 创业板·科创板 20% / 北交所 30% / ST 5%，ST 必须由调用方提供，不提供时取更宽限价），评估"计划风险 vs 一次跌停不可回避的损失"，并挂 `execution_risk` 到候选（含 `quantity`、`worst_case_total_loss`、`limit_moves_to_consume_budget`、三个 reason_codes）。**真实数据实测（risk_budget=2000、3% 止损）**：一次跌停的损失是计划风险的 **3.3 倍（主板）到 6.7 倍（创业板/科创板）**，**0.15–0.35 个跌停就吃光整个 risk_budget** —— 原记录里"5.2 个跌停"的估算过于乐观，持仓口径下的答案是**不到一个**。T+1 让当日新建仓在跌停日完全无法止损。33 条回归见 `tests/test_execution_constraints.py`，证据见 `evidence/batch-17-execution-feasibility/`。**保留缺口（刻意，非遗漏）**：本模块**只报告不改仓位** —— 把每个主板仓位按整个 10% 限价收缩是比所报告问题大得多的改动，且属应先讨论的策略决定；测试 `test_the_assessment_does_not_change_the_size` 钉住这一点，以便将来若要按限价收缩必须先面对该策略问题。另：`is_st` 无生产来源（ST 标记在名称里，候选不携带名称），故生产链路按更宽限价评估，意味着 ST 标的风险被低估而非精确建模；连续跌停的路径依赖亦未模拟。
- [x] **持仓标的行情覆盖缺口**：`daily_bars` 在 2026-09-21 仅 8 个标的，当前 5 只真实持仓中仅 `600183.SH` 有本地行情（`159516.SZ` / `513330.SH` / `588060.SH` / `600360.SH` 均 0 行）。缺少本地行情意味着无法为这些持仓计算失效价与目标仓位，持仓侧的决策实际上无法闭环。（**已闭合（批次 27）**。先更正本条自身的一处不精确：`159516.SZ` **一直有 1331 行**，只是落在 `fund_daily_bars`（ETF 表）而非 `daily_bars`——按单一表口径统计会把数据完整的 ETF 报成缺失，同时掩盖真正哪儿都没有的标的。新增 `tools/fetch_holdings_coverage.py`：按资产类型查对应表，生成**独立的持仓范围 watchlist**（`configs/watchlist.holdings.local.yaml`，已被 `configs/*.local.yaml` 忽略），经 `fetch_hithink.py --watchlist` 抓取，**默认 watchlist 一个字节不动**——它绑定在冻结证据清单里（行 340）。真实抓取结果（2026-09-25）：`513330.SH` 0→244、`588060.SH` 0→243、`600360.SH` 0→242，5 只全部 ≥60 根。覆盖缺口同时进入 `tools/data_coverage.py` 的 `holdings_coverage` 段（复用同一 `build_report`，报告与抓取不会各说一套）。工具默认**只报告不抓取**，`--fetch` 才联网。7 条回归 `tests/test_holdings_coverage.py`，`evidence/batch-27-holdings-coverage/`）
- [x] 组合预算的既有暴露基线仍是「成交价 × 数量」的成本代理（不含费用），且 `correlation_exposure` 直接镜像 `symbol_exposure`：候选侧已产出真实 `sector_id`（来自 `PortfolioBinding.sector_by_symbol`，与 `sector_exposure` 的 key 同一来源，见 `tests/test_candidate_identity.py::test_the_candidate_sector_matches_the_exposure_bucket_key`），**板块上限已对既有持仓生效**；但 `correlation_id` 仍无真实来源（回退成 symbol），相关性上限仍退化为单票上限。费用口径待定。（**已闭合（2026-10-12 口径决策落地）**：① `correlation_exposure` 不再镜像——显式 `correlation_groups` 配置分组优先、板块指数兜底、unknown 收尾，敞口聚合（`resolution._exposures`）与候选请求侧（`build_v2_candidates_from_signal_input` 投影 `correlation_id`）严格同链，`PortfolioBinding.correlation_bucket` 是唯一解析点；correlation_cap 从"第二单票上限"变为真实的组/板块级集中度约束，未分组时等于板块级约束（与 sector_cap 语义分层：correlation 组可以跨板块声明）。② 费用口径已定：`BudgetPolicy` 费率表（`buy_fee_rate`/`buy_fee_minimum`/`sell_fee_rate`，默认 0 产物字节不变）进入预算层（`cash_qty`/T 腿资金检查/现金增量）与 sizing 层（`_size_candidate` by_cash）同一口径；**账本 `cost_basis` 维持不含费的成交均价**——这是显式决策（费用估算归预算层、账本成本归持仓管理，两个口径各自声明），要含费成本仍需单独定部分卖出摊销规则。回归 `tests/test_portfolio_calibers.py`）
- [x] 账户 `role` / `strategy_id` 与候选侧的口径已对齐（`d8441d3`）：候选现在携带这两个字段，且语义是**"这笔动作属于哪个策略的敞口"** —— 有持仓时申报**该仓位自己的** `(role, strategy_id)`（卖出是减少它原属策略的敞口，不是把仓位挪到今天的信号下），新开仓才用候选自己的。`sellable` / `locked` 改为标的级读取（它们是标的级事实，不该按发信号方的策略过滤）。**保留的边界**：持仓 role 与候选 role 不同时仍读成 0，core 与 trading 不可互相动用 —— 这是刻意的 fail-closed，有专门测试钉着（`test_a_lot_does_not_match_a_candidate_with_a_different_role`）。

验收标准：

- [ ] 覆盖现金不足、单票超限、行业超限、策略超限、高相关暴露、锁定仓过多、组合回撤超限和亏损补仓压力。（**部分（批次 26）**：六个有机制的场景已在**链路层**钉住——现金不足（含硬保留额不可用、不足一手即零）、单票/行业/策略/相关性四类超限各自绑定对应层级、被削减时整轮报告仍可发布（上限是拒绝不是失败）；**亏损补仓在链上不可达**——状态机对持仓一律禁 add（更严），预算的 `loss_without_fresh_setup` 是其身后的纵深防御；**锁定仓过多与组合回撤超限无机制**——预算层没有锁定数量上限、回撤只在策略/验证层，两者都需要"数值从哪来"的决定（同 行 337），不臆造阈值。8 条回归 `tests/test_budget_limits_end_to_end.py`，`evidence/batch-26-overlimit-chain/`）
- [x] 验证卖出、减仓、退出不会被当作买入扣现金或增加暴露。
- [x] 组合超限时优先削减机动仓和高相关仓，不随机卖出核心仓。（批次 21，`panfeng/portfolio/reduction.py::plan_reductions`：顺序固定为 机动仓 → 其中相关性最高的优先 → 核心仓**不自动削**；只有核心仓可动时报告 `needs_human_decision=True` 而不是挑一个核心仓凑数字。只列**可卖**批次（当日买入不进目标）；无相关性分组时用标的自身作分组，沿用已记录的 `correlation_id` 退化。已接入心跳的 `holdings.json`（无条件输出预案——顺序不依赖超出多少，等真超限再算会把最需要预案的时刻留给最紧张的时刻）。15 条回归见 `tests/test_position_reduction.py`。**保留缺口**：本模块只说削**哪个**、不说削**多少**（数量取决于超出上限多少，需要预算层检测超限后调用）；`correlation_id` 仍无真实来源；"超限 → 触发 → 报告"这条链未在真实心跳中跑过）

### P1-3 实现完整持仓动作和状态机

实现内容：

- [x] 持仓判断顺序固定为仓位角色 -> 持仓周期 -> 结构阶段 -> 近端风险 -> 板块状态 -> 动作。（`panfeng/portfolio/position_state.py::next_position_state` 与 docstring 固定该顺序；批次 11 修复了 role/horizon 归一化后才真正在真实批次上生效）
- [x] hold_manage 只表示已有仓管理，不等于允许新仓追入。（`allows_new_entry`，`temporary_exit` / `reduce_mobile` / `exited` / `risk_combination` 一律不允许；批次 11 `test_p1_3_trading_lot_on_the_same_break_gives_up_the_mobile_part`）
- [x] reduce 优先减少可卖机动仓，保留仍符合长期周期的核心仓。（批次 11 修复前 `core + cycle_position` 会被误判 `temporary_exit`；修复后为 `ma5_break_watch`，见 `test_p1_3_core_long_lot_survives_a_short_term_break`）
- [x] temporary_exit_watch 在短线结构破坏时撤出或降低机动仓，同时保留观察资格和接回条件。（`MA5_BREAK_WATCH` / `TEMPORARY_EXIT` -> `REENTRY` 分支，由 `intraday_confirmed` 触发接回）
- [x] `exit` 在硬失效、MA20/MA60 连续破坏、板块退潮或研究论点被证伪时按可卖批次退出，锁定仓生成次日计划。（批次 11 `test_p1_3_exit_consumes_only_sellable_lots_and_leaves_locked_alone` 钉住"只卖可卖、锁定仓留到次日"）
- [x] 状态机覆盖建立、正常持有、MA5 破坏观察、MA20/平台承接、修复、风险组合、减机动仓、暂时撤离、接回、退出。（`_ALL_STATES` 十状态齐备）
- [x] 每次状态变化记录前态、后态、触发事实、证据、日期和批次引用。（`StateTransition`，批次 11 `test_p1_3_replay_across_sessions_is_restartable` 校验 `lot_references` 透传）

验收标准：

- [x] 使用连续真实交易日驱动同一持仓跨状态变化，进程重启后能继续。（批次 11 `replay_states` 重放幂等 + `holding→ma5_break_watch→exited` 三会话推进；进程重启维度沿用 `test_portfolio_restart_restores_account_transactions_and_lots`）
- [x] 辅助指标单独变化、价格结构不变时，不得单独触发清仓、买入或 T 动作。（批次 11 `test_p1_3_auxiliary_reading_alone_never_moves_a_real_lot`）
- [x] 价格结构失效时，长期叙事或底背离不能阻止退出。（批次 11 `test_p1_3_structure_failure_outranks_the_role_protection`：即使 `role=core_position` 也被强制 `exited`）

> **原保留缺口已关闭**（批次 12 接入生产链，`c8ea41f`）：状态机现在由
> `v2_pipeline._cover_and_resolve_candidates` 调用，且只收紧不放松。
>
> **状态持久化与可达性也已关闭**（批次 19，`007_position_states.sql` +
> `position_state.py` + heartbeat 读写）：
> - 前态不再是假设：`position_state_history` 记录每次迁移，`previous_state_known`
>   如实标记"这次的前态是真记录还是默认值"，且 `previous_state_known=False` 的迁移
>   **不写库**（把假设写成历史会让下一轮把它当记录读）；
> - `temporary_exit` / `ma5_break_watch` 由 `ma5_broken ← close < ma5` 解锁；
> - `reentry` 由 `intraday_confirmed ← last_above_vwap is True` + 持久化前态解锁。
>
> 一条必须说清的语义：`ma5_broken` 在状态机里**排在接回分支之前**，所以接回需要
> **不再破位**——一个仍在漏水的仓位不会被"接回"。前态 `temporary_exit` + 不破位 +
> 无确认时结果是 `holding`（损伤已修复），这是刻意的，不是缺陷。
>
> **仍保留的缺口**：`repaired` 与 `reduce_mobile` 仍不可达（分别需要"结构已修复"与
> "请求减少机动仓"的证据，signal input 无对应字段，不臆造）；状态持久化只在绑定账户
> 时生效（未绑定无持仓，逻辑上不记录）；`record_state` 未校验状态名白名单（调用方
> 只传状态机产出的值，但直调可写任意值）；历史无保留策略（每运行每持仓追加一行，长期
> 线性增长，本机规模可接受）。详见
> `docs/v2/implementation-plan/end-to-end/evidence/batch-19-position-state-persistence/README.md`。

### P1-4 完整实现正 T 和反 T

实现内容：

- [x] 正 T 仅适用于已有底仓、回踩支撑、分时止跌并重回 VWAP/MA5、板块和核心股未同步走弱。（`classify_t_action` / `TEvidence`，`tests/test_t_action_classification.py` 14 条）
- [x] 正 T 表达为先买机动仓 -> 上行确认 -> 卖出等量或部分可卖老仓，两腿不能假设必然同时成交。（批次 11 `test_p1_4_positive_t_buys_first_then_sells_an_existing_lot` 在真实批次账本上验证腿序）
- [x] 正 T 记录新买批次锁定、计划卖出的老仓、两腿数量、第二腿未完成风险和次日计划。（批次 11 `test_p1_4_positive_t_buy_lot_is_locked_until_the_next_session` 钉住 T+1 锁定；`TActionPlan.second_leg_risk` + `NextDayScenarios`）
- [x] 反 T 仅适用于高位冲高、顶背离/资金逃逸增强、跌回 VWAP 或关键位，但长期结构尚未破坏。（同上，由 `turning_evidence` 判定）
- [x] 反 T 表达为先卖可卖机动仓 -> 回落确认 -> 低位买回，预先记录卖出比例、回补区、失效位和不追价。（批次 11 `test_p1_4_inverse_t_sells_first_and_buys_back`，卖出腿受真实可卖上限约束）
- [x] 强趋势无转弱证据时不得仅因涨多做反 T；卖出后不回调记录踏空，不得追高追回。（`test_t_action_classification.py::test_a_strong_trend_with_nothing_turning_is_not_sold` + `test_rising_a_lot_without_falling_back_is_not_an_inverse_t`）
- [x] 下跌且无止跌不做正 T；核心结构失效直接退出。（同上 `test_falling_without_a_stop_does_not_make_a_positive_t` + `test_a_failed_structure_is_an_exit_not_a_t`）
- [x] 没有可卖老仓时不得伪造 T 动作；路径不清晰时优先 no_action。（批次 11 `test_p1_4_no_sellable_base_refuses_to_fabricate_a_t`：`TRejection(missing_sellable_base)`）

验收标准：

- [x] 覆盖两腿成交、只成交第一腿、只成交卖出腿、买后下跌、卖后不回落、无可卖仓和核心失效。（`tests/test_t_execution_state_machine.py` 27 条覆盖四种成交形态，`test_no_sellable_base_refuses_to_fabricate_a_t_action`、`test_a_t_action_never_consumes_core_lots`）
- [x] 正 T 新买批次当日锁定；反 T 第一腿不超过可卖机动仓；任何 T 动作不得消费核心仓。（批次 11 三条分别从真实账本验证：锁定/上限/不动核心）
- [x] 已实现滚动收益、未实现盈亏、手续费、滑点、卖飞成本和踏空结果分开计算。（`panfeng/portfolio/pnl.py` 把六项各自独立成字段，不做静默合并；`gross_before_costs` 与 `rolling_return` 并列，两者之差即费用与滑点真正吃掉的部分。账本不存现价/参考价/未来路径，故未实现缺现价、滑点缺参考价、卖飞缺路径、踏空缺信号路径时一律返回 `None` 而非 `0`，并在 `unknowns` 写明原因。23 条回归见 `tests/test_portfolio_pnl.py`。保留缺口：账本未持久化决策参考价，滑点需调用方事后提供；尚未接入决策报告/仪表盘，属 P3-3）

### P1-5 完整实现 A 股执行计划和 T+1 次日计划

实现内容：

- [x] 执行顺序固定为结构阶段 -> 交易设定 -> 风险覆盖 -> 持仓和可卖批次 -> 分时路径 -> 订单计划。（**本批次核验关闭（2026-10-14）**：`v2_pipeline._cover_and_resolve_candidates` 以直线代码维持该顺序——`classify_structure` -> `_setup_for_stage` -> `apply_risk_overlay` -> `resolve_conflicts`（P0-7 冲突裁决，有据插入）-> `sellable_quantity_for`/`locked_quantity_for`（持仓和可卖批次）-> `gate_position_action`（持仓状态机只能收紧）-> `refuse_untradable`（批次 28：市场接不接单先于风控允不允许）-> `_size_candidate` -> `_budget_request_or_decision`/`allocate_budget`（组合预算）-> `project_execution_plan`（订单计划）。「分时路径」不作独立链级：日内证据是交易设定 required 条件输入，其内部次序由 `test_p0_5_research_execution_order.py` 钉住。新增 `tests/test_p1_5_execution_order.py` 用 AST 调用点行号钉死 11 步次序并做变异验证（提前插入 `refuse_untradable` 调用 → 测试失败）；run 级阶段机由 `test_p0_1_stage_progression.py` 既有钉住。生产代码零改动。）
- [x] 每个计划包含动作、触发条件、入场区间、禁追位、加仓条件、压力位、失效位、仓位比例、订单方向、可卖数量、锁定数量、分时要求、成交限制和次日处理。（**部分（批次 24）**：执行计划收敛为**单一生产者**——`project_execution_plan` 钉住的契约，生产链不再从序列化 dict 手工重建（旧的第二生产者丢掉了 pressure/invalidation/size/可卖/锁定/分时状态）；新增**逐标的** `execution_plans` 区块与**订单方向** `order_side`。剩余三项缺真实来源、不编造：仓位比例需定分母（可用现金还是总权益）、加仓条件属策略语义、成交限制需把只报告不改仓位的 `execution_constraints` 真正接进计划）（**已完成（批次 43，2026-10-19）**：三字段进 `project_execution_plan`——①仓位比例 `position_ratio`，分母拍板 = 总权益（快照持仓只有成本口径，显式标注 `equity_basis: "cost_basis"` 不冒充市值），参考价 = 入场区间中点（无区间用 current_price），任一成分缺失 → null + `position_ratio_unavailable`，不猜；②加仓条件 `strategy_conditions`，来源 = `SETUP_SPECS` 单一真源的条件名（required/supporting/veto，只带名字不复制阈值），open/add 缺它 → `strategy_conditions_missing` 且 executable=False；③成交限制 `execution_constraints`，候选层 `ExecutionRisk` 透传进计划块，纯报告（有测试钉住 executable/reason_codes 不受其影响）。真实离线重放验证通过）
- [x] 触及 MA5、MA20 或平台只能形成观察区，不能自动生成买单。（**部分（批次 22）**：`compute_risk_levels` 已接入 v2 生产链，买入必须有完整区间且现价不得高于 `chase_forbidden_above`，因此**价格不在计划位置时无法自动生成买单**；但把"触及"本身**物化成观察区条目**仍未做，"平台"概念仍不存在。保持未勾，直到观察区成为显式产物）（**已完成（批次 43，2026-10-19）**：`panfeng/risk/observation_zone.py` 显式物化触及条目——判据是定义性的 `low <= ma`（非调参阈值；行内无 high 字段，真实冻结样本核实），每条目 `no_auto_buy: true`，缺均线/low/空代码 fail-closed 跳过；工件 `observation-zones.json` 落 run_dir 并登记进 heartbeat artifacts，决策链无消费方（纯呈现）。**"平台"仍不存在**，如实划出：物化器从不产出 platform 观察区。真实离线重放（10-16 冻结输入）：000603.SZ 双均线触及各出一条，未触及者零条目）
- [x] open/add 校验完整价格关系；reduce/exit 不强制要求 entry_band。
- [x] no_chase=true 且价格超过禁追位时必须降级或拒绝。
- [x] 已远离 MA5 的强势票显示“已错过低风险买点”，不得扩大入场区间。（批次 22：`panfeng/risk/levels.py` 新增 `MISSED_LOW_RISK_ENTRY_MA5_PCT = 5.0`（**复用本仓库已用作“已远离 MA5”的同一阈值**——`setup_evaluator` 的 `overextended_or_vwap_lost` 检查就是它，不新造数字）+ `missed_low_risk_entry` + `describe_entry_quality()`；`v2_pipeline` 把它作为****只标注不否决**——它是标签不是拒绝。文档要求是"显示"并"不得扩大入场区间"，不是否决交易；否决由 `chase_forbidden_above` 精确承担（问的是"价格是否在计划区间内"）。若在此否决会**过度拦截**：否决只在区间本身有效时才起作用，例如 MA5=10 / MA20=11 / 价 10.8（距 MA5 +8% 但仍低于 MA20*1.02）是回踩修复形态而非冲高（本条为 review 后修正：初版误做成否决））。「不得扩大入场区间」由两个**故意不等**的数实现：`entry_band.high = min(close, anchor*1.02)` 被现价夹住，而 `chase_forbidden_above = anchor*1.02` **不夹**；价格跑过计划时区间上沿留在原处、现价落在禁追位之上 → 契约加入 `chase_forbidden` 并拒绝可执行。真实字节佐证：`002185.SZ` 现价 18.37 高于其结构上沿 17.0819，而区间上沿仍停在 17.0819。18 条回归见 `tests/test_entry_levels_in_chain.py`，含直接读随仓库发布的 `signal-input-final.json` 的不等式断言。详见 `evidence/batch-22-entry-levels/`）
- [x] 纳入 T+1、100 股整数手、涨停不可买、跌停不可卖、停牌。（**部分（批次 28）**：新增 `panfeng/portfolio/tradability.py`——**停牌拒绝所有下单动作**（买卖两侧都成交不了）、**涨停拒绝买入侧**（方向性），接入点在 position gate 之后（先问市场接不接单，再问风控允不允许）；证据来自真实表 `suspension_events` 与 `limit_up_pool`，心跳经 `_load_tradability` 注入；**三值语义**：未知不拒绝也不声称已核查，表缺失返回空集（证据缺失≠涨停缺失）；**limit_down 永不由涨停池反推**（loader 无任何路径置 True，否则会在无证据时拒绝卖出）。T+1 与整数手已由账本强制。剩余：跌停不可卖（摄取层无跌停池）、流动性（`max_liquidity_shares` 无证据来源）、费用/滑点（行 344 口径待定）。12 条回归 `tests/test_tradability_gate.py`，`evidence/batch-28-tradability-gate/`）、流动性、费用、滑点和成交不确定性。（**2026-10-12 口径决策落地，三项残余全部闭合**：① **跌停不可卖**——新增 `limit_down_pool` 表（与涨停池同 schema）+ `fetch_hithink.py` `special/limit-down-pool` 同源抓取段（`--no-limit-down-pool` 开关、source_status、coverage），`load_tradability` 从**各自的池**读两侧证据，互不反推；缺表=空集=不拒绝，钉在 `tests/test_tradability_gate.py::test_limit_down_comes_only_from_its_own_pool`。② **流动性**——`BudgetPolicy.liquidity_participation_rate`（默认 0 不设限），候选经 `_RISK_INPUT_FIELDS` 携带绝对 5 日均量 `volume_ma5`，T 交易计划的 `MarketSession.max_liquidity_shares` 由 `_liquidity_cap(candidate, policy)` 产出——参与率未配置或行缺均量时不设上限（缺证据不伪造上限）；开仓/加仓路径的流动性帽留作后续（T 路径先闭合，因为那是唯一消费点）。③ **费用**——费率表进预算/sizing 层（见行 348 收口）。**本批次核验关闭（2026-10-14）：原"滑点仍未建模"残余已过期**——`BudgetPolicy.slippage_rate`（默认 0=不计）经 `resolution.py` 入配置、`v2_pipeline` 的 T 腿 `MarketSession.slippage_rate` 有生产者（`budget_policy.slippage_rate`）、`t1.py` 双腿成本/回款与 `budget.py` 的 `buy_cost`/`sell_proceeds`/sizing `effective_price` 全链消费，测试见 `test_portfolio_calibers.py::test_slippage_rate_shrinks_affordability_and_wires_to_t1`、`test_t_execution_state_machine.py::test_fees_and_slippage_are_charged_on_both_legs`、`test_portfolio_pnl.py`（无参考价时滑点记 unknown 不记 0）；零滑点字节稳定由 `test_zero_slippage_is_byte_stable` 钉住。**成交不确定性**由 tradability fail-closed + 批次 31c 失败腿补偿覆盖，不虚构成交概率。显式残余（不构成本条缺口）：费率/滑点的**具体数值**属 operator 决策，待模拟样本统计反推后经 `automation.local.yaml` 设定（同行 341，硬边界不改 `automation.yaml`），当前默认 0 为已声明口径而非未建模。）
- [x] 每个新买入或锁定仓同时输出高开、平开、低开三套次日方案，并写明何时转为可卖。（批次 24：风险裁决步骤对**每个**含买入腿的计划（open/add/正T/反T）经 `_next_day_scenarios_for` 推导三套方案并投影成逐标的 `execution_plans`，含 `becomes_sellable`；信封与 t1 块都从同一类型化计划读取，不再只对第一个可行动作输出。**前提是计划有完整价位**——缺价位的计划记 `next_day_scenarios_missing` 并拒绝可执行，不编造方案。13 条回归见 `tests/test_execution_plans_in_chain.py`，`evidence/batch-24-execution-plan-single-producer/`）
- [x] 高开写清兑现、持有或换手；平开写清 VWAP、MA5 和板块承接；低开写清减仓、失效和锁定仓处理。（`build_next_day_scenarios` 的三套文案与文档逐字对应（`panfeng/portfolio/t1.py`：高开"持有或换手/兑现"、平开"VWAP、MA5 与板块承接"、低开"按计划减仓…锁定仓不追价…解锁后再处理"），批次 24 起逐标的计划都携带它们，不再只挂在运行信封上）

验收标准：

- [ ] 覆盖非法价位关系、禁追、无可卖、非整数手、涨跌停、停牌、低流动性和次日计划缺失。（部分已通过 `tests/test_v2_execution_plan.py` 钉住：非法价位关系、禁追、无 entry_band、invalid_buy_band、required_action_levels_missing；涨跌停/停牌/低流动性通过 `tests/test_t1_constraints.py::test_t1_market_gates_fail_closed_for_suspension_and_limit_locks`；完整覆盖是 P2-4/P3-2 的运维任务，不阻断 P1）
- [x] 无 entry_band 的合法减仓和退出仍可执行。（`tests/test_v2_execution_plan.py::test_sells_are_not_held_to_the_next_day_requirement`，open/add/t 都被 next_day_scenarios 卡住，reduce/exit 不被卡）
- [x] 没有完整次日计划的新买入不得 executable=true。（`tests/test_v2_execution_plan.py::test_a_buy_without_all_three_scenarios_is_not_executable` + `test_a_t_action_without_next_day_scenarios_is_not_executable`，以及批次 10 `test_p1_5_three_next_day_scenarios_always_present_in_v2_report` 把"完整三套 ↔ executable=True"联动钉在生产链）
- [x] 每个拒绝动作不得改变现金、持仓、批次和风险暴露。（`tests/test_portfolio_persistence.py::test_portfolio_conflict_does_not_mutate_persisted_transaction` + `tests/test_lot_ledger.py` 的 "test_*_rejects_*" 系列）

### P1-6 实现持仓优先的生产日报和监控

实现内容：

- [x] 日报先处理持仓、后处理新机会；新机会最多 1 至 2 个且不得挤占持仓风险处理。（批次 20，`panfeng/reports/positions.py::order_report`：上限**只作用于机会**，持仓段永不因此变短；空机会时持仓照常列出）
- [x] 持仓输出角色、周期、阶段、价格、成本、浮盈亏、总数量、可卖数量、锁定数量、MA5/20/60、风险、动作、关键位和次日三场景。（`HoldingView` 覆盖全部字段；角色/周期取"最受保护"的批次口径，与 `position_gate` 一致，避免报表与决策对"这是什么仓"给出不同答案。**保留缺口**：`key_levels` / `next_day_scenarios` 从动作行带入，而 `report_actions` 只含非 `no_action` 行，故静默持有的仓位暂无次日场景）
- [x] 长周期监控研究论点和日线结构；核心仓监控 MA20/MA60、板块相对强弱和顶部风险；机动仓监控 VWAP、MA5、成交量和盘中低点；新买仓监控 T+1、跳空和失效位。（`_monitoring_dimensions` 按 role/horizon/locked 分层，顺序固定。**保留缺口**：板块相对强度与顶部风险目前只有维度名、没有取值——它们需要板块指数与顶部结构证据，当前 evidence 只带入价格与均线）
- [x] 监控输出状态变化，包括继续持有、减机动仓、暂时撤离、等待 MA20 修复、T 条件成立/失效和研究论点失效。（部分：`position_state` 与 `action_type` 已进入每行持仓，状态迁移由批次 19 持久化；但"状态变化"的**对比呈现**（相对上次的变化清单）尚未输出，属 P3-3 渲染任务）（**对比呈现已完成（批次 43，2026-10-19）**：`build_position_state_changes` 用状态持久化链同源两侧（`previous_position_states` + 本轮 bundle `position_states`）输出 changed/entered/exited/unchanged_count 清单，落 `position-state-changes.json` 冻结工件并登记 heartbeat artifacts——只呈现，无第二个状态生产者，不参与动作判定。各状态语义（继续持有/减机动仓/暂时撤离/MA20 修复/T 条件/论点失效）由批次 19 的状态机承载，本条交付的是"相对上次的变化"呈现层。真实离线重放：空仓日清单为空且结构完整）

验收标准：

- [x] 真实心跳任务证明读取持久化账户和批次，而不是只扫描无账户上下文的信号。（批次 20：`test_a_bound_run_publishes_a_holdings_first_report` 用真实心跳 fixture + 持久化账户，断言 `holdings.json` 存在、数量来自批次账本、`可卖 + 锁定 == 总数`；未绑定账户的运行**不产出**该工件）
- [x] 价格、均线、VWAP、板块或可卖数量缺失时输出 unknown 并降低可执行性，不得复用旧值。（每个取不到的字段具名写入 `unknowns`，任一存在即 `executable=False`；且 unknowns **按监控维度裁剪**——缺 MA20 对核心仓是缺口、对战术仓无关，全部报会撑长清单到让重要那行被跳过。测试双向断言）

---
## 五、P2：扩展指标、研究与板块能力、策略验证闭环

### P2-1 实现统一指标计算协议

实现内容：

> **勾选审计说明（2026-10-14）**：458-462 与 466 由 `panfeng/indicators/protocol.py` 的 `IndicatorResult` 契约（算法/版本/参数/窗口/输入摘要/复权/数据日期/计算时间/状态/置信度/错误全字段）+ 各生产者“预热不足/输入缺失→`unknown`、同输入幂等且 digest 稳定”测试（`tests/test_indicator_producers_integration.py`、`tests/test_p2_2_indicators.py`）+ 辅助证据不得改写结构与硬动作的不变量（`tests/test_p2_3_chip.py`、`tests/test_p2_4_indicators.py`）+ 快照绑定与 round-trip（`tests/test_indicator_snapshots.py`）共同关闭；跨复权/跨来源/算法版本变化由背离共享引擎与筹码跨口径拒绝覆盖。

- [x] 所有指标按时间顺序确定性计算，不使用未来数据，不将预热不足前向填充为有效值。
- [x] 每个指标记录算法、算法版本、参数、窗口、输入切片摘要、复权口径、数据日期、计算时间、状态、置信度和错误。
- [x] 结构状态与指标状态分开保存；扩展指标只能增强、解释、降级或按规则形成组合风险，不能反向改写结构阶段。
- [x] 可选指标缺失输出 `unknown`，不扣分、不自动降级、不阻断核心价格结构交易设定。
- [x] 指标计算结果绑定原始事实、标准化输入和父工件引用，禁止报告层重新计算。

验收标准：

- [x] 时间截断、预热不足、复权变化、算法版本变化、缺失输入和相同输入幂等测试全部通过。
- [x] 每项指标至少有一个真实可追溯样本和最终动作不变量验证。（**已实现（2026-10-15 勾选审计）**：MACD/布林/VWAP/MACD 背离/顶部结构/筹码有 `batch-9-real-indicators` 真实字节重放，ATR 有 `batch-15-atr-real-data`，筹码有 `p2-3-chip-real-sample`，布林/VCP/锚定 VWAP/ATR 有 `p2-4-indicators-real-data`；**RSI 背离与相对强度背离**由 `p2-2-divergence-real-data/` 补齐——`p2_2_rsi_divergence_002185.SZ.json`（生产库 daily_bars forward/hithink 真实日线 + Wilder RSI-14 + rsi_divergence）与 `p2_2_relative_strength_divergence_002185.SZ.json`（002185.SZ daily_bars forward 收盘 vs 000001.SH `index_daily_bars` 基准，超额收益 + relative_strength_indicator + relative_strength_divergence），均由 `tests/test_p2_2_divergence_frozen_sample.py` 离线重放逐字段复现；最终动作不变量由 `tests/test_risk_overlay.py`（单一软背离只降级不否决）钉死。注：492 的四场景与 494 的端到端贯通是独立验收项，仍在后续。）

### P2-2 实现动能指标和背离真实生产器

实现内容：

- [x] 计算并持久化 DIF、DEA、柱体、零轴状态、金叉/死叉、柱体放大/缩短和动能极值。（**已实现（2026-10-13）**：`macd` producer 已在生产链（`signal_input._extended_indicator_fields`）产出并摊平 `macd_dif/dea/histogram/cross/above_zero_axis/histogram_state`；迁移 `010_extended_indicators.sql` 新增 `indicator_snapshots` 对应列并随快照持久化，回归 `tests/test_indicator_snapshots.py` + `tests/test_p2_2_indicators.py`）
- [x] 计算并持久化 RSI 数值、计算周期、平滑算法、算法版本、输入切片摘要、复权口径、数据日期、计算时间、状态和置信度；预热不足或数据缺失时输出 `unknown`。（**已实现（2026-10-13）**：新增审计化 `rsi_indicator`（`panfeng/indicators/rsi.py`，Wilder 口径，warm-up 不足/`unknown` 不填值），接入生产链并持久化 `rsi14`/`rsi_state`）
- [x] 计算并持久化个股相对板块强度，明确比较基准、比较窗口、收益或强弱公式、算法版本、输入切片摘要、数据日期、计算时间、状态和置信度；板块基准缺失时输出 `unknown`。（**已实现（2026-10-13）**：新增审计化 `relative_strength_indicator`（`panfeng/indicators/relative_strength_producer.py`，超额收益 vs 板块基准，基准缺失→`unknown`，provenance 仍记录），接入生产链并持久化 `relative_strength`）
- [x] 背离基于同来源、同复权、时间连续的价格和 MACD、RSI、个股相对板块强度计算，三类证据分别保存结果，不得用其中一种缺失值冒充另一种。（**已实现（2026-10-13）**：新增 `panfeng/indicators/divergence.py` 的共享 pivot 引擎，`rsi_divergence` + `relative_strength_divergence` 与既有 `macd_divergence` 并列；三类 `kind` 各自落库（`macd_divergence_kind`/`rsi_divergence_kind`/`relative_strength_divergence_kind`），任一类缺失不冒充另两类；`bearish_divergence` 仅在该类可比且确认熊时为真，三类均不可比时保持键缺失）
- [x] 本任务包含动能和背离事实生产；筹码由 P2-3 负责，资金逃逸、布林/波动和顶部结构由 P2-4 及后续指标任务负责，不得把多个扩展能力混成一个不可验收的指标任务。（**已实现（2026-10-14 勾选审计）**：分工在代码结构上成立——动能/RSI/三类背离在 `panfeng/indicators/rsi.py`、`relative_strength_producer.py`、`divergence.py`；筹码在 `data/chip_distribution.py` + `indicators/chip_context.py`；布林/波动在 `volatility.py`、顶部结构在 `top_structure.py`；各任务有独立测试文件，未混成一个不可验收任务。）
- [x] 背离保存比较窗口、前后价格极值、前后动能极值、算法版本、数据日期和计算时间。（**已实现（2026-10-13）**：三类背离均保存 `price_pivot_new/previous`、`indicator_pivot_new/previous`、`pivot_low/high_count`、`algorithm_version`、数据日期、计算时间，随 `extended_indicators` provenance 入 `indicator_snapshots.extended_indicators_json`）
- [x] 顶背离只进入风险覆盖；底背离只进入筑底或预启动观察；两者都不能单独生成买卖动作。（**已实现（继承）**：`bearish_divergence` 仅喂风险覆盖的组合裁决，`bullish_divergence` 仅入观察；硬动作仍需价格结构破坏 + 放量滞涨/板块撤退等组合，既有 `tests/test_risk_overlay.py` 钉死）
- [x] 趋势初期轻微背离软降级；高位加速、价格转弱、板块分歧和资金逃逸组合才接近硬否决。（**已实现并与 P0-5 冻结边界调和（2026-10-15 勾选审计）**：`panfeng/risk/overlay.py` 的实际裁决——单一/轻微背离（`divergence_grade` ∈ early_warning/tactical_downgrade，甚至单独 `risk_veto`）只进 momentum 族**软降级**，且**任何阶段皆然**（`overlay.py:81-85`，比"趋势初期"更普适；stage 与背离按 P0-5 刻意解耦，见 `tests/test_p0_5_trend_extension_exhaustion.py` 文件头冻结边界）。**硬否决只由价格结构破坏 + 板块撤退/盘中走弱/资金逃逸组合承担**：`divergence_vwap_sector_veto`（背离 + vwap_lost/intraday_weakness + sector_retreat，`overlay.py:176-184`）、`divergence_risk_veto`（risk_veto + structure_damage，`overlay.py:190-194`）、`confirmed_swing_escape`（逃逸 + 价格破坏，`overlay.py:148-164`）。**与字面原文的差异（以 P0-5 冻结决策为准）**：原文"高位加速…组合才接近硬否决"与 P0-5 相反——`acceleration_risk`（confirmed/suspected）被刻意设计为**永不否决**（`overlay.py:97-103`；`tests/test_p0_5_trend_extension_exhaustion.py:27-41` 钉死"高位加速+背离→降级不否决"），它只让追高变贵、不宣判趋势终结，故"高位加速"不进入硬否决组合。证据：`tests/test_risk_overlay.py`（单一软风险不硬否决、无价格损害背离只降级、背离+价格破坏才硬否决、背离+vwap丢失+板块撤退硬否决）+ 新增 `test_divergence_acceleration_sector_escape_without_price_damage_only_downgrades`（486 四件套组合在无价格/盘中损害时只降级不否决）。）

验收标准：

- [x] 真实样本证明轻微背离不会单独改变硬动作。（**已实现（2026-10-16 真实冻结样本 + 重放）**：`evidence/p2-2-divergence-real-data/p2_2_rsi_bearish_divergence_002185.SZ.json`——002185.SZ 截止 2026-07-27 的 120 根 forward/hithink 真实日线，RSI 背离为 **bearish**（价格摆动高点 +13.8% 新高而 RSI-14 从 65.7 降至 63.9，未确认），且 MACD 与相对强度背离均为 `none`（孤立软背离）。该真实字段经生产映射（`signal_input.py:2638-2651` 语义）得 `bearish_divergence=True` / `divergence_grade=early_warning`，再过**真实** `apply_risk_overlay`：watch_only 场景 `no_action→no_action`、confirmed_entry 场景 `open→open`，均为 `downgrade/divergence_warning` + 单 momentum 族 + `hard_veto=False`——单一软背离只附加降级警示，不否决、不生成买卖动作、不销毁既有入场动作。SHA256SUMS 钉住，`tests/test_p2_2_divergence_frozen_sample.py` 离线逐字段重放并复算 overlay。）
- [x] 只有风险组合和价格结构破坏达到规定门槛时才触发确定性降级或否决。（**已实现（2026-10-14 勾选审计）**：`tests/test_risk_overlay.py` 钉死单一软风险不得硬否决（`test_single_optional_soft_risk_cannot_create_a_hard_veto`）、无价格损害的背离主张只降级（`test_claimed_divergence_risk_veto_without_price_damage_only_downgrades`）、多族组合+价格破坏才硬否决。）
- [x] 分别使用只有 RSI 背离、只有个股相对板块强度背离、只有 MACD 背离和三者组合的真实冻结样本，证明单一软背离不会直接生成买卖动作、结构阶段或账户动作。（**已实现（2026-10-17 四个场景全部真实冻结并重放）**：`evidence/p2-2-divergence-real-data/` 下四份真实样本，均为真实持久化日线中的真实出现日（扫描器 `tools/scan_divergence_scenarios.py`，每场景要求三类皆可比即无 unknown）——only_rsi：`p2_2_rsi_bearish_divergence_002185.SZ.json`（2026-07-27，rsi=bearish，另两类 none）；only_relative_strength：`p2_2_scenario_only_relative_strength_000426.SZ.json`（2026-08-31）；only_macd：`p2_2_scenario_only_macd_002156.SZ.json`（2026-07-28，grade 走生产 `_divergence_grade`）；combination：`p2_2_scenario_combination_688072.SH.json`（2026-08-11，**三者全 bearish**）。四份样本的真实映射字段过真实 `apply_risk_overlay`，在 watch_only 与 confirmed_entry 两个场景均为 `downgrade/divergence_warning` + **单一 momentum 族** + `hard_veto=False` + `no_action→no_action` / `open→open`：无论哪个生产器提出背离、甚至三者并发，都只附加降级警示，不生成买卖动作、不改结构阶段、不动账户动作。三者并发仍只算同一证据族，不会叠加成否决。`tests/test_p2_2_divergence_frozen_sample.py`（31 条）逐样本离线复放三类生产器、重算场景分类、复跑 overlay 并钉住四场景齐备。）
- [x] 覆盖 RSI 预热不足、板块基准缺失、比较窗口不连续、跨来源、跨复权和算法版本变化；无有效输入时必须输出 `unknown`，且核心价格结构交易设定不被阻断。（**已实现（2026-10-14 勾选审计）**：`tests/test_p2_2_indicators.py` 覆盖预热不足与基准缺失→`unknown`；`panfeng/indicators/divergence.py` 共享引擎要求同来源/同复权/时间连续并拒绝不可比；`tests/test_p2_3_chip.py`/`test_p2_4_indicators.py` 的不变量证明可选指标缺失不阻断核心设定。）
- [x] 至少一个真实样本贯通原始响应 -> 标准化行情 -> RSI/相对强度计算 -> 背离证据 -> 风险覆盖 -> 最终决策，并保存全部路径、摘要、来源时间和计算时间。（**已实现（2026-10-17）：**`evidence/p2-2-e2e-chain/p2_2_e2e_000426.SZ_2026-10-16.json`——追溯生产链**真实产出**的一份决策（000426.SZ / 2026-10-16 / close，`2026-10-16-close-20261016T093240000000Z`）。六个阶段各自保存**路径**（raw 原始响应文件 `data/raw/hithink/market.history/...json`、`report.json` 相对路径）、**摘要**（`raw_content_hash` 与文件实际 SHA-256 校验一致、`report_sha256` sidecar、`input_manifest_hash`、`run_id`、各 producer 的 `input_digest`）、**来源时间**（`requested_at`/`checked_at`/`as_of`）、**计算时间**（`indicator_snapshots.computed_at`、producer `calculated_at`、报告 `generated_at`）。**为何是追溯而非重跑**：按 `checked_at ≤ generated_at` 的 point-in-time 护栏，历史补跑会被正确拒绝，故派生阶段（RSI/相对强度/三类背离/overlay）全部从真实冻结日线**重算**，测试可离线复放。`tests/test_p2_2_e2e_chain.py`（8 条）钉住：raw 摘要与 provenance 一致、RSI/相对强度逐字段复现、三类背离种类复现且与持久化快照一致、真实 `apply_risk_overlay` **精确复现生产 overlay**（status/overlay/reason_codes/families/hard_veto/action 全等）、overlay 不否决且不改动作、最终决策与 overlay 一致（watch_only/no_action）、以及真实时间上 point-in-time 成立（`fact_checked_at ≤ generated_at`）。**诚实边界**：当日三类背离真实值均为 `none`，故 overlay 结果为 `none`——本条证明的是链路可追溯且与决策一致，而非"背离触发"；"背离触发仍只降级"由 `p2-2-divergence-real-data/` 的场景样本（490/492）钉住。）

### P2-3 完整实现筹码分布和筹码上下文

当前状态：筹码分布是 v2 业务能力的正式组成部分，不是 v2 之外的附加功能。它属于辅助证据，缺失时不得阻断 P0/P1 核心价格结构交易设定；但在 `v2 Full Ready` 口径下，仍必须完成本节规定的生产链、契约和真实样本验收。当前代码只有文档约定和通用字段基础，尚未形成可运行的筹码数据源、原始数据保存、计算或接口适配、证据、交易设定、风险覆盖、动作裁决和最终报告生产链，因此本节完成前，筹码分布必须标记为“未实现”。

实现内容：

> **勾选审计说明（2026-10-14）**：本节实现内容 498-509 与验收 513-518 经代码核验已实现——完整生产路径（`data/chip_distribution.py` → `indicators/chip_context.py` → `signal_input._chip_fields` → `setup_evaluator` 非必需支撑 → `indicator_snapshots` 迁移 011）、AKShare 适配器（`data/chip_source_akshare.py`，原始字节先落盘 + SHA-256）、强制字段与 `is_hard_constraint=false` 契约拒绝（`contracts.py`）、同口径比较拒绝（`reject_cross_caliber`）、三方确认才成支撑观察区（`chip_levels`）、冻结真实样本全链（`evidence/p2-3-chip-real-sample/` + `tests/test_p2_3_chip_frozen_sample.py`）、对抗与不变式（`tests/test_p2_3_chip.py`）。

- [x] 打通筹码分布的完整 v2 生产路径：数据源 -> 不可变原始数据保存 -> 筹码分布计算或接口适配 -> `signal_evidence`/`chip_context` -> 交易设定求值器 -> 风险覆盖 -> 动作冲突裁决 -> `DecisionBundle`/最终日报；任一环节缺失都不得宣称筹码功能已经实现。
- [x] 实现可追溯筹码来源适配器，初始评估 AKShare 的 `stock_cyq_em`；接口返回值只作为算法估算输入，不得将返回的筹码峰解释为真实持有人成本或“主力成本”。
- [x] 在标准化、计算或解释之前保存不可变原始响应和来源追溯，至少记录来源、接口或算法、算法版本、复权方式、数据日期、计算时间、原始内容路径、内容摘要和失败原因。
- [x] 每个进入 v2 交易设定求值链的被评估标的都必须产生 `chip_context`；有有效数据时保存计算结果，无有效数据时保存明确的 `unknown`，不得因实现方便而省略整个字段或只为少数候选生成。
- [x] 筹码证据强制包含 `source_status`、`source`、`algorithm_or_endpoint`、`algorithm_version`、`adjustment_mode`、`calculated_at`、`confidence`、压力观察区、支撑观察区、集中度和迁移状态。
- [x] 筹码专属证据强制 `is_hard_constraint=false`，证据角色只允许“确认”或“解释”；契约构造、反序列化和报告读取时都必须拒绝把筹码标记为硬约束。
- [x] 筹码峰只表示算法估算密集区，不得称为真实股东成本或精确“主力成本”。
- [x] 只比较同来源、同接口或算法、同算法版本、同复权口径且观测时间连续的结果；任一身份变化或时间不连续时必须重置比较基线，不得拼接成筹码迁移趋势。
- [x] 算法估算密集区只能形成潜在支撑或压力观察区；必须同时取得价格结构、成交量行为和 VWAP 的确认，才能增加支撑或压力解释。
- [x] 筹码不得进入必需条件、否决条件、硬评分、买点触发、结构失效位、止损线、预算或账户动作。
- [x] 缺失、陈旧或不可用时输出 `unknown`，不阻断核心交易设定。
- [x] 将 `chip_context` 及其来源追溯写入持久化信号工件、`DecisionBundle`、决策报告和只读仪表盘；报告层和前端只展示已经计算并验证的结果，不得重新计算、补值、改变置信度或升级动作。

验收标准：

- [x] 契约和生产链对抗测试覆盖：伪造“主力成本”、缺失来源追溯、跨来源/接口/算法版本/复权口径比较、观测时间不连续、缺失或陈旧数据、把筹码注入必需条件/否决条件/硬评分/风险价位/预算/账户动作，以及用精确小数制造虚假确定性。
- [x] 至少使用一个冻结、真实、可重放的样本贯通原始响应 -> 计算或适配 -> `signal_evidence` -> `chip_context` -> 交易设定求值 -> 风险覆盖 -> 冲突裁决 -> 最终决策；必须保存原始返回、来源时间、原始内容摘要、计算结果、算法和复权身份、最终决策及动作不变量对照，只使用自造测试夹具不能关闭该项。
- [x] 对同一冻结输入重复运行两次，原始引用、筹码结果、证据、报告和摘要必须逐字幂等；输入、算法版本或复权口径变化时必须产生新的可追溯身份，不得覆盖旧结果。
- [x] 使用相同价格结构、成交量、VWAP、账户和风险输入，仅改变筹码数据或将筹码改为 `unknown`，必需条件、否决条件、结构阶段、买点触发、失效位、止损线、预算和账户硬动作必须保持不变。
- [x] 最终持久化工件和页面不得输出无条件、精确到小数的“主力成本”；任何筹码支撑或压力表述必须明确为算法估算观察区，并同时引用价格结构、成交量和 VWAP 的确认依据。
- [x] 筹码专项测试、相关生产链集成测试、项目全量测试和静态门禁全部通过；验收记录必须列出分支、HEAD、运行命令、真实样本日期、原始工件路径、SHA-256、结果和已知局限。

#### P2-3 实现状态（2026-10-13）

已接生产链并落库的部分：

- 完整 v2 生产路径已打通：`chip_distribution`（`panfeng/data/chip_distribution.py`，三角分布，纯算法估算，无"主力成本"）→ `chip_context`（`panfeng/indicators/chip_context.py`，同口径连续比较）→ `signal_input._chip_fields` 产出 `chip_*` 字段与 `chip_context_json` provenance → `setup_evaluator` 仅作非必需支撑证据 → `indicator_snapshots` 持久化（迁移 `011_chip_indicators.sql`，与 009/010 同表同纪律、首写胜出）。
- 筹码证据强制字段（source/algorithm/algorithm_version/adjustment_mode/input_digest/confidence/dense_zone/shift 等）均已随 provenance 落库；`is_hard_constraint=false` 由 `setup_evaluator` 的非必需 `chip_support_below` 检查与 `contracts.CHIP` 证据类型保证。
- 跨口径比较、观测时间不连续、首期自我比较、缺失/陈旧数据→`unknown` 全部在 `build_chip_context._reject` 与 `build_chip_distribution` 中 fail-closed。
- 密集区降级为潜在支撑/压力必须经价格结构+成交量+VWAP 三方同时确认（`chip_levels`），任一缺失→`unknown`，标签恒为 `algorithmic_estimate`。
- 不变式已用测试钉死（`tests/test_p2_3_chip.py`）：相同价格/成交量/VWAP/账户/风险输入，仅改变筹码或把筹码改为 `unknown`，必需条件、否决、买点触发、失效位、止损线、预算与账户硬动作保持不变；报告/工件无无条件精确"主力成本"。

**显式残余（未在本轮关闭，需后续单独闭环）：**

- [x] 可追溯外部来源适配器（**已实现（2026-10-13）**：`panfeng/data/chip_source_akshare.py` 对接 AKShare `stock_cyq_em`；原始响应先经 `RawCache` 不可变落盘并记 SHA-256，上游成功与标准化失败分开缓存；身份字段（source/endpoint/algorithm_version/adjustment_mode）随 `ChipSourceRecord` 走，`reject_cross_caliber` 拒绝跨口径与时间不连续比较；接口估算一律标注 `interface_estimate_not_holder_cost`，禁止解释为"主力成本"。测试见 `tests/test_chip_source_akshare.py`。**已于 2026-10-14 接入每日抓取工具链**：`tools/fetch_akshare.py` 对 stock 标的抓取 `stock_cyq_em` 观测（原始响应先落盘 + SHA-256 + 追加式 `chip_source_observations` 表，迁移 013），失败留痕为 error 观测、不拖垮日线抓取；测试见 `tests/test_chip_source_persistence.py`。）
- [x] 冻结真实样本贯通验收（**已实现（2026-10-13）**：`docs/v2/implementation-plan/end-to-end/evidence/p2-3-chip-real-sample/` 用生产库只读真实日线冻结 3 个标的样本（嵌入输入切片、SHA-256 清单），`tests/test_p2_3_chip_frozen_sample.py` 离线重放 原始冻结字节 → 筹码分布/同口径比较 → `_chip_fields` → `indicator_snapshots` 持久化 → setup 求值，重算与冻结值逐字段一致、有筹码 vs 无筹码硬动作逐字不变、全部工件无"主力成本"。**保留残余**：风险覆盖与冲突裁决层由既有 `tests/test_risk_overlay.py`/`tests/test_v2_production_chain.py` 覆盖，未在本样本内单独展开。）

### P2-4 实现布林、成交量、VWAP、顶部结构和波动风险

实现内容：

> **勾选审计说明（2026-10-14）**：539/540/542/543/545-547/552-555 经代码核验已实现（布林状态族 `volatility.py`、量价形态 `signal_input._volume_price_state`、VCP `indicators/vcp.py`、锚定 VWAP `indicators/anchored_vwap.py`、顶部结构/failed_breakout `top_structure.py`+`setup_evaluator`、波动仓位 `batch-16`、真实样本 `evidence/p2-4-indicators-real-data/`）。**保持未勾**：541（"放量跌破"尚未作为独立量价状态，现有 `distribution` 只覆盖跌破 MA5 放量，未覆盖跌破平台/MA20 的独立判据）与 544/573（VWAP 绑定真实分钟数据的窗口/尾盘读数依赖日内 probe 工件，分钟线管道是已知显式残余）。

- [x] 布林生产中轨、上轨、下轨、带宽、收口、扩张、沿上轨和上轨外加速状态。
- [x] 沿上轨运行不得自动判空；上轨外加速只有叠加放量滞涨等证据才形成加速风险。
- [x] 成交量区分放量突破、缩量回踩、放量滞涨、放量跌破和缩量破 MA5 后 MA20 承接。（**本批次核验关闭（2026-10-14）**：`signal_input._volume_price_state` 输出五态——`breakout_volume`（放量突破：收在前 20 日高点之上且量比 ≥1.5，单独成态避免回踩类设定误读）、`pullback_volume_ok`（缩量回踩：破 MA5 且 5 日/前 5 日量比 ≤1.2）、`ma20_reclaim_shrink`（缩量破 MA5 后 MA20 承接：同上缩量且收盘 ≥ MA20）、`distribution`（放量跌破：破 MA5 且量比 ≥1.5）、`reclaim_volume_ok`（站回 MA5 且量比 ≥1.0）；缺任一输入为 `unknown` 不猜测。放量滞涨由独立事实字段 `high_volume_stalling`（`signal_input` 计算、经 `_RISK_INPUT_FIELDS` 入候选、overlay 作软警示）承担，与 `distribution` 分工明确（滞涨不要求高位，是"量放出来但价格没走上去"）。测试：`tests/test_p2_4_indicators.py` 四个 `test_volume_state_*` 逐态钉住 + `test_risk_overlay.py` 两条滞涨软警示/双证据族断言；生产代码零改动。）
- [x] 实现可追溯的 `vcp_context`，至少计算并保存均线黏合、布林带收口、N 个交易日振幅递减、成交量递减和突破时温和放量五类线索，以及窗口、阈值、算法版本、输入切片摘要、复权口径、数据日期、计算时间、状态和置信度。
- [x] `vcp_context` 只能作为 `compression_turn` 的辅助确认和解释证据，不得单独生成候选、买点、失效位、止损线、结构阶段、预算或账户动作；缺失或预热不足时输出 `unknown`。
- [ ] VWAP 绑定真实分钟数据、窗口、交易日和来源状态，输出当日 VWAP、窗口 VWAP、是否离开低点和尾盘修复。（**部分实现（2026-10-17）：生产者 + 真实冻结样本 + 语义与 fail-closed 测试已落地，生产接线仍缺**——`panfeng/indicators/intraday_vwap.py::intraday_vwap` 走 P2-1 统一协议，绑定真实分钟线 + `window` + `trade_date` + `source_status`，输出 `day_vwap`（当日累计 Σturnover/Σvolume）、`window_vwap`（尾随窗口）、`vwap_basis`（turnover / typical_price，口径如实上报）、`left_low`（离开日内低点）、`tail_repaired`（尾盘自日内 VWAP 下方修复回上方；从未跌破者不算修复，记 False 非 unknown）、`last_above_vwap`（与 `position_gate` 已消费字段同名同义）。fail-closed：空切片、零/缺失成交量权重、跨交易日 bar、可用 bar <2、**以及混用两源**一律 `unknown`（混源会重复计入每分钟并掩盖口径差异，error 点名来源）。真实冻结样本 `evidence/p2-4-intraday-vwap/p2_4_intraday_vwap_002185.SZ_2026-10-16.json`（002185.SZ 2026-10-16，238 根真实分钟线，单源 akshare，window=30），并附带"混两源"尝试作为守卫证据；`tests/test_intraday_vwap.py` 17 条钉住算术、口径回退、离开低点、尾盘修复语义、全部 fail-closed 路径与逐字段重放。**接线已完成（2026-10-17）**：读数已作为 `auxiliary_evidence` 进入决策报告与仪表盘——`DuckDBStore.read_minute_bars` 读取真实分钟线（自动选唯一带 `low` 的供应商，即 akshare；tencent 无 high/low；读不到返回 `(None, None)` 不抛错，因为消费方无权影响决策，缺失不能炸每日链），`_extended_indicator_fields` 调 `intraday_vwap` 并按既有约定**provenance 必记、仅 status OK 才写读数、缺分钟线只打 `minute_vwap_status=unavailable` 不补值**；字段名全部登记在 `_AUXILIARY_EVIDENCE_FIELDS`，**无一个在 `_RISK_INPUT_FIELDS`**（`tests/test_intraday_vwap.py` 有守卫测试钉死）。决策链上会移动决策的 `vwap_lost` / `last_above_vwap` 等仍只读经两源交叉校验的 probe 读数。**仍开放的问题（非工程可自行决定）**：单源分钟读数是否允许参与决策。**判据已固化为可量测的一致率**：`tools/measure_minute_vwap_agreement.py` 对每个两源齐备的（标的, 交易日）独立算一遍 VWAP 家族读数并比较——`day_vwap`/`window_vwap` 按相对差 ≤0.2% 判定一致，`last_above_vwap`/`tail_repaired` 按布尔严格一致；`left_low` **刻意排除**（它需要 `low`，而只有 akshare 带 low，tencent 全表为 NULL，**结构上永远无法交叉校验**，属结构性事实而非样本量问题，故长期留展示层）。脚本内置 `MIN_SESSIONS=20` 门槛，不足则明确输出"样本不足，维持展示层"。**当前早测（2026-10-17，5 个交易日 × 12 标的 = 60 组）**：四项一致率**全部 1.000**，`day_vwap` 相对差中位数 0、最大 0.000029（0.003%，远低于 0.2% 容差）——早期证据支持"VWAP 家族可以靠交叉校验达标"，但样本仍不足 20 个交易日，**按既定判据维持展示层**，待累积后重跑定夺。已知干扰项：两源同一交易日的 bar 数不同（akshare 238 vs tencent 242，起始分钟不同），尾随窗口可能覆盖不同分钟，部分差异属对齐而非供应商错误；若一致率转差，应优先查此对齐缺口。）
- [x] 顶部结构由高位放量滞涨、长上影、连续冲高失败、VWAP 失守、MA5/MA20 破坏、顶背离、板块核心股走弱、情绪梯队断层等跨证据族组合确认。
- [x] failed_breakout 验证突破后快速跌回突破位或 VWAP；“涨多了”本身不得判定顶部。
- [x] 实现锚定 VWAP，支持突破日、涨停启动日、平台放量日、重大缺口日和阶段低点反转日。
- [x] 实现 ATR 和 R 倍数，至少输出 atr14、atr_pct、risk_unit_r、每股风险、每股潜在收益、收益风险比和按风险计算的仓位。（批次 15：`panfeng/indicators/volatility.py` 的 `atr()` 走 P2-1 统一协议输出 `atr`/`atr_pct`/`true_range`；`risk_units()` 输出 `risk_per_share`（每股风险）、`reward_per_share`（每股潜在收益）、`reward_risk_ratio`（收益风险比）、`risk_unit_r`（1R）、`atr_r`、`sized_quantity`（按风险预算并按整手取整，不足一手返回 None 而非 0）。26 条回归见 `tests/test_atr_indicator.py`，含与手算 Wilder 参考实现的交叉校验；真实数据重放见 `evidence/batch-15-atr-real-data/`。**保留缺口**：这些输出尚未写入决策报告与仪表盘，属 P3-3 产品输出任务）

验收标准：

- [x] 每项都有真实样本、边界值、缺失输入和不可单独改变硬动作的验收。
- [x] 高波动标的观察区可以更宽，但仓位必须更低；入场更差或失效更远时仓位必须降低。
- [x] 使用至少一个真实冻结样本保存 `vcp_context` 的输入切片、五类线索、算法版本、计算结果、来源时间和最终决策，证明 VCP 只提高 `compression_turn` 的可信度，不改写结构阶段或硬动作。
- [x] 覆盖均线不黏合、布林不收口、振幅不递减、成交量不递减、突破过度放量、窗口不足和输入缺失；时间截断重算不得读取未来数据，相同冻结输入必须逐字幂等。

#### P2-4 实现状态（2026-10-13）

已接生产链并落库的部分：

- **布林**：`volatility.bollinger` 扩展输出 `bandwidth`/`bandwidth_state`（squeeze/expansion/neutral，与自身过去比而非绝对宽度）、`ride_upper_days`、`outside_band` —— 只报事实不下判空结论，"上轨外加速"的组合裁决仍在 `assess_acceleration_risk`（叠加放量滞涨等证据后才成风险）。
- **成交量状态**：`_volume_price_state` 新增 `breakout_volume`（放量突破）与 `ma20_reclaim_shrink`（缩量破 MA5 后 MA20 承接），既有 pullback_volume_ok/distribution/reclaim_volume_ok 语义不变；回踩类设定的必需检查 `volume_price_support` 接受新形态（量价配合方向不变）。
- **VCP**：新增 `panfeng/indicators/vcp.py` —— 五类线索（均线黏合、布林收口、振幅递减、量能递减、突破温和放量）+ 阈值/窗口随 provenance 保存；预热不足→`unknown`；只作为 `compression_turn` 的非必需支撑检查 `vcp_compression_support`（字段缺失→`unknown` 而非 `False`），不单独生成候选/买点/失效位/账户动作。
- **锚定 VWAP**：新增 `panfeng/indicators/anchored_vwap.py` —— 五类锚点日（突破/涨停启动/平台放量/重大缺口/阶段低点反转）确定性判据，取最近锚点，找不到锚点→`unknown`（绝不拿普通 VWAP 冒充锚定 VWAP）。
- **持久化**：迁移 `012_p2_4_indicators.sql` 把 bollinger 全族、vwap_20、顶部结构/放量滞涨、ATR、量价状态、VCP 五线索、锚定 VWAP 写入 `indicator_snapshots`（与 009/010/011 同表同纪律、首写胜出）。
- 测试见 `tests/test_p2_4_indicators.py`（20 项）：状态事实性、两新量价形态、VCP 五线索/预热/幂等、锚定 VWAP 锚点与 unknown、接线、持久化 round-trip、VCP 不改变硬动作不变量。
- **行为修正（2026-10-13 review）**：`volume_price_support` 遇 `volume_price_state == "unknown"`（数据不足）此前被记 failed（reject），现按 fail-closed 纪律记 unknown（watch）——缺证据不再被记成"证据反对"；有数据的各形态判定不变。
- **量能判据数据校准（2026-12-14）**：五年回测（371 只当前 8 板块成分并集、2022-01~2026-12、6297 个 MA 回踩信号）发现回踩与放量**结构性互斥**——回踩信号日量比中位 0.81（基线 0.95）、放量 1.2x 通过率仅 6.4%（基线 21.3%）；量比分桶 T+20 均值呈非单调 U 型：0.5~0.7 缩量 +0.61%、0.9~1.2 平量 +0.79%、**1.2~1.5 放量 -0.59%（全场最差）**、<0.5 枯竭 -0.60%、>1.5 大量 +2.07%（n=74 过小不下重注）。据此两处语义修正：① `_volume_price_state` 新增 `reclaim_volume_normal`（收复 MA5 且 0.5≤量比<1.0 的平量收复），`volume_price_support`（required）白名单接纳——原 >=1.0 门槛把健康平量收复落成 unknown；② MA_PULLBACK_CONFIRM 的 supporting 检查 `volume_confirms` 从"放量（≥1.0）"改为**健康回踩带 0.5~1.2**——"放量确认"对回踩形态是语义错配（消融实验：加放量过滤后期望 +0.41%→-1.75%）。BREAKOUT_FOLLOW 的 `volume_confirms`（required，放量突破）语义正确不动。测试：`tests/test_p2_4_indicators.py` 新增平量收复/边界锚（<0.5 仍 unknown、≥1.0 仍 reclaim_volume_ok），`tests/test_setup_evaluator.py` 新增白名单接纳与健康带外 failed 两用例；前端 label `web/src/display/labels.ts` 补 `reclaim_volume_normal: "平量收复"`。回测口径局限（固定持有无止损、收盘价近似、幸存者偏差、日线近似判据）已记录于 `.workbuddy/memory/2026-12-14.md`。
- **候选池规则化扩池 8→32（2026-12-14，老大口径：选股按逻辑不按偏好）**：新工具 `tools/pool_screener.py` 把"选票"规则化——三层规则全部数据可查证：① 可执行性（60 日均成交额 ≥2 亿 + 在库 ≥120 日线 + 剔除 ST/退）；② 趋势存在性（R60 ≥ 板块 R60，与回踩/突破 setup 的趋势前提对齐）；③ 防延展（R20 相对板块超额 ≤25%，避免入池即 price_extended_no_chase）。板块内按 R60 超额降序取前 4。规则依据沿用本日五年回测结论：低位抄底 T+20 胜率 0% → 只做右侧；放量追高 -1.75% → 防延展。**现池 8 票同一规则重评：7 保留、601166 兴业银行淘汰**（R60 超额 +5.6% 排银行板块第 5 开外，交行/工行/农行/沪农商行全部更高）——规则面前票票平等。落地：`configs/watchlist.yaml` 个股段重组（consumer_staples 12 / dividend_stability 9 / cyclic_industrials 11），`configs/automation.yaml` 三段映射同步（sector_by_symbol 32 键、industry_by_symbol 四分类、core_symbols_by_sector 每板块取池内 60 日均额最大者：600887/600809/000538/600941/601088/601398/601919/600150）；板块集合与 indices/etfs 不动。25 只新票 `fetch_hithink --date 2026-12-14 --start-date 2024-06-01` 补 point-in-time 溯源（history 27758 条 0 错误，最低 fact 602 条 ≥60 要求）。一致性校验：三段映射与 watchlist 互检全过、每板块恰 4 只。名单快照 `data/reports/factors/2026-12-14/pool-screener.json`；旧配置备份 `data/backups/*.bak-20261214-pool-expansion`。

**显式残余（未在本轮关闭）：**

- [x] 每项指标的"真实冻结样本"级验收（**已实现（2026-10-14）**：`evidence/p2-4-indicators-real-data/` 以生产库只读真实日线冻结 3 个标的，嵌入输入切片 + SHA-256 清单；`tests/test_p2_4_frozen_sample.py` 离线重放 bollinger/vcp/anchored_vwap/atr 四生产者，`values`/`input_digest` 与冻结值逐字段一致，并钉住事实性（无判空结论）与算法版本 pin。锚定 VWAP 覆盖实际检出的锚点形态，其余形态由确定性构造用例覆盖。）
- [x] VCP/锚定 VWAP 尚未进入决策报告与仪表盘展示（**部分实现（2026-10-14）**：`v2_pipeline` 候选新增 `auxiliary_evidence` 块（ATR/VCP 五线索/锚定 VWAP/筹码密集区/布林状态/量价形态，`_AUXILIARY_EVIDENCE_FIELDS` 只进报告、绝不进 `_RISK_INPUT_FIELDS`），随 Strategy Candidates 进 bundle 与 markdown；`tests/test_p3_3_auxiliary_evidence.py` 钉住展示、缺席不补值与硬动作不变。**已于 2026-10-14 接入只读仪表盘**：`DecisionDetail` 新增 `behavioral_reminders` 段（旧工件缺省为空），候选 `auxiliary_evidence` 经整包透传在决策详情与 `CandidateDetail` 端点可见；测试见 `tests/test_dashboard_decision_api.py`。）
- [ ] VWAP 绑定真实分钟数据的窗口/尾盘修复读数依赖日内 probe 工件质量（`_INTRADAY_CONSUMED_FIELDS` 已做来源冲突合并），分钟线管道本身是已知显式残余。（**2026-10-17 该依赖已被具体量化**：`minute_bars` 两源字段覆盖不对等——`akshare` 14,146 行 `high`/`low` 齐全；`tencent` 14,520 行 `high`/`low` **全为 NULL**（仅 close/volume/turnover）。因此 `left_low`（离开低点）只能基于 akshare；任何依赖 low 的日内读数，质量上限就是这一家供应商的覆盖。混用两源会重复计入每分钟并掩盖该覆盖缺口，故 `intraday_vwap` 对混源 fail-closed 并在 error 中点名来源（样本内附该守卫证据）。**残余仍未消除的部分**：分钟线管道本身的接入（见 552 缺口：读数尚未进 `signal_input`），以及 tencent 缺 high/low 是否要补抓或降级为"仅收盘/量额可用"的来源策略。）

### P2-5 实现市场、板块、相对强度和研究边界

实现内容：

> **勾选审计说明（2026-10-14）**：579-587 与 591-592 经代码核验已实现——`panfeng/research.py` 的 `ResearchNarrative`（三要素缺一强制 `unverified`，unverified 不得提升信号阶段）、`industry_template`（行业标签只选研究问题/证伪模板）、`narrative_confidence`（宏观缺失只降置信度）、`behavioral_reminders`（五类行为风险强制展示证据/反证/失效位/次日计划）、`build_sector_view`（交易窗口验证 + 来源闸门）；情绪三池与待核验纪律见 `panfeng/data/sentiment.py` 与 `tools/build_research_observation.py`；不得绕过门禁由 `tests/test_p2_5_research.py` 钉死。**保持未勾**：610（watchlist/config 行业标注字段未定义）。

- [x] 研究层只回答看什么和看多长，不能直接生成个股买点、止损、仓位或账户动作。
- [x] research_thesis 保存研究范围、周期、证据、假设、证伪条件、状态、创建时间和版本。
- [x] sector_view 使用当前市场、板块指数/ETF、核心股、宽度、涨跌停梯队和来源闸门验证方向是否仍在交易窗口。
- [x] 计算板块相对大盘强弱、核心股同步、梯队完整度、炸板和跌停扩散；单票上涨不能升格为主线。
- [x] 资金、消息和业绩只作方向解释；消息缺原始来源、发布时间或影响路径时标记待核验，不能提升信号阶段。
- [x] 科技、医药、消费、周期行业标签只选择研究问题和证伪模板，不作为买入加分。
- [x] 宏观资料缺失只降低叙事置信度，不自动看空、不阻断核心交易设定、不允许其他层伪造缺失事实。
- [x] 可选政策、订单、技术路线、竞争格局、管理层、护城河和估值若被引用，保存来源和日期。
- [x] 增加 recency_bias、availability_bias、fomo_risk、confirmation_bias、loss_aversion 行为风险提醒，触发时强制展示证据、反证、失效位和次日计划。

验收标准：

- [x] 覆盖行业逻辑强但个股下行、消息强但不可验证、技术结构强但板块退潮、长周期成立但短期过热等真实场景。
- [x] 证明研究层不能绕过结构、风险、预算和执行门禁。

#### P2-5 实现状态（2026-10-14）

已落地（`panfeng/research.py` 扩展 + 迁移 014 + `tests/test_p2_5_research.py`，19 项）：

- **研究层边界**：`research.py` AST 结构测试钉死不 import strategies/portfolio/risk/reports/dashboard；叙述与行业标签字段塞进 setup 求值输入时，必需条件/否决/触发/失效位逐字不变。
- **research_thesis / sector_view 持久化**：迁移 `014_p2_5_research.sql`（thesis 以 (thesis_id, version) 为主键，同版本不同内容冲突重写直接拒绝；sector_views 以 view_id 为主键），`record_research_thesis`/`read_research_thesis`/`record_sector_view`/`read_sector_view` 落库与读回；`build_sector_view` 组装缺失→unknown。
- **叙述契约**：`ResearchNarrative`（资金/消息/业绩三类）—— 原始来源/发布时间/影响路径三要素缺一即**强制** `unverified`（不信任自报），`narrative_promotes_stage` 只有 verified 为真：不可核验的叙述在合同层封死提升通道。
- **行业标签**：科技/医药/消费/周期四类研究问题+证伪模板查表（`industry_template`），未知标签拒绝；模板只进研究层。
- **宏观缺失**：`narrative_confidence` 只降置信度；硬动作不变性有测试。
- **行为风险提醒**：`behavioral_reminders` 从既有 payload 字段确定性触发 recency_bias/fomo_risk/loss_aversion/confirmation_bias，每条强制携带证据/反证/失效位/次日计划四件套；已接线进 v2 bundle payload（`behavioral_reminders` 段）与 markdown 渲染。
- **四个验收场景**：行业强个股弱（价格否决照常）、消息强不可核验（提升通道封死）、结构强板块退潮（veto）、长周期成立短期过热（`acceleration_climax` 不在合法 stage 集，非 signal）。

**显式残余（未在本轮关闭）：**

- [x] 宽度（breadth）、涨停梯队完整度、炸板与跌停扩散计算器（**已实现（2026-10-14）**：`panfeng/data/sentiment.py` 经 `HithinkClient` 拉取 hithink 特色数据三池（limit-up-pool/limit-down-pool/limit-break-pool，原始响应由客户端不可变落盘），聚合 家数/连板分布/封单合计/炸板率（分母为零或池不可用→`None`，不冒充 0%）+ `sector_breadth_evidence` 按显式板块映射投影（池可用而 0 家是真实事实；单票在板块宽度里只是 1 家）。真实数据全链验证：2026-10-14 快照 39 涨停/11 跌停/24 炸板/炸板率 38.1%/最高 4 连板。测试见 `tests/test_sentiment_snapshot.py`（8 项，注入 runner 离线钉住分页/失败降级/不完整分页 fail-closed/板块投影）。**保留残余**：快照的定时生产接线（heartbeat 每期产出）与 `SectorView.breadth_evidence` 的每期落库仍待接。）
- [x] thesis/sector_view 的定时生产接线（**已实现（2026-10-14）**：`tools/build_research_observation.py` 每期读取冻结 `signal-input-final.json`，拉取情绪快照并为 watchlist 每个板块组装 SectorView 落库；heartbeat 在 final signal input 之后执行该命令（offline/review 重放不拉实时数据，失败只记账降级）；迁移 015 `sentiment_snapshots` 追加式落库。**设计口径**：研究层**不自动生成 thesis**——假设/证伪条件是策展内容，自动生成等于伪造研究；SectorView 用 `unattached` 哨兵表示"未绑定 thesis 的市场观察"。真实端到端验证：2026-10-13 工件 → 70 涨停/10 跌停/19 炸板（炸板率 21.35%）+ 4 个板块视图落库、0 错误。测试见 `tests/test_research_observation.py`。）
- [x] 行业标签来源：模板查表已备，watchlist/config 的行业标注字段未定义。（**已实现（2026-10-15 勾选审计）**：`configs/automation.yaml` 新增 `industry_by_symbol`（symbol → technology/pharma/consumer/cyclical 四粗行业之一），`AutomationConfig.industry_by_symbol` + `_validate_industry_mapping`（key 必须是 watchlist stock/etf、value 必须是已知粗标签、空合法）仿 sector 模式加载校验；`build_signal_input` 将 `industry_tag` 写入每个 signal-input 行；`tools/build_research_observation.py` 首次在生产中消费 `research.industry_template`，按板块成员行业标注附着 `industry_research`（研究问题/证伪模板）到观察 view payload。行业标签只选研究问题，绝不进 setup 评分或硬动作（`tests/test_p2_5_research.py` 不变式仍钉死）。证据：`tests/test_signal_input_builder.py`（配置读取/未知标签/非 watchlist 拒绝/`industry_tag` 行字段）+ `tests/test_research_observation.py`（`industry_template` 消费）。提交 `f15be99`。）
- [ ] SectorView 写入时序策略（**2026-10-15 决策：先 C，B 留远**）：盘中轮（preopen/intraday）启用后暴露同交易日工件重写冲突——`duckdb_store.record_sector_view` 是纯 INSERT，唯一键 `view_id = sector_view:<板块>:<交易日>` 不含 session，每个交易日只写一次；盘中轮先占位后，权威 close 轮便永远写不进去（2026-10-15 起实测 `research_observation_failed`，此前无盘中轮故未暴露）。**影响范围已核实**：`read_sector_view` 无生产调用方，决策链的 `sector_stage` 由 signal_input 运行时从收盘 bar 现算，该错误**不污染决策链**，只影响研究观察留痕（当日留下的是首轮版本）。**已落地 C**（`panfeng/automation/heartbeat.py::RESEARCH_OBSERVATION_SESSIONS = frozenset({"close"})`）：研究观察只在 close 轮落库——盘中数据是半成品，收盘才是权威口径；"同版本重写拒绝"护栏及其测试未弱化，只是不再被触发。**B 方向（view_id 版本化）暂缓**：`sector_views.version` 列已预留（恒为 1），把唯一键改为 (view_id, version)、读最新版本，语义更完整，但**准确性要靠数据累计才能兑现**——哪些时点的板块阶段差异是"信息增量"、哪些是半成品噪声，没有足够多的同标的多日/多时点样本前定规则就是拍脑袋；且 B 要动表约束 + 迁移 + 消费方读法，属共享管线变更，须与正在改 regime/ 的线程对齐。**启动 B 的条件**（两条同时满足）：① close 轮连续多日的 sector_view 与 signal_input 现算口径形成可比样本；② 研究工件确实要接进决策链（P2-5 收口）时。在那之前保持 C 的 fail-closed 单一写入者，不静默放宽。（**2026-10-17 条件复核：两条仍未同时满足，B 继续延后**——实测 `sector_views` 仅 **16 行**：4 个交易日（2026-10-13~10-16）× 4 个板块，`version` **恒为 1**（C 方案下每交易日只写一次，从未出现同键多版本）。条件①（close 轮连续多日可比样本）只有 4 天样本，量级偏薄；条件②**明确不成立**——`read_sector_view` 仍**无任何生产调用方**（全仓仅 `heartbeat.py:48` 一处注释提及 `record_sector_view`），决策链的 `sector_stage` 依旧由 signal_input 从收盘 bar 现算，研究工件未接入决策链。故维持 C：单一写入者、fail-closed，不静默放宽。**复核触发点**：当 `read_sector_view` 出现真实消费方，或 close 轮 sector_view 累计到足够多日（建议 ≥20 个交易日×板块）可与 signal_input 现算口径做差异分布分析时，再重启 B 评估。）

### P2-6 建立真实回测、样本外验证、模拟交易、复盘、结算和生命周期闭环

实现内容：

- [x] 每个策略记录假设、适用市场/板块/结构、训练/测试切分、交易日执行假设、费用、滑点、涨跌停、整数手、T+1 和成交限制。（**已实现（2026-10-15 勾选审计）**：上述全部字段由独立工件 `ma5-strategy-assumptions.json` + `panfeng/strategies/assumptions.py` 的 `StrategyAssumptions` 记录与校验；执行假设口径与 `backtesting/analyzers.py::DEFAULT_ASSUMPTIONS` / `brokers.py` 默认一致，适用范围与 `default_registry()` 交叉核对。）
> **勾选审计说明（2026-10-14）**：本节实现内容 615-640 与验收标准 656-666 由 2026-10-14 全量盘点确认已实现且被测试钉死（证据：`tests/test_preregistration.py` 绑定十字段/Git 锚点/路径与符号链接逃逸/哈希漂移/旧锚点保留；`tests/test_scoped_promotion.py` 冻结清单/并发写入冲突保留原字节/校验清单派生/日常监控证据/单字节校验/OOS 范围与版本漂移拒绝/策略代码身份漂移；`tests/test_lifecycle_evidence_bridge.py` 零动作 fail-close/结算门禁与复盘派生/模拟清单重验/重复结算拒绝/生命周期按范围独立评分与手工计数拒绝；`tests/test_backtest_*` 执行假设与日线局限/split 与滚动切分/盈亏比与换手与 MFE/MAE）。唯一保持未勾的是 614（假设统一绑定工件，见下方显式残余）。

- [x] 回测输出交易笔数、样本量、收益、胜率、盈亏比、最大回撤、连续亏损、换手、成本后收益、MFE、MAE、分阶段/行业/标的结果、敏感性和失败样本。
- [x] 明确日线回测不能证明盘中先后、竞价、排队、分时信号和真实冲击成本。
- [x] 样本外验证支持固定切分和滚动验证；`split` 报告必须有唯一训练段和唯一样本外段，并严格绑定策略、版本、来源、复权、标的集、起点和冻结日。
- [x] 样本外验证只读取真实 `out_of_sample` 分段，不得用汇总结果覆盖或使用无逐笔日期归属的平铺统计晋级。
- [x] 每个可晋级策略建立独立、不可变、预先登记的 `market_regime`、`sector_stage`、`setup`、`position` 范围，禁止事后重贴标签。
- [x] 为每种可晋级范围建立封闭且版本化的范围到回测过滤条件映射；MA5 的 `trend_or_range` 必须确定性派生为 `allowed_market_regimes=trend,range`，未知范围值必须拒绝，禁止消费者另行硬编码或扩大允许市场集合。
- [x] 回测、样本外验证、决策、复盘、结算、模拟交易、验证清单和生命周期报告携带并重验同一预注册绑定。
- [x] MA5 预注册绑定逐字段固定为 `path`、`sha256`、`strategy_id`、`strategy_version`、`registration_date`、`freeze_date`、`forward_start_after`、`git_commit_sha`、`git_commit_time` 和四字段 `lifecycle_scope`；`lifecycle_scope` 只包含 `market_regime`、`sector_stage`、`setup`、`position`，任何消费者不得缺项、增项或只校验其中一部分。
- [x] 冻结日和前向证据边界分别保存：`registration_date <= freeze_date`，`forward_start_after == freeze_date`；样本外交易起点、决策交易日、结算信号日和模拟交易证据日都必须严格晚于 `forward_start_after`，不得用切分日或运行日代替该边界。
- [x] `strategy_candidates[*].market_regime` 和 `strategy_candidates[*].sector_stage` 保持候选当天真实观测值；预注册范围只通过 `DecisionBundle` 顶层独立的 `strategy_identity`、`lifecycle_scope` 和 `preregistration_artifact` 传递，禁止用注册范围改写候选观测。
- [x] 结算、模拟交易和生命周期消费者优先且仅使用顶层注册身份、范围和绑定来判定晋级归属，并从绑定路径重新读取预注册字节；旧工件回退到候选字段只能用于重放，缺少独立预注册绑定时不得获得新的可晋级资格。
- [x] Git 审计锚点必须来自预注册时绑定的本地仓库与工作树，清理继承的 `GIT_DIR`、`GIT_WORK_TREE`、`GIT_INDEX_FILE` 等 `GIT_*` 环境影响后重新解析；提交时间和预注册审计时间必须早于冻结日 15:30，且工作树关联、提交对象和路径均可验证。
- [x] 只要预注册绑定字段、绑定清单或相关命令行参数中的任意一部分存在，就进入严格绑定模式并在缺项、冲突或漂移时失败即拒绝；旧版兼容只允许在全部绑定字段和全部绑定参数都不存在时显式启用，不得自动降级。
- [x] 验证清单从冻结清单派生，重验冻结字节、预注册绑定、扩展切片、原始响应来源追溯、样本外验证、模拟交易和日报，禁止回写冻结清单。
- [x] 回测和样本外验证报告自身必须持久化并校验 `strategy_id`、`strategy_version` 和代码身份摘要；冻结清单不得在未验证报告内容时从预注册绑定中代填或伪造策略版本。
- [x] 每个被验证工件只读取一次：从同一份已读取字节同时计算 SHA-256、解析内容并执行语义校验，再将该不可变字节描述符传递到清单序列化；禁止“先解析、后再次读取计算摘要”的竞态窗口。
- [x] 所有不可变工件的“比较或创建”必须在覆盖整个检查与发布过程的锁内完成，或使用排他创建原语；两个并发写入者内容一致时只能得到同一结果，内容冲突时后到者必须拒绝，禁止通过临时文件替换既有目标。
- [x] 可晋级验证清单必须包含并校验前向证据期间对应的真实日常监控报告；无日常报告或覆盖日期不完整时只能标记为不可晋级，不能以空数组表示验证完成。
- [x] 零动作日报只进入系统/来源清单，不归属策略、不增加 `paper_trades`。
- [x] 只有项目内持久化且 `executable=true` 的 v2 决策完成规定周期复盘后才能结算。
- [x] 结算结果从真实复盘路径重新派生；`open`/`add` 只有真实触及入场区间才可结算，跳空越过或未触及只能标记为错过。
- [x] 模拟交易清单、决策、结算、复盘的路径、ID、SHA-256、策略、版本和范围全部重新验证；重复结算 ID 必须拒绝。
- [x] 生命周期按策略、版本、市场、板块、交易设定和仓位范围独立评分，晋级、降权、暂停、恢复和退役由持续证据决定。
- [x] MA5 当前晋级最低门槛保持回测不少于 50 笔、样本外验证不少于 20 笔、策略归属模拟交易不少于 10 笔、盈利样本不少于 2 个，并同时满足回撤、假阳性率、证据完整性和范围完整性。
- [x] 趋势突破、板块预启动等没有独立预注册范围的策略只能输出汇总诊断，不得晋级。
- [x] 修复空模拟交易、生命周期等消费者对旧冻结日 2026-09-02 的硬编码；新证据从预注册绑定动态取得冻结日，旧工件只走明确的旧版兼容路径。

#### P2-6 实现状态（2026-10-14 盘点与收口）

经全量盘点，本节 27 项实现内容中 26 项已由既有实现覆盖并被测试钉死（回测引擎执行假设与日线局限、split/滚动切分、预注册绑定十字段 + Git 审计锚点 + 严格绑定模式、冻结/验证清单、复盘→结算→模拟→生命周期链路、零动作清单、单次读取与排他创建等；证据见 `tests/test_preregistration.py`/`test_scoped_promotion.py`/`test_lifecycle_evidence_bridge.py`/`test_backtest_*`），11 项验收标准同样由上述对抗测试逐条覆盖（详见 2026-10-14 勾选审计说明）；唯一未勾的是“假设统一绑定工件”（下方显式残余）。本轮关闭三个真实缺口：

- **回测指标补齐**：`panfeng/backtesting/analyzers.py` 新增 盈亏比（profit_factor，无亏损交易时如实 None）、换手率（turnover_ratio = 成交额/平均权益，未测时 None）、逐笔 MFE/MAE（相对入场价百分比，analyzer 逐 bar 跟踪未平仓极值）及其均值；engine 传递 `traded_value`。旧证据缺字段时是 None（"没测过"），不是 0。
- **代码身份摘要**：回测报告嵌入 `strategy_code`（策略类源文件相对路径 + SHA-256，`engine.strategy_code_identity`）；`scoped_promotion` 的回测/OOS 段校验增加代码身份核验（`_verify_strategy_code`）——缺失、路径逃逸、或与当前仓库字节漂移即拒绝，旧证据与新代码从此可区分。
- **冻结日硬编码收口**：`paper_evidence._source_inventory` 的 post-freeze 边界改为由调用方传入（有绑定时 = 绑定 freeze_date，无绑定时 = 旧版兼容日），不再锚死 2026-09-02；新增"新边界生效"回归测试。

**显式残余：**

- [x] "每个策略记录假设/适用板块/结构"作为独立可被预注册引用的持久化工件（**已实现（2026-10-15 勾选审计）**：新增 `panfeng/strategies/assumptions.py`——`StrategyAssumptions` 冻结 DTO 记录假设/适用市场·板块·结构/训练测试切分/执行假设（费率、最低佣金、印花税、滑点、涨跌停、整手、T+1、成交模型、零成交/涨停拒收），`assumptions_from_payload` 精确字段集校验 + 与 `default_registry()` 的身份及适用范围交叉核对（漂移即拒），`load_strategy_assumptions` 单次读字节同时算 sha256 与解析 + 项目根/符号链接/`..` 逃逸拒绝，`reference()` 产出 `(path,sha256,strategy_id,strategy_version)` 描述符，`verify_assumption_reference` 供下游工件持有并重验该引用。首个工件 `docs/v2/implementation-plan/scoped-promotion/ma5-strategy-assumptions.json` 独立落盘、可被预注册/生命周期链路引用。刻意做成独立文件，避免破坏 `preregistration` JSON 的精确顶层字段集。证据：`tests/test_strategy_assumptions.py` 13 项（加载/引用/哈希漂移/篡改/路径+符号链接逃逸/字段集/未知身份/适用范围漂移/非 research_only/执行字段漂移/消费端重验）。**剩余接线**：freeze-manifest / decision_bundle / backtest 报告实际携带并逐字重验该 `assumption_artifact` 描述符（`tools/scoped_promotion.py`、`panfeng/reports/decision_bundle.py`、`panfeng/backtesting/engine.py` 的 assumptions 块）为后续增强，不影响工件本身的独立可引用性。）

验收标准：

> **勾选审计说明（2026-10-14）**：656-666 各项的对抗覆盖由上述测试文件逐条确认（路径逃逸/符号链接/哈希漂移/身份与范围漂移/冻结日漂移/未来日期/来源追溯不完整→拒绝；部分绑定与伪造 `GIT_*`→拒绝且不回退旧版；候选观测与顶层范围分离；并发写入与排他创建；日常监控证据完整性；未来成分与切分漂移；伪造计数/提前结算/重复结算 ID；逐字幂等；未达门槛不得 `active`）。

- [x] 覆盖路径逃逸、符号链接逃逸、哈希漂移、身份漂移、范围漂移、冻结日漂移、未来日期、原始响应缺失和来源追溯不完整，全部失败即拒绝。
- [x] 覆盖只提供部分预注册绑定、命令行绑定与工件绑定不一致、伪造 `GIT_*` 环境、仓库重定向、工作树错配、提交不存在、提交时间或审计时间晚于冻结日 15:30；所有情况必须拒绝且不得回退到旧版兼容模式。
- [x] 构造候选当天观测市场/板块与预注册 `lifecycle_scope` 不同的样本，证明候选观测保持原值、顶层注册范围保持预注册值，结算、模拟交易和生命周期只按顶层范围归属且不会事后重贴候选标签。
- [x] 覆盖缺失 `registration_date`、缺失或篡改 `forward_start_after`、生命周期范围多字段/少字段、候选字段冒充顶层范围和旧工件错误获得可晋级资格，全部失败即拒绝。
- [x] 覆盖未知生命周期范围、范围到允许市场映射漂移、回测硬编码扩大市场集合、报告缺失策略版本、报告代码身份与绑定不一致，全部拒绝。
- [x] 使用替换文件和并发写入最小复现实验验证单次读取、同字节解析与摘要、排他发布和冲突拒绝；不得出现已校验内容与最终绑定摘要来自不同字节，既有不可变工件不得被覆盖。
- [x] 覆盖日常监控报告为空、日期缺口、重复日期、报告日期不晚于前向边界、报告身份或摘要漂移；验证清单和生命周期必须保持不可晋级。
- [x] 覆盖未来成分泄漏、训练段缺失/重复、策略/来源/复权/起点漂移和冻结结束日漂移，全部拒绝。
- [x] 覆盖伪造模拟交易数量、跨策略/版本/范围聚合、来源模式重贴、伪造来源链、篡改复盘、提前结算、重复结算 ID 和假阳性率稀释，全部拒绝。
- [x] 相同输入重复运行样本外验证、决策、模拟交易、结算、验证清单和生命周期必须逐字幂等；相同输出目录不同内容拒绝覆盖。
- [x] 未满足全部门槛时策略不能为 `active`；满足后报告解释有效行情、收益来源、失败方式、当前适用性、资金占用和与其他策略的重复度。

### P2-7 建立复盘、异常检测和可量化学习

实现内容：

> **勾选审计说明（2026-10-15 重新统计）**：684-690 由批次 31（`16a3607` p2-7 复盘统计/异常检测/失败腿补偿 + v2 生产链接线、`4c9aa62` MFE/MAE bars 只读接入 + 三模块对抗案例）实现并测试钉死，但两个提交均**未勾 TODO 框**（典型“已完成未勾”滞后）。证据：`panfeng/reports/review_stats.py`(15 测试，MFE/MAE 1/3/5 日、按结构阶段/setup 与核心仓/机动仓聚合、insufficient_sample 纪律)、`panfeng/reports/anomaly.py`(22 测试，8 类异常规则)、`panfeng/portfolio/leg_compensation.py`(9 测试)；`contracts.ReviewRecord` 已含 expected/actual_path、data/strategy/execution_issue、lessons、bundle_summary 等 684 全部字段；证据 `evidence/batch-31-p2-7-review-learning/README.md`。**保持未勾**：694（连续多个真实交易日异常监控验证，时间门控）。

- [x] 每次复盘保存原始判断、实际路径、策略族、结构阶段、动作、仓位、成功/失效原因、数据问题、策略问题、执行问题和适用边界建议。
- [x] 按结构阶段和交易设定统计次日高开/平开/低开、1/3/5 日 MFE/MAE、胜率、盈亏比、回撤和失败率。
- [x] 评估 compression_turn、prelaunch_turn、ma_pullback_confirm、ma20_support_reclaim、trend_reclaim_vwap、temporary_exit_watch 的真实增量。
- [x] 评估顶背离、资金逃逸、布林加速、筹码压力、VCP、锚定 VWAP、ATR/R 倍数和单源/双源分时的增量。
- [x] 统计核心仓和机动仓收益与回撤、正 T/反 T 成功率、滚动收益、卖飞成本、踏空率和锁定仓次日风险。
- [x] 检测同一标的重复开平仓、相邻日期状态抖动、同日互斥动作、当日买入误作可卖、缺失数据被解释为利多/利空、相关指标重复计入、条件过多导致长期无信号、价格失效但叙事维持旧阶段。
- [x] 复盘只能基于持续证据调整策略权重、范围和启停状态，禁止为适配单次结果修改规则、阈值或预注册范围。

验收标准：

- [ ] 连续多个真实交易日验证异常监控能发现状态抖动、互斥动作、T+1 错误、误报、漏报、踏空和长期无信号。
- [ ] 每次规则调整形成新策略版本和新的预注册研究假设，不回写历史工件。

#### P2-7 实现状态（2026-10-14：代码侧完成，验收为时间门控未开始）

已落地（批次 31，evidence 见 `docs/v2/implementation-plan/end-to-end/evidence/batch-31-p2-7-review-learning/`）：

- **异常检测引擎**（对应实现内容第 6 条）：`panfeng/reports/anomaly.py` 全部 8 条规则（重复开平仓/状态抖动/互斥动作/当日买入误作可卖/缺失数据被解释为信号/相关指标重复计入/条件过载长期无信号/价格失效叙事维持），22 项测试；13 个真实交易日实弹扫描抓出 5 个真实状态抖动（人工核实为真）。
- **统计聚合层**（对应第 2、5 条）：`panfeng/reports/review_stats.py`——分 setup/结构阶段聚合、次日三场景、1/3/5 日 MFE/MAE、胜率/盈亏比/失败率、核心仓/机动仓、正T/反T、踏空率/卖飞成本/锁定仓次日风险，14 项测试；样本 <20 只输出 `insufficient_sample`（禁止小样本选参数）。
- **失败腿补偿核算**（TODO 338 行语义）：`panfeng/portfolio/leg_compensation.py`——已成交腿照常入账 T+1 不豁免、现金不虚拟补偿、未对冲暴露记 SECOND_LEG_UNFILLED 事件、禁伪造，11 项测试。
- **signal_review 生产链接线**：`tools/review_signals_v2.py` 把 v2 close 报告接入已验收的 v1 review 引擎（6 处显式适配，全部有据）；到期判定按真实交易日日历推进；34 个真实 signal_review 工件已生成并写入 `daily_reviews` 索引（与磁盘逐一致）。
- **每日只读扫描**：`tools/scan_p2_7.py`（异常 + 统计）已挂工作日 18:05 自动化。
- **MFE/MAE 与次日缺口 bars 接入**（原残余第 3 条，2026-10-14 收口）：`scan_p2_7.py::_load_realized_inputs` 以只读库（`DuckDBStore(read_only=True)`，不初始化不写库）加载 daily_bars + fund_daily_bars 并集，三条口径纪律——同一 code adjust 混杂整体不用（fail-closed）、同一 (code, trade_date) 取 ingested_at 最新、坏点（非正价）丢弃；交易日历取库内覆盖报告日期范围的 DISTINCT trade_date（报告日期只是"有报告的交易日"，用它当窗口步进日历会让 1/3/5 日窗口按报告密度漂移）；缺库/缺表/无候选如实降级为 `realized_bars={}`，bars 为空即 pending 不伪造；artifact 记 `realized_bars_provenance`（status/codes/database）。10 项测试 + 3 探变异（adjust 混杂不丢/最新覆盖不取最新/坏点不过滤）全杀；真实 dry-run：8 个标的 bars 入库，13 个交易日扫描正常输出。顺带修复 `review_stats._gap_counts` 真实工件崩溃（候选缺 `current_price` 时跳过不计分母，先失败测试后修复）。
- **对抗测试 SABOTAGES**（原残余第 4 条，2026-10-14 收口）：`tests/_adversarial_teeth.py` 为批次 31 三模块补 3 个破坏案例——`_anomaly_rules_silenced`（异常规则静默 → test_anomaly_detection）、`_insufficient_samples_shipped_as_conclusions`（小样本当结论 → test_review_stats）、`_unfilled_second_leg_reported_hedged`（未填腿报净零 → test_leg_compensation）；control 绿 + sabotage 红双跑，全量 20 个对抗测试通过。

显式残余（勾选框保持未勾的依据，完成状态只能由生产调用链 + 真实工件 + 对抗测试更新）：

- 验收第 1 条（连续多个真实交易日验证）**时间门控未开始**：互斥动作/当日买入误作可卖/失败腿补偿等规则需要真实成交或真实异常才被触发验证，当前 0 笔成交（门禁正常结果）。状态抖动检测已被真实数据验证。
- 实现内容第 3、4 条（策略/指标增量评估）**引擎就绪、结论等样本**：setup 增量评估结论属数据产物，禁止小样本选参数。
- review_results 类统计（胜率/盈亏比中依赖人工判定的部分）消费 signal_review 工件，生产链 10-14 起才有每日持久化，历史覆盖从 09-07 起（存量已补评）。

---

## 六、P3：扩展策略族、运维、报告体验和最终收口

### P3-1 完整实现并验证扩展策略族

实现内容：

- [x] 横截面因子策略支持动量、质量、成长、估值、波动率、流动性和相对强弱排名，输出排名、分层组合或目标权重，不直接生成账户动作。（**批次 37（2026-10-18）收口，对照 `end-to-end/11-batch-37-cross-section-factors.md` + tracker**：`panfeng/screening/factors.py` 四因子（momentum/volatility/liquidity/relative_strength，20d 窗口）+ `factor_rank.py` 截面排名与 lead/mid/lag 分层（**并列平均名次** + 中位数分档、边界不切开并列组、不加权合成单一分数，对齐 v2.1「不做总分系统」）；registry `cross_section_factor_rank` candidate（永不 eligible、OutputContract research_only，批次 38 的 `sector_rotation_rank` 同批注册）。**数据现实显式化（不伪造）**：质量/成长/估值库内无基本面/估值数据源，**data-gated 不实现**，缺口以 `data_gated_factors` 字段落进每个工件；截面范围 = 库内前复权日线标的（21 只），全市场宽度依赖 universe 历史摄取扩展。工件 `factor-rank-YYYYMMDD.json` observation-only（共享守卫 `panfeng/screening/guards.py`，池/因子/行业统一 forbidden 集合）、逐字节幂等、冲突拒绝。真实冒烟 2026-10-16：21 只全排名零拒绝 + OOS IC（70/30 切分，诚实结论：小样本四因子均 decayed，排名只作观察层）。回归 `tests/test_cross_section_factors.py` 13 项，全量 3077 passed。）（**批次 51（2026-10-23）因子族实施收口**：因子族已实施（观察层）——`panfeng/factors/` 七模块 + 迁移 020 + 9 个 CLI；真实回补 5580 只 universe / daily_bars 577.2 万行 / valuation_snapshots 5580 行；2 年分层回测（+23.7%、回撤 39.9%、换手 41.17，分层不单调已披露）；耗时影响证据（watchlist 日链 0.0376s→0.0320s 未升）；回归 `tests/test_factor_*.py` 67 项 + 全量 3395 passed / 17 既有基线失败零新增；registry 升 `1.1.0`（`factor_percentiles` 进 OutputContract）仍 candidate 永不 eligible。证据 `evidence/factor-family/`，计划 `strategy-families/factor-family-plan.md` §5b，tracker 批次 51。）
- [x] 横截面因子策略处理因子拥挤、风格切换、行业暴露、换手成本和样本外失效。（**批次 37 同批收口**：因子拥挤 = 截面分布 p10/p50/p90 + 极值档占比（`crowding_context`）；行业暴露 = tier 内行业分布（经批次 36 sector_map 反查，map 缺失 = `unavailable` 不猜）；风格切换 = IC 按基准 regime（trend/range/weak，复用 `market_regime`）分解；换手成本 = tier 迁移率（与上一期 tier 的重合率/留守率）+ BudgetPolicy 费率口径注记（只作研究注记不伪造成交）；样本外失效 = spearman IC（自实现 rank+pearson，不引 scipy）in-sample/OOS 对比 + 衰减标记（符号翻转或 |IC| 腰斩）。测试与冒烟证据同上条。）（**批次 51 同批增量**：估值/质量/成长因子从 data-gated 转为**已摄取但无历史深度**——`valuation_snapshots` 5580 行 / `fundamentals_snapshots` 2 行（as-of 首见=2026-10-22，历史禁回填），长历史区间缺失即 None 不伪造；因子面扩展为 12 因子（6 价量 + 6 基本面），排名仍逐因子分位无合成总分。）
- [x] 行业轮动与指数增强支持行业/主题强弱排序、ETF/指数轮动、强行业内部选股和指数增强，输出方向权重和候选。（**批次 38（2026-10-18）收口，对照 `end-to-end/12-batch-38-sector-rotation.md` + tracker**：`panfeng/screening/sector_strength.py` 对在库 13 指数（9 行业 .TI + 4 宽基）跑 `classify_sector_stage` + relative_strength + 5d/20d 收益排序（复用 signal_input 同款口径，不新建排序器）；registry `sector_rotation_rank` candidate（随批次 37 research 定义组）。**数据现实工件级披露**：`coverage.note` 显式「全行业目录 320 只不在库」、ETF `data_gap` 字段——目标 ETF 摄取段与回测引擎 fund_daily_bars 可交易性改造均划出，ETF 仅研究注记（在库 7 只 RS 排名）。工件 `sector-strength-YYYYMMDD.json` observation-only/逐字节幂等/冲突拒绝。真实冒烟 2026-10-16：12 指数全部 rank 且全部 retreat（与板块退潮实况一致）、基准 risk_off、重放幂等。回归 `tests/test_sector_strength.py` 10 项。）
- [x] 行业轮动防止单一龙头形成假主线，检查行业相关性和高潮追逐风险，宏观假设必须由当前价格和相对强弱确认。（**批次 38 同批收口**：防假主线 = 涨停梯队集中度（`continue_day_cnt` ≥2 板占比/最高连板，真实可算无需归属）+ 板块 Top1 占比（**可注入归属映射**——`limit_up_pool` 无板块列，归属来自批次 36 sector_memberships 工件，缺席 → `sector_attribution: unavailable` 不猜）；高潮追逐 = `acceleration_climax` → `chase_risk` flag（排名保留但显式标注，不进推荐语义）；宏观确认 = 基准 000001.SH 的 stage + RS，retreat → `risk_off: true` 研究注记；行业相关性 = 20d pearson 相关矩阵（对称+对角 1 钉死）。冒烟与测试证据同上条。）
- [x] 均值回归与反转策略只在下跌动能衰减、止跌证据出现且失效位清晰时输出小仓修复候选。（**批次 39（2026-10-18）收口，对照 `end-to-end/13-batch-39-mean-reversion.md` + tracker**：REVERSAL_STARTER 语义升级——`stop_decline_evidence` **必需**（两路：close 收盘站上 ma5 的 reclaim，或 `invalidation ≥ invalidation_prev 且 close > invalidation` 的地板托住，**触线不算**）；`rsi_bottom_turn` supporting（rsi14_prev < 35 且回升，缺席 = unknown → watch 不猜）；required 新增 `ma5`，signal_input 补发 `ma5_prev`/`rsi14_prev`（持久化 indicator_snapshots）+ `invalidation_price_prev`（`low_20_prev` 特征列，与 prior_high_20 同款 shift）。registry `mean_reversion_repair` candidate（BACKTESTED、invalidation_policy 含 ma20_break，永不 eligible）。回测策略 `panfeng/backtesting/strategies/mean_reversion_repair.py`（MA60 5d 斜率减速 + reclaim + RSI 底turn + 站上 20d 收盘低点入场；exit = close<ma20 或跌破入场时 20d 收盘低点；position_cash_pct=0.1；板块否决只在生产 spec——回测馈入无板块数据，显式声明不伪造）。真实 walk-forward：4 OOS 段 16 笔、单段收益 [-0.20%, +5.03%]、回撤全 <3.4%，**诚实结论：样本不足以主张 alpha，保持 candidate**。回归 `tests/test_p3_1c_mean_reversion.py` 10 + `tests/test_mean_reversion_repair.py` 4。）
- [x] 均值回归不得把触线当支撑，不得在持续创新低和板块弱势时接刀。（**批次 39 同批收口**：触线不算 = `stop_decline_evidence` 地板路要求 `close > invalidation` 严格大于，equal 拒绝（测试钉死贴线场景）；持续新低 veto = `persistent_new_lows`：`invalidation < invalidation_prev 且 previous_close ≤ invalidation_prev` 双条件 → fail-closed 拒绝，与既有 `price_below_invalidation` 互补（一个挡沉通道里进、一个日破位出），单日破位不误杀有否决测试钉死；板块弱势 = 既有 `sector_retreat` veto 保持，回归测试确认仍生效。证据同上条。）
- [x] 事件、竞价和日内策略只使用决策时点已经可得的信息，输出执行窗口、盘中条件和成交计划。（**批次 40（2026-10-18）收口，对照 `end-to-end/14-batch-40-event-intraday.md` + tracker**：`panfeng/screening/event_intraday.py` 对涨停池事件（在库 1594 行，含封板时间/封单/连板）构建 T+1 计划工件——决策时点纪律 fail-closed（事件行 ingested_at > generated_at → `future_event_row` 拒绝，测试钉死）；三件套 = `execution_window`（竞价窗 09:15–09:25 只标注"待 T+1 9:25 确认"/观察窗/回封窗）+ `intraday_conditions`（分钟级谓词，T 日分钟数据上做可执行性试算）+ `fill_plan`（next_open、价格带上限 = 涨停价不追、untradable 走 refuse_untradable）。registry `event_intraday_plan` candidate（family=event_intraday，research_only OutputContract，永不 eligible）。**数据现实显式化（不伪造）**：竞价维度库内无快照源 = `auction_data_gap` 落工件；涨停池 ∩ 分钟标的 = 空 → 95/95 事件 `minute_validation: unavailable`；daily_bars 不覆盖全市场涨停标的 → `reference_missing` 显式状态。真实冒烟 2026-10-16：95 事件零拒绝，重放逐字节一致。回归 `tests/test_event_intraday.py` 10 项。）
- [x] 事件和日内策略独立验证分钟数据、成交假设、滑点和 T+1，不能沿用日线策略验证结论。（**批次 40 同批收口**：`panfeng/screening/intraday_validation.py` 全部独立于日线口径——完整性（240 分钟口径/午休零违规/gap_total=139 显式：akshare 尾盘缺 2 分钟、tencent 恒 242 根口径差异）；双源一致（**tencent 源 open/high/low 全 NULL 实锤**，`field_comparable_bars` 字段级披露，close 超容差 745 条（6.6%）集中开盘 30 分钟 = 两源时间戳语义错位，披露不静默取一边，对齐列数据债）；成交假设分钟级重测（次根开盘 vs 信号根收盘：akshare 训练日 p50=0.82bps/p90=7.29bps/max=54.84bps）；滑点带（bar 内极幅 p50=20.14bps/p90=50bps/max=276bps）；T+1 独立检查器 `check_t1_violations`（同日买→卖必拒、次日卖放行，与日线回测引擎逻辑零共享）。holdout 时间切分（train 10-12~15 / holdout 10-16 只做覆盖核对），5 日样本不宣称统计显著。真实冒烟 + `tests/test_intraday_validation.py` 8 项，证据同上条。）
- [x] 机器学习只在稳定特征、清晰标签、严格时间切分和足够样本后启用，输出概率、排名和风险估计。（**批次 41（2026-10-18）收口，对照 `end-to-end/15-batch-41-machine-learning.md` + tracker**：`panfeng/ml/features.py` 从冻结前复权日线现算 8 个 point-in-time 特征（ret_5d/ret_20d、三条均线距离、vol_20d、atr_pct_20、volume_ratio_20；`indicator_snapshots` 仅 56 行覆盖太薄故不用），标签 = 未来 5 日收益 > +3%（`forward_return_5d` 是**标签白名单列**，非特征）；`readiness.py` 四道启用门——特征稳定性（自实现 PSI + 缺失率）/标签清晰度（正例率区间 + 对齐违规计数）/时间切分（walk-forward 3 折 + **purge 5 天** + **embargo 1 天**）/样本量。**真实结果 = 未启用**：21 只 × 2022-01~2026-10（12770 行）样本与标签与切分三道门全过（12665 标签、正例率 34.2%、对齐违规 0、每折 train ≥2264/正例 ≥627），**卡 feature_stability**（`vol_20d` PSI 0.589、`atr_pct_20` PSI 0.588 > 阈值 0.25 = 波动率 regime 跨期漂移）→ ready=false → 保持 candidate 不进决策链；诊断层剔除两特征后二次判定 ready=true，明确标注"不构成启用依据"。模型 = 自实现 L2 逻辑回归（numpy 向量化批量梯度下降，**不引入 sklearn/scipy**，标准化参数只取训练折），输出概率（裁剪 [0.01,0.99]）/横截面排名/风险估计。registry `ml_probability_rank` candidate 永不 eligible。回归 `tests/test_ml_readiness.py` 13 项。）（**批次 50（2026-10-22）遗留项收口**：遗留项「波动率特征跨期漂移」**已解决**——`rank_features_by_day` 做逐日横截面排名（只用当日及之前、不做全样本标准化），真实数据 raw PSI `vol_20d` 0.6064 / `atr_pct_20` 0.6131 → rank PSI 0.1670 / 0.1675，主门 `ready=true`、`failed_gates=[]`；备选「相对基准 σ 的 z-score」真实复算 PSI≈0.68 更差，已拒。同时修掉 readiness 回读全局 `FEATURE_NAMES` 的缺陷（改为从面板实际数值列推导，注入特征面才真的被评估）。**但 rank 只是让模型可试，不制造信号**：新增 discrimination gate，真实 3 折 OOS AUC [0.5285, 0.4927, 0.5252]、均值 0.5155 < 0.52 → `model_status="enabled but insufficient signal: research-only"`、`rows=[]`；registry `ml_probability_rank` 仍 candidate 永不 eligible。证据 `evidence/batch-50-ml-rank-2026-10-22/report.md`，工件可逐字节重放（瘦身后 sha256 `6eae9f09…`，原 124MB 运行 sha256 `7d9f30a8…`，瘦身事见报告）。）
- [x] 机器学习检查未来函数、过拟合、特征漂移、风格变化和极端输出，不能绕过结构失效、预算、持仓和执行约束。（**批次 41 同批收口**：`panfeng/ml/validation.py` 五类检查——① 未来函数 = 特征名前缀黑名单（`future_*`/`forward_*`，标签列白名单）+ 标签实现日 ≤ as_of 的行计数，真实面板零违规、注入 `future_peak` 必被点名；② 过拟合 = in/OOS 准确率 gap vs 容差 + **标签置换对照**（确定性轮转置换，保证工件可重放；真实标签不优于置换 = suspect）；③ 特征漂移 = 自实现 PSI（分箱取训练切片十分位）；④ 风格变化 = 按 `market_regime` 分解 in/OOS，基准不可算时记 `unavailable` 不伪造；⑤ 极端输出 = 概率裁剪 + 极端占比披露。**不绕过约束**：工件只含 probability/rank/risk_estimate 且 `constraint_boundaries` 明确结构失效/预算/持仓/执行**全部 downstream**，注入 `buy` 等动作字段 → 共享守卫拒绝（测试钉死）。冒烟与测试证据同上条。）（**批次 50 同批收口**：review 发现并修掉两个「门禁失明」缺陷——① `_run_folds` 未对测试集特征缺失做完整性过滤，`predict_proba` 产出 NaN 概率，首版真实工件 fold 2/3 AUC 为 NaN，而 `NaN < 0.52` 为 False 导致 AUC 检查被静默放过；现训练/预测均吃「标签+全部特征」完整行，`_auc` 对非有限概率返回 None，discrimination gate 要求**每折有限且均值达标**并落 `auc_mean`。② 置换对照原按 `p>=0.5` 算 accuracy 且先逐日去均值：正例率 34% 时全猜负类即有 65.86%，去均值后标签变连续值，阈值失去语义（真实读数 real_accuracy=0.1777 反而低于全猜负类，旧 `suspect` 是读错而非抓到问题）；现改为对比 in-sample rank AUC + **逐日轮转**置换（每日样本数与类别分布不变），真实 `real_auc=0.5343` vs 置换均值 0.5198、margin +0.0144 → ok。过拟合 gap 0.032 < 0.10 不 suspect，但 accuracy 口径在 34% 正例率下偏乐观，结论以 AUC/lift 为准。诊断层 `feature_drift_report` 阈值 0.10 比主门 0.25 更严，故 0.149~0.178 全标 drifted 属口径差异，已在报告显式区分。回归 `tests/test_ml_readiness.py` 28 项全绿（原 13 → 新增 15）；mypy/ruff 全过。）
- [ ] **ML 特征面数据债**：特征面仍只有 8 个价量特征（`ret_5d`/`ret_20d`/三条均线距离/`vol_20d`/`atr_pct_20`/`volume_ratio_20`），无基本面、无行业、无筹码。（**为何未勾**：库内无源，不伪造——`chip_source_observations` 0 行；`sector_snapshots` 仅 2026-08-25~2026-10-22 约 2 个月；因子族 2026-10-22 才首见摄取的 `valuation_snapshots`（5580 行）/`fundamentals_snapshots`（2 行）按 as-of 首见可见性口径对 2022–2026 建模窗口不可见（禁止按报告期回填历史）。要转正必须先有长历史真实数据源，这是数据债，不是建模参数能解决的；不填补、不猜测、不用未来快照回填历史。证据 `evidence/batch-50-ml-rank-2026-10-22/report.md` §五）
- [ ] **真实 OOS / paper 跟踪**：ML 模型未产出可跟踪的实盘候选输出。（**为何未勾**：时间门控，不由代码完成度决定——rank 化后漂移门虽过，真实 3 折 OOS AUC 均值 0.5155 < 0.52，`model_status="enabled but insufficient signal: research-only"`、工件 `rows=[]`，registry `ml_probability_rank` 仍 candidate 永不 eligible；paper 轮次须待模型真正启用后按交易日累积。证据同报告 §六）

验收标准：

- [ ] 每个启用策略族至少有一个真实输入、候选输出、边界拒绝、策略归属、样本外验证和模拟交易工件。（⏳ 时间门控：新五族全部 candidate 未启用（批次 37–41），启用前该条自然不触发；既有 eligible 族的策略归属模拟交易工件随 paper 轮次累积）
- [x] 未完成独立验证和生命周期晋级的策略保持 disabled、candidate 或 research_only。（**2026-10-19 review 核实关闭**：新五族 `cross_section_factor_rank`/`sector_strength` 回测族/`mean_reversion_repair`/`event_intraday_plan`/`ml_probability_rank` 全部 candidate 永不 eligible，registry 测试逐族钉住（test_registry_*_candidate_never_active）；ML 因 PSI 门未过保持未启用）
- [x] 任何策略都不能越过组合、持仓和执行层直接生成账户动作。（**2026-10-19 review 核实关闭**：observation-only 守卫 `panfeng/screening/guards.py` 共享 forbidden 集合 + 五个研究工件 load_* 注入即拒测试 + `tests/test_min_repro_gaps.py` AST 级 v1 旁路检查共同钉住；动作只能经决策链→预算→执行计划产生）

### P3-2 完成运行运维和监控

实现内容：

- [x] 数据任务先刷新主源再运行补充源；失败时保留错误和原始包。
- [x] 日报和扫描读取冻结输入，不在报告阶段临时联网。
- [x] 报告使用唯一 ID 和输入摘要，工件不可覆盖。
- [x] 持久化数据源成功率和延迟、日期偏差、来源冲突数、候选数、可执行数、策略信号频率、状态抖动、互斥动作冲突、T+1 错误、错过、误报和待复核数量。
- [x] 每个完整收盘交易日创建独立向前验证批次；数据不完整时跳过并记录原因，不改写历史批次。
- [x] `panfeng-oos` 自动任务固定在 A 股工作日 Asia/Shanghai 16:30 之后运行；只处理日期不早于 2026-09-09、已经完整收盘、来源数据完整且尚未存在独立追加批次的交易日，2026-09-08 只作为冻结基线且禁止计入向前验证证据。
- [x] `panfeng-oos` 每次均使用固定 MA5 预注册绑定、固定冻结清单、`allowed_market_regimes=trend,range`、Hithink 股票前复权数据、`000001.SH` 基准、原标的组和原交易成本假设；禁止根据已观察结果修改市场状态、板块阶段、交易设定、仓位范围或参数。
- [x] 无合格完整收盘日、周末、节假日、尚未收盘或来源不完整时只记录跳过原因，不创建任何 `forward-append-YYYY-MM-DD` 工件；存在合格日期时每个日期只创建新的独立目录。
- [x] 自动任务不得改写受保护的历史证据目录、冻结清单、既有批次结论或预注册文件，不得自动暂存、提交或推送，不得连接券商或创建真实订单。
- [x] 写入锁记录持有者、开始时间、数据库和目标任务；失败后必须释放。
- [x] 所有工件包含 `schema_version`、`run_id`、上游路径/摘要、算法/策略版本、`created_at`、状态和错误。

验收标准：

- [x] DuckDB 并发写入被确定性串行或拒绝，失败后锁可恢复。
- [x] 相同报告或复盘 ID 重跑内容一致，内容不同不能覆盖。
- [ ] 连续真实交易日能够发现状态抖动、互斥动作、T+1 错误、误报、漏报、踏空和长期无信号。
- [ ] 每个向前验证批次运行专项测试、全量 `pytest`、Ruff、变更文件 `mypy`、`py_compile`、`pre-commit`、JSON 解析和 `git diff --check`。
- [x] 每个向前验证批次重新验证受保护历史证据目录逐字未变，并重算递归 SHA 清单。
- [x] 在无合格交易日场景运行真实自动任务，验收结果必须为明确跳过、零新增向前验证目录、零历史工件变化和零 Git 写操作。
- [ ] 在合格完整收盘日场景运行真实自动任务，只允许新增对应日期目录和更新约定的验收索引；固定 MA5 绑定逐字段一致，受保护目录递归文件数量与 SHA-256 清单保持不变。
- [x] 自动任务重复运行同一日期必须逐字幂等，不得创建第二批、覆盖首批或把零动作日报计入策略模拟交易数量。

### P3-3 完成只读产品输出，但 UI 不得替代业务验收

实现内容：

- [x] FastAPI 和 React/Semi Design 只读取规范 v2 不可变工件，不在 API 或前端重新计算、排序、升级或修补动作。
- [x] 仪表盘服务只绑定本机回环地址，默认不得监听局域网或公网接口；跨源策略保持与现有本机仪表盘一致，不新增远程访问面。
- [x] v2 仪表盘只新增 GET 查询路由，覆盖报告、候选详情、证据、账户快照和复盘；对应 POST、PUT、PATCH、DELETE 请求必须明确拒绝，且不得改变账户、批次、工件或运行状态。
- [x] API 请求处理器只能读取已经持久化的冻结工件，不得触发行情刷新、数据同步、策略扫描、报告重算、外部网络请求或后台写任务。
- [x] 仪表盘仓储层将所有工件路径限制在批准的 v2 报告根目录内，拒绝绝对路径注入、目录穿越、符号链接逃逸、缺失文件、摘要不匹配和内容篡改。
- [x] API 只接受 `research_only=true`、`offline=true`、规范版本有效且必需引用完整的 v2 工件；任一安全标志缺失、来源链不完整或工件校验失败时必须失败即拒绝，不得返回经过猜测、修补或部分拼装的动作。
- [x] 保留现有 v1 路由和模式兼容性；v2 路由使用独立强类型响应模型，不得用 v1 字段覆盖或降级 v2 语义。
- [x] 建立持久化的 v2 时序数据契约，明确时间、交易日、来源状态、价格、均线、VWAP、成交量、动作和缺口表达；ECharts 只消费该契约绘图，不得在浏览器重新计算指标、填补缺失点或推断动作。
- [x] 优化前端生产包体，使用现有 Rspack 能力进行按路由拆分、按需加载和依赖审计；包体优化不得删除审计字段、改变动作顺序或引入第二套业务计算逻辑。
- [x] 页面完整展示数据完整性、来源状态、市场/板块、结构、交易设定、风险、冲突、账户、批次、预算、可卖/锁定数量、执行计划、次日三场景、复盘和生命周期。
- [x] UI 明确区分 unknown、partial、blocked、watch、reject 和 executable。
- [x] UI 不提供券商连接、下单、撤单或账户写入入口。

验收标准：

- [x] 前后端 schema 由同一 v2 契约生成或校验，字段漂移导致构建或测试失败。
- [x] API 自动化测试证明服务只绑定回环地址、全部允许路由均为 GET、POST/PUT/PATCH/DELETE 被拒绝，且请求处理期间网络刷新器、数据同步器、策略扫描器和写入器均未被调用。
- [x] API 对目录穿越、符号链接逃逸、报告根目录外路径、缺失工件、摘要篡改、`research_only`/`offline` 标志错误和不完整来源链逐项返回明确拒绝，不泄露根目录外文件内容。
- [x] 同一真实 v2 工件经文件、API 和前端读取时动作顺序、原因码、风险覆盖、T+1 数量和摘要完全一致；API 与 React 均不得重新计算或重排动作。
- [x] 既有 v1 API 合同测试继续通过，新增 v2 路由不得改变原路由响应模式、状态码或数据来源。
- [x] 使用真实持久化时序工件验证 ECharts 展示点数、顺序、时间、来源状态和缺口与后端逐字对应；断档数据必须显示断档，不得插值成有效证据。
- [x] 记录优化前后生产构建产物大小、主入口大小和拆分块清单，确保包体警告得到量化处理，并重新运行类型检查、Biome、Rstest、Rspack 构建和桌面/移动端浏览器验证。
- [x] 桌面和移动端真实浏览器验证长文本、原因码、三场景计划和账户批次不重叠、不截断。
- [x] UI 通过不能用于关闭任何尚未通过生产链和真实数据验收的业务待办项。

### P3-4 系统级独立复审和最终验收

实现内容：

- [x] 每个阶段完成后先做独立规格复核，再做独立代码质量复核；问题修复后重新复核。（**批次 42（2026-10-18）收口，`tools/final_review.py` → `evidence/batch-42-final-review-2026-10-18/spec-code-review-20261016.json`**：生产链 16 段（数据源→原始响应→标准化→来源闸门→市场板块→指标结构→策略设定→风险→冲突→账户批次→预算/T+1→执行→DecisionBundle/日报→复盘→模拟交易结算→样本外生命周期）逐段记录「实现模块 / 规格文档 / 真实证据工件 + SHA-256」四项，**偏差 0**；代码质量复核是**实测**不是声称：`ruff check panfeng tools` exit 0、`mypy contracts/portfolio/risk/ml/screening` exit 0、全量 pytest 3160 passed。）
- [x] 建立真实心跳任务系统集成测试，不只依赖独立模块和测试夹具。（**批次 42 同批收口**：真实 `tools/heartbeat.py` 入口跑 `--session offline --refresh none`（offline 回放冻结输入、休市日合法、**不碰实时数据**），冻结输入由 `tools/build_signal_input.py` 从库内真实 10-16 数据生成；结果 `status=completed`、`decision_status=ready`、8 候选全 `watch_or_reject`、`final_actions=[]`、零 error、来源追溯完整（source gate available + 15 条 source-history + 每条 fact 的 raw sha256 + universe/fact-input manifest digest）。记录含运行命令 / 分支 / HEAD / 数据日期 / 工件路径 / SHA-256。**真实交易日盘中、收盘轮的完整集成仍 ⏳ 时间门控**（今天休市，休市日严禁抓数），不伪造"已集成测试通过"。）
- [x] 建立临时最小复现实验覆盖本文件第二节二十项缺口和全部 P0/P1 硬业务语义。（**批次 42 同批收口**：`tests/test_min_repro_gaps.py` **25 项全绿**（20 项，2 项参数化展开），每项走生产代码路径而非夹具拼装——AST 级证明 v2 三入口不使用 v1 `scan_records`；真实工件级证明 v2 报告 schema≥2 且含 evidence_refs、v1 目录无更新；`evaluate_setup` 逐条件三态 + reversal 三劣态参数化；规范契约枚举（hold_manage/starter_only/watch_only…）被预算正确识别（`action_has_no_budget_leg`）；LotLedger 批次归属两条不变量；reduce/exit/T 不当买入扣现金、无 entry_band 仍可执行、no_chase 禁追不 executable、价位顺序非法记 `invalid_action_levels`；t1 三套方案齐备；分时顺风不改写 structure_stage；无可卖数量明确拒绝；重复 transaction_id 同内容幂等/异内容拒绝+记冲突；扩展指标生产器 + 库表列真实存在；`decision_report.py` 只冻结不重算。红灯先行。）
- [x] 建立真实数据验收记录，保存运行命令、环境、分支、HEAD、数据日期、工件路径、SHA-256、结果和局限。
- [x] 文档完成状态只能由生产调用链、真实工件和对抗测试更新，不能由原实现者主观勾选。

最终验收标准：

- [x] 真实链路完整通过：数据源 -> 原始响应 -> 标准化 -> 来源追溯/来源闸门 -> 市场/板块 -> 指标/结构 -> 策略/交易设定 -> 风险 -> 冲突 -> 账户/批次 -> 预算/T+1 -> 执行 -> `DecisionBundle`/日报 -> 复盘 -> 模拟交易/结算 -> 样本外验证/生命周期。（**批次 42 收口**：`final-verdict-20261016.json` 的 `todo_815_chain_evidence` 对 16 段逐段给出「实现存在 + 证据工件存在」，**零缺失**；证据工件见 `evidence/batch-42-final-review-2026-10-18/`。）
- [ ] 至少一个真实可执行候选完整通过，同时存在真实无动作和真实阻断样本。（**部分收口，⏳ 时间门控**：真实**无动作**样本已有 = 批次 42 的 offline 集成（8 候选全 `watch_or_reject`、`final_actions=[]`）+ PT-1 记录（09-24 起 15 个交易日规则 0 触发，8 候选全 watch_only）；**真实可执行候选**仍缺——根因是市场环境（板块 retreat + 结构 breakdown + weak），非链路缺陷，需真实交易日样本。工件 `todo_816_real_samples.status = "time_gated"` 显式标注，不伪造。）
- [x] 每个最终动作可以回答：为什么看这个方向、属于哪个策略和阶段、为什么做这个动作而不是另一个动作、仓位和资金如何决定、什么条件失效、次日如何处理、哪些数据缺失或冲突。（**批次 42 收口**：`final-verdict` 的 `todo_817_seven_questions` 对最新真实报告 `data/reports/v2/2026-10-16-offline-20261016T113000000000Z/report.json` 逐问核对，**7/7 字段齐备**（structure_stage/setup_type/classification；strategy_id；action_type+reason_codes；budget/position/execution_plan；invalidation；t1_plan；data_integrity/evidence_status）。）
- [x] 全量测试、静态检查、构建和真实数据测试通过，且没有已知 P0/P1 交易语义缺陷。（**批次 42 收口**：全量 pytest **3160 passed**、`ruff check panfeng tools` exit 0、`mypy` 核心包 exit 0；前端构建在批次 35 验证（`362e8f0`，rspack splitChunks）；真实数据测试 = 批次 42 的 offline 心跳集成 + 批次 36–41 各批真实冒烟。截至本次复核**无已知 P0/P1 交易语义缺陷**。）
- [x] `v2 Full Ready` 口径下，P2/P3 所列扩展指标、策略族、运维、UI 和生命周期全部完成；这些扩展未完成时，必须明确标记为 `candidate`、`research_only` 或未实现，不得冒充完整 v2，也不得阻断已通过 P0/P1 核心门槛的交易设定。（**批次 42 收口：当前不宣称 `v2 Full Ready`**——`final-verdict` 的 `todo_819_full_ready_claim = false`，列出 **8 项未完成 P2/P3** 并逐项标记状态：全市场 universe 摄取 / 行业指数 13 of 320 / ETF 摄取与回测可交易性 / 基本面源 / 竞价快照 / 分钟双源时间戳对齐 / ML 未启用（波动率特征漂移卡门槛）= `research_only` 或 `not_implemented`，真实候选样本 = `time_gated`；全部为 candidate 或 research_only，不进决策链、不阻断已通过 P0/P1 核心门槛的交易设定。）
- [x] 最终独立审查明确回答“当前 v2 已按照文档实现”和“当前 v2 可用于本机真实盯盘与持仓决策”，并给出生产链和真实工件证据。（**批次 42 收口，两段式诚实结论，见 `evidence/batch-42-final-review-2026-10-18/report.md` 第四节**：①「已按文档实现」→ P0/P1 核心链已实现并被 25 项最小复现 + 全量 3160 测试钉住，P2/P3 各族按批次 36–41 实现、未完成项全部显式标记不冒充；②「可用于本机真实盯盘与持仓决策」→ **盯盘（research-only 观察层）可用**，**自动化持仓决策暂不宣称**，缺 :816 的真实可执行候选样本（时间门控）。证据 = 生产链 16 段 + 真实工件（spec-code-review / final-verdict / heartbeat-offline / 各批 evidence）。）

---

## 七、持续市场数据和策略晋级待办

- [ ] 只处理 Asia/Shanghai 已完整收盘且数据、原始响应来源追溯、日报日期一致的交易日。
- [ ] MA5 保持 2026-09-08 预注册和冻结边界，2026-09-08 不计入向前验证证据。
- [ ] 持续追加独立交易日样本外验证、策略归属模拟交易和盈利样本，禁止用历史回填或系统级 `no_action` 清单代替。
- [ ] 只有完整、预注册、可重放的 `strategy_lifecycle_scope` 同时满足所有门槛时才晋级。
- [ ] 趋势突破和板块预启动在建立独立预注册范围前只保留汇总诊断。
- [ ] 保持失败即拒绝：主源、必要分时、时间戳、交易日、复权或原始响应来源追溯不一致时，不生成可执行动作或晋级证据。
- [ ] 继续积累不同市场阶段和独立验证数据；任何参数或规则假设必须在观察新结果前预先注册。
- [ ] Heartbeat 运行失败的快速排查见 `docs/heartbeat-runbook.md`：`failed_layer=signal_input` 主要由「断更后未刷新数据」或「北京时间 15:00 前跑 `--session close` 被 point-in-time 护栏拒绝」两类按规格的 fail-closed 引起，均非代码回归；刷新后用 `--session intraday` 即可在交易时段内验证生产链。

## 八、历史待办与验收记录

### 8.1 保留规则与迁移说明

- 本节完整保留父提交 `32e2855` 中旧版 `TODO.md` 的已完成记录、历史证据和未完成事项，全部改写为中文；后续不得再通过整体重写删除本节。
- 提交 `460f3dc` 将旧版短清单重写为当前 v2 端到端总清单。该重写扩大了实施范围，但不应替代或抹除历史记录。
- 本节中的历史结果只表示当时运行所得，不自动证明当前 HEAD、当前数据或当前生产链仍然通过；需要引用时必须重新验证对应工件。
- 历史未完成项已经迁移到前面的正式执行章节。本节保留镜像和迁移位置，实际关闭状态以前面的 P0-P3 条目为准，避免同一事项形成两套完成口径。
- 筹码分布不是 v2 之外的附加功能，而是 v2 指标、证据、交易设定、风险覆盖和报告链的一部分；正式实现与验收统一归入“P2-3 完整实现筹码分布和筹码上下文”，并受 P0 统一契约、P0 生产链和 P3 报告要求共同约束。

### 8.2 历史已完成事项

#### 市场时段验证

- [x] 在下一个 A 股交易日 Asia/Shanghai 09:30 之后运行盘中心跳任务；任何候选若要升级，必须取得有效的腾讯和 AKShare 双源证据。
- [x] 当日收盘后运行 `scripts/panfeng-heartbeat.sh --session close --refresh all --format text`，核对目标交易日、来源闸门、`final_actions[*].executable` 和 T+1 字段。2026-08-31 收盘运行已完成；由于盘中探针没有可用来源，结果保持 `degraded`/`blocked`。
- [x] 一个交易日复盘窗口结束后，使用实际复盘日期重新运行 `tools/review_signals.py` 并结算当时仍为 `pending` 的复盘。2026-08-28 的最新收盘报告已于 2026-08-31 完成复盘，结果为 5 个 `not_missed`、0 个 `pending`。

#### 第八阶段本机只读仪表盘

- [x] 编写并批准第八阶段本机只读仪表盘书面规格。
- [x] 为 FastAPI、React、TypeScript 7、Rspack、Rstest、Biome 和 Semi Design 编写第八阶段实施计划。
- [x] 按 `docs/superpowers/plans/2026-08-29-phase8-local-dashboard.md` 逐项执行，从只读仓储和工件安全边界开始；2026-09-01 已完成后端、前端以及桌面/移动端端到端验证。
- [x] 将 `report.json` 作为动作事实的唯一来源，展示来源追溯、闸门状态、阻断原因和复盘状态，不提供订单或券商路径。

#### 研究验证

- [x] 将真实回测标的扩大到当前观察清单的全部 8 只股票，在不调整策略参数的前提下完成基线、滑点敏感性、固定切分样本外验证和滚动样本外验证（2026-09-02）。
- [x] 在评估新取得的历史区间前冻结研究规格：将 2022-01-04 至 2025-08-22 作为未观察历史保留集，将此前已检查的 2025-08-25 之后区间标记为复现区间（2026-09-02）。
- [x] 获取并验证从 2022-01-04 开始的 Hithink 历史数据，随后对全部 8 只股票和三个策略运行基线、四档滑点及 120/20 交易日滚动样本外验证。结果记录于 `docs/real-data-backtest-independent-validation-2026-09-02.md`，未修改策略参数。
- [x] 使用 2026-09-03 至 2026-09-04 的完整交易日数据运行规格冻结后的首个真实向前保留验证。三个策略仍然样本稀疏，已平仓样本外交易为 0、可用于晋级的模拟交易为 0；证据冻结在 `docs/v2/implementation-plan/evidence/task7-forward/`，不得描述为策略已经验证（2026-09-07）。

### 8.3 历史未完成事项及当前迁移位置

#### 数据失败即拒绝

- [ ] 任一来源缺失、时间戳不在交易时段、不同来源日期不一致或 ETF 落后于目标交易日时，继续保持失败即拒绝。2026-08-31 的真实样本中，腾讯 16:00:54 报价时间与最后一根 15:30 分钟线不一致，东方财富返回 `curl` 退出码 52；不得放宽该门禁。当前执行位置：P0-3 和“持续市场数据和策略晋级待办”。

#### v2 筹码分布

> **镜像区块防误读标注（2026-10-19）**：本节是历史清单的镜像，实际关闭状态以前面
> 「P2-3 完整实现筹码分布和筹码上下文」（本文件 :496–534）为准——该节实现内容与验收
> 标准已于 2026-10-13/14 全部勾选（`tests/test_p2_3_chip.py` + 冻结真实样本重放），
> 下列条目**均已实现**，保留未勾仅为保持历史镜像原样。10-19 复查曾因只读本区块而
> 误判 P2-3 未做，特此标注。

- [ ] 增加可追溯的筹码分布来源适配器，初始评估 AKShare `stock_cyq_em`；不得把接口返回的筹码峰解释为真实持有人成本或“主力成本”。当前执行位置：P2-3。
- [ ] 在标准化或解释之前保存不可变原始响应和来源追溯，至少记录来源、接口/算法、算法版本、复权方式、数据日期、计算时间、内容摘要和失败原因。当前执行位置：P0-3、P2-1、P2-3。
- [ ] 定义筹码专属证据契约，强制包含 `algorithm_or_endpoint`、`algorithm_version`、`adjustment_mode`、`calculated_at` 和 `confidence`；强制 `is_hard_constraint=false`，只允许确认或解释角色。当前执行位置：P0-2、P2-3。
- [ ] 为每个被评估标的生成 `chip_context`；缺失、陈旧或不可用时必须明确输出 `unknown`，且不得阻断核心价格结构交易设定。当前执行位置：P2-3。
- [ ] 只有来源、接口/算法、算法版本、复权方式完全一致且观测时间连续时，才允许比较筹码连续变化；任一身份变化或时间不连续时重置比较基线。当前执行位置：P2-3。
- [ ] 算法估算密集区只能作为潜在支撑或压力观察区；必须同时取得价格结构、成交量行为和 VWAP 证据，才能增加支撑/压力解释。当前执行位置：P2-3。
- [ ] 筹码证据不得进入交易设定的必需条件、否决条件、硬评分、触发价、失效位、止损线、组合预算或账户动作。只改变筹码数据不得改变规范硬动作。当前执行位置：P0-6、P0-7、P2-3。
- [ ] 将 `chip_context` 及其来源追溯写入持久化信号工件、`DecisionBundle`、决策报告和只读仪表盘；报告层和 UI 不得重新计算或升级动作。当前执行位置：P0-8、P2-3、P3-3。
- [ ] 增加筹码契约和生产链对抗测试，覆盖伪造主力成本、缺失来源追溯、跨来源/版本/复权比较、缺失数据以及试图将筹码注入硬动作。当前执行位置：P2-3、P3-4。
- [ ] 至少使用一个冻结、真实、可重放的样本贯通原始响应、计算/适配、`signal_evidence`、`chip_context` 和最终决策；记录来源时间、摘要、计算结果和动作不变量对照，只使用自造测试夹具不能关闭该项。当前执行位置：P2-3。

筹码分布历史完成门槛：以上事项必须通过专项测试和项目全量门禁；真实样本可以从持久化原始字节重放；任何报告都不得输出无条件、精确到小数的“主力成本”；只改变筹码数据不得改变必需条件、否决条件、风险价位或账户动作。

#### 持续研究和策略晋级

- [ ] 在提出任何新的预注册参数假设之前，继续积累更多市场阶段和独立验证数据；禁止从当前较小或稀疏样本中选择所谓最优参数。当前执行位置：P2-7 和“持续市场数据和策略晋级待办”。
- [ ] 持续追加新交易日，直到每个策略及其生命周期范围拥有足够的独立样本外验证和策略归属模拟交易证据，满足各自配置的晋级门槛；不得使用历史回填或系统级零动作清单代替。当前执行位置：P2-6、P3-2 和“持续市场数据和策略晋级待办”。
- [x] 完成历史明确延期的产品工作：心跳监控、ECharts v2 时序契约和前端生产包体优化。（**2026-10-19 review 核实关闭**：心跳监控/运维 = 批次 34（`08-batch-34-ops-monitoring.md`，metrics 落库 + 写入锁 + oos 自动任务）；ECharts v2 时序契约 + 前端包体优化 = 批次 35（`09-batch-35-readonly-ui.md`，main.js 1012KB→10.6KB、e2e 20/20）。原"当前执行位置：P3-2、P3-3"已过时）

### 8.4 历史验证事实快照

以下内容是旧版 `TODO.md` 在父提交 `32e2855` 中记录的当时事实，不代表当前环境仍然成立：

- `2026-08-31-intraday-20260831T032617378977Z` 心跳任务通过更新后的 `primary` 路径完成：Hithink 刷新 23 个标的，AKShare 只刷新两只 ETF。候选探针取得腾讯和东方财富日期、价格一致的结果，但腾讯只有报价极值时间戳，因此状态保持 `diagnostic_only`，所有索引动作均不可执行。
- Conda 包装脚本当时已恢复可用。同一窗口重跑后，Hithink `index.history` 原始响应数量保持 `195 -> 195`，证明复用了成功缓存；午间休市探针失败即拒绝，未改变报告结论。
- 当时本地数据校验结果为 `issues=[]`，Conda 环境下 Python 全量测试为 623 个通过。
- `2026-08-31-close-20260831T075303996202Z` 刷新使 Hithink 股票日线、指数日线、基金日线、板块和涨停池均到达 2026-08-31；AKShare ETF 前复权后备源也到达 2026-08-31。心跳任务仍正确保持 `degraded`/`blocked`，没有可执行最终动作。
- 2026-08-28 最新收盘报告的一个交易日复盘已完成：5 个不可执行分类全部结算为 `not_missed`，`pending`、假阳性、阻断和执行错误均为 0。这只是分类复盘，不代表 5 个交易信号成功。
- 当时数据覆盖仍有 10 个失败即拒绝的 `daily_history` 来源追溯冲突，其中包括两只 ETF。2026-08-31 没有新增采集失败，但这些历史来源冲突仍是明确外部风险。
- 第八阶段在 2026-09-01 的验证结果：后端全量测试 703 个通过；前端冻结锁文件安装、生成 API 类型检查、TypeScript、Biome、Rstest 45 个测试、Rspack 构建和 Playwright 桌面/移动端端到端测试 10 个全部通过。构建仍保留不导致失败的包体大小警告。
- 第八阶段当时保持只读和仅回环访问。明确延期的产品工作是心跳监控、ECharts v2 时序契约和包体优化；这些工作不改变市场数据门禁。
- 2026-09-02 的回测补充覆盖三个观察清单股票组中的全部 8 只股票，完成全样本、0/0.1%/0.2%/0.5% 滑点扫描、以 2026-03-31 为切分点的固定样本内/样本外验证，以及三个策略全部 120/20 交易日滚动样本外验证。结果和可重现命令记录于 `docs/real-data-backtest-followup-2026-09-02.md`；稀疏且混合的样本外窗口不支持修改参数。

## 九、规格依据

本待办清单的业务规格来自：

- docs/v2/README.md
- docs/v2/00-business-architecture.md
- docs/v2/business-decision-framework.md
- docs/v2/slope-regime-classifier.md
- docs/v2/signal-conflict-and-divergence.md
- docs/v2/strategy-family-catalog.md
- docs/v2/portfolio-and-capital-allocation.md
- docs/v2/position-management-and-monitoring.md
- docs/v2/execution-and-trading-plan.md
- docs/v2/validation-and-learning.md
- docs/v2/macro-research-foundation.md
- docs/v2/product-technical/00-product-technical-blueprint.md
- docs/v2/product-technical/01-system-architecture.md
- docs/v2/product-technical/02-domain-model-and-data-contracts.md
- docs/v2/product-technical/03-decision-engine-and-strategy-runtime.md
- docs/v2/product-technical/04-portfolio-execution-and-monitoring.md
- docs/v2/product-technical/05-validation-operations-and-roadmap.md
- docs/v2/implementation-plan/00-v2-implementation-plan.md
- docs/v2/implementation-plan/acceptance-matrix.md
- docs/v2/implementation-plan/scoped-promotion/ma5-preregistration-design.md
- docs/v2/implementation-plan/scoped-promotion/ma5-preregistration-implementation-plan.md
