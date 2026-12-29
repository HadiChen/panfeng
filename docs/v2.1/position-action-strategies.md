# 持仓动作策略方案：减仓 / 止盈 / 波段 / 加仓

**状态：设计已定稿。Phase 1（G1 减仓自动通道）已于批次 65（2026-12-29）落地，见 `docs/v2/implementation-plan/end-to-end/31-batch-65-position-reduce-channel.md`；Phase 2–5（G2a / G2b / G4 / G3）仍未排期、未实现。**
**性质：v2.1 专项增强。不宣称 Phase 2–5 能力已进入生产代码。**

## 一、背景与现状基线（2026-12-28 实测）

### 1.1 虚拟仓性质

`paper-account-001` 全部成交来自项目策略链对真实行情的决策：v2 决策报告（preopen/intraday/close）的 `execution_plans` → `tools/paper_round.py` 按真实日线/分钟线/竞价快照撮合结算，费率走唯一口径 `BudgetPolicy`。无随机模拟、无人工手动下单。任何持仓动作方案都必须落在「策略层产出动作 → 同一预算/执行/结算链」这条既有路径上，不允许旁路。

### 1.2 已具备、无需重做的部分

| 层 | 位置 | 现状 |
| --- | --- | --- |
| 动作契约 | `panfeng/contracts.py:187-214` | `open/add/reduce/exit/positive_t/inverse_t` 全枚举 + 分类允许集（`confirmed_entry` 才允许 `add` 等） |
| 冲突优先级 | `panfeng/risk/conflicts.py:22-32` | `exit(0) > reduce(1) > temporary_exit_watch(2) > … > inverse_t/positive_t(5) > add(6) > open(7)` |
| 预算 | `panfeng/portfolio/budget.py` | 卖出净回款、`add` 亏损且无新 setup 拒绝（:337）、硬风险预留 |
| 仓位状态机 | `panfeng/portfolio/position_gate.py:230-295` | 状态强制收敛（TEMPORARY_EXIT→REDUCE 等） |
| 撮合/结算 | `panfeng/execution/orders.py`、`settlement.py` | T+1 锁定、账本 lot 消费、买腿/卖腿来源标记 |
| 止损状态机 | `panfeng/stop/` | 7 状态、三风险线（`warning ≥ structural > disaster`）、确认窗口、假跌破收回 |
| 自动止损卖出 | `heartbeat.py:1830` → `stop_exit.py` → `v2_pipeline.py:2139` | 仅 `exit_available` 合成自动 EXIT（2026-12-25 接线） |
| 结构止损线 | `heartbeat.py:1495-1510` | `planned_invalidation`，缺失时回退波段仓 MA20 / 核心仓 MA60 |
| 观察区 | `panfeng/risk/observation_zone.py`（批次 43） | 触及 MA5/MA20 物化为显式观察条目，`no_auto_buy: true` |
| 加仓条件投影 | `v2_pipeline.py:1675` | `strategy_conditions` 按 `SETUP_SPECS` 投影条件名（单一真源） |
| 止损线调整原语 | `panfeng/stop/policy.py:133` | `adjust_stop_policy`：单线移动、禁止下移、全量审计；**生产链无调用点** |

### 1.3 缺口（本文要补的）

1. **无止盈**：全库 `take_profit`/`止盈`/`目标价`/`trailing_stop_hierarchy` 零命中；止损线只防破位，不跟随浮盈上移。
2. **减仓裁决不执行**：`suspected_breakdown → prepare_reduce_trading`（减机动仓）、`temporary_exit_watch`（暂时撤离）只到报告展示层，`stop_exit.py:53` 只筛 `exit_available`。
3. **无加仓产出点**：契约/预算支持 `add`，候选生成层无人产出。
4. **无 T 腿产出点**：`positive_t`/`inverse_t` 契约、撮合、结算、冲突序全支持（`v2_pipeline.py:1953`），无生成来源；`buyback_commitment`（买回承诺）字段已存在但无生产者。
5. **实测佐证**：314 份 v2 报告 3247 条 `execution_plans` 仅 `no_action`(3247) + `open`(65)；12-17 以来 4 笔落账全是 `open`。

### 1.4 策略研究约束（必须遵守）

- 12-14 五年回测定性：A 股短窗口 = 反转/题材资金市，**α 薄于贝塔**，裸信号期望≈0。因此**一切新动作必须建立在既有结构证据上**，禁止引入「涨幅达标即卖/买」这类与回测结论相悖的固定百分比规则。
- v2.1 文档边界：均线是观察层级不是自动指令；不把多个辅助指标组合成「全部满足才动作」的总分系统；不混淆预警/触线/疑似破位/确认破位/灾难止损；不绕过 T+1 与可卖数量；不因新增设计宣称已实现。
- 硬边界：严禁最小实现；红灯→绿灯；fail-closed 不猜默认；未完成不许宣称完成；不改 `configs/automation.yaml` / `watchlist.yaml`。

## 二、动作总纲

四个动作共享同一执行底座（预算 → 执行计划 → 撮合 → 结算 → 复盘），差别只在**信号来源**。统一风险序沿用 `resolve_conflicts` 既有优先级：**退出 > 减仓 > 暂离 > 持有 > T > 加仓 > 新开**。同一 symbol 上卖单与买单不得并存（退出优先原则，`v2_pipeline.py:2150` 已实现，扩展动作照此继承）。

```text
信号层（各目标自己的证据与裁决）
  -> 统一候选/动作计划（ActionType + 分类 + SETUP_SPECS 条件投影）
  -> resolve_conflicts 冲突序
  -> BudgetPolicy 预算
  -> paper_round 撮合结算（真实行情）
  -> 复盘 review + dashboard 展示动作来源
```

## 三、目标与执行动作

### 目标 G1：减仓自动通道（REDUCE）—— ✅ 批次 65 已落地（2026-12-29）

> **落地说明（批次 65）**：按 2026-12-29 拍板收敛为动态整手减仓口径——`suspected_breakdown`
> 按「破位深度（`structural_stop → disaster_stop`）+ 残余 `risk_budget` 安全带兜底」计算
> 100 股整数倍减仓量（单手直接出清）；`TEMPORARY_EXIT` 清出单组全部可卖机动仓；
> 核心仓单独持有或混组 fail-closed。详见 `docs/v2/implementation-plan/end-to-end/31-batch-65-position-reduce-channel.md`。

**目标陈述**：把止损状态机已有的 `prepare_reduce_trading`（疑似破位）与 `temporary_exit_watch`（暂离观察）裁决接成自动卖单，使账户在「确认破位清仓」之前先有一档「减机动仓」的梯度动作。这是四个目标中离现有架构最近的一个，先做。

**信号来源（全部已有，不新增阈值）**：

| 裁决 | 触发状态（已有） | 动作 |
| --- | --- | --- |
| 减机动仓 | `suspected_breakdown`（确认窗口未走完/未确认的破位） | REDUCE 机动仓可卖部分 |
| 暂离观察 | `temporary_exit_watch`（MA20/平台破位但长周期未证伪） | REDUCE 机动仓 + 保留观察池标记 |

**执行动作**：

- G1-1 `panfeng/stop/actions.py`：`_ACTION_BY_STATE` 语义补全——`suspected_breakdown` 的裁决对象增加可执行的 `executable_quantity`（当前该字段只在 exit 路径填实）。
- G1-2 新增 `build_stop_reduce_items`（与 `build_stop_exit_items` 同构，`stop_exit.py`）：只合成**单一 `(role, strategy_id)` 组**的可卖数量；多组持仓 fail-closed 交人工（继承 `heartbeat.py:1830` 不拆单原则）。合成的候选带 `source: position_stop_reduce`，动作 `reduce`，替换同 symbol 常规候选并前置（与退出同法，防卖单落错 role 组）。
- G1-3 `v2_pipeline.py` 接线：`stop_rulings` 处理块在 exit 合成后追加 reduce 合成；`reduce` 动作计划走既有预算链（`budget.py:294` 卖出分支已支持）。
- G1-4 报告与界面：`execution_plan.reason_codes` 带 `position_stop_reduce` + 状态名；dashboard 决策页标注动作来源。
- G1-5 测试（红灯先行）：状态注入 `suspected_breakdown` → paper_round 回放出 REDUCE 卖单；多组持仓 → fail-closed 留记录；与 EXIT/ADD 同 symbol 冲突 → 优先级正确。

**验收**：真实数据回放中，历史上出现过 `suspected_breakdown` 的持仓日，回放产出 REDUCE 计划且结算后持仓减少、账本一致；全量 pytest 回归绿。

### 目标 G2：止盈（结构性，两条线）

> **落地说明（批次 66，G2a）**：已完成移动止损线（G2a）——`StopPolicy` 新增可选
> `trailing_reference` / `trailing_activation`，`evaluate_trailing_stop_raise` 严格按
> `warning_price → structural_stop → disaster_stop` 顺序只上移不下移并量化至 `0.0001`；
> 新增迁移 `025_stop_policy_adjustments.sql`（按当前开仓生命周期 `min(lot.executed_at)` 隔离）；
> `heartbeat.py` 仅在 `session == "close"` 时评估并持久化，后续跌破走既有自动 `EXIT` 通道；
> 看板新增只读 `GET /api/v2/account/stop-adjustments` 与 `PaperPage`「止损线轨迹」卡片。详见
> `docs/v2/implementation-plan/end-to-end/32-batch-66-trailing-stop-raise.md`。
>
> **落地说明（批次 67，G2b）**：已完成高位走弱兑现减仓（G2b）——新增 `panfeng/automation/profit_reduce.py`，
> 复用既有信号归并为 4 个独立走弱证据族（`momentum` / `volume_price` / `intraday` /
> `risk_or_sector`，`top_structure` 与 `high_volume_stalling` 同族不重复计数）；
> 浮盈 + 高位上下文 + ≥2 族走弱时仅对单一机动仓组按动态整手 `ceil(lots * (fam-1) / 3)`
> 减仓（单手全出），`classification` 保持 `hold_manage`，核心仓不动、混组 fail-closed。
> 详见 `docs/v2/implementation-plan/end-to-end/33-batch-67-profit-reduce.md`。

**目标陈述**：让浮盈得到保护与兑现。**明确不做固定百分比/目标价止盈**（与五年回测结论相悖），只做两类结构动作：

- **2a 移动止损线（浮盈保护）**：结构线跟随持有周期参考线上移。现有 `structural_stop = planned_invalidation`，回退 MA20/MA60——当参考线高于当前结构线且持仓浮盈时，`adjust_stop_policy` 上移 `structural_stop`（只上移不下移的硬规则已存在），后续跌破即走现有 confirmed_breakdown → 自动 EXIT。**不新增状态机状态，不新增判定，只是让既有线跟随结构。**
- **2b 兑现减仓（高位走弱）**：触及压力位/前高后出现走弱证据组合（`docs/v2/signal-conflict-and-divergence.md` 已定义的「加速高位 + 顶背离 + 跌破 VWAP → 禁止新增，减机动仓」等分歧组合），合成 `reduce` 动作。证据模块（背离、VWAP、放量）均已存在，只做组合裁决与候选合成，不发明新指标。

**执行动作**：

- G2-1 `StopPolicy` 增加预定义 trailing 规则字段（`policy.py` 文档已预留「pre-defined trailing rule」语义）：`trailing_reference`（ma20/ma60/结构位）+ 启用条件（浮盈阈值以**结构证据**表述，如收盘价站上压力位）。参数在开仓计划派生，写入 policy，不允许运行时临场拍数。
- G2-2 `heartbeat.py` 止损策略构造处（`:1559`）：满足 trailing 条件时调用 `adjust_stop_policy` 上移并持久化审计记录（`StopPolicyAdjustment`）；同时上移 `warning_price` 保持线序。止损状态机照常判定——**移动止盈的执行动作就是既有 EXIT 通道，零新增执行代码**。
- G2-3 新增 `panfeng/automation/profit_reduce.py`：输入既有分歧/背离证据与持仓角色，输出 `reduce` 候选（机动仓优先，核心仓不动——遵守 5.2「不把减机动仓写成长期逻辑彻底失败」）；接入 `v2_pipeline` 与 `resolve_conflicts`。
- G2-4 测试（红灯先行）：trailing 上移只升不降、审计完整、跌破新线触发 EXIT；兑现减仓证据齐 → REDUCE 计划、证据缺 → 不合成（fail-closed）。

**验收**：用 12-17 以来真实持仓回放，至少覆盖一次「浮盈 → 线上移 → 回落触发自动卖出」与一次「高位走弱 → REDUCE」的完整链路；dashboard 能看到线的历史轨迹。

### 目标 G3：做波段（正 T / 反 T）—— ✅ 批次 69 已落地（2026-12-29，默认观察计数模式）

> **落地说明（批次 69）**：按「探针节奏离散撮合」落地——新增 `panfeng/automation/swing_t.py`、
> `panfeng/execution/swing_t_review.py`；`t1.py` 增补 `BuybackCommitment`；`broker.py` 支持
> `FILL_BASIS_PROBE`（`probe@HH:MM`，缺席 fail-closed `probe_bar_missing`）；`orders.py` 新增
> 可选 `expand_t_legs=False`（默认保持旧拒单契约）；`v2_pipeline.py` 默认
> `allow_swing_t_execution=False` 观察计数。详见
> `docs/v2/implementation-plan/end-to-end/35-batch-69-swing-t.md`。

> **定调（2026-12-28 老大拍板）**：A 股交易均为 T+1，唯有持有底仓（昨日或更早批次）才可做「T+0」——当日卖腿只能动 `sellable_quantity`（昨日及以前批次），当日买入的新仓位锁定、不可用于当日卖腿。这与既有账本语义完全一致（lot `is_sellable_at` / `RoleHolding.sellable_quantity` / `t1_locked`），无新增约束，写死为本目标前提。
>
> **路线修正（2026-12-28 二次评估）**：放弃「分钟级撮合引擎」设想，改为**探针节奏离散撮合**。已核实的现有原料：
> - 4 个盘中探针（9:35 / 10:30 / 13:30 / 14:30，`tools/a_share_intraday_probe.py`）抓分钟点并经心跳持久化进 `minute_bars`（探针子进程不开 DuckDB，单写者约束）；
> - 决策工件已带探针时点价：`v2_pipeline.py:1989` 以 `last_price` 构造 `MarketSession`；
> - T 计划构造器 `build_t_action_plan` 已存在（T+1 仓位状态 `build_t1_position`、费率同源 BudgetPolicy）；
> - 撮合层只差一个 **probe-basis 分支**：当日 intraday 决策按其工件内探针时点价成交（工件标注 `fill_basis: probe@HH:MM`），替代现行「当日决策按当日 close」。既有 close-basis 的 fail-closed 规则（`round.py:63`：半成品快照不得冒充收盘价）**不改语义、原样保留**，probe-basis 是显式新增的第三种基准，防前视性质相同——决策时点 = 成交时点，同一探针。
>
> 相比分钟级撮合引擎，改动量小一个数量级（撮合分支 + 工件标注 + 测试，估 ~150 行）。**仍待拍板的两项**：
> 1. **探针缺席处置**：automation 日志显示 9:35/10:30 槽位缺席频率不低（app 未开）。T 计划依赖探针在轨——缺席时计划**作废**（fail-closed，推荐）还是**顺延至下一探针**（价格漂移风险），须定规则；
> 2. **时点滑点披露**：BudgetPolicy 统一滑点 0.001 对 9:35 时点可能低估冲击成本，观察期内在复盘披露「探针时点成交 vs 后续走势」偏差，不单独建模。
>
> **优先级：四目标中最低**（顺序改为 G1 → G2a → G2b → G4 → G3）。理由：探针在轨率是运营前提，先让 G1/G2 持仓管理跑稳、攒探针在轨数据，再启 T。

**目标陈述**：对机动仓（`trading_position`）在探针节奏下做受控 T+0 波段，利用已有 T 腿执行底座。**波段只属于机动仓**：核心仓/波段仓不做 T（`stop/actions.py` 的 `t_allowed/reverse_t_allowed` 裁决字段按状态控制，波动结构未坏才允许）。

**动作语义（沿用契约）**：

| 动作 | 语义 | 触发 |
| --- | --- | --- |
| `positive_t`（正T） | 回踩支撑买入，冲高卖出同量 | 观察区条目（observation_zone 已物化 MA5/MA20 触及）+ 分时企稳证据 |
| `inverse_t`（反T） | 高位先卖机动仓，低价买回同量 | 兑现减仓证据（G2-3）成立且 `reverse_t_allowed` |

**执行动作**：

- G3-1 `buyback_commitment` 生产者：反T 计划强制携带买回承诺（数量、买回区间、时限），结算层校验未按期买回 → 复盘 anomaly（防「反T 做成半仓逃命」）。字段已存在，补执行计划与校验。
- G3-2 正T 产出：观察区条目从「纯展示 `no_auto_buy`」扩展出**显式 T 候选通道**（仅机动仓 + `t_allowed=true` + 分时证据齐），数量上限 = 机动仓可卖量（T 腿不放大净敞口）。
- G3-3 T 腿与止损共存序：`t1_locked` / 同 symbol 有 EXIT/REDUCE 裁决时 T 腿让位（`resolve_conflicts` 优先级已保证，补测试）。
- G3-4 测试（红灯先行）：T 腿开平配对结算、T+1 锁定约束、越权（核心仓 T / 状态禁止 T）被拒。

**验收**：真实分钟线回放中正T/反T 计划能走完撮合→结算→复盘全链，净持仓变动为零（T 腿自配对）。

### 目标 G4：加仓（ADD）—— ✅ 批次 68 已落地（2026-12-29，默认观察计数模式）

> **落地说明（批次 68）**：新增 `panfeng/automation/position_add.py` 并接入 `v2_pipeline.py`；
> 默认 `allow_position_add_execution=False`（仅观察计数，带 `position_add_observation_only`
> 不自动下单），放开实跑仍需拍板。保留 `loss_without_fresh_setup` 硬闸、总风险帽与
> `symbol_cap` 复核。详见 `docs/v2/implementation-plan/end-to-end/34-batch-68-position-add.md`。

**目标陈述**：盈利持仓在结构确认后的受控加仓。**放最后做**：α 薄于贝塔的环境里加仓是放大敞口，必须等 G1/G2 稳定、且有回放证据支持后再启用。

**触发语义（全部既有概念，不新增阈值）**：仅 `confirmed_entry` 分类 + 持仓浮盈 + 回踩结构位企稳（MA20/平台回踩不破并重新站回——即文档 5.1「波段仍可能延续，可作为接回观察区」）；`budget.py:337` 的「亏损且无新 setup 拒绝加仓」保留为硬闸。加仓条件清单沿用 `strategy_conditions`（SETUP_SPECS 投影，批次 43 已定）。

**执行动作**：

- G4-1 候选层 ADD 规则：对已有持仓且满足回踩企稳证据的标的产出 `add` 候选（单一 `(role, strategy_id)` 组，与原开仓策略一致）；无证据不产出。
- G4-2 预算复核：加仓数量受 `add` 既有预算分支约束（单笔风险预算、槽位、行业帽不变），加仓后单票敞口帽复核。
- G4-3 与减仓序冲突测试：同 symbol 浮亏 + 加仓候选 → `loss_without_fresh_setup` 拒绝路径回归。
- G4-4 测试（红灯先行）+ 真实回放验收。

**验收**：回放出现 ADD 计划，且被预算/状态机正确放行或拦截；上线后首月仅观察计数，不放开实跑（等老大点头）。

## 四、实施顺序与依赖

```text
Phase 1  G1 减仓通道      —— 纯接线，风险最低，先有「梯度地卖」
Phase 2  G2a 移动止损线   —— 浮盈保护（复用 adjust_stop_policy + 既有 EXIT 通道）
Phase 3  G2b 兑现减仓     —— 与 G1 共用 reduce 底座
Phase 4  G4 加仓          —— 回放验证后需老大点头才放开
Phase 5  G3 波段 T        —— 最低优先（2026-12-28 老大拍板降级）：探针在轨率是
                            运营前提，待 G1/G2 跑稳 + 缺席处置规则拍板后再启
```

每个 Phase 固定流程：**红灯测试 → 实现 → 全量回归（3751+ 基线）→ 真实数据回放 → dashboard 展示 → 更新进度 tracker**。禁止跳步宣称完成。

## 五、统一边界（所有 Phase 生效）

1. 一切动作走既有预算/执行/结算链，无旁路；费率唯一口径 `BudgetPolicy`。
2. 撮合口径不变：昨日 close 决策 → 今日开盘；当日 preopen/intraday → 当日收盘。
3. 多组 `(role, strategy_id)` 持仓的自动卖单维持 fail-closed 不拆单，留记录交人工。
4. 不做固定百分比止盈/止损外的新价格阈值；不引入总分系统；均线只作结构证据。
5. 不改 `configs/automation.yaml` / `watchlist.yaml`；扩池等账户级变更仍需老大点头。
6. 每个动作在 `execution_plan.reason_codes` 标注来源（`position_stop_reduce` / `trailing_stop_raise` / `profit_reduce` / `observation_zone_t` 等），复盘可归因。
7. 上线节奏：先虚拟仓观察计数 → 数据足够后按策略研究流程终审 → 放开实跑需老大点头。

## 六、与现有文档的关系

- 遵守 `docs/v2/position-management-and-monitoring.md` 的持仓动作语义（5.1–5.4）与「均线是观察层级」约束。
- 遵守 `docs/v2.1/position-stop-decision-module.md` 的止损状态机语义，不新增状态、不混淆裁决等级。
- 遵守 `docs/v2.1/README.md` 的 v2.1 边界；本文为设计定稿，实施以各 Phase 的批次文档与进度 tracker（`docs/v2/implementation-plan/end-to-end/07-hard-work-progress-tracker.md`）为准。
