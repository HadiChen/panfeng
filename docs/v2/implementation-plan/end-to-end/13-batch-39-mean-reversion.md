# 批次 39：均值回归与反转（P3-1c，TODO:734–735）

> 开工日期：2026-10-18。依赖现有 REVERSAL_STARTER（setup_evaluator L58–84，已 active）
> 与回测引擎（单标的日线直接可用，多标的横截面轮动不涉及）。
> 纪律红线（TODO:735）：不把触线当支撑；持续创新低不接刀；板块弱势不接刀。

## 一、现状与缺口

REVERSAL_STARTER 已覆盖大半三要素：动能衰减 = MA60 斜率减速（COMPRESSION_TURN 判据
含 `ma60_slope_pct_5d_prev` 对比）+ MACD histogram 衰减；止跌证据 = 结构阶段
（compression_turn/prelaunch_turn 路由）；失效位 = `invalidation_price`（low_20）+
`price_below_invalidation` veto。**缺口（本批补）**：

1. **止跌证据没有独立判据**——目前全靠结构阶段间接承载。补 required 条件
   `stop_decline_evidence`：close 站回 MA5（**收盘站回**，非盘中触线）或 20 日收盘低点
   不再下移（与 BASE_BUILDING 同口径），二者取一即止跌证据成立。触线不算。
2. **RSI 触底回升未接**：补 supporting 条件 `rsi_bottom_turn`（RSI14 前值 <35 且当前
   > 前值，缺 RSI = unknown 不 fail-open）。
3. **持续创新低不接刀**：补 veto `persistent_new_lows`（close 或 low 创 20 日新低即否），
   与既有 `price_below_invalidation`（单日跌破失效位）互补——失效位跌破是「离场」，
   持续新低是「根本不进场」。
4. **样本外与回测证据**：TODO:743 要求每族有样本外验证工件。均值回归族现无专属回测
   策略。新建 `backtesting/strategies/mean_reversion_repair.py`（入场 = 动能衰减 + 止跌
   证据 + 失效位清晰三条件的纯价格/指标版；出场 = MA20 失守或失效位破位）+ 注册
   `BACKTEST_STRATEGIES` + walk-forward/OOS 真实跑。**板块弱势 veto 在生产 spec 侧覆盖**
   （`sector_retreat` 既有；回测 feed 无板块数据，诚实声明不伪造板块条件）。

## 二、实现要点

- `setup_evaluator.py`：`REVERSAL_STARTER` spec 增 `stop_decline_evidence`（required）、
  `rsi_bottom_turn`（supporting）、`persistent_new_lows`（veto）。条件实现遵循三态惯例
  （True/False/None，None=unknown→watch）。**这是生产行为变更**：红灯测试先行
  （构造止跌证据缺失的 features → 条件 failed/unknown，断言不产 signal），再实现。
- `panfeng/backtesting/strategies/mean_reversion_repair.py`：
  - 入场：MA60 斜率 5 日减速（当期 > 前期）+ close > MA5（昨收 ≤ MA5，即「站回」）+
    RSI14 < 35 后回升 + close > low_20（未破 20 日收盘低点）。
  - 出场：close < MA20 或 close < 入场时 low_20（失效位）。
  - 小仓：`position_cash_pct` 取保守值并写进策略 docstring 与证据。
- 注册：`BACKTEST_STRATEGIES["mean_reversion_repair"]`；registry 增
  `mean_reversion_repair`（family=`mean_reversion`，candidate——回测证据齐全前不 active，
  生产决策链仍走既有 REVERSAL_STARTER）。
- 证据：`tools/backtest.py` + walk-forward 切分跑 2022→2026 真实日线（21 只），留
  OOS 段指标；模拟交易工件按 PT 链现有口径（不要求本批接 paper 下单）。

## 三、文件清单

| 动作 | 文件 |
|---|---|
| Edit | `panfeng/strategies/setup_evaluator.py`（spec 三条件）、`tests/test_setup_evaluator.py` 或新建 `tests/test_p3_1c_mean_reversion.py` |
| Create | `panfeng/backtesting/strategies/mean_reversion_repair.py` |
| Edit | `panfeng/backtesting/engine.py`（BACKTEST_STRATEGIES）、`panfeng/strategies/definitions.py`（candidate 定义） |
| Create | `tests/test_mean_reversion_repair.py`（回测策略单测） |
| Evidence | `docs/v2/implementation-plan/evidence/batch-39-mean-reversion-2026-10-18/` |

## 四、验收门

- [ ] `stop_decline_evidence` required：缺失/未成立不产 signal（红灯先行，测试钉死）
- [ ] 触线不算支撑：盘中触及 MA5 但收盘未站回 → 条件不成立（测试用例）
- [ ] `persistent_new_lows` veto：创 20 日新低即否，独立于失效位破位
- [ ] `rsi_bottom_turn` 三态：缺 RSI = unknown → watch 不 reject
- [ ] 板块弱势 veto 保持（sector_retreat 既有测试不弱化）
- [ ] 回测策略单测（入场/出场/失效位各一）+ 真实 walk-forward OOS 证据落盘
- [ ] registry：REVERSAL_STARTER 保持 active；新定义 candidate 且不进 eligible
- [ ] 全量 pytest + 变更文件 mypy/ruff；生产行为变更只影响 REVERSAL_STARTER 候选生成
