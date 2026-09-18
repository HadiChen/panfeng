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

```bash
/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng \
  python -m pytest -q
```

结果：`1256 passed, 1 warning`。warning 为既有 FastAPI/Starlette TestClient 弃用提示。

## 未完成的真实验收

- 未取得用户提供或项目内已有的脱敏真实账户快照。
- 未生成 `evidence/batch-6-real-account/`。
- heartbeat 尚未配置真实账户 ID 或账户快照位置，因此真实生产运行仍会保持 `portfolio_resolution_pending`。
- 尚未接入逐标的停牌日历；当前交易日历只覆盖市场周末和节假日。
- 批次 7 的正 T、反 T、订单腿和高开/平开/低开三场景尚未实现，本批次不得将预算通过等同于可执行交易。
