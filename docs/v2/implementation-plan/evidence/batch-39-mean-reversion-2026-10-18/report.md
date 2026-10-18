# 批次 39 证据：均值回归与反转（P3-1c）

日期：2026-10-18。批次文档：`end-to-end/13-batch-39-mean-reversion.md`。
提交：见 tracker 批次 39 行。

## 一、产出

| 动作 | 文件 | 说明 |
|---|---|---|
| Edit | `panfeng/strategies/setup_evaluator.py` | REVERSAL_STARTER：`stop_decline_evidence`（required）、`rsi_bottom_turn`（supporting）、`persistent_new_lows`（veto）；spec required 增 `ma5` |
| Edit | `panfeng/automation/signal_input.py` | 摊平 `ma5_prev`/`rsi14_prev`（快照持久化值，point-in-time 安全）+ `invalidation_price_prev`（`low_20_prev`，与 `prior_high_20` 同款 shift 口径） |
| Create | `panfeng/backtesting/strategies/mean_reversion_repair.py` | 回测版三要素入场 + 失效位/MA20 双出场，`position_cash_pct=0.1` 小仓 |
| Edit | `panfeng/backtesting/engine.py`、`strategies/__init__.py`、`panfeng/strategies/definitions.py` | `BACKTEST_STRATEGIES` 注册 + `mean_reversion_repair` candidate 定义 |
| Create | `tests/test_p3_1c_mean_reversion.py`（10 项）、`tests/test_mean_reversion_repair.py`（4 项） | |

## 二、验收门逐条

| 验收门 | 证据 |
|---|---|
| `stop_decline_evidence` required，缺失/未成立不产 signal | `test_stop_decline_requires_close_above_ma5_not_touch`（close==MA5 贴线不算 → reject）；`test_stop_decline_missing_evidence_is_unknown_not_reject`（缺前值 → unknown → watch） |
| 触线不算支撑 | 收盘口径 `close > ma5` 严格大于，`close == ma5` 不成立（同上测试钉死） |
| `persistent_new_lows` veto | `test_persistent_new_lows_veto_blocks_knife_catching`（低点下移 + 昨收在其下 → reject）；`test_single_day_new_low_is_not_persistent_veto`（单日历史窗口变化不误伤） |
| `rsi_bottom_turn` 三态 | `test_rsi_bottom_turn_three_states`（passed/unknown，supporting 缺证据不否决） |
| 板块弱势 veto 不弱化 | `test_sector_retreat_veto_remains` + 既有 sector_retreat 测试全数保留 |
| 回测策略单测 | 入场（减速+站回+RSI 触底）、RSI 不满足不入场、失效位破位离场（高于 MA20 也离场）、`BACKTEST_STRATEGIES` 注册 |
| REVERSAL_STARTER 保持 active | `test_reversal_starter_stays_active_in_registry`；新定义 candidate 不进 eligible |

## 三、真实 walk-forward 证据（21 只 watchlist 组、2022-01-04 → 2026-10-16）

命令：`tools/backtest.py --strategy mean_reversion_repair --walk-forward-train-days 365
--walk-forward-test-days 180 --slippage-perc 0.001 --position-cash-pct 0.1`；
工件：本目录 `walk-forward.json`（schema_version 2，research_only）+ `walk-forward.md`。

| 段 | 测试窗 | 交易数 | 胜率 | 收益% | 最大回撤% |
|---|---|---|---|---|---|
| walk_forward_1 | 2023-07→2024-04 | 3 | 66.7 | -0.07 | 0.26 |
| walk_forward_2 | 2024-04→2024-12 | 3 | 33.3 | +5.03 | 3.33 |
| walk_forward_3 | 2024-12→2025-09 | 7 | 28.6 | -0.20 | 0.78 |
| walk_forward_4 | 2025-09→2026-06 | 3 | 33.3 | -0.89 | 1.40 |
| 合计 | 4 段 OOS | 16 | — | — | 全部 <3.4 |

**诚实结论**：策略可产生交易且风控在起作用（各段回撤均 <3.4%、失效位离场真实触发），
但 16 笔 OOS 样本不足以宣称 alpha（两段为负）——这正是 registry 保持 `candidate`
不晋 active 的量化理由；模拟盘攒样本后再评估晋级。

## 四、实现要点记录

- `_evaluate_semantics` 里读失效位必须从 features 重取（`evaluate_setup` 的局部变量
  `invalidation` 不在该作用域——首版 NameError）。
- mypy 对 backtrader 子类 `params` 元组推断过严：加显式 `params: tuple` 注解；
  `_should_enter` 的 None 检查改成可窄化的早退分支。
- 持续新低判据 = 「20 日低点仍下移 AND 昨收 ≤ 前日低点」，与失效位破位（当日离场）
  互补：一个管「下移通道里不进场」，一个管「破位当日离场」。
- 测试信号日必须留出下一根 bar 供成交（首版信号放最后一行导致 0 成交）。
