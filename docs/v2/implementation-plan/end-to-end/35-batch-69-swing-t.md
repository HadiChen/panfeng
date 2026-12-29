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

## 五、复盘接线（2026-12-29 补）

批次 69 落地时 `panfeng/execution/swing_t_review.py` 只有测试调用，属于死代码。本次接线：

- `run_paper_round` 每轮结算前跑 `check_buyback_commitments` + `probe_slippage_disclosure`
  （按 fill 的 trade_date 分组、共享全轮订单簿，承诺按 `(report_id, symbol)` 配对），
  结果进入 `PaperRoundResult.swing_t_review` → `paper_round.json` 新增 `swing_t_review` 段
  （`buyback_anomalies` / `probe_slippage_disclosures`），并追加 human-readable warnings；
  md 报告新增 "Swing T review" 节，CLI 非零时输出 `swing t review` 计数行。
- **异常进 warnings 不进 violations**：当日未买回在承诺时限内是待办不是流程断裂；
  violations 语义（流程断裂、退出码 2）不变。
- **round 三处 `build_paper_orders` 开启 `expand_t_legs=True`**：投影层不再用
  `t_legs_require_leg_expansion` 二次拦截；真正的执行闸门是策略层
  `allow_swing_t_execution`（默认 False，观察计数）。`build_paper_orders` 函数默认值不变。
- **reconcile 修复 T 腿配对**：`reconcile_round` 原按 `order.intent == plan.action_type`
  配对，T 展开后必判 `signal_without_order` + `order_without_signal`×2；现 T 计划
  （`positive_t`/`inverse_t`）与其两条腿订单（`t_buy`/`t_sell`）配对，每腿独立产出
  executed/refused（半腿成交 = 1 executed + 1 refused，不是 violation）。
- 探针滑点披露的调用点已就位：round 当前只有 close/next_open 撮合，且
  `load_session_bars` 不加载 probe 价（无数据源），故线上披露恒为空；待探针撮合
  与 probe 价数据源接入后自动点亮，无需再改。
- **探针漂移披露接通（2026-12-29 补，观察模式成本证据）**：swing T 关着没有
  probe fills，但探针槽位价已在 `minute_bars` 在轨（9:35/10:30/13:30/14:30 四槽，
  经心跳持久化）。round 新增 `load_probe_marks`（持仓票 × 四槽位分钟 close，
  多源同分钟取字典序首源，缺席留缺口不插值），复盘段新增
  `disclose_probe_drift`（每票每槽位 probe 价 vs 当日收盘，号向与既有
  probe slippage 披露一致）；进 `paper_round.json` 的
  `swing_t_review.probe_drift_disclosures` + warnings（持仓票分钟线缺席点名可见）
  + md "Swing T review" 节 + CLI `probe_drift` 计数。口径：当日 forward 复权
  close 因子为 1，与分钟线原始价同日可比；收盘价缺失的票跳过不编数。
  真实数据首跑（12-29）：601225.SH 09:35 槽漂移 1.35%、午后收敛 ≤0.17%；
  601919.SH 全天 |漂移| ≤0.16%。探针在轨率由缺席 warning 日度可见。
- 测试：`test_paper_round.py` 新增 2 例（卖腿成交买腿被拒 → 异常入报告+warnings+
  violations 为空；双腿自配对 → 无异常），定向面 203 passed。

## 六、安全阀加固与三年回测归档（2026-12-29 补）

针对 `4801285` 与 `27dfc96` 复审发现的两处隐患进行加固，并归档当日两份三年期只读回测证据：

- **恢复 `run_paper_round` 默认安全阀（`expand_t_legs: bool = False`）**：
  `run_paper_round` 当前仍只有 `close`/`next_open` 撮合分支、尚无 `probe@HH:MM` 撮合。
  三处 `build_paper_orders` 改为透传 `expand_t_legs`（默认 `False`），防止将来只打开
  `allow_swing_t_execution=True` 时买卖双腿在同一收盘价零价差成交、白亏双边手续费；
  现有 T 腿复盘单测改为显式传 `expand_t_legs=True`。
- **加固探针漂移披露同口径原始收盘校验（`load_raw_session_closes`）**：
  `panfeng/execution/round.py` 新增 `load_raw_session_closes`（优先取 `minute_bars`
  `14:57..15:00` 原始收盘 `minute_raw_close`，缺席时回退 `daily_bars` `adjust='none'`
  `daily_raw_close`）及 `_has_newer_daily_bars`（识别已存在更新日期的 `forward` 日线）。
  当回放历史日期且缺乏原始收盘价时 fail-closed 跳过该标的披露并发 warning，避免除权后
  `forward` 收盘价与原始分钟价跨口径误比；`disclose_probe_drift` 输出可选 `close_caliber`
  溯源字段。
- **三年回测证据归档**：
  - `docs/v2/implementation-plan/evidence/position-action-3y-backtest-2026-12-29/position-action-3y-validation.md`（内置 Phase-5 基线、V0→V5 消融、G3 38 天真实 1 分钟线探针回放）
  - `docs/v2/implementation-plan/evidence/position-action-3y-backtest-2026-12-29/integrated-pool-action-3y.md`（批次 61 三层选股漏斗 + 90 行业动态轮动与 V0/V3/V4/V5 联合回测）
