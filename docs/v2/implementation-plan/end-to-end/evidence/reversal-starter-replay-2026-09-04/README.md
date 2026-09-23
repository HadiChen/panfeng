# 「0 动作」根因诊断 + `REVERSAL_STARTER` 真实重放（2026-09-04）

2026-09-23 收盘运行得到 `status=completed` / `decision_status=ready` / `failed_layer=null`
/ `final_actions=0`。本目录记录对「为什么是 0 动作」的完整追查，以及一次**带有账户绑定的
真实重放**——它证明链路能产出开仓意图，同时暴露出真正卡住「第一笔可执行交易」的三个堵点。

## 1. 结论先说

`0 动作` **既不是"策略层空"，也不是"数据层空"**。真实原因是：

> **2026-09-23 那天，自选池里没有任何标的进入可逆阶段（`prelaunch_turn` / `compression_turn`）。**

当天 8 个候选的结构分布是 `downtrend`×5、`breakdown`×1、`prelaunch_turn`×1、
`trend_reclaim`×1。唯一的 `prelaunch_turn` 是 `002156.SZ`，它被合法门禁
`condition_failed:ma60_slope_not_accelerating_down`（ma60 斜率 −0.296 ≤ −0.25）拒掉；
唯一的 `trend_reclaim` 是 `002185.SZ`，它需要盘中字段，被
`missing_required:intraday_vwap,new_low_15m,new_low_30m` 卡住。

**反例证明**：2026-09-04 的 `002837.SZ` 处于 `prelaunch_turn`，`REVERSAL_STARTER` 直接产出
`setup_status=signal` + `resolved_action_type=open`。同一套代码、同样的规则。

## 2. 全历史扫描：`REVERSAL_STARTER` 有大量可命中切片

对 `daily_bars`（`source=hithink`、`adjust=forward`，20 个标的、2022-01-04 ~ 2026-09-23）
逐日重算 MA/斜率/收敛度并跑 `classify_structure`：

| structure_stage | 计数 |
|---|---|
| downtrend | 8318 |
| trend_extension | 1462 |
| trend_reclaim | 871 |
| **prelaunch_turn** | **454** |
| base_building | 47 |
| **compression_turn** | **29** |

其中 **290 个 (标的, 日期)** 同时满足 `REVERSAL_STARTER` 的全部日线必需条件
（`ma60_slope > -0.25`、`ma20_slope >= -0.10`、`ma5_slope > 0`、`close >= min(ma5,ma20,ma60)`）。
被拒的 193 条**全部**卡在同一处：`ma60_slope > -0.25`。

`2026-06-01` 之后仍有 **13 条**通过，其中包含 `2026-09-04 002837.SZ`——恰好是
`universe_snapshots` 唯一有快照、且批次 8 已回放过的近期交易日。

> 这一条同时修正了此前的两个误判：
> ①「`REVERSAL_STARTER` 结构性无法命中」——不成立，它有 290 个历史切片；
> ②「0 动作主因是 `minute_bars` 表无落库路径」——不准确。`REVERSAL_STARTER` 的 required
> 全是日线字段（`intraday_not_making_new_low` 是 `required=False`），盘中字段只影响
> `trend_reclaim_vwap` / `breakout_follow` 一族。

## 3. 真实重放：2026-09-04（带 `paper-account-001` 绑定）

```bash
$PY tools/heartbeat.py --date 2026-09-04 --session close --refresh none \
  --generated-at 2026-09-04T15:35:00+08:00 \
  --run-id 2026-09-04-close-20260904T073500000000Z --format json
```

产物：本目录 `2026-09-04-close-20260904T073500000000Z/`（heartbeat/signal-input/probes）
与 `v2-report-2026-09-04-close-20260904T073500000000Z/report.json`。

### 3.1 产生了开仓意图

`final_actions[0]`：

| 字段 | 值 |
|---|---|
| `action_type` | `open` |
| `setup_type` | `reversal_starter` |
| `structure_stage` | `prelaunch_turn` |
| `classification` | `starter_only` |
| `candidate_id` | `002837.SZ:2026-09-04:reversal_starter` |
| `risk_overlay` | `distribution_warning` |
| `current_price` | `62.88` |
| `invalidation` | `52.59` |
| `executable` | **`false`** |

### 3.2 为什么仍然 `executable=false`

`reason_codes = ["high_volume_stalling", "portfolio_resolution_pending", "required_action_levels_missing"]`。
逐条定位（**三条都是 fail-closed 的正确行为，不是 bug**）：

1. **`portfolio_resolution_pending`** —— `errors` 末条给出精确原因：
   `portfolio_resolution_failed: account snapshot is later than the decision time;
   import an account snapshot that is not from the future`。
   `paper-account-001` 的快照是 `2026-09-22`，而本次决策时刻是 `2026-09-04`——
   快照来自"未来"，被防未来数据泄漏的护栏拒绝。这是**回放历史日期特有的问题**，
   实时运行（快照 ≤ 当天）不会触发。
2. **`required_action_levels_missing`** —— `entry_band` 为 `null`。按 TODO 第 225 行
   （已勾选）"完全无有效盘中价格时只能生成条件触发计划，不能写成当前可成交"，
   没有盘中确认价就不给可成交区间。本次探针全部 `stale`（见下），所以没有入场区间。
3. **`high_volume_stalling`** —— 风险层判定的放量滞涨，属软性降级。

### 3.3 探针为何全部被拒

12 条 `probe_artifact_rejected`，每条的 `validation.status = "stale"`，
`note = "source returned a different trading date than requested"`。
根因：`--refresh none` + 历史日期，探针抓到的仍是**当前（09-23）**的分钟数据，
与请求的 `trade_date=20260904` 不一致 → fail-closed 拒绝（正确）。

## 4. 真正卡住「第一笔可执行交易」的三个堵点（按可修复性排序）

1. **盘中双源校验粒度过粗（唯一可工程修复的）**
   `tools/a_share_intraday_probe.py::cross_validate` 用
   `last_diff_pct <= 0.05 and high_diff_pct <= 0.15 and low_diff_pct <= 0.15`
   一刀切；任一项超标即整条 artifact 判 `conflict`。
   实测 2026-09-23 的 6 个 conflict 标的，**`last_diff_pct` 全部为 `0.0`**（两源收盘价
   完全一致），冲突**全部**由日内 `high/low` 触发。而下游真正消费的是
   `vwap` / `last_above_vwap` / `made_new_low`——这三项在两源上完全一致。
   全库 183 个 probe 工件：`available` 62、`single_source` 77、`conflict` 43。
   ⚠️ 改它属于**门禁粒度**变更，会触碰 TODO 第 136 行（`diverged/conflict` 阻断升级）
   与第 144 行红线（禁止为出信号放宽门禁）——**需要老大拍板，不单方面改**。
2. **回放历史日期时账户快照"来自未来"** —— 只影响历史回放；实时运行无此问题。
3. **`ma60_slope > -0.25` 门禁** —— 全历史 193 条 turn 命中被它拒。它是机制合法的
   技术门禁，是否"偏严"需要单独的阈值论证，不宜轻动。

## 5. 复现

```bash
PY=/Users/huadi/opt/anaconda3/envs/panfeng/bin/python
# 全历史 turn 扫描
$PY - <<'PY'
import duckdb, pandas as pd, sys; sys.path.insert(0, ".")
from panfeng.indicators.ma import moving_averages, moving_average_slopes, convergence_score
from panfeng.regime.structure import classify_structure
from panfeng.contracts import StructureStage
con = duckdb.connect("data/panfeng.duckdb", read_only=True)
df = con.sql("select thscode,trade_date,close from daily_bars "
             "where source='hithink' and adjust='forward' order by 1,2").df()
# 逐标的向量化算 MA/斜率/收敛度 → 逐日 classify_structure → 统计 stage 与 turn 命中
PY
# 重放（需 paper-account-001 快照日期 ≤ 目标日期，否则见 3.2 第 1 条）
```

## 6. 本目录不包含什么

- 不含任何对 `configs/automation.yaml`、`configs/watchlist.yaml` 的改动。
- 不含对门禁阈值的改动——第 4 节第 1 条只做了**定位**，未动代码。
- 产物已从 `data/reports/` 移入本目录，生产目录无残留。
