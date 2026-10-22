# 首次全口径真实运行观察（2026-10-12 close）

run: `2026-10-12-close-20261012T095700000000Z`（paper-account-001 绑定、refresh=none）。
结果：`status=completed` / `decision_status=ready` / `failed_layer=null` / `errors=[]` / 8 候选 / 0 动作。

## 新口径首次真实生效的可观测点

1. **correlation_id 板块兜底生效**：8 个候选全部携带板块指数桶
   （885552.TI / 885756.TI / 885530.TI / 886044.TI）——不再是 symbol 回退。
2. **minute_bars 首次真实落库**：12 标的 × 480 分钟（09:30–15:00 全日），
   来自当日 preopen/intraday/close 多次运行的 sidecar 同键覆盖，内容幂等。
   空壳表正式成为证据管道。
3. **费率/滑点/参与率管道活跃**：`account_constraints` cash 100000 /
   reserve 10000 / risk_budget 2000；`601899.SH` 产出 `desired_quantity=1800`
   （费率感知 sizing 路径走通）。
4. **fail-closed 正确**：全市场急跌日（板块指数 −2.6%），7/8 候选
   `breakdown(stage_confirmed)`（收盘破 20 日低 = tier1 决策失效位即时触发，
   合法）；全部 watch_only / no_action，`candidate_not_today_actionable` 门禁在列。
5. **probe 双源门禁照常工作**：2 个 probe `validation.status=conflict`
   （000603 高点差 1.03% > 0.15%）→ `allowed_for_signal=false`，不进信号。

## 观察到的非缺陷但值得知道

- `desired_quantity=1800` 出现在 breakdown（watch_or_reject）候选上：sizing
  在 setup 求值前对全部绑定候选统一运行，最终动作仍被
  `budget_action_has_no_budget_leg` 正确拒绝——数字是噪声不是风险，但若嫌脏
  可把 sizing 挪到 setup 通过之后（留观，不动）。
- 当日无任何候选进入可逆阶段：与 2026-09-23 的观察一致——急跌日结构层
  fail-closed 是设计行为。
