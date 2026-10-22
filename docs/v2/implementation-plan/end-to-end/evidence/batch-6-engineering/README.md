# 批次 6 工程验收记录

日期：2026-09-18

## 范围

本记录只证明批次 6 的工程实现和自动化回归，不冒充脱敏真实账户验收。项目当前没有可追溯的脱敏真实账户快照，因此 `batch-6-real-account` 仍保持未完成。

已实现：

- 账户现金、保留现金、总资产、风险预算、版本和对账状态导入与持久化。
- `core / trading` 旧输入兼容，并在交易、lot、消费审计和数据库中规范化为 `core_position / trading_position`。
- 每笔买入生成独立 lot，记录账户、交易、买入时间、原始数量、剩余数量、可卖日期、角色、周期、策略、来源动作和对账来源。
- 卖出只消费匹配标的、角色、策略、来源动作且已经可卖的 lot。
- 当日买入锁定；配置交易日历后，周末和非交易日不会自然解锁。
- 同 transaction_id 同内容幂等；异内容拒绝并持久化冲突审计。
- 持久化实际消费的 lot、数量、成本、角色和策略。
- lot 快照显式持久化 `sellable_position / locked_today_buy`，不只依赖运行时临时计算。
- DuckDB 重启后重新加载账户、交易和 lot，摘要保持一致。
- 旧版无摘要交易表升级后，相同交易重放会回填规范摘要，不会误报冲突。
- 新账户版本必须包含既有完整交易历史，禁止覆盖账户后遗留无法重放的旧流水。
- 无可卖数量直接 rejected，不返回 proposed quantity 0。
- 买入流水不得透支账户现金。
- 买入扣现金并增加暴露；reduce/exit 增加现金并释放暴露。
- 卖出释放暴露时最低截断为零，不得生成负暴露并虚增后续预算。
- 批量预算按硬风险、核心仓维护、确认机会、预启动和可选机会排序，并使用稳定业务键消除输入顺序影响。
- v2 pipeline 的多个候选共享同一份现金与暴露上下文，不得分别重复使用全部现金。
- v2 pipeline 在提供账户快照、预算上下文和预算策略时完成 `portfolio_resolved`，输出账户约束和预算结果；执行计划仍以 `execution_plan_pending` 保持不可执行，等待批次 7。

## 红灯证据

攻击测试在修复前精确失败：

- 卖 trading 错误消费 core。
- 指定 strategy_id 时跨策略消费。
- 匹配角色和策略的可卖数量不足却未拒绝。
- 相同 transaction_id 不同内容被静默忽略。
- 周末仅因自然日期变化错误解锁。
- 无可卖数量返回 proposed quantity 0。
- 同优先级预算请求依赖输入顺序。
- pipeline 多个候选分别重复使用同一份现金。
- 买入流水允许透支现金。
- 卖出把未知暴露扣成负数并虚增后续预算。
- 旧版交易表缺少摘要时，相同交易重放被误判冲突。
- 较高账户版本遗漏旧 transaction 后破坏重启恢复。
- 未按时间排序的券商流水先处理卖出、后处理历史买入。
- lot 快照缺少显式可卖性维度。

## 绿灯命令

```bash
/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng \
  python -m pytest -q \
  tests/test_account.py \
  tests/test_lot_ledger.py \
  tests/test_portfolio_budget.py \
  tests/test_t1_constraints.py \
  tests/test_portfolio_persistence.py \
  tests/test_v2_setup_integration.py
```

结果：`58 passed`。

扩展到真实账户接线与费用契约后（2026-09-18 下午）：

```bash
/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng \
  python -m pytest -q \
  tests/test_portfolio_fees.py \
  tests/test_import_account_cli.py \
  tests/test_broker_statement.py \
  tests/test_convert_broker_statement_cli.py \
  tests/test_portfolio_resolution.py \
  tests/test_heartbeat_portfolio.py
```

结果：`73 passed`。

```bash
/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng \
  python -m pytest -q
```

结果：`2 failed, 1343 passed, 1 warning in 716s`。1343 = 上一轮 1306 + 本轮 37，
**算术精确吻合，零回归**。两个失败是 `test_daily_report.py` /
`test_review_signals.py` 的并发写锁时序用例，已在干净 HEAD 工作树上复现，
属本机既有问题（`_BundleLock.__enter__` 在 `_lock_wait()` 之前就检查 deadline，
而单次争锁尝试在本机需 57–78ms，超过测试 patch 的 50ms 预算），与批次 6 无关。
warning 为既有 FastAPI/Starlette TestClient 弃用提示。

## 未完成的真实验收

- 未取得用户提供或项目内已有的脱敏真实账户快照。
- 未生成 `evidence/batch-6-real-account/`。
- 尚未接入逐标的停牌日历；当前交易日历只覆盖市场周末和节假日。
- 批次 7 的正 T、反 T、订单腿和高开/平开/低开三场景尚未实现，本批次不得将预算通过等同于可执行交易。

## 真实账户接线（2026-09-18 补充）

原先"heartbeat 尚未配置真实账户 ID 或快照位置"这一条已经不再是代码缺口：现在
**配置了就能读，读不到就显式降级**。仍未完成的是**真实快照本身**（需要用户导出，
采集口径见 `data/account/README.md`）。

新增/修改：

| 位置 | 作用 |
| --- | --- |
| `panfeng/portfolio/resolution.py` | 把持久化账户在**决策时刻**重放成 pipeline 需要的 `portfolio_snapshot + budget_context + budget_policy` |
| `panfeng/portfolio/account.py` | 抽出 `load_account_payload()`，让只读连接也能重建账户 |
| `panfeng/automation/heartbeat.py` | `run_heartbeat(..., portfolio_binding=...)`；读不到账户时 `status=degraded`、`failed_layer=portfolio`、`errors` 带 `portfolio_resolution_failed: <原因>` |
| `panfeng/automation/v2_pipeline.py` | `run_frozen_v2_pipeline()` 接受并透传组合三件套 |
| `panfeng/automation/signal_input.py` | 解析 `configs/automation.yaml` 的 `portfolio:` 段（未配置则为 `None`，既有行为不变） |
| `configs/automation.yaml` | `portfolio:` 段默认注释掉；一经打开，账户不可读即降级 |
| `tools/import_account.py` | 导入入口（此前 `tools/` 下零个调用方） |
| `tools/convert_broker_statement.py` + `panfeng/portfolio/statement.py` | 交割单/粘贴表格 → 合同 JSON 的转换器 |
| `panfeng/portfolio/ledger.py` + `004_portfolio_fee.sql` | `fee` 纳入现金契约（买入扣含费金额、卖出扣费用、买入现金校验含费） |

三条写死的时刻语义（都有测试钉住）：

1. **T+1 按决策时刻算**，不按账户 `snapshot_at`。快照日买入在快照时点锁定、下一交易日可卖。
2. **日历日期取 Asia/Shanghai**。`tools/heartbeat.py` 的 `generated_at` 是 UTC，盘前运行常在 UTC 前一天。
3. **运行日一定并入日历**，否则找不到下一个交易日，快照日买入会永久锁定。

已记录的口径边界（非 bug，等批次 7 一并决策）：

- 敞口是**成交价×数量**的成本代理（不含费用），不是市值。
- `correlation_exposure` 镜像 `symbol_exposure`：候选侧目前不发 `correlation_id`，默认取股票代码。
- `sector_exposure` 用 `sector_by_symbol` 的板块指数代码，而候选侧目前一律发 `unknown`，所以板块上限**暂时对既有持仓没有约束力**。
- 候选侧目前不产出 `role` / `strategy_id`（默认 `trading` / `unassigned`），所以标注成
  `core` / 具体策略的持仓对候选读成**可卖 0**（fail-closed，但要注意）。

红灯项（修复前精确失败）：绑定账户后 `account_constraints` 仍是零默认值、T+1 可卖量进不了已发布动作、
`as_of` 用 UTC 日期取日、绑定但账户缺失时静默退回未绑定、`portfolio:` 段出现未知键时不报错。
