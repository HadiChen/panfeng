# 批次 42 证据：P3-4 系统级独立复审和最终验收（TODO:807–820）

- 日期：2026-10-18（周日，休市 —— 所有真实数据动作只用库内已摄取数据 / 冻结输入回放，
  **未抓任何实时行情**）
- 工件（本目录）：
  - `spec-code-review-20261016.json`（:807 规格 + 代码质量复核）
  - `final-verdict-20261016.json`（:815–820 最终验收）
  - `heartbeat-integration-record.json`（:808 系统集成记录，含命令/HEAD/工件/SHA-256）
  - `heartbeat-offline.json`（:808 心跳真实输出）

## 一、:807 独立规格复核 + 独立代码质量复核

- 生产链 **16 段**逐段复核（数据源 → … → 样本外/生命周期）：实现模块、规格文档、
  真实证据工件（含 SHA-256）三项齐全，**偏差 = 0**。
- 代码质量复核是**实测**而非"应该没问题"：
  - `ruff check panfeng tools` → exit 0
  - `mypy contracts/portfolio/risk/ml/screening` → exit 0
  - 全量 pytest → **3160 passed**

## 二、:808 真实心跳系统集成测试

系统级（真实 `tools/heartbeat.py` 入口，不是单模块夹具）：

```
python tools/heartbeat.py --date 2026-10-16 --session offline --refresh none \
  --run-id 2026-10-16-offline-20261016T113000000000Z --format json \
  --generated-at 2026-10-16T11:30:00+00:00
```

- 结果 `status=completed`、`decision_status=ready`、**8 个候选全部 `watch_or_reject`**、
  `final_actions=[]`、零 error。
- 来源追溯完整：source gate `available`，含 15 条 `source-history`、每条 fact 的
  `raw_content_hash`（sha256）、universe manifest digest、fact-input manifest digest。
- `offline` 会话回放冻结输入（`signal-input-final.json` 由 `tools/build_signal_input.py`
  从库内真实 10-16 数据生成，8 行），休市日合法、**不碰实时数据**。
- **真实交易日盘中/收盘轮的完整集成仍 ⏳ 时间门控**（今天休市，休市日严禁抓数），
  不伪造"已集成测试通过"。

## 三、:809 二十项缺口最小复现实验

`tests/test_min_repro_gaps.py`：**25 项全绿**（20 项，其中 2 项参数化展开），每项都是
生产代码路径上的最小复现，不是夹具拼装：

| 缺口 | 复现方式 |
|---|---|
| 1 v1 scan_records | AST 级：heartbeat/v2_decision/v2_pipeline 三个入口**不使用** `scan_records`（v1 模块仍在，仅 `tools/signal_scan.py` 用） |
| 2/3 v2 报告 | 真实工件：`data/reports/v2/*/report.json` 最新为 schema_version≥2、含 evidence_refs；v1 目录无更新工件 |
| 4 setup 逐条件 | `evaluate_setup` 返回 conditions/required/veto 三态 |
| 5 reversal 三劣态 | 下行均线 / 分时新低 / 板块退潮 三参数化 → 均不 passed |
| 6/7 规范契约 | ActionPlan+BudgetRequest 组合；Classification 六枚举被预算识别（hold_manage+hold → `action_has_no_budget_leg`，starter_only+open 不是） |
| 8 RiskOverlay | `apply_risk_overlay` 返回规范对象 |
| 9/10 批次归属 | LotLedger：trading 卖不动 core 仓；指定 strategy 卖只动该策略批次 |
| 11/12/13/14 | reduce/exit/T 不当买入扣现金；无 entry_band 仍可执行；no_chase 禁追区不 executable；价位顺序非法 → `invalid_action_levels` |
| 15/16/17 | t1 三套方案齐备；分时顺风不改写 structure_stage；无可卖数量 → 明确拒绝且 `proposed_quantity=0` |
| 18 | 重复 transaction_id：内容相同幂等（总量仍 100），内容不同拒绝 + 记 `conflicts` |
| 19 | `panfeng.indicators.build_features` 存在 + 库表 `indicator_snapshots` 含 macd/bollinger/chip/top_structure/divergence 列 |
| 20 | `tools/decision_report.py` 调 `build_decision_bundle` 且**不**调 `run_minimal_v2_pipeline`/`run_v2_decision` |

## 四、:815–820 最终验收（诚实结论）

- **:815 链路证据**：16 段逐段有实现 + 真实证据工件（见 §一）。
- **:816 真实样本**：`final-verdict` 记 `time_gated`。本次 offline 集成给出**真实无动作样本**
  （8 候选全 watch_or_reject、final_actions=0），但**真实可执行候选**仍需真实交易日
  （PT-1 记录：09-24 起 15 个交易日规则 0 触发，市场环境所致）。不伪造。
- **:817 七问**：对最新真实报告逐问核对，**7/7 字段齐备**（方向/策略阶段/为何此动作/
  仓位资金/失效条件/次日处理/数据缺失或冲突）。
- **:818 门禁**：全量 pytest 3160 passed、ruff exit 0、mypy exit 0；前端构建在批次 35
  验证（rspack splitChunks，`362e8f0`）。
- **:819 不得冒充 Full Ready**：工件 `todo_819_full_ready_claim = false`，并列出
  **8 项未完成 P2/P3**（全市场 universe 摄取、行业指数 13/320、ETF 摄取与回测可交易性、
  基本面源、竞价快照、分钟双源对齐、ML 未启用、真实候选样本），逐项标记
  `research_only` / `candidate` / `not_implemented` / `time_gated`。
- **:820 最终独立审查结论（两段式，诚实）**：
  1. "已按文档实现" → **P0/P1 核心链已实现并被 25 项最小复现 + 全量测试钉住**；
     P2/P3 各族按批次 36–41 实现，未完成项均显式标记，不冒充完成。
  2. "可用于本机真实盯盘与持仓决策" → **盯盘（research-only 观察层）可以**；
     **自动化持仓决策暂不能宣称**，缺 :816 的真实可执行候选样本（时间门控）。

## 五、遗留（显式划出，不冒充完成）

1. 真实交易日的完整心跳集成（preopen/intraday/close 真实轮）与真实可执行候选样本；
2. 分钟双源时间戳语义对齐（745 条 close 不一致）；
3. 波动率类特征漂移 → ML 启用门槛未过；
4. 竞价快照、ETF、基本面数据源摄取；
5. PT-5 模拟交易连续 N 个交易日验收（随真实交易日累积）。

## 六、Review pass 补充（2026-10-19，独立复查发现并已修）

1. **`final_verdict` 证据单根查找（真缺陷）**：`todo_815_chain_evidence` 只查
   `evidence/` 单根，而 `spec_code_review` 是双根（早批次 batch-1/batch-2 验收证据在
   `end-to-end/evidence/`）→ 冻结工件 `final-verdict-20261016.json` 中 5 个段被误报
   `evidence_present: false`（`risk_overlay`/`conflict_resolution`/`account_batch`/
   `budget_t1`/`execution`）。修复：抽 `_evidence_path()` 双根查找 +
   `chain_evidence_inventory()` 单一来源，两工件共用；`tests/test_final_review.py`
   3 项钉住（含对真实仓库断言 **16/16 段证据全部可见**）。原始冻结工件按不可变
   纪律保留，本节为文字更正：**16 段证据实际全部存在**，:815 结论不变。
2. `spec_code_review` 的 16 段复核与偏差 0 结论不受本缺陷影响（该路径原本就是双根）。
3. **:819 未完成清单补充（2026-10-19 review）**：原 8 项漏掉了两块真实剩余工作，
   已补进 `UNFINISHED_P2_P3`（代码侧，冻结 JSON 不改写）：① **P2-3 筹码分布全链**
   （TODO:875–884，适配器/契约/chip_context/对抗测试全部未做）；② **四处代码级残余**
   （VWAP 生产接线 TODO:552、观察区物化 TODO:426、计划三字段等来源决策 TODO:425、
   状态变化对比呈现 TODO:448）。**这两块都不是时间门控项**——v2.0 的"剩余"除时间
   门控外，还有这部分待老大拍板排期的工程。
