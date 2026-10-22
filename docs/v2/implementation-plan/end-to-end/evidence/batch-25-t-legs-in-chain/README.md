# 批次 25 — 两腿 T 接入生产链（P1-2 / P1-4）

关闭 `TODO.md` 行 335，行 334 部分关闭。

## 1. 之前：T 永远到不了腿

`positive_t` / `inverse_t` 候选一路走到预算，被 `propose_budget` 用
`t_action_execution_legs_required` 一律拒绝 —— 两腿从未被规划，报告说不出这个 T 到底
做什么，TODO 要求"验证现金、暴露和失败腿补偿语义"时**没有东西可验**。

两腿状态机（`t1.py` 的 `build_t_action_plan` / `TExecutionState`）早已实现并有 27 条
单元测试，但与批次 12 的状态机、批次 24 的执行计划一样：**代码写了，生产链没调用**。

## 2. 修复：在链上规划两腿

风险裁决步骤里，动作若是 T 且账户已接入，就用**真实账户状态**规划两腿：

- `build_t1_position(snapshot, symbol)` 给出可卖/锁定/可用现金；
- `sellable_core` 从持仓的角色维度取出 —— **核心可卖部分在配腿之前就被扣除**，与
  "trading 卖出不消费 core 批次"（P1.1.a）是同一条规则，只是应用到 T 的规划而非成交；
- 拒绝 → 具体理由进入 blocking reasons，fail-closed
  （`missing_sellable_base` / `insufficient_cash` / `suspended` / `invalid_buy_levels`）；
- 成功 → 腿写入候选（进报告），买入腿数量交给预算确认资金。

三套次日方案只推导一次（供 T 配腿与执行计划投影共用），推导两次就会让两者有机会
互相矛盾。

## 3. 预算侧：T 是什么，预算就怎么核

两腿同尺寸、同会话：买入腿抽走现金，卖出腿当天还回来，所以**全日净暴露变化为零**，
真正的问题是账户能否在卖出腿结算前垫付买入腿。

- 无腿的 T → 仍拒绝（`t_action_execution_legs_required`），行为与之前一致；
- 有腿的 T → 按**买入腿数量**核准，`cash_delta` 为买入腿流出，
  `exposure_delta = 0`（净额为零 —— 在这里抬高暴露会把账户当天持有的数量重复计一次）；
- 现金减去硬性风险保留额仍不够买入腿 → `t_action_insufficient_cash` 拒绝。

`build_t_action_plan` 内部已用 `_affordable(state.available_cash)` 把买入腿封顶过一次，
预算的职责是**确认资金**，不是重新推导计划 —— 两道检查，不是一道。

## 4. 测试（`tests/test_t_legs_in_chain.py`，8 条）

链上：
- 有底仓的 positive T 报出两腿：先买后卖、同尺寸、现金先出后进
- 预算按买入腿核准、`exposure_delta = 0`、现金流出
- 平仓账户 → `missing_sellable_base`，动作与执行计划都不可执行
- **300 core + 800 trading 并存时，配腿只用 800**（总可卖 1100，core 被先扣掉）
- 现金不够一手 → `insufficient_cash`（账户以 4600 买入 500 股@9 剩 100，再买一手@10
  不够 —— 快照 setup 本身就要能成立，否则账本连初始交易都拒绝）

预算单元：
- 无腿仍拒绝；有腿按腿数核准且净暴露为零；现金不足（低于保留额）拒绝

既有预算/两腿状态机/执行计划测试全部通过、未改动。

## 5. 门禁

- `pytest` 全量 **2032 passed**、零失败（本批次 +8）
- `ruff` / `mypy` 全清

## 6. 保留缺口（诚实标注）

- **失败腿补偿语义未做**（行 334 的剩余部分）：`TActionPlan.second_leg_risk` 记录了
  `SECOND_LEG_UNFILLED`，但当第二腿真的未成交时，现金/暴露的**补偿核算**（第一腿
  已成交的持仓如何入账、踏空如何记录）尚未接进链上 —— 那是 P2-7 复盘计量的范围。
- 反 T 的链上路径与正 T 对称（同为 T 分支），但本批次的测试只对正 T 做了端到端验证；
  反 T 的分类与拒绝语义由 `test_t_action_classification.py` 的 14 条覆盖。
