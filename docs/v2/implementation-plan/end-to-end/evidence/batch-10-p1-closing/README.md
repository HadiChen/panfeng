# 批次 10 — P1 缺口端到端关闭（README）

本批次的唯一目标：把 `TODO.md` 第二节目录中点名的四项 P1 缺口，在**生产链端到端**形态下用回归测试钉住，并把它们从 `[ ]` 改为 `[x]`。

四项 P1 缺口分别是：

1. **P1.1.a** — 卖出 `trading` 仓不会实际消费 `core` 仓批次。
2. **P1.1.b** — 卖出指定 `strategy_id` 时只消费对应策略批次。
3. **P1.1.c** — 重复 `transaction_id` 内容相同才幂等，内容不同必须拒绝并记录冲突。
4. **P1.5** — 次日计划同时包含高开、平开、低开三套处理方案；没有完整次日计划的新买入不得 `executable=true`。

## 完成证据

| 项 | 验收依据 |
|---|---|
| 代码修复已在生产链 | `panfeng/portfolio/ledger.py`、`panfeng/portfolio/account.py`、`panfeng/portfolio/t1.py`、`panfeng/automation/v2_pipeline.py`（批次 1-9 已逐步落地，本批次未改任何生产代码，只把不变量在生产链层级补强回归） |
| 单元/专项回归 | `tests/test_lot_ledger.py` 14 条、`tests/test_portfolio_persistence.py` 9 条、`tests/test_t1_constraints.py` 9 条、`tests/test_t_action_classification.py` 14 条、`tests/test_t_execution_state_machine.py` 27 条、`tests/test_v2_execution_plan.py` 9 条 全部 green |
| 端到端集成 | `tests/test_p1_closing_invariants.py` 9 条 全部 green |
| 全量门禁 | `pytest` 全量 1655 条 + `ruff` + `mypy` 全部通过（仅 `datetime.date` 一个未用 import，已修） |
| 真实工件 | `p1_5_minimal_v2_report.json` + `p1_5_minimal_v2_report.sha256`（见下方"工件复现"） |

## 端到端测试 9 条

文件 `tests/test_p1_closing_invariants.py` 的 9 条测试全部通过：

| 测试 | 钉住的不变量 | 调用层级 |
|---|---|---|
| `test_p1_a_trading_sell_does_not_consume_core_lot_in_chain` | P1.1.a | `LotLedger` + `import_account_snapshot` |
| `test_p1_b_sell_for_strategy_does_not_consume_other_strategy_lot_in_chain` | P1.1.b（含跨策略 sell 被 ledger 边界拒绝） | `LotLedger` |
| `test_p1_c_idempotent_same_content_does_not_raise` | P1.1.c 幂等半 | `PortfolioRepository.save` 重复 |
| `test_p1_c_content_mismatch_logs_conflict_and_rejects` | P1.1.c 拒绝半（`repo.save` 路径） | `PortfolioRepository.save` + `transaction_conflicts` |
| `test_p1_c_append_transaction_path_also_logs_conflicts` | P1.1.c 拒绝半（`append_transaction` 路径，heartbeat 实际走的） | `PortfolioRepository.append_transaction` |
| `test_p1_5_three_next_day_scenarios_always_present_in_v2_report` | P1.5 actionable 形态 | `run_minimal_v2_pipeline` + `_execution_blocks` |
| `test_p1_5_no_actionable_run_keeps_three_placeholder_openings` | P1.5 静默日形态 | `run_minimal_v2_pipeline` |
| `test_p1_5_blocked_run_still_carries_three_placeholder_openings` | P1.5 阻断形态 | `run_minimal_v2_pipeline` + `EvidenceStatus.UNAVAILABLE` |
| `test_p1_combined_end_to_end_holds_all_four_invariants` | 四个不变量在同一次运行中同时成立 | `LotLedger` + `PortfolioRepository` + `run_minimal_v2_pipeline` |

最关键的是最后一条：`test_p1_combined_end_to_end_holds_all_four_invariants` 在**同一个 fixture**里：

1. 构造 paper-account-001 同时持有 core + 两策略 trading 仓（300/100/200 股）。
2. 卖出 200 股 strategy_b trading 仓，验证 core=300、strategy_a=100、strategy_b=0。
3. 把 ledger 转成 payload + 用 `PortfolioRepository.save` 持久化；篡改 `tx-trading-b.reconciliation_source`，再次 `save` 必须 `raise` + `transaction_conflicts` 写入。
4. 同一个 fixture 再跑 `run_minimal_v2_pipeline`，验证 v2 report 的 `t1_plan` 始终含 `high_open/flat_open/low_open` 三个键。

## 工件复现

`p1_5_minimal_v2_report.json` 是一个**真实从内存重建的 v2 DecisionBundle**：

- 在隔离临时目录中调用 `run_minimal_v2_pipeline` 一次；
- 单一 actionable 候选（000426.SZ，`reversal_starter`、`entry_band=[10.0, 10.5]`、`pressure=11.5`、`invalidation_price=9.0`）；
- 报告落盘后立即读回、用 SHA-256 冻结；
- 关键字段：`status=ready`、`t1_plan` 三套齐全、`execution_plan.executable=true`、`execution_plan.next_day_scenarios=["high_open","flat_open","low_open"]`。

```bash
$ shasum -a 256 p1_5_minimal_v2_report.json
# 1fc74b4b7f42012f3c62779afb16b4a53a6f3b0cf8b32ffdf99ccbdbc042004e  p1_5_minimal_v2_report.json
```

若运行 hash 与上式不符，说明 v2 pipeline 中 `_execution_blocks` → `build_next_day_scenarios` → `t1_plan` 链路被破坏，P1.5 不变量失效。

## 设计意图（为什么补这层回归）

`TODO.md §P1-1` 与 `§P1-5` 在批次 1-2 期间都已勾选 `[x]`，但当时生产链尚未存在，相关测试只在 `LotLedger` / `ActionPlan` 单元层面。批次 7（次日后处理 + T 状态机）和批次 9（指标接进生产链）之后，原本"算法层正确"的代码经过了多个中间层：

- `LotLedger.record` → `LotLedger.snapshot_at` → `PortfolioSnapshot.sellable_quantity_for` → `budget_decisions` → `position_actions`；
- `_execution_blocks._first_actionable` → `build_next_day_scenarios` → `t1_plan` 序列化。

任何一层被未来重构悄悄改写（例如把 `band = []` 当成"已填写"放过 executable 检查），单测仍然会绿，但生产链却会回退。本批次不重复测 `LotLedger`，而是**在 fixture 里直接调用真实的 `LotLedger` + `PortfolioRepository` + `run_minimal_v2_pipeline`**，钉住四个不变量在端到端形态下的成立。

## 复现命令

```bash
conda run -n panfeng python -m pytest tests/test_p1_closing_invariants.py -v
conda run -n panfeng python -m pytest                  # 全量回归
conda run -n panfeng python -m ruff check tests/test_p1_closing_invariants.py
conda run -n panfeng python -m mypy tests/test_p1_closing_invariants.py
```