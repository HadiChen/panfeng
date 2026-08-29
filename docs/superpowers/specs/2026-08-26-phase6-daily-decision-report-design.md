# 第 6 阶段：每日决策报告与信号复盘设计

## 目标

第 6 阶段把已经落库的行情、来源状态、固定跟踪池、Phase 3 市场/板块状态和 Phase 4 信号结果组装为可离线生成、可审计、可历史重放的每日决策工件。每次运行同时生成机器可读 JSON 与人工可读 Markdown，并为后续交易日的错过信号、误报、待观察和歧义结果提供确定性的复盘入口。

系统仍是 A 股 T+1 研究与人工决策支持工具，不连接券商、不提交订单、不保证收益。

## 方案选择

采用“不可变文件工件为事实源，DuckDB 只保存结构化行情和轻量索引”的方案。

- 完整 snapshot、signal、probe、daily report 和 review 对象保留为 JSON/Markdown 文件，避免把嵌套的 source gate 和盘中证据压平成不可重放的关系字段。
- DuckDB 继续保存行情及 latest source status，并新增窄索引表，便于按日期、标的、分类和复盘结论查询工件。
- 每份日报在生成时固化当时看到的 source observations。后续 `source_status` 更新不能改变旧报告的证据。
- 报告服务只组合已经计算出的信号分类，不能重新解释或提升 Phase 4 的分类。

不采用以下方案：

- 只拼接临时 JSON：缺少运行身份、历史重放和复盘索引。
- 全量 DB-first 报告模型：迁移面过大，且容易丢失嵌套证据和原始工件边界。
- 在 `daily_report.py` 内抓行情或运行盘中探针：违反无网络生成要求，并把刷新、扫描、确认和报告职责混在一起。

## 范围与非目标

### 本阶段交付

- `panfeng/reports/snapshot.py`：只读组装不可变报告输入快照。
- `panfeng/reports/daily.py`：生成稳定的日报 DTO 和最终动作。
- `panfeng/reports/review.py`：基于历史报告和后续已落库数据生成复盘 DTO。
- `panfeng/reports/render.py`：从同一 DTO 渲染 Markdown。
- `tools/daily_report.py`：离线日报 CLI。
- `tools/review_signals.py`：离线复盘 CLI。
- 为现有 `tools/signal_scan.py` 和 `tools/a_share_intraday_probe.py` 增加向后兼容的工件版本元数据，不改变扫描、排序或探针判定逻辑。
- DuckDB 轻量索引表和显式写入 API。
- `data/reports/daily/` 下按运行保存的 JSON/Markdown 工件。
- 单元、合同、CLI、fail-closed、真实 DuckDB smoke 和静态检查。

### 明确不做

- 不新增网络抓取、定时任务、heartbeat 包装器或 Web UI。
- 不新增券商、下单、自动仓位管理或自动止损路径。
- 不修改 Phase 4 的阈值、排序和最多 5 个候选/2 个可执行候选限制。
- 不将复盘用于参数搜索、自动调参或收益承诺。
- 不用日线 OHLC 猜测无法确定的盘中先后顺序。
- 不声称发现固定跟踪池和已持久化信号输入之外的全市场漏检。

## 模块边界

### `panfeng/reports/snapshot.py`

职责：

- 从 DuckDB 读取指定交易日及其历史预热窗口。
- 从 `configs/watchlist.yaml` 解析固定跟踪池和板块指数。
- 使用现有 Phase 3 指标和状态 API 生成市场及板块诊断快照。
- 读取可选的本地 signal JSON 和 probe JSON；校验 schema、交易日、路径和摘要。
- 从 `SourceGate` 生成带时区、可 JSON 序列化的 observations。
- 输出不可变、JSON-safe 的 `ReportSnapshot`；不写文件、不访问网络、不调用 Phase 4 扫描规则。

市场状态使用 `000001.SH` 的日线和现有 `build_features()` / `market_regime()`。板块轮动独立计算配置中的 `sector_indices`，用同日期上证指数作相对强弱基准，再调用 `sector_stage()`。这些状态仅用于报告章节；candidate 自身的 `market_regime` 和 `sector_stage` 仍以已落盘 signal artifact 为准。

若缺少 signal artifact，snapshot 仍然有效，但必须记录 `signal_artifact_missing`，机会池为空，动作层只能输出非执行的 `no_action`。若显式传入 signal/probe 文件但文件损坏、schema 不兼容或交易日不匹配，CLI 视为输入错误并非零退出，不生成看似成功的报告。

现有 Phase 4 工件采用明确的 legacy 兼容规则：

- 当前不含 `schema_version` 的 signal scan 根对象只有在严格匹配既有 `candidate_count/actionable_count/blocked_count/candidates` 结构及 candidate 合同时，识别为 `schema_version=0`。snapshot 保留原始内容和摘要，并在输入描述符记录 `compatibility=legacy_unversioned`。
- 当前不含 `schema_version` 的 intraday probe 只有在严格匹配既有 `ok/thscode/trade_date/validation/sources/signal_ready` 结构时，识别为 `schema_version=0`。由于它缺少稳定工件版本和生成时间，只能作为诊断快照，不能单独满足 required source timestamp gate，也不能消除复盘中的 OHLC 路径歧义。
- Phase 6 为两个现有生产器新增 additive 的 `schema_version=1`、`artifact_type`；probe v1 另外包含带 offset 的 `generated_at`。版本 1 才能作为完整审计证据。未知显式版本或不匹配 legacy 结构的工件必须拒绝，不能猜测版本。
- 输入描述符中的 `schema_version` 是检测后的版本；legacy v0 不会被改写成 v1，也不会改变原始 SHA-256。

### `panfeng/reports/daily.py`

职责：

- 从 `ReportSnapshot` 生成稳定的 daily report DTO。
- 生成数据完整性、市场状态、板块轮动、机会池、固定跟踪列表、最终动作和最近复盘章节。
- 直接嵌入 Phase 4 `scan_records()` 的候选合同，不重排、不升格 classification。
- 将缺失、过期、单源、冲突和错误交易日转化为结构化 blocked reason codes。

### `panfeng/reports/review.py`

职责：

- 读取一份历史 daily report 以及报告日期之后的真实交易日数据。
- 使用显式正整数 `evaluation_horizon_trading_days`，按真实交易日而非自然日构造评价窗口。
- 只复盘该历史工件中已经评估和保存的候选。
- 输出 `confirmed`、`missed`、`not_missed`、`false_positive`、`pending`、`ambiguous` 或 `review_blocked`。
- 将产生信号的 `signal_reason_codes` 与事后评价的 `review_reason_codes` 分离。

### `panfeng/reports/render.py`

- Markdown 只消费 daily/review DTO，不查询数据库、不重新计算分类。
- 所有表格单元格和行内文本复用 Phase 5 同等级别的 Markdown/HTML 转义。
- JSON 与 Markdown 必须展示相同的日期、状态、候选数、动作数、blocked sections、评价窗口和复盘计数。

### CLI

`tools/daily_report.py` 和 `tools/review_signals.py` 只负责参数解析、调用纯服务、原子写文件、更新轻索引和返回稳定退出码。CLI 不包含业务规则。

## 工件布局与运行身份

每次日报运行使用独立目录：

```text
data/reports/daily/<trade-date>/<report-id>/
  snapshot.json
  report.json
  report.md
  reviews/
    <review-id>.json
    <review-id>.md
```

`report_id` 由交易日、session 和带 UTC 的运行时间组成，例如 `2026-08-26-close-20260826T071000123456Z`。`session` 枚举为 `preopen`、`intraday`、`close`，默认 `close`。测试通过注入 clock 固定 ID 和生成时间。

`snapshot.json` 固化 signal/probe 内容或明确的缺失状态，并为每个外部本地文件记录相对路径、SHA-256 和 schema version。日报不依赖后续仍可访问原输入路径才能重放。

文件使用同目录临时文件写入并通过 `Path.replace()` 原子替换。snapshot、JSON 和 Markdown 全部成功后才更新 DuckDB 索引。若索引写入失败，CLI 非零退出但保留已经完整落盘的事实工件；使用相同 `--report-id` 重跑可幂等补写索引。默认禁止覆盖已存在且摘要不同的 report ID。

## DuckDB 轻量索引

新增表：

### `report_runs`

- `report_id VARCHAR PRIMARY KEY`
- `trade_date DATE NOT NULL`
- `session VARCHAR NOT NULL`
- `generated_at TIMESTAMP NOT NULL`，写入前统一转换为 UTC naive，读取时恢复 UTC offset。
- `decision_status VARCHAR NOT NULL`
- `schema_version INTEGER NOT NULL`
- `input_digest VARCHAR NOT NULL`
- `snapshot_path VARCHAR NOT NULL`
- `json_path VARCHAR NOT NULL`
- `markdown_path VARCHAR NOT NULL`

### `signals`

- `(report_id, code) PRIMARY KEY`
- `trade_date DATE NOT NULL`
- `classification VARCHAR NOT NULL`
- `action_strength VARCHAR NOT NULL`
- `signal_stage VARCHAR NOT NULL`
- `executable BOOLEAN NOT NULL`
- `artifact_path VARCHAR NOT NULL`

### `daily_reviews`

- `review_id VARCHAR PRIMARY KEY`
- `report_id VARCHAR NOT NULL`
- `review_date DATE NOT NULL`
- `evaluation_horizon_trading_days INTEGER NOT NULL`
- `confirmed_count INTEGER NOT NULL`
- `missed_count INTEGER NOT NULL`
- `false_positive_count INTEGER NOT NULL`
- `pending_count INTEGER NOT NULL`
- `ambiguous_count INTEGER NOT NULL`
- `blocked_count INTEGER NOT NULL`
- `json_path VARCHAR NOT NULL`
- `markdown_path VARCHAR NOT NULL`

完整 candidate、source observations 和 review evidence 不拆入关系表。索引写入在单个 DuckDB 事务内幂等完成。新表进入 `ALL_TABLES` 供诊断计数，但不进入通用行情 `DATA_TABLES`，避免被 `write_dataframe()` 当作行情表写入。

## Daily Report JSON 合同

根对象：

```json
{
  "schema_version": 1,
  "report_type": "daily_decision_report",
  "research_only": true,
  "report_id": "2026-08-26-close-20260826T071000123456Z",
  "trade_date": "2026-08-26",
  "session": "close",
  "generated_at": "2026-08-26T07:10:00.123456+00:00",
  "offline": true,
  "decision_status": "ready",
  "inputs": {},
  "data_integrity": {},
  "market_state": {},
  "sector_rotation": {},
  "opportunity_pool": {},
  "fixed_watchlist": [],
  "final_actions": [],
  "review": {},
  "warnings": []
}
```

### `inputs`

- `database`、`watchlist_path`、`signal_artifact`、`probe_artifacts`。
- 每个文件引用包含 `path`、`sha256`、`schema_version` 和 `status`。
- 路径保存为相对项目根路径；项目根之外的输入必须复制进 snapshot，报告不得泄露任意绝对路径。

### `data_integrity`

- `status`: `ready|partial|blocked`。
- `blocked_sections`: 排序后的章节名。
- `reason_codes`: 去重并保持确定性顺序。
- `source_gates`: 本次运行固化的 gate 和 observations。
- `failed_ingestions`: 与目标交易日/固定池有关的失败摘要。

`checked_at` 和 `last_success_at` 必须带显式 offset。DuckDB `source_status` 在写入时已经标准化为 UTC naive，报告读取器必须按该存储合同恢复 `+00:00`；不得对任意外部无时区输入做相同猜测。`data_date` 单独保留，不能由 `checked_at` 推导。

### `market_state`

- `symbol` 固定为 `000001.SH`。
- `state`: `trend|range|weak|unavailable`。
- `verified`: 布尔值。
- `data_date`、`source`、`checked_at`、`last_success_at`。
- `indicators`: 至少包含 `close`、`ma20`、`ma60`。
- `reason_codes`。

缺少指标时状态为 `unavailable`。指标可计算但 source/date gate 不合格时保留诊断值但 `verified=false`，不得作为可执行动作证据。

### `sector_rotation`

- `leading`: `pre_launch` 或 `right_side_confirmed` 的板块事实行。
- `retreating`: `retreat` 的板块事实行。
- `overheated`: `acceleration_climax` 的板块事实行。
- `unavailable`: 缺数据或 gate 不合格的板块事实行。

每行包含 `code`、`name`、`stage`、`verified`、`data_date`、`source`、关键指标和 `reason_codes`。候选标的与板块的归属只使用显式配置/已落盘 signal 字段；报告层不根据名称猜测映射。

### `opportunity_pool`

直接保留 Phase 4 字段：

- `candidate_count`
- `actionable_count`
- `blocked_count`
- `candidates`

candidate 保留 `code`、`name`、`signal_stage`、`action_strength`、`classification`、风险位、T+1 plan、市场/板块状态、指标、source status 和 `reason_codes`。日报可以增加引用字段，但不能删除或改变原分类字段。

### `fixed_watchlist`

覆盖配置中的股票和 ETF 跟踪组，不只列出有信号的标的。每行包含：

- `code`、`name`、`asset_type`、`groups`
- `data_date`、`source`、`close`
- `signal_classification` 或 `not_evaluated`
- `watch_status`: `action|confirm|watch|remove|unavailable`
- `reason_codes`

指数和板块指数进入市场/板块章节，不重复进入普通固定跟踪列表。

`watch_status` 只映射已落盘 Phase 4 结论，不在报告层重新判断：

| `signal_classification` | 诊断数据是否可用 | `watch_status` | 说明 |
| --- | --- | --- | --- |
| `today_actionable` | 是 | `action` | 保留原候选结论；是否可执行仍由 `final_actions.executable` 的完整 gate 决定 |
| `tomorrow_confirm` | 是 | `confirm` | 仅等待后续确认，不表达当日可买 |
| `watch_only` | 是 | `watch` | 继续观察 |
| `reject` | 任意 | `remove` | 从当次机会选择中移除；不自动修改 `watchlist.yaml` |
| `not_evaluated` | 是 | `watch` | 固定池中存在，但 signal artifact 没有该标的；追加 `signal_not_evaluated` |
| `not_evaluated` | 否 | `unavailable` | 缺少合格诊断数据；追加对应 source/date reason code |

“诊断数据可用”仅表示能展示带来源和日期的事实，不等于 source gate 允许执行。若已落盘 candidate 存在，必须优先使用其 classification 映射；报告层不得因新的诊断值改变该 classification。

### `final_actions`

列表长度始终为 1 到 3：

- 首先按照 Phase 4 已输出的 candidate 顺序选择 `today_actionable`，最多 2 条。
- 剩余位置可以保留原顺序选择 `tomorrow_confirm` 或 `watch_only`。
- `reject` 不进入最终候选动作；其删除/回避结论保留在机会池和固定跟踪列表。
- 全部候选被阻断、拒绝或缺失时，输出且只输出一条 `action_type=no_action`。

每条动作包含 `rank`、`action_type`、`code`（`no_action` 时为 null）、`classification`、`executable`、`summary`、`reason_codes` 和 `evidence_refs`。只有原 classification 为 `today_actionable` 且本次固化 gate 仍通过时，`executable=true`，并可以原样引用 Phase 4 已产生的 `entry_band` 与 T+1 plan。其他动作不得包含可买入式字段或被措辞为已确认。

### `review`

嵌入最近一份适用的历史复盘摘要。没有复盘工件时必须输出：

```json
{
  "status": "not_available",
  "review_id": null,
  "reason_codes": ["review_artifact_missing"],
  "missed_signals": [],
  "false_positives": []
}
```

不得用空数组加成功状态暗示已经完成复盘。

## 决策状态与 fail-closed 不变量

### `ready`

- 报告成功生成。
- signal artifact 合法且与交易日一致。
- 没有数据或证据缺口阻止候选被忠实解释；影响 executable final actions 的日线和盘中 source/date gates 全部合格。
- `ready` 不要求存在 `today_actionable`。健康数据下只有 `watch_only`、`tomorrow_confirm`、`reject` 或没有合格机会时，仍为 `ready`，并输出一条 reason 为 `no_eligible_action` 的 `no_action`。

### `partial`

- 报告成功生成，但某些不影响现有 final actions 的市场/板块/固定池章节存在缺口。
- 或部分候选因自身 source/date 证据缺口被阻断，但至少一个 executable final action 仍有完整证据链。
- 所有缺口均进入 `blocked_sections` 和 reason codes。

### `blocked`

- 报告成功生成，但数据或证据缺口阻止了可信决策，而不是仅仅“今天没有交易机会”。
- 缺 signal artifact、无法评价候选的日线证据不可用，或所有原本可能执行的候选都因盘中单源/冲突、错误 `data_date`、required observation 时间戳无效而降级，均导致 blocked。
- blocked 报告仍完整输出 JSON/Markdown，并以一条 `no_action` 满足最终动作章节。

状态按 `blocked -> partial -> ready` 的顺序决定：先检查全局/全部可执行证据链阻断，再检查局部缺口，最后才是 ready。Phase 4 的正常策略分类本身不构成数据阻断；`reject`、`watch_only` 和因 `actionable_cap` 产生的 `tomorrow_confirm` 都不能单独把状态改成 blocked。

硬性不变量：

- `trade_date == daily.data_date == required intraday.data_date`。
- 日线 gate 必须有可用 `hithink`；盘中 gate 必须同时有唯一的 `tencent` 和 `eastmoney`。
- `missing|stale|single_source|conflict|unavailable` 不得产生 `executable=true`。
- 伪造 `allowed=true` 不能绕过 observation 校验。
- 非可执行分类的 `entry_band` 必须为 null，T+1 plan 只能表达等待/不适用。
- 报告层不能将 `watch_only`、`tomorrow_confirm` 或 `reject` 升格为 `today_actionable`。
- `generated_at` 不能替代行情 `data_date` 或 source success 时间。

## Review JSON 合同

根对象：

```json
{
  "schema_version": 1,
  "report_type": "signal_review",
  "research_only": true,
  "review_id": "...",
  "report_id": "...",
  "signal_trade_date": "2026-08-26",
  "review_date": "2026-09-02",
  "evaluation_horizon_trading_days": 5,
  "generated_at": "2026-09-02T08:00:00+00:00",
  "source_status": {},
  "reviewed_signals": [],
  "missed_signals": [],
  "false_positives": [],
  "summary": {}
}
```

`evaluation_horizon_trading_days` 是必填正整数；CLI 不提供隐式默认。调用方必须明确选择窗口，例如 5 个交易日。窗口使用 `000001.SH` 的真实交易日期，并要求目标股票在相同日期有合格日线。窗口未结束或数据不完整时，相关结果为 `pending` 或 `review_blocked`，不得提前判定。

### Review row 合同

`reviewed_signals` 是唯一的完整复盘记录集合。每条记录固定包含：

- `code`、`name`、`signal_classification`、`was_final_action`。
- `review_result`: `confirmed|missed|not_missed|false_positive|pending|ambiguous|review_blocked`。
- `counterfactual_only`: 布尔值；非执行分类的事后上涨只能标记为 counterfactual。
- `evaluation_window`: `start_date`、`target_end_date`、`observed_through_date`、`complete`。日期未知时为 null，不得用自然日补齐。
- `outcome_date`、`outcome_close`: 首次形成确定结论的交易日和收盘价；没有确定结论时均为 null。
- `pressure`、`invalidation`: 原样来自历史 report artifact，不从后续数据重算。
- `signal_reason_codes`、`review_reason_codes`，两者均为去重且确定性排序的数组。
- `evidence_refs`: 指向历史 report/snapshot JSON pointer 或实际行情主键的稳定字符串数组；不得引用临时内存对象或绝对路径。
- `note`: 可选的人类说明，不参与分类和统计。

`missed_signals` 和 `false_positives` 不复制完整记录，分别是从 `reviewed_signals` 按原顺序过滤出的 `code` 数组。`summary` 固定包含 `total_count`、`confirmed_count`、`missed_count`、`not_missed_count`、`false_positive_count`、`pending_count`、`ambiguous_count`、`blocked_count` 和 `execution_error_count`。所有计数都从 `reviewed_signals` 派生；`execution_error_count` 只统计 `counterfactual_only=false` 的 `missed|false_positive`，因此 counterfactual 条目不会被算作执行错误。

日报根对象中的 `review` 只嵌入最近一份适用 review artifact 的 `review_id`、`review_date`、`evaluation_horizon_trading_days`、`summary`、`missed_signals` 和 `false_positives`。完整 review row 仍以不可变 review JSON 为事实源。

### 评价范围

- `today_actionable` 且进入 final actions 的候选可评价 `confirmed|false_positive|pending|ambiguous|review_blocked`。
- 当时已在 opportunity pool、但未进入 final actions 的候选可评价 `missed|not_missed|pending|ambiguous|review_blocked`。
- `tomorrow_confirm`、`watch_only` 和因 source gate 阻断的候选即使后来上涨，也必须保留 `review_non_actionable_by_design`，不能伪装成“当时应该买入”。
- 未出现在当时 snapshot/signal input 中的标的不属于本阶段 missed 范围。

### 日线评价规则

- 评价从 signal trade date 之后第一个真实交易日开始。
- 对可执行候选，使用后续每日收盘与已固化的 `pressure` / `invalidation` 比较：先出现 `close >= pressure` 为 `confirmed`；先出现 `close <= invalidation` 为 `false_positive`。
- 完整窗口内两者都未出现时为 `false_positive`，原因码为 `review_no_follow_through`。
- 缺少 pressure/invalidation、后续数据或 provenance 时为 `review_blocked`。
- 若需要使用 high/low 或入场带判断，而同一日同时覆盖互斥路径且没有持久化分钟级 probe，必须返回 `ambiguous`，原因码为 `review_ohlc_path_ambiguous`。
- 不使用 signal 当日 OHLC 评价自身。

### Missed 规则

- 只评价当时已持久化但未进入 final actions 的候选。
- 在完整窗口内，若后续收盘先达到其诊断 `pressure`，且之前未收盘跌破 `invalidation`，记录为 `missed`。
- `review_reason_codes` 同时记录当时未选入原因，例如 `review_ranked_below_final_actions`、`review_actionable_cap`、`review_intraday_confirmation_missing` 或 `review_source_blocked`。
- source-blocked/non-executable candidate 的 missed 条目必须标记 `counterfactual_only=true`，不计入“执行错误”统计。

### Review reason codes

固定命名空间至少包含：

- 可评价性：`review_pending_window`、`review_missing_report_artifact`、`review_missing_realized_bar`、`review_missing_probe_artifact`、`review_schema_mismatch`、`review_source_blocked`。
- 结果：`review_hit_pressure`、`review_broke_invalidation`、`review_no_follow_through`、`review_ranked_below_final_actions`、`review_actionable_cap`、`review_intraday_confirmation_missing`。
- 歧义：`review_ohlc_path_ambiguous`、`review_non_actionable_by_design`。

未知 reason code 在写入前拒绝，避免自由文本污染统计。人类说明进入独立 `note` 字段。

本阶段以 `panfeng/reports/` 为唯一实现包名；总架构文档中早期示意性的 `panfeng/reporting/` 在第 6 阶段文档同步时更正，不同时保留两个包。

## CLI 合同

### `tools/daily_report.py`

必填/默认参数：

- `--date YYYY-MM-DD` 必填。
- `--db` 默认项目配置数据库。
- `--watchlist` 默认 `configs/watchlist.yaml`。
- `--session` 默认 `close`。
- `--signal-json` 可选；缺失时生成 blocked report。
- `--probe-json` 可重复；缺失时由现有 gate 决定降级。
- `--output-root` 默认 `data/reports/daily`。
- `--report-id` 可选，用于恢复/幂等重跑。

成功生成 ready、partial 或 blocked 报告均返回 0，因为 blocked 是合法研究结果，不是工具失败。非法参数、损坏的显式输入、数据库/schema 错误、文件写入失败或索引失败返回非零，并在 stderr 给出单行错误，不打印 traceback。

### `tools/review_signals.py`

- `--report-json` 必填。
- `--evaluation-horizon-trading-days` 必填正整数。
- `--review-date` 可选，默认当前本地日期但写入时显式记录。
- `--db` 默认项目配置数据库。
- `--probe-json` 可重复。
- 输出默认写入目标 report run 的 `reviews/`。

窗口未完成时成功输出 pending review 并返回 0。损坏输入、非法窗口或 IO/schema 错误返回非零。

## `data_coverage` 依赖修复

现有 `tools/data_coverage.py` 直接序列化 DuckDB 中的 UTC-naive `checked_at` / `last_success_at`，输出缺少 offset。Phase 6 在复用 coverage 逻辑前必须：

1. 用回归测试锁定 source status 时间戳带 `+00:00`。
2. 将 gate/observation 序列化抽到共享纯函数。
3. `data_coverage` 与 report snapshot 同时复用该函数。
4. 仅对由 `DuckDBStore.write_source_status()` 明确标准化的字段恢复 UTC；外部 naive 时间仍 fail-closed。

当前 23 条 source status 全部缺少 `data_date`，因此真实数据库的 Phase 6 smoke 预期生成 `decision_status=blocked` 和一条 `no_action`，不能修改 gate 来让 smoke 变绿。

## 测试策略

### Daily Report

- 根 JSON 合同、JSON-safe/finite 校验和 schema version。
- JSON/Markdown parity 与 Markdown/HTML 转义。
- 完全断网时仅靠 DuckDB、watchlist 和本地 artifacts 生成报告。
- signal artifact 缺失时生成 blocked/no_action；显式损坏时非零退出且不写成功报告。
- `missing|stale|single_source|conflict|wrong data_date|naive timestamp` 全部 fail-closed。
- 伪造 `allowed=true`、重复 provider 和错误复权不能绕过 gate。
- `final_actions` 始终 1 到 3；最多 2 条 executable；非执行动作没有买入字段。
- market、sector、fixed watchlist 即使无候选也完整输出诊断事实。
- 同一 DTO 的 Markdown 数量、状态、日期和 reason codes 与 JSON 一致。
- 原子写、同 ID 幂等、不同摘要禁止覆盖、索引失败保留事实工件。

### Review

- horizon 必填、正整数并按真实交易日计算。
- signal 当天数据不参与后验评价。
- future window 不完整为 pending。
- pressure 先到、invalidation 先到、无跟随和 provenance 缺失。
- OHLC 路径不确定且无 probe 时为 ambiguous。
- missed 只覆盖已持久化候选；counterfactual 不计入执行错误。
- reason code 白名单、JSON/Markdown parity 和索引幂等。

### 集成与真实数据

- 临时 DuckDB 端到端：snapshot -> daily JSON/Markdown -> review JSON/Markdown -> index rows。
- monkeypatch 网络入口为异常，证明两个 CLI 不访问网络。
- 当前 `data/panfeng.duckdb` 只读 smoke：生成 schema 完整的 blocked report，不断言具体市场结论。
- 全量 `pytest`、`compileall`、`pyflakes`。
- 扫描 Phase 6 模块，确认没有网络 adapter、券商或订单提交依赖。

## 验收标准映射

| 路线图要求 | 验收证据 |
| --- | --- |
| `tools/daily_report.py` | CLI 单元测试、临时库集成、真实库 smoke |
| `tools/review_signals.py` | 明确 horizon 的复盘合同与 CLI 测试 |
| `data/reports/daily/` Markdown + JSON | 每次运行目录中同源 DTO 双输出 |
| 数据完整性 | `data_integrity`、固化 gate 和 blocked sections |
| 市场状态 | `market_state` 事实、来源、日期和验证状态 |
| 主线与退潮板块 | `sector_rotation.leading/retreating/overheated/unavailable` |
| 机会池 | 原样嵌入 Phase 4 扫描合同 |
| 固定跟踪列表 | 配置全覆盖，不依赖是否有信号 |
| 最终 1-3 条动作 | 1-3 数量不变量、最多 2 executable、全阻断时 no_action |
| 错过和误报 | 历史工件 + 显式未来交易日窗口 + reason code 白名单 |
| 无网络生成 | 断网测试和真实 DuckDB smoke |
| 准确来源和时间戳 | source/date gate、UTC offset、输入摘要和不可变 snapshot |

## 当前真实数据的预期行为

当前数据库有足够的股票和指数历史 bar 生成市场、板块及固定池诊断，但 source status 缺少 `data_date`，且没有持久化的腾讯/东方财富盘中双源状态。因此首次真实 smoke 的正确结果是：

- 报告和所有章节成功生成。
- `decision_status=blocked`。
- 可计算的状态标记为 diagnostic/unverified。
- `final_actions` 只有一条 `no_action`。
- 不输出 `today_actionable` 买入字段。
- review 在没有完整未来窗口时为 `not_available` 或 `pending`。

这属于外部数据就绪状态，不是代码失败，也不得通过伪造 `data_date` 或放宽双源 gate 修复。
