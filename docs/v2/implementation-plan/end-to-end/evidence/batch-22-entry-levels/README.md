# 批次 22 — 入场区间接入生产链与「已错过低风险买点」（P1-5）

关闭两条：

- `TODO.md` 行 421：已远离 MA5 的强势票显示"已错过低风险买点"，不得扩大入场区间。
- `TODO.md` 行 418 的一半：不能让价格自行为买单开路。

起因是一个**阻塞级缺陷**，它是在为行 421 找落点时发现的。

## 1. 阻塞级缺陷：买入侧在生产链上永远拿不到入场区间

真实 signal input（`data/reports/automation/2026-09-23/.../signal-input-final.json`）的
行有 **74 个字段**，含 `close`、`ma5`、`ma20`、`low_20`、`high_20`、`prior_high_20`、
`distance_ma5_pct`、`distance_ma20_pct`、`rsi14`、`vwap_20`、`invalidation_price`、
`pressure` —— **但没有 `entry_band`，也没有 `no_chase` / `chase_forbidden_above`**。

而 `v2_pipeline.py` 里**没有任何地方计算入场区间**：`compute_risk_levels`
（`panfeng/risk/levels.py`）一直存在，却只被**已退役的 v1 规则扫描器**
（`panfeng/strategies/rules.py`）调用。

后果：`ActionPlan` 每次都以 `required_action_levels_missing` 拒绝买入动作 ——
**买入侧在生产链上是死的**，而且失败得"很有道理"，看起来像风控在正常工作。

这与批次 12 修的状态机缺口是同一类：**代码写了，生产链没调用**。

## 2. 修复：把 `compute_risk_levels` 接进候选构造

在 `build_v2_candidates_from_signal_input` 里，行 → 候选时补上派生出的
`entry_band` / `chase_forbidden_above` / `no_chase` / `missed_low_risk_entry`。

两个口径上的决定：

- **行里显式给了 `pressure` / `invalidation_price` 就用行里的**，不覆盖成派生值。
  行是风险层实际评估过的东西，用派生值顶掉它会让报告与产生它的评估互相矛盾。
- **`no_chase` 用原有算法**（`distance_ma20_pct >= 8` 或 `rsi14 >= 80`），不新造阈值。

## 3. 「不得扩大入场区间」：两个数不一样，差别就是守卫

`levels.py` 现在同时给出两个值，而它们**故意不相等**：

| 字段 | 值 | 含义 |
|---|---|---|
| `entry_band.high` | `min(close, anchor * 1.02)` | 被现价**夹住**，不会要求高于今天市场给的价 |
| `chase_forbidden_above` | `anchor * 1.02`（**不夹**） | 计划的**结构上沿** |

这是"不追高"能成立的原因。当价格已经跑过计划：

- 区间上沿**留在计划放它的地方**；
- 现价位于 `chase_forbidden_above` **之上** → 契约加入 `chase_forbidden` → 不可执行。

如果两个值都夹住，区间就会跟着价格一起上移 —— 那恰恰是产品要求我们拒绝的"扩大入场
区间"。

### 真实字节上的验证

```
000603.SZ  setup=watch_or_reject   band=None                        chase=35.8841  price=33.78
002185.SZ  setup=trend_reclaim_vwap band={low:16.5795,high:17.0819} chase=17.0819  price=18.37  no_chase=True
```

`002185.SZ` 的现价 18.37 **高于**其结构上沿 17.0819，而区间上沿仍停在 17.0819 ——
**没有被拉高去够价格**。这正是要钉住的行为，测试直接用不等式断言它，而不是去读实现。

## 4. 「已错过低风险买点」的判定

```python
MISSED_LOW_RISK_ENTRY_MA5_PCT = 5.0
missed_low_risk_entry = distance_ma5_pct >= 5.0
```

**阈值不是新造的**：5.0 是本仓库已经用作"已远离 MA5"的那个值 ——
`setup_evaluator` 的 `overextended_or_vwap_lost` 检查用的就是它。同一个条件在全仓库
用一个数字描述，而不是两个会各自漂移的数字。

语义边界（都写了注释和测试）：

- 这**不是卖出信号**，也**不是否定研究论点**。它只说：**入场**不再是风险定义的那个入场。
- 因此它是**标注而非否决**（初版误做成阻断 blocking reason，review 后修正）。

**为什么不能做成否决**（review 发现）：买入被拒当且仅当 `close >= anchor*1.02`
（`chase_forbidden`），所以"价格不在计划位置"已由禁追位精确承担。额外加的否决**只在
区间本身仍然有效时**才起作用——例如 MA5=10 / MA20=11 / 价 10.8：距 MA5 +8% 但仍低于
MA20*1.02，这是**回踩修复形态而非冲高**，否决它是错的。文档的动词是"显示"+ "不得扩大
入场区间"，不是"不得买入"。
- `distance_ma5_pct` 缺失时判定为 `False` —— 没有证据不等于"买点没了"。

## 5. 一个被顺手明确的边界：价格在锚下方时不生成区间

`compute_risk_levels` 原本就会在 `high <= low` 时返回 `None` 区间。价格低于锚时，
"在支撑附近买入"会变成"在市场价上方买入"，所以**没有区间**才是诚实的答案 ——
编一个出来是个没人能成交的价位。这条现在被测试明确钉住了。

## 6. 测试（`tests/test_entry_levels_in_chain.py`，18 条）

- **区间本身**：按 setup 取锚（pullback→MA5、breakout→前高、其余→MA20）；
  `chase_forbidden_above` 是**未夹**的结构上沿而 `entry_band.high` 被现价夹住；
  价格跑过计划时区间保持未扩大（不等式断言）；价格低于锚时不编造区间；
  缺 close 时两者皆不可用。
- **规则**：距 MA5 达阈值 → 标记；接近 MA5 → 不标；距离缺失 → 不标（不是"没了"）。
- **接线**：行 → 候选带上区间与结构上沿；行里显式价位**赢过**派生值；跑飞的行到达候选
  时已被标记。
- **真实字节**：`test_the_shipped_signal_input_now_yields_entry_levels` 直接读随仓库
  发布的 `signal-input-final.json`，断言每个候选都有可被拒绝的结构上沿，且
  **区间上沿从不超过结构上沿、也不超过跑飞的现价**。
- **契约层**：价格高于禁追位 → `chase_forbidden` 且不可执行；区间内 → 不受影响。
- **生产链**：`missed_low_risk_entry` 阻塞买入且理由可审计；普通候选不受新理由影响；
  跑飞现价端到端被拒；**旧有的"缺区间"守卫没有被新理由削弱**。

## 7. 门禁

- `pytest` 全量 **1983 passed**（本批次新增 18 条）、零失败
- `ruff` 全清、`mypy` 全清（含新增测试文件）

> 说明：全量验证在**其他线程开始一轮 `SourceGate` → `SourceGateVerdict` 的半程重命名
> 之前**完成，该重命名暂时打断了 `panfeng.automation` 的导入链。本批次的三个文件与该
> 重命名无关，提交时用路径限定只带自己的改动。

## 8. 保留缺口（诚实标注）

- **行 418 的「观察区」产物仍缺**：本批次保证"价格不在计划区间内就不能自动生成买单"
  （`chase_forbidden`），但把"触及 MA5/MA20/平台"本身**物化成一个观察区条目**还没有做，
  "平台"概念也仍不存在。该条 TODO 保持未勾。
- **`no_chase` 与 `missed_low_risk_entry` 是两条独立理由**：前者基于 MA20 距离与 RSI，
  后者基于 MA5 距离。它们可以同时成立，目前不相加、不互相推导。
- **未跑真实心跳**：验证用的是随仓库发布的冻结 signal input 字节，不是一次新的收盘运行。
