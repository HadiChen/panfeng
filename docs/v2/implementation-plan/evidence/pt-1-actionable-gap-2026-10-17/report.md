# PT-1 诊断：`today_actionable` 历史 0 次的根因

> 编写：狗蛋，2026-10-17。所有数字均由当日代码/工件实测得出，方法见文末「复现方式」。
> 对应 `docs/v2/implementation-plan/paper-trading-landing-plan.md` 的 PT-1。

## 结论（先看这个）

**不是"规则严格到不出信号"，也不是"防线设计错误"，而是三件事叠加：**

1. **日线入场规则确实会触发** —— 回放窗口 22 个交易日里触发 **80 次**，触发的全是 walk-forward
   已验证正期望的分支（`range_ma5_pullback` 75 + `trend_breakout_pullback` 5）。
2. **这 80 次 100% 被盘中确认门禁降级**成 `tomorrow_confirm`（reason `intraday_confirmation_missing`）——
   这就是 `today_actionable` 历史 0 次的直接原因。
3. **现在的门禁已经能放行**（今天收盘轮 12 个 probe 中 **7 个 `allowed=True`**）。09-24 以来
   **日线规则本身一次都没触发**：4 板块全 `retreat`、8/8 结构 `breakdown`、`market_state=weak`。

一句话：**门禁曾经堵死、现在已通；眼下卡在市场环境。**

## 一、回放事实

走生产代码路径（`tools.signal_scan.load_input` + `panfeng.strategies.rules.scan_records`，
不是另写一套判定），回放 `data/reports/automation/**/signal-input-*.json`：

| 项 | pre 工件 | final 工件 |
|---|---|---|
| 工件数 | 122 | 123 |
| 覆盖交易日 | 22（2026-08-28 ~ 2026-10-16） | 同 |
| 特征行 | 1960 | 同 |
| 分类分布 | reject 400 / watch_only 130 / tomorrow_confirm 80 | reject 405 / watch_only 130 / tomorrow_confirm 80 |
| intraday gate 状态 | unavailable 610 | unavailable 506 / **available 109** |

`pre` 阶段没有 probe 是设计使然（probe 在 scan 之后跑），所以 pre 的 intraday 恒 unavailable。
**final 工件里 intraday 已有 109 次 available —— 说明盘中确认通路是活的。**

### 规则触发按日期分布（final 口径）

| 交易日 | 入场规则触发 | 因盘中缺失降级 |
|---|---|---|
| 2026-08-28 | 57 | 57 |
| 2026-08-31 | 11 | 11 |
| 2026-09-01 | 4 | 4 |
| 2026-09-04 | 3 | 3 |
| 2026-09-21 | 3 | 3 |
| 2026-09-23 | 2 | 2 |
| **合计** | **80** | **80** |
| 2026-09-24 ~ 2026-10-16（15 个交易日） | **0** | 0 |

## 二、门禁为什么曾经堵死（三个已变化的原因）

1. **源组合不是现在的口径**：历史 probe 的两源是 **tencent + eastmoney**，而门禁要求
   `frozenset({"tencent", "akshare"})`；且 `_same_probe_window_identity` 判定分钟窗口不对齐
   （`same_window=False`）。现在的门禁一律不认 → fail-closed，这个行为是对的。
2. **high/low 供应商口径差把整条工件判成 conflict**：例 2026-08-28 `000426.SZ`
   两源 `last_diff_pct=0.0` 一致，但 `high_diff_pct=0.272`、`low_diff_pct=0.3561`
   → 整条 `status=conflict`。旧逻辑按整条 status 合取否决。
   **已修**：`_intraday_confirmation_allowed` 现在只看被消费字段
   `('vwap', 'last_above_vwap', 'new_low_15m', 'new_low_30m')`，日内极值不再否决确认。
3. **部分 probe 压根没落盘**：80 次降级里有 **16 次**找不到 probe 文件（`probe_artifact_rejected`
   或窗口校验不过，工件被删除）。

## 三、门禁现在的状态（今天实测）

今天收盘轮 `2026-10-16-close-20261016T093240000000Z` 的 12 个 probe，
用当前门禁代码（`_load_probe_artifacts` + `_intraday_row_gate`）重放：

| 结果 | 数量 | 说明 |
|---|---|---|
| `allowed=True`（observations=2，tencent+akshare） | **7** | 000426.SZ / 000603.SZ / 002156.SZ / 002837.SZ / 159516.SZ / 159652.SZ / 600183.SH |
| `allowed=False`（被消费字段不齐） | 5 | 002185.SZ / 159511.SZ / 300499.SZ / 301018.SZ / 600584.SH |

即：**探针链路健康，门禁能放行。** 今天没有候选触发入场规则，所以没有 `today_actionable` 样本。

## 四、历史样本能不能补成验收证据

**不能。** 用今天的门禁代码重放那 80 次降级候选：

- 16 次：probe 文件已不存在；
- 37 次：`_intraday_gate_from_artifact` 返回 None（旧工件口径不认）；
- 27 次：`_probe_observation` 返回 None（源/时间戳不可用）；
- **0 次放行**。

旧 probe 是 tencent+eastmoney 口径，与现在的 tencent+akshare 不是同一契约，
用它们回放不能证明今天的生产链有问题，也不能"追溯"出 `today_actionable`。

## 五、PT-1 验收怎么办

计划原验收口径：「在历史某段可复现数据上，生产链能产出至少 1 个 `today_actionable` 候选
（有 entry_band / pressure / invalidation / executable=true），且该产出可被测试复现」。

按上面第四节，这条**用现有真实历史工件无法满足**。建议口径调整为：

1. **等真实轮次**：门禁已通，下一次板块回到 `right_side_confirmed` / 市场回到 `range|trend`
   且入场规则触发的那一轮，就是首个真实 `today_actionable` 样本。不做任何放宽去凑。
2. **把"不放宽"钉死**：以今天的 7 个 `allowed=True` probe 为夹具，写回归测试钉住
   「两源齐 + 窗口对齐 + 被消费字段齐 → 门禁放行」，防止门禁再次静默堵死。
   同时钉住「tencent+eastmoney 或窗口不对齐 → 必须 fail-closed」。
3. **不得为凑信号放宽**：`retreat` 板块、`breakdown` 结构、`weak` 市场不出信号是
   规则的本意，与 09-23 的定论一致，不是缺陷。

## 六、对后续队列的影响

- **PT-2/PT-3/PT-4（信号→委托→收盘撮合→账户写回）不依赖市场**，是纯机制建设，
  可以用夹具和测试完整验证，建议照常推进。
- **PT-5（盈亏对账）依赖真实成交样本**，需要等第一个 `today_actionable` 出现。
- **PT-0 模式2（候选池）**价值受市场环境约束：弱势日池子本来就该为空
  （`docs/v2.1/candidate-pool-construction.md` 附录十一 D 已承认），但它可以先建、先观察。

## 复现方式

```bash
PY=/Users/huadi/opt/anaconda3/envs/panfeng/bin/python
# 1) 回放所有冻结特征行，统计分类与 reason
$PY - <<'PY'
import glob, sys, collections
sys.path.insert(0, '.')
from tools.signal_scan import load_input
from panfeng.strategies.rules import scan_records
cls, rea = collections.Counter(), collections.Counter()
for f in sorted(glob.glob('data/reports/automation/*/*/signal-input-final.json')):
    rows, dg, ig = load_input(f)
    if not rows:
        continue
    for c in scan_records(rows, daily_gate=dg, intraday_gate=ig)['candidates']:
        cls[c['classification']] += 1
        for r in c['reason_codes'] or ():
            rea[r] += 1
print(dict(cls)); print(rea.most_common())
PY
# 2) 用当前门禁重放某轮 probe（注意 trade_date 必须传 date 对象，不是字符串）
$PY - <<'PY'
import sys, glob
from pathlib import Path
from datetime import date
sys.path.insert(0, '.')
from panfeng.automation.signal_input import _load_probe_artifacts, _intraday_row_gate
d = 'data/reports/automation/2026-10-16/2026-10-16-close-20261016T093240000000Z/'
for f in sorted(glob.glob(d + 'probes/*.json')):
    code = Path(f).stem
    arts, reason = _load_probe_artifacts([Path(f)], trade_date=date(2026, 10, 16))
    g = _intraday_row_gate(code, date(2026, 10, 16), arts, probe_error_reason=reason)
    print(code, g['allowed'], len(g.get('observations') or []))
PY
```

### 复现时的两个坑（我都踩了，别再踩）

1. `_intraday_gate_from_artifact` 收的是 **artifact 对象**（要有 `.schema_version` /
   `.audit_capability` / `.content`），传裸 dict 会在第一行返回 `None`，看起来像"门禁坏了"。
2. `_load_probe_artifacts(..., trade_date=...)` 要的是 **`datetime.date`**，传字符串会
   抛 `AttributeError`，被包成 `probe_load_failed:AttributeError`，读起来像数据问题。
