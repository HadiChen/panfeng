# 批次 0 基线记录

## 仓库状态

- 分支：`codex/v2-implementation`
- 基线 HEAD：`1a73789abcf15fbdcca3ee2145e3ce5a8f775a42`
- Python：`3.11.13`
- 环境命令：`/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng`
- 记录时工作树变更：仅本批新增的实施计划、测试和证据记录。

## 现有模块测试基线

命令：

```bash
/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng \
  pytest -q \
  tests/test_contracts.py \
  tests/test_setup_evaluator.py \
  tests/test_risk_overlay.py \
  tests/test_portfolio_budget.py \
  tests/test_lot_ledger.py \
  tests/test_heartbeat_automation.py \
  tests/test_decision_bundle.py
```

结果：`64 passed in 3.28s`。

该结果只证明独立模块和模拟 runner 测试可运行，不能证明 v2 已接入真实 heartbeat。

## 真实持久化工件基线

- 最新工件：`data/reports/daily/2026-09-09/2026-09-09-intraday-20260909T063144180729Z/report.json`
- SHA-256：`ded7e6261696fc975606cc199bcad9f5c567b12a6ecd79cb1796c302d1c9a02b`
- `trade_date`：`2026-09-09`
- `schema_version`：`1`
- `decision_status`：`blocked`
- `data_integrity.status`：`ready`
- `final_actions` 数量：`1`
- `data/reports/v2`：没有生产工件。

该工件证明当前 heartbeat 仍然输出 v1 日报；不能通过适配器把它重标为 v2。

## 批次 0 红灯清单

- 唯一规范 `ActionPlan` 尚不存在，风险、预算和执行不能直接共享同一对象。
- 买入价位完整顺序和禁追区没有统一失败即拒绝校验。
- 卖出预算方向仍可能被按买入处理。
- 最小 `run_minimal_v2_pipeline()` 入口尚不存在。
- blocked 和健康 no_action 尚不能由真实 v2 应用入口生成不可变 `schema_version=2` 工件。

上述红灯必须分别在批次 1 和批次 2 转绿。

## 初始红灯结果

- `pytest -q tests/test_v2_end_to_end_baseline.py`：4 个业务失败；明确显示规范 `ActionPlan` 缺失、`build_action_plan()` 不接受规范身份和来源字段。
- `pytest -q tests/test_v2_minimal_pipeline.py`：3 个业务失败；明确显示 `minimal v2 pipeline entrypoint is missing`。
- 首次版本曾表现为 pytest 收集期导入失败；测试随后改为测试体内明确断言并重新运行，以上结果为有效红灯证据。

## 转绿归属

- 批次 1 负责让唯一 ActionPlan、价位、禁追、预算方向、风险强类型和 DecisionBundle 直接序列化测试转绿。
- 批次 2 负责让来源状态真值表、blocked/no_action、partial 阶段异常、不可变写入和 heartbeat 接入测试转绿。

## 最终结果

- 批次 0 的现有模块基线保持通过。
- 所有初始红灯均已被批次 1、2 的生产实现转绿并纳入全量测试。
- 本批没有修改受保护 MA5 freeze 或历史 forward 证据。
- 后续 setup、账本、完整预算、T+1、扩展指标和有动作生产链仍按批次 3-12 执行。

