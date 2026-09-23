# probe 门禁粒度修正：从「整条 artifact 连坐」到「按被消费字段判定」

**日期**：2026-09-23
**类别**：契约演进（经老大拍板，非单方面放宽）
**触发**：「0 动作」阻塞链的**第二环** —— 修好第一环（策略层/结构层）也不够，
probe 的 `conflict` 会把从未被消费的字段变成被消费字段的否决票。

---

## 1. 问题：一个从未被消费的字段否决了被消费的字段

`tools/a_share_intraday_probe.py::cross_validate` 用**整体合取**判定：

```python
ok = last_diff_pct <= 0.05 and high_diff_pct <= 0.15 and low_diff_pct <= 0.15
"status": "available" if ok else "conflict"
```

而下游 `panfeng/automation/signal_input.py::_intraday_features_from_artifacts`
**只消费四个字段**：`vwap`、`last_above_vwap`、`new_low_15m`、`new_low_30m` ——
**完全不读 `high` / `low`**。但它要求上游 `validation.status == "available"`，
于是 `high/low` 一超标，整条 artifact 被 `continue` 掉。

**2026-09-23 实跑证据**：8 个 probe 工件里 6 个 `conflict`，
它们的 `last_diff_pct` **全部为 0.0**（两源收盘价一模一样）、
`vwap` 两源完全相同（`002185.SZ` 都是 `18.2149`）、
`last_above_vwap` 与 `made_new_low` 两源一致 —— 冲突**全部**由日内极值那约 0.16% 触发。

后果：`TREND_RECLAIM_VWAP` 的三个 **required** 字段
（`intraday_vwap` / `new_low_15m` / `new_low_30m`，见
`panfeng/strategies/setup_evaluator.py` 的 `SETUP_SPECS`）永久 `missing_required`，
该策略**结构性不可触发**。同理波及 `MA_PULLBACK_CONFIRM`、`BREAKOUT_FOLLOW`。

**这是粒度错误，不是阈值错误。** 阈值一个都没动。

---

## 2. 契约边界：什么被改了，什么绝对没动

| 项 | 状态 |
|---|---|
| `last` / `high` / `low` 的 0.05% / 0.15% / 0.15% 阈值 | **未动** |
| 整体 `status` 与 `allowed_for_signal` 的判据与语义 | **未动**（`conflict` 时仍为 `False`） |
| 来源缺失 / 时间不在交易时段 / 日期不一致 / ETF 落后 → 拒绝 | **未动**（TODO 144 四条款全部保留） |
| 单源 / 无源 / 窗口不对齐 → 拒绝且不给字段级白名单 | **未动**（fail-closed 保持） |
| 新增：`validation.field_status` 逐字段报告两源可比性 | **新增**（可选键，向后兼容） |
| 消费侧：行级门禁改为按被消费的四个字段判定 | **改动** |

`field_status` 的每个判据都**照搬现有消费侧代码**（`_intraday_features_from_artifacts`
L1597–1618 的 vwap 0.15% / 布尔一致 / 窗口一致），没有引入任何新标准。

**TODO 136「conflict 阻断升级」未被违反**：该条约束的是 P0-3 的**来源闸门**
（`panfeng/data/source_status.py::SourceGate`），与 probe artifact 的
`validation` 是两套独立机制。本次改的是后者。

---

## 3. 改动清单

| 文件 | 改动 |
|---|---|
| `tools/a_share_intraday_probe.py` | 新增 `_field_status()` 与三个阈值常量；`cross_validate` 返回体追加 `field_status`（仅在双源且窗口对齐时出现） |
| `panfeng/reports/snapshot.py` | `_validate_probe_validation` 允许并校验 `field_status` 形状（**恰好** 7 键）；`_validate_probe_root` 重算比对（工件自洽）；`_validate_probe_source` 返回的 summary **补齐** `vwap` / `last_above_vwap` / `windows` |
| `panfeng/automation/signal_input.py` | 新增 `_INTRADAY_CONSUMED_FIELDS` 与 `_intraday_confirmation_allowed()`；`_intraday_gate_from_artifact` 与 `_intraday_features_from_artifacts` 改为按字段判定 |

**为什么必须同时补 `_validate_probe_source` 的返回**：`cross_validate` 的入参契约
在生产路径（`_summarize_aligned_sources`）与校验路径（snapshot 重新解析）上必须一致。
校验路径原本只回传 `source/date/last/high/low` 五个键，字段级判定必然与 payload 对不上
—— 那是「工件自洽」校验的假阳性。两个 round-trip 测试正是因此暴露了它。

---

## 4. 真实数据验证

### 4.1 2026-09-23 实跑 8 个 probe 工件

| thscode | 旧 status | 新 status | 被消费字段 | field_status 明细 |
|---|---|---|---|---|
| 000426.SZ | conflict | conflict | **全可用** | high=conflict，其余 available |
| 000603.SZ | conflict | conflict | **全可用** | high=conflict，其余 available |
| 002156.SZ | conflict | conflict | **全可用** | high=conflict，其余 available |
| 002185.SZ | conflict | conflict | **全可用** | high=conflict，其余 available |
| 600183.SH | conflict | conflict | **全可用** | high=conflict, low=conflict，其余 available |
| 600584.SH | conflict | conflict | **全可用** | high=conflict，其余 available |
| 159516.SZ | available | available | 全可用 | 全 available |
| 159652.SZ | available | available | **有阻断** | `new_low_15m=conflict`、`new_low_30m=conflict` |

- 6 个 conflict 标的的**被消费字段全部转为可用** → `TREND_RECLAIM_VWAP` 等策略
  的三个 required 字段可以拿到值。**顶层 status 仍是 conflict，未放松。**
- `159652.SZ` 是**加严**：两源 `last=1.547`、`vwap=1.5493`、`above=False` 完全一致，
  但 `made_new_low` **一源 False 一源 True**。旧逻辑下下游 `_same_known_bool`
  同样会拒（拒绝点更晚），新逻辑在门禁处就挡住 —— **下游结果不变，
  且证明字段级判定有真实辨别力，不是万金油**。

### 4.2 全库 183 个 probe 工件：证明本次改动对 status 零影响

用 `git show HEAD:tools/a_share_intraday_probe.py` 取改动前版本做对照：

| 对照 | 数量 | 判读 |
|---|---|---|
| HEAD 版重算 ≠ 新代码重算（status） | **0** | 本次改动**未改变** status 判据 |
| 存储值 ≠ 新代码重算（status） | 20 | 历史 artifact 陈旧（`f113d16` 改过极值计算），**改前就存在** |

被消费字段判定分布：全可用 74 / 有阻断 5 / 无字段级白名单 104
（后者为单源 77 + 窗口不对齐等不可比形态，一律回退旧逻辑）。

---

## 5. 变异测试（验证测试的辨别力）

「修好后能过」不等于「修好了」。四组变异全部被精确捕获：

| 变异 | 目标测试 | 结果 |
|---|---|---|
| `EXTREME_DIFF_PCT_TOLERANCE` 0.15 → 0.25（放松极值门禁） | `test_cross_validate_exposes_field_level_status_without_relaxing_the_top_gate` | **FAILED** ✓ |
| `VWAP_DIFF_PCT_TOLERANCE` 0.15 → 1.0（放松 vwap 门禁） | `test_cross_validate_marks_a_genuinely_divergent_consumed_field_as_conflict` | **FAILED** ✓ |
| 消费侧忽略 `field_status`（永远回退整体 status） | `test_build_signal_input_uses_intraday_features_when_only_extremes_diverge` | **FAILED** ✓ |
| 字段级判定变万金油（conflict 也当 available） | `test_build_signal_input_still_blocks_when_a_consumed_field_diverges` | **FAILED** ✓ |

---

## 6. 新增测试

`tests/test_a_share_intraday_probe.py`（+6）：
- 字段级白名单出现，且顶层 `status` / `allowed_for_signal` 维持原判
- 被消费的数值字段（vwap）真分歧 → 报 conflict
- 被消费的布尔字段（made_new_low）两源不一致 → 报 conflict
- 全一致 → 全 available
- 窗口不对齐 / 单源 / 无源 / 日期不符 → **不给**字段级白名单（fail-closed）

`tests/test_signal_input_builder.py`（+2）：
- 极值分歧但被消费字段一致 → 行拿到 intraday 特征、`gates.intraday.allowed=True`
- 被消费字段真分歧 → 行仍 `unknown`、gate 仍拒绝

---

## 7. 生效条件与后续

- `field_status` 是**可选键**：旧 artifact（无此键）自动回退到旧逻辑，
  已冻结的历史证据不被追溯重解释。**本次改动不会改变既有 evidence 的判读。**
- 端到端生效需要**重新抓取当天 probe**（生成带 `field_status` 的新工件）。
  下一次每日推进即自然生效。
- 未做（不属本次范围）：`minute_bars` 落库路径、策略注册 0/9（TODO P0-4）。
  0 动作的主因仍在策略注册，本次只是拆掉了盘中字段侧的连坐。
