# 批次 69：持仓动作策略 Phase 5（G3 波段正反 T 与探针节奏离散撮合）

- 日期：2026-12-29
- 对应设计：`docs/v2.1/position-action-strategies.md` §三 目标 G3（Phase 5）
- 前置：`7e4fa76`（批次 68 / Phase 4：G4 浮盈回踩加仓）

## 一、目标与约束

- 坚守 A 股 T+1 铁律：波段 T 只动单一 `(trading_position, strategy_id)` 组的**昨日及更早可卖底仓**；核心仓不动、混组 fail-closed。
- 采用**探针节奏离散撮合**（`fill_basis="probe"` / `"probe@HH:MM"`），保留既有 `close` / `next_open` 语义；探针缺席（`probe_price=None` 或 bar 缺失）严格作废（`probe_bar_missing`，fail-closed），不静默顺延。
- 反 T 强制携带 `BuybackCommitment`（数量、区间、时限、时间、原因）；复盘侧提供独立校验与探针滑点披露（不改动 `panfeng/reports/anomaly.py` 既定 8 条 `ANOMALY_RULES` 契约）。
- **默认观察计数模式**：`allow_swing_t_execution=False`（带 `swing_t_observation_only`），`build_paper_orders` 默认 `expand_t_legs=False`（保留 `t_legs_require_leg_expansion` 向后兼容）；优先级严格低于 `EXIT`/`REDUCE`/`ADD`。
- 修复关键细节：`v2_pipeline` 对 `POSITIVE_T` / `INVERSE_T` 跳过 `_size_candidate` 与 `apply_regime_cap_to_candidate`，防止净零敞口的 T 腿被买入定仓覆写。

## 二、改动文件清单

- `panfeng/portfolio/t1.py`：新增 `BuybackCommitment` 数据类，`TActionPlan` 增补可选 `buyback_commitment` 与 `to_dict()`（`inverse_t` 自动挂接）。
- `panfeng/automation/swing_t.py`（新建）：`SwingTVerdict`、`evaluate_swing_t`、`build_swing_t_items`（正 T：`observation_zone_t` + 分时企稳；反 T：高位走弱 + `buyback_commitment`；允许风险叠加 `TEMPORARY_EXIT_WATCH` 时在 `reverse_t_allowed=True` 下评估反 T）。
- `panfeng/automation/heartbeat.py`：止损裁决透传 `positive_t_allowed` / `reverse_t_allowed`。
- `panfeng/automation/v2_pipeline.py`：新增可选 `allow_swing_t_execution: bool = False`，接入 `build_swing_t_items`，透传 `t_detail` 至 `action_source_detail`，并为 T 腿跳过买入定仓覆写。
- `panfeng/execution/broker.py`：新增 `FILL_BASIS_PROBE` / `REASON_PROBE_MISSING`、`SessionBar.probe_price` / `probe_at`、`probe@HH:MM` 校验与记录、`t_buy` / `t_sell` 意图映射。
- `panfeng/execution/orders.py`：`PaperOrder` 增加可选 `buyback_commitment`（`None` 时省略），`__post_init__` 兼容 `t_buy`/`t_sell`；`build_paper_orders` 新增可选 `expand_t_legs: bool = False`。
- `panfeng/execution/swing_t_review.py`（新建）：`check_buyback_commitments`（检测 `unfulfilled_buyback_commitment`）与 `probe_slippage_disclosure`（披露探针价 vs 收盘价偏差）。
- `web/src/display/labels.ts`：新增 `observation_zone_t`、`swing_t_inverse`、`swing_t_observation_only`、`unfulfilled_buyback_commitment`、`probe`、`probe_bar_missing` 中文标签。
- `tests/test_swing_t.py`（新建，5 条端到端测试）。
- `docs/v2.1/position-action-strategies.md`、`docs/v2/implementation-plan/end-to-end/07-hard-work-progress-tracker.md`。

## 三、验证结果

- `ruff format --check` / `ruff check`（8 文件）、`mypy`（7 源码文件）：0 问题
- 定向 pytest（`test_swing_t`, `test_paper_orders`, `test_paper_broker`, `test_paper_settlement`, `test_anomaly_detection`）：`157 passed`
- 覆盖点：
  - 正 T 与反 T 双腿自配对结算后净持仓变动恒为 `0`（`1000 → 1000`），现金正确反映价差扣费，`reconciliation_status=reconciled`；
  - 探针缺席严格拒单 `probe_bar_missing`；
  - 反 T 仅成交卖腿时检出 `unfulfilled_buyback_commitment` 异常；
  - `EXIT` 与 `profit_reduce` 严格优先于 `swing_t`。
