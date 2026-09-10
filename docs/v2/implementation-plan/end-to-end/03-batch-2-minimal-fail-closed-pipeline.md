# 批次 2：最小失败即拒绝 v2 纵向生产链实施计划

> **供执行代理使用：** 必须使用 `superpowers:test-driven-development`，先让 `tests/test_v2_minimal_pipeline.py` 的红灯逐个转绿。

**目标：** 建立可由 heartbeat 调用的唯一 v2 应用入口，先可靠处理数据阻断和健康无动作两条路径，并持久化不可变 `schema_version=2` 决策工件。

**架构：** 新入口只编排既有领域服务，不复制指标和策略逻辑。第一阶段仅承诺 `blocked -> no_action` 与 `ready -> no_action`；来源阻断后不得调用候选、风险、预算或执行阶段。heartbeat 同时保留 v1 日报兼容输出，但 v2 工件必须来自真实入口，不能包装 v1 结果冒充。

**技术栈：** Python、现有 `DecisionBundle`、不可变工件写入器、heartbeat runner、pytest 临时目录。

---

### 任务 2.1：实现最小应用状态机

**文件：**

- 新建：`panfeng/automation/v2_pipeline.py`
- 修改：`panfeng/automation/__init__.py`
- 修改：`tests/test_v2_minimal_pipeline.py`

- [x] 定义 `created -> data_checked -> features_ready -> candidates_generated -> risk_covered -> portfolio_resolved -> plan_published -> review_pending` 状态。
- [x] 输入包含 `run_id`、交易日、生成时间、冻结输入摘要、来源闸门和来源引用。
- [x] 核心来源只有 `available` 可继续；`stale`、`single_source`、`diverged`、`conflict`、`unavailable`、`unknown` 均停止在 `data_checked` 并输出 blocked no_action。以后只有在明确声明为辅助来源的独立 gate 中才能允许 `single_source` 继续。
- [x] 来源可用但没有候选时走到 `plan_published`，输出 ready no_action。
- [x] 下游回调可注入用于测试；blocked 路径断言下游零调用。
- [x] 任一已进入阶段发生异常时输出 `partial`，保留已完成 transition 和输入引用，不得伪造未执行阶段；盘前、盘中、收盘、离线和复盘模式使用同一入口。

### 任务 2.2：持久化不可变 v2 工件

**文件：**

- 修改：`panfeng/reports/decision_bundle.py`
- 复用：`panfeng/reports/artifacts.py`
- 修改：`tests/test_v2_minimal_pipeline.py`

- [x] `run_id` 与 `report_id` 使用同一不可变身份；输出 `report.json` 和 `report.md`，都包含 `schema_version=2`、状态、transition history、来源日期、证据引用和明确 no_action。
- [x] 相同路径相同字节重复写入幂等；不同字节拒绝覆盖。
- [x] JSON 与 Markdown 从同一个不可变 Bundle 生成。

### 任务 2.3：接入真实 heartbeat

**文件：**

- 修改：`panfeng/automation/heartbeat.py`
- 修改：`tools/heartbeat.py`
- 修改：`tests/test_heartbeat_automation.py`
- 修改：`tests/test_v2_minimal_pipeline.py`

- [x] heartbeat 在冻结 `signal-input-final.json` 形成后调用同一个 v2 应用入口；v2 决策不得读取 v1 `signal-scan.json` 或 v1 `report.json` 作为候选、风险或动作来源。
- [x] v2 工件写入 `data/reports/v2/<report_id>/report.json` 和 `report.md`，与现有 `DecisionBundleStore` 的读取布局一致；heartbeat artifacts 引用同一路径。
- [x] heartbeat envelope 暂时保持 v1 兼容版本，但 artifacts 必须明确引用真实 v2 decision；不得把 schema 1 日报重标成 schema 2。
- [x] v2 失败不得产生可执行动作；失败原因进入 heartbeat errors/failed_layer。普通阶段失败必须持久化 blocked/partial 工件；若不可变发布本身冲突，则不得覆盖既有字节，必须在 heartbeat 中记录并引用冲突工件路径。

### 任务 2.4：真实数据验收

- [x] 使用当前本地 DuckDB 和最新完整交易日运行一次 close heartbeat，不在报告阶段联网。
- [x] 验证 v1 兼容日报与 v2 decision 使用同一交易日和运行标识。
- [x] 保存报告路径、SHA-256、来源日期、decision status 和 no_action/executable 状态。
- [x] 断网重放同一冻结输入并逐字比较。

### 任务 2.5：批次 2 验收

- [x] `tests/test_v2_minimal_pipeline.py` 全部转绿。
- [x] heartbeat 定向测试和全量测试通过。
- [x] heartbeat 集成测试监控 `scan_records`/v1 report 输出，证明改变 v1 动作不会改变最小 v2 no_action；`rg` 只作为辅助证据。
- [x] 只关闭 `TODO.md` 中已经由 blocked/no_action 最小链证明的条目；有动作链仍保持未完成。
