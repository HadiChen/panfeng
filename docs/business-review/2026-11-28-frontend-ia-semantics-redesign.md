# 前端重构方案：从「字段墙」到「决策答案」

> 日期：2026-11-28
> 触发：老大原话 ——「我根本没读懂这些数据、指标里面到底蕴含着什么信息，而且前端排版体验也差，又乱」
> 性质：**解决方案文档，不动代码**。落地按第 8 节的批次另立文档。
> 纪律：本文所有「现状」结论都指到 `文件:行号` 或实测工件；所有「判据」都指到源码；
> 推测的地方明确标「待确认」，不编数字。

---

## 0. 一页结论

**问题不是"界面丑"，是"信息没有翻译"。**

界面把后端 DTO 原样平铺：一只候选 40 余个顶层字段、`auxiliary_evidence` 里再套 30 余个、
外加 8 条证据，全部等权重排在同一屏。老大看到的是一堵字段墙，读不出「今天能不能动手」和
「不能动是因为哪一条」。

**三件事，按顺序做：**

| 顺位 | 做什么 | 解决什么 | 依赖 |
|---|---|---|---|
| 1 | 结论带 + 阻断清单（把"答案"和"卡点"提到第一屏） | 读不懂结论 | 前端为主，后端补 3 个字段 |
| 2 | 指标词典（每个数字配「含义 / 判据 / 怎么读」） | 读不懂数字 | 纯前端 + 文档 |
| 3 | 排版规范（字号阶 / 间距 / 栅格 / 数字格式） | 又乱 | 纯前端 |

**一句话取舍**：宁可第一屏只显示 **8 行 × 8 列**，也不要一屏塞 600 行字段。
细节全部进抽屉，不进主界面。

---

## 1. 实测盘点（2026-11-28 当前代码）

### 1.1 路由与导航

`web/src/app/router.tsx:58-88` 共 11 条路由，导航只露 4 项（`AppShell.tsx:17-26`）：

| 导航项 | 路由 | 对应页面 |
|---|---|---|
| 研究总览 | `/` | `OverviewPage.tsx`（371 行） |
| 决策工作台 | `/decisions/:reportId` | `DecisionPage.tsx`（**1161 行**） |
| 策略族研究 | `/research` | `ResearchPage.tsx`（742 行，5 tab） |
| 数据质量 | `/data-quality` | `DataQualityPage.tsx` |
| （不露入口） | `/reports`、`/reviews`、`/decisions/:id/timeseries` | 归档 + 行情 |

### 1.2 每个页面实际渲染什么

| 页面 | 主要内容 | 判读门槛 |
|---|---|---|
| 研究总览 | 市场状态标题 + 6 个 KPI + 执行计划卡 + 候选队列 + 数据门列表 | 与决策页**重复渲染同一份 DTO**（同一个 `report_id`、同候选、同执行计划） |
| 决策工作台 | hero + 首选候选摘要 + 市场板块卡 + 账户卡 + 冲突卡 + **6 个 Tab**（候选 / 执行与 T+1 / 持仓与预算 / 最终动作 / 审计 / 原始 DTO） | 单只候选卡片一次铺 12 条 Descriptions + 价位 + 条件清单 + 阶段流水 + 风险标记 + 证据表；要滚 3 屏才看到"为什么不行" |
| 策略族研究 | 因子截面 / 行业轮动 / 回放复盘 / 事件日内 / ML 就绪 | 5 个 tab 里有 2 个是"没数据"态（事件日内无日更工件、ML 不可用），仍占一级入口 |
| 数据质量 | 数据门表 + 时点事实表 | 纯工程审计口径，与"今天怎么操作"零关联 |

### 1.3 决策包体积与重复（实测 `data/reports/v2/2026-11-26-intraday-20261126T023430000000Z/report.json`）

| 项 | 事实 |
|---|---|
| 文件体积 | **639 KB / 14 932 行** |
| 重复序列化 | 同一份决策内容存了两遍：外层一份（`account_constraints` @2 行、`strategy_candidates` @10204 行）+ `payload` 内再一份（@1768 行、@4501 行）。**体积约一半是重复。** |
| 单只候选 | 40+ 顶层字段（`atr`/`atr_pct`/`pressure`/`invalidation`/`invalidation_price`/`chase_forbidden_above`/`entry_band`/`classification`/`resolved_classification`/`candidate_classification`/`setup`/`setup_evaluation`/`risk_overlay`/`risk_snapshot`/`structure_snapshot`/`transition_history` …），`auxiliary_evidence` 内再 30+ 个（VWAP、布林、筹码、VCP、整数支撑位 5 条…） |
| 同义字段并列 | `invalidation` = `invalidation_price` = 53.71；`classification` = `resolved_classification` = `candidate_classification` = `watch_only`；`setup_evaluation` 在顶层和 `setup.setup_evaluation` 各一份 |
| `name` 字段 | **8 只候选的 `name` 全部等于代码本身**（`"name": "000538.SZ"` @10455 … 8/8） |

> `name` 的根因已定位：`panfeng/automation/signal_input.py:2091-2097` 的 `_row_name()`
> 查 `symbols.name`，查不到就 `return thscode`。该表这批标的没有名称 → 回填代码。
> 连带后果：`OverviewPage.tsx:321-323` 的 `textValue(row.name,"") || nameOf(code) || "未命名标的"`
> 因为 `name` 非空，**永远走不到名称目录**，屏幕上同一只票的代码出现两次。

---

## 2. 为什么读不懂：五个根因（都有代码/数据证据）

### 根因 1｜结论是聚合标量，因果链被压扁

`market_state` 在真实工件里只有两个键：

```json
"market_state": { "status": "weak", "trade_date": "2026-11-26" }
```

没有收盘价、没有 ma20/ma60、没有基准代码。读者只拿到一个形容词，无法复核、无法理解。

板块层同样：`sector_state` 是 `{板块代码: 阶段词}` 的字典（`report.json:10185-10197`），
8 个板块 8 个词，**没有一个数字**。而我在 11-28 提交里加的 `strength` 四字段
（`sector_day_change_pct` / `sector_volume_ratio_5` / `sector_above_ma5` / `sector_distance_ma5_pct`）
在 11-26 这个包里**还不存在**（改动晚于该包日期），所以现在看到的仍是裸标签。

### 根因 2｜口径天生滞后，却被读成"当下"

这是最容易误判的一条，代码写得很清楚：

```python
# panfeng/regime/sector_stage.py:34-42
if extension_pct >= 10 or (rsi14_value is not None and rsi14_value >= 80):
    return "acceleration_climax"
if close < ma20 and ma5 <= ma20:
    return "retreat"
if close > ma20 and ma5 > ma20 and relative_strength > 0:
    return "right_side_confirmed"
if ma5 > ma20 and relative_strength >= 0:
    return "pre_launch"
return "retreat"
```

**只用了 4 个量：close、ma5、ma20、relative_strength（+rsi14）。**
不看成交量、不看 ma60、相对强度门槛只是 `> 0`。

后果：板块当天放量反攻 +3%，只要收盘还在 ma20 下方，判出来仍然是 `retreat`。
读者看到"退潮"以为在跌，其实是"还没修复到均线上方"。

`v2_decision.py:203-210` 的注释已经把这层意思写进去了，但**没传到界面上**：
界面只显示 `retreat`，不显示"当日 +2.8% 但仍在 ma20 下方 1.2%"。

### 根因 3｜字段无契约，前端只能猜

`panfeng/dashboard/decision_schemas.py` 里 `strategy_candidates: list[dict[str, Any]]` ——
候选是**无类型字典**。前端拿不到字段清单，只能写一堆 `asRecord` / `??` 兜底：

```tsx
// DecisionPage.tsx:408-414
const code = textValue(row.code ?? row.symbol ?? row.candidate_id, "");
const name = textValue(row.name, "") || (nameOf(code) ?? "");
const overlay = asRecordLoose(row.risk_overlay);
const snapshot = asRecordLoose(row.risk_snapshot);
const structure = asRecordLoose(row.structure_snapshot);
```

`row.code ?? row.symbol ?? row.candidate_id` 这种链式兜底，说明**前端不确定后端到底给哪个**。
不确定性最后全部转化成界面上的冗余行（"分类（原始）" / "分类（resolved）"）。

### 根因 4｜四套状态机并排，没有层级

一只候选同时挂着四个不同抽象层的标签，界面上平铺在一起、字号相同：

| 标签 | 来源 | 回答的问题 |
|---|---|---|
| `market_regime` = `weak` | 大盘均线排列 | 今天市场给不给风 |
| `sector_stage` = `retreat` | 板块均线排列 | 这个板块行不行 |
| `structure_stage` = `downtrend` | 个股结构规则 | 这只票自身形态 |
| `setup_type` = `watch_or_reject` / `classification` = `watch_only` | 策略路由与结论 | 系统最后怎么判 |

读者的正确阅读顺序是 **市场 → 板块 → 个股 → 形态 → 结论**（漏斗，逐层收窄）。
界面给的是「四个同行 Tag」，读者只能平行比较，看不出"哪一层把它拦下来的"。

### 根因 5｜"否决项"语义反了，制造假警报

`SetupConditionList.tsx:95-105` 把 `setup_evaluation.veto` 渲染成「否决项」。
但 `veto` 是 **声明的规则清单**，不是已触发的事件：

```python
# panfeng/strategies/setup_evaluator.py:164-166
SetupType.WATCH_OR_REJECT: SetupSpec(
    SetupType.WATCH_OR_REJECT, (), (), ("source_conflict", "missing_core_evidence")
),
# 真正触发才写进 reason_codes：
# panfeng/strategies/setup_evaluator.py:289-291
for field in spec.veto:
    if features.get(field) is True:
        reasons.append("veto:" + field)
```

所以 11-26 包里那只 watch_only 的 000538.SZ，界面显示「否决项：来源冲突、核心证据缺失」——
**实际一条都没触发**（它的 `reason_codes` 是空数组 `[]`，`risk_overlay.hard_veto` 也是 `false`）。
这比不显示更糟：读者会以为数据出问题了。

---

## 3. 设计原则

| # | 原则 | 具体含义 |
|---|---|---|
| P1 | **先答案，后证据** | 第一屏只回答「今天能不能动手」。证据在第二屏，原始 DTO 在抽屉里 |
| P2 | **一个数字必须能被复核** | 显示 `weak` 的地方，旁边必须能展开 `close / ma20 / ma60`。不可复核的状态词不上主界面 |
| P3 | **层级用视觉表达，不用更多文字** | 漏斗四层（市场/板块/个股/形态）用缩进 + 字号 + 灰度区分，不靠增加说明段落 |
| P4 | **字段只出现一次** | 同义字段（`invalidation` / `invalidation_price`）合并；重复序列化不上屏 |
| P5 | **口径要说人话，但不能失真** | 「退潮」必须带一句「这是均线排列口径，滞后于当日涨跌」。不夸大、不暗示买卖 |
| P6 | **缺失即缺失** | 没抓到就显示"未取证"并说明缺什么，不用 0 / 灰色 Tag 顶替（现有 `fail-closed` 纪律延续） |

---

## 4. 新信息架构

### 4.1 导航：4 项 → 3 项

```
今日决策   /            ← Overview + Decision 合并
研究台账   /research    ← 保留 3 个有数据的 tab
数据体检   /data-quality
```

**合并理由**：Overview 和 Decision 渲染的是同一份 `decision` DTO（同一 `report_id`、
同一候选队列、同一执行计划），Overview 只是 Decision 的摘要投影。合并后少一次跳转、
少一套重复维护的展示逻辑。

`/reports`、`/reviews` 继续保留直达，不占菜单（归档已停产，现状正确）。

### 4.2 决策页：四屏，从上到下

#### 屏 1｜结论带（Answer Bar）

一屏高度内必须看完，不需要滚动。

```
┌────────────────────────────────────────────────────────────────────┐
│ 2026-11-26 · 盘中            数据 ready · 只读                      │
│                                                                    │
│  0 只可开仓                                                        │
│  8 只候选全部观察；主因：7/8 板块处于退潮（均线口径）               │
│                                                                    │
│  大盘 weak      板块 1/8 可用     执行 no_action      03:34 生成    │
│  000001.SH      881155 银行       0 条持仓动作                      │
├────────────────────────────────────────────────────────────────────┤
│ 一句话结论由数据生成，不写死（见 7.1 verdict.headline）             │
└────────────────────────────────────────────────────────────────────┘
```

| 元素 | 数据来源 | 现在有没有 |
|---|---|---|
| 大结论句 | `execution_plan.executable` + 候选分类计数 | 有数据，**无字段**，需后端拼（7.1） |
| 大盘状态 | `market_state.status` | 有，但无数字（7.2） |
| 板块可用数 | `sector_state.sectors` 计数 | 有 |
| 动作 | `execution_plan.action_type` / `executable` | 有 |
| 生成时间 | `generated_at` | 有 |

#### 屏 2｜阻断清单（Blockers）

这是**当前完全缺失**、但老大最需要的一屏：按"卡在哪一层"排序列出，而不是罗列所有字段。

| 层 | 规则 | 当前 | 需要 | 影响 |
|---|---|---|---|---|
| 数据门 | `source_conflict` | 冲突 | 无冲突 | 全局 |
| 市场 | `market_tailwind` | weak | trend | 2 只（突破类） |
| 板块 | `sector_retreat` | 7/8 退潮 | 非退潮 | 7 只 |
| 结构 | `downtrend` | 2 只 | 非下跌 | 2 只 |
| 形态 | `core_setup_unconfirmed` | 未确认 | 已确认 | 8 只 |

> 表格里的规则名**全部来自实测**：`setup_evaluation.veto` 与 `reason_codes` 的真实取值。
> 但「影响几只」和「需要什么」后端目前**不提供**，需要新增结构化 `blockers`（7.3）。

#### 屏 3｜候选矩阵（8 行 × 8 列）

把 8 只候选压成一张表，一屏看全。这是替代现在"每只一张大卡片"的关键。

| # | 标的 | 结构 | 形态 | 结论 | 现价 | 触发 | 失效 | 卡点 |
|---|---|---|---|---|---|---|---|---|
| 1 | 600809.SH 山西汾酒 | trend_pullback | ma_pullback_confirm | watch_only | 168.20 | 169.50 | 162.30 | 板块退潮 |
| … | | | | | | | | |

- 点击行 → 右侧抽屉：条件清单 / 阶段流水 / 风险标记 / 证据 / 原始 JSON（**分 5 个折叠区，默认全收起**）
- 价位三列固定：现价（`current_price`）、触发（`setup_evaluation.trigger_price`）、失效（`setup_evaluation.invalidation_price`）
- 「卡点」取屏 2 同源数据，只显示**这条候选自己**的阻断项，不重复全局项

#### 屏 4｜持仓与资金（无仓时整块隐藏）

现在无论有没有仓都渲染"持仓明细 / 预算决策"两张空表（`report.json` 里
`position_states: []`、8 条 `budget_decisions` 全 `rejected`）。
无仓时应该只说一句：**「空仓，可用现金 100,000，单笔风险预算 2,000」**。

### 4.3 研究页与体检页的收敛

| 现状 | 建议 |
|---|---|
| 研究页 5 tab，其中「事件日内」无日更工件、「ML 就绪」恒不可用 | 收进二级「实验区」折叠，不占一级 tab。一级只留：因子截面 / 行业轮动 / 回放复盘 |
| 数据质量页 8 列大表 | 拆成两块：**红绿灯摘要**（几道门、几道不通）在上，明细表折叠在下 |

---

## 5. 指标词典（本文核心）

> 用法：这份表就是界面 Tooltip 的文案源，也是新人上手的第一份材料。
> 「怎么读」只解释**含义**，不含操作建议（本项目只做研究，不出买卖指令）。

### A. 市场层

| 显示名 | 字段 | 人话 | 真实判据（源码） | 怎么读 / 别误读成 |
|---|---|---|---|---|
| 趋势 / 震荡 / 弱势 | `market_state.status`（`market_regime`） | 大盘中期均线排列的三档分类 | `regime/market_regime.py:20-24`：`trend` = close>ma20 且 ma20>ma60；`weak` = close<ma20 且 ma20<ma60；其余 `range` | **不是涨跌判断，是均线排列**。指数当天涨 1% 仍可能 `weak`。⚠️ `close>ma20` 但 `ma20<ma60` 会落到 `range` 而不是 `trend` |
| （新增）基准 | `market_benchmark` | 这条判定用的是哪个指数 | `automation/signal_input.py` 的 `market_benchmark_for()`（11-28 新增，创业板→399006.SZ、科创→000688.SH、深市→399001.SZ、其余→000001.SH） | 同一个包内不同票可能挂不同基准。跨基准分叉时 `market_state.status` 报 `mixed` 并给 `by_benchmark` |
| （新增）分叉 | `market_state.by_benchmark` | 各基准各自的状态 | `automation/v2_decision.py:138-190` | 沪指 weak + 创业板 range = 正常世界状态，不是数据故障。只有**同基准**出现多个 regime 才报 `conflict` |

### B. 板块层

| 显示名 | 字段 | 人话 | 真实判据 | 怎么读 / 别误读成 |
|---|---|---|---|---|
| 加速高潮 | `acceleration_climax` | 板块过热 | `regime/sector_stage.py:34`：偏离 ma20 ≥ **10%** 或 RSI14 ≥ **80** | 最先判定，优先级最高。过热 ≠ 见顶，只是"追进去性价比差" |
| 退潮 | `retreat` | 板块还在均线下方 | `sector_stage.py:36`：close < ma20 **且** ma5 ≤ ma20 | ⚠️ **滞后口径**。当天大涨但没站上 ma20，仍判退潮 |
| 右侧确认 | `right_side_confirmed` | 板块短期形态转好 | `sector_stage.py:38`：close > ma20 **且** ma5 > ma20 **且** rs > 0 | ⚠️ **不看成交量、不看 ma60、rs 门槛只是 >0**。可能是下跌途中的反弹修复，不等于主升浪 |
| 启动前 | `pre_launch` | 均线转好但价还没站回去 | `sector_stage.py:40`：ma5 > ma20 且 rs ≥ 0（且 close ≤ ma20） | 确定性弱于右侧确认 |
| （新增）当日涨幅 | `sector_day_change_pct` | 板块今天涨了多少 | `signal_input.py` 的 `_sector_strength_observation()`（11-28 新增） | 和 `retreat` 并排看，才能识别"跌了很久今天反攻" |
| （新增）量比 | `sector_volume_ratio_5` | 今天量能是近 5 日均量的几倍 | 同上 | >1 放量、<1 缩量。反攻要带量才算数 |
| （新增）站上 MA5 | `sector_above_ma5` | 短期均线站没站上 | 同上 | 配合 `retreat` 看修复进度 |
| 同步状态 | `sector_sync_status` | 个股和板块方向是否一致 | `evaluate_sector_sync` | 取值 `unknown` = **没抓到探针**（证据缺口），不是"不同步"。11-28 已把这两种情况拆开（`sync_evidence.status`） |
| 取证可得性 | `sync_evidence.status` | 板块探针抓到几个 | `v2_decision.py` `_aggregate_sector_state`（11-28 新增） | `available` / `partial` / `unavailable`；`partial` 会列出 `missing_probe` 的具体板块代码 |

### C. 个股结构层

判定顺序固定，**先命中先返回**（`regime/structure.py:102-155`）：

| 顺位 | 结构 | 人话 | 判据要点 |
|---|---|---|---|
| 1 | `breakdown` 破位 | 跌破失效位/关键支撑 | `close <= invalidation` 或结构破坏 |
| 2 | `trend_extension` 趋势延伸 | 多头排列且价格在最上方 | `ma5>ma20>ma60` + `close > ma5` + 三线斜率 up |
| 3 | `trend_pullback` 趋势内回踩 | 多头排列中回踩到 ma5 下方 | `ma5>ma20>ma60` + `ma20 < close <= ma5` + 斜率 up（11-11 补的空洞） |
| 4 | `trend_reclaim` 趋势收复 | 从下方收复均线 | 价格上穿 + ma60 仍 flat/down |
| 5 | `prelaunch_turn` 启动前转向 | 均线将转未转 | 短均线转角 + 价在 ma20/ma60 下方 |
| 6 | `compression_turn` 压缩转向 | 均线收敛后转向 | 收敛度 ≤ 阈值 + ma60 斜率减速 |
| 7 | `base_building` 底部构筑 | 在 ma20 附近横住 | 价守住 flat ma20 + 长均线仍下行 |
| 8 | `downtrend` 下跌趋势 | 空头排列 | 三线向下 |
| — | `unknown` 未分类 | 没有规则命中 | 正常不应出现；出现即规则缺口 |

> 读法：结构层回答「这只票自己长什么样」，**与板块无关**。
> 所以会出现"结构 trend_pullback（还行）+ 板块 retreat（不行）"的组合——
> 这正是需要漏斗解释的地方，而不是矛盾。

### D. 形态与结论层

| 显示名 | 字段 | 人话 | 真实判据 |
|---|---|---|---|
| 形态类型 | `setup_type` | 走哪套入场条件检查 | `strategies/setup_evaluator.py:173-189` 的 `SETUP_STRUCTURE_MAP`：结构 → setup 的路由表（唯一真源） |
| `reversal_starter` | 反转启动 | 压缩/启动前转向的入场 | 见 `SETUP_SPECS` |
| `ma_pullback_confirm` | 均线回踩确认 | 多头回踩的入场 | 11-11 新增 `trend_pullback` 路由到此 |
| `ma20_support_reclaim` | MA20 支撑收复 | 底部构筑的入场 | |
| `trend_reclaim_vwap` | VWAP 收复 | 趋势收复的入场 | |
| `breakout_follow` | 突破跟随 | 趋势延伸的入场 | |
| `watch_or_reject` | 只观察 / 拒绝 | 下跌、破位的默认出口 | required 与 supporting 都是空，只有两条 veto 规则 |
| 必选条件 | `setup_evaluation.required` | **必须具备**的条件名清单 | 声明清单，不是执行结果 |
| 辅助条件 | `setup_evaluation.supporting` | 加分项，不单独否决 | 同 MA_PULLBACK_CONFIRM 的 `volume_confirms` 是 `required=False` |
| 否决规则 | `setup_evaluation.veto` | **⚠️ 规则清单，不是已触发** | `setup_evaluator.py:289-291`：只有 `features[field] is True` 才写 `reason_codes: "veto:<field>"` |
| 条件明细 | `setup_evaluation.conditions[]` | 每条条件的实际状态 | `state` ∈ `passed` / `failed` / `missing`；`required` 标必选/可选；`reason_code` 形如 `condition_failed:<name>` |
| 结论 | `classification` | 最终分类 | `watch_only` / `confirmed_entry` 等。**`resolved_classification` 与 `classification` 实测恒等，界面不应并列显示** |
| 拒绝判读 | `reason_codes` | 判定理由 | `condition_failed:*` = 条件确实没过（正常）；`missing_required:*` = 数据链路残缺（异常，要查） |

### E. 价位层

| 显示名 | 字段 | 人话 | 怎么读 |
|---|---|---|---|
| 现价 | `current_price` | 决策生成时的价格 | 盘中快照，非收盘价 |
| 入场区间 | `entry_band.low ~ high` | 允许进场的价格带 | 现价落在带内才算"位置合适" |
| 触发价 | `setup_evaluation.trigger_price` | 越过这条才激活 | 常等于 ma5 或平台位 |
| 压力位 | `pressure` | 上方阻力 | 来自 `platform_prior_high` 等 |
| 失效位 | `invalidation`（= `invalidation_price`） | 跌破即逻辑失效 | **风控基准**：`risk_budget` 按"买入价到失效位距离"反推可买股数 |
| 禁追线 | `chase_forbidden_above` | 高于此价不许追 | 防追高；超延展时小仓试错也受此限 |
| 波动率 | `atr` / `atr_pct` | 平均真实波幅（金额 / 占价比） | `atr_pct` 2% ≈ 日均波动 2 元/百元。止损宽度要与此匹配 |

### F. 风险层

| 显示名 | 字段 | 人话 | 怎么读 |
|---|---|---|---|
| 风险覆盖 | `risk_overlay.overlay` | 风险层给动作打的补丁 | 实测值 `divergence_warning`（顶背离告警）等；`hard_veto=true` 才是一票否决 |
| 动作前后 | `risk_overlay.action_before` → `action_after` | 风险层改写了什么 | 两者不同 = 风险层降级了动作，这个变化比结论本身重要 |
| 顶部结构 | `top_structure` | 是否出现顶部形态 | 布尔 |
| 高量滞涨 | `high_volume_stalling` | 放量不涨 | 布尔；量能来自 `volume_ma5` 对比 |
| 顶背离 | `bearish_divergence` + `divergence_grade` | 价格新高但指标没新高 | `divergence_grade=early_warning` 是预警级，非确认 |
| 加速风险 | `acceleration_risk` | 涨速过快 | 实测 `suspected`（疑似）。**疑似不等于成立** |
| 禁追 | `no_chase` | 本次不许追价 | 布尔 |
| 错失低风险入场 | `missed_low_risk_entry` | 曾经有过好位置没进 | 布尔；用于复盘归因，不是批评 |

### G. 资金层

| 显示名 | 字段 | 人话 | 怎么读 |
|---|---|---|---|
| 可用现金 | `account_constraints.cash_available` | 能下单的钱 | 实测模拟账户 100,000 |
| 冻结现金 | `cash_reserved` | 不参与交易的最低留存 | 实测 10,000 |
| 单笔风险预算 | `risk_budget` | **单笔最多亏多少钱** | 实测 2,000 元。**不是仓位上限，是亏损上限**。可买股数 = floor(risk_budget ÷ 每股最大亏损 ÷ 每手股数) |
| 已用风险 | `used_risk_budget` | 已承担的风险敞口 | 剩余 = risk_budget − used |
| 可卖 / 锁定 | `sellable_quantity` / `locked_quantity` | T+1 边界 | A 股 T+1：当日买入不可卖。`sellable=0` 时做 T 无意义 |
| 预算决策 | `budget_decisions[]` | 每只票的预算裁定 | `status=rejected` + `reason_codes=["action_has_no_budget_leg"]` = **本次动作本来就没有资金腿**（不是资金不够）。这个区别必须写明 |

### H. 数据质量层

| 显示名 | 字段 | 人话 | 怎么读 |
|---|---|---|---|
| 数据门 | `data_integrity.source_gates{}` | 每类数据源能不能用 | `status=available` 才放行；`conflict` = 多源打架；其余一律阻断（fail-closed） |
| 完整性状态 | `data_integrity.status` | 整体判定 | `ready` / 其他 = 不出可执行结论 |
| 证据 | `evidence[]` | 每条结论背后的证据 | `confidence` 实测有 `0.0` 的（结构类），不是所有证据都等权 |
| 硬约束标记 | `evidence[].is_hard_constraint` | 是否硬约束 | `true` 表示这条不可协商 |
| 时点事实 | `data_quality.observations[]` | 每根 bar 的来源链 | 工程口径，不上主界面 |
| 对账 | `reconciliation.consistent` | paper 账本对不对得上 | `true` = 一致；不一致要人看 |

---

## 6. 排版规范

现状问题：`Typography.Title` 用了 `heading={1}` 到 `level={5}` 两套 API 混用、
大量内联 `style={{ marginTop: 12 }}`、卡片内外间距不一致、数字不齐。

### 6.1 字体与字号阶（收敛到 6 档）

| 用途 | 字号 | 字重 | 备注 |
|---|---|---|---|
| 结论数字 | 32 | 600 | 等宽 + `tabular-nums` |
| 页面标题 | 22 | 600 | 一页只有一个 |
| 区块标题 | 15 | 600 | 卡片标题 |
| 正文 | 13 | 400 | 中文正文最小 13 |
| 表格 / 密集行 | 12 | 400 | |
| 辅助 / 单位 | 11 | 400 | 灰度 `--muted` |

**禁止**：同一页面出现两套标题 API；`heading` 与 `level` 混用（antd 6 已统一为 `heading`，存量 `level={5}` 逐步替换）。

### 6.2 栅格与间距

- 12 列栅格，内容最大宽度 **1240px** 居中，不做全屏拉伸
- 间距基数 **4px**：卡内 12、块间 20、页面上下 24
- 屏 2 阻断清单：8 列主表 + 4 列说明；屏 3 候选矩阵占满 12 列
- 表格行高 **34px**（现状偏松，8 行候选撑不满一屏）

### 6.3 数字格式（统一出口，别再各处 `toFixed`）

| 类型 | 规则 | 例 |
|---|---|---|
| 价格 | 2 位小数 | `168.20` |
| 百分比 | 2 位 + `%` | `+2.83%` |
| 金额 | 0 位 + 千分位 | `100,000` |
| 数量 | 整数 + 股 | `300 股` |
| 缺失 | `—`（em dash），不是 `0`、不是空 | `—` |

> 现状 `OverviewPage.tsx:31-35` 的 `pctText` 与 `ResearchPage.tsx:25-28` 的 `fmt`
> 是两份独立实现，语义一致但没共享。应收进 `web/src/display/` 一个 `formatNumber` 家族。

### 6.4 色彩

已有 token（`styles/app.css:10-21`）语义正确，继续用，但**收紧用法**：

| Token | 值 | 只允许用于 |
|---|---|---|
| `--up` | `#d95842` 朱红 | 上涨、盈利（A 股红涨） |
| `--down` | `#2d7568` 墨绿 | 下跌、亏损 |
| `--amber` | `#9c611c` | 预警（阻断、缺口、冲突） |
| `--ink` / `--muted` | `#1f2d2b` / `#566059` | 文字层级 |

**规则**：红绿只表示涨跌与盈亏，**不表示"好/坏"**。"可执行"用中性强调色（`--night` 描边 + 深色字），
不用绿；"不可执行"用 `--amber`，不用红。避免"绿色=可买"的误读。

### 6.5 组件使用红线

| 禁止 | 替代 |
|---|---|
| 原始 JSON 上主界面 | 抽屉内折叠，默认收起 |
| 原始枚举值上屏（`no_action` / `watch_only`） | 一律过 `labelOf()` |
| 同义字段并列（分类原始 / 分类 resolved） | 合并为一列，值不同时才显示 `原始 → resolved` |
| 无仓时渲染空持仓表 | 一句摘要代替整块 |
| `Descriptions` 逐行铺 12 条字段 | 两列 `grid` 的 label:value，或直接进矩阵表 |
| 空白的失败风险标记（`是/否` 全列） | 只显示为 `true` 的项，`false` 收进"其余正常" |

---

## 7. 后端要补的数据（老大说的"有些数据需要后端提供"）

按优先级排，前 3 项不补，前端做得再好也只能靠猜。

### 7.1 「结论句」字段（P0）

现在 `execution_plan` 只有 `action_type` + `reason_codes`，无法生成人话结论。
建议在决策包里加一段**派生文本**（由生成端算，前端只显示，不在前端拼字符串）：

```json
"verdict": {
  "headline": "0 只可开仓：8 只候选全部观察，主因 7/8 板块退潮",
  "counts": { "confirmed_entry": 0, "watch_only": 8, "rejected": 0 },
  "primary_blocker": "sector_retreat"
}
```

> 为什么放后端：结论句依赖全部候选的聚合与规则优先级，前端重算等于把业务逻辑搬进浏览器，
> 必然和真实链路漂移。

### 7.2 状态带数字（P0）

| 现状 | 建议 |
|---|---|
| `market_state` = `{status, trade_date}` | 加 `benchmark` / `close` / `ma20` / `ma60` / `ma20_gt_ma60` |
| `sector_state.sectors` = `{code: 阶段词}` | 每板块加 `{stage, close, ma20, relative_strength, day_change_pct}`（`strength` 四字段 11-28 已落，需确认落进 `sector_state` 而不是只进候选行） |

**取数可行性待确认**：`market_regime` 是从 benchmark 的 features 行算出来的
（`signal_input.py:820`），features 里 close/ma20/ma60 都有，落盘时一并写出应该不需要新取数。
这条要在批次文档里先验证再承诺。

### 7.3 结构化阻断项（P0，最关键）

现在只能从 `reason_codes` 的字符串里猜。建议：

```json
"blockers": [
  { "layer": "sector", "rule": "sector_retreat",
    "current": "retreat", "required": "!= retreat",
    "scope": "symbol", "affected": 7 }
]
```

`layer` 取值固定为 `data` / `market` / `sector` / `structure` / `setup` —— 正好对应屏 2 的分组。
`affected` 让"影响几只"不用前端重算。

### 7.4 类型化候选摘要（P1）

`strategy_candidates: list[dict[str, Any]]` 让前端只能猜。建议新增只读端点：

```
GET /api/v2/decisions/{report_id}/summary
→ { verdict, market, sectors[], candidates[], positions[], gates[] }
```

`candidates[]` 每项 10 个字段封顶：
`code / name / structure / setup / classification / price / trigger / invalidation / blockers / executable`。
完整字段仍走详情端点（现有 `/candidates/{candidate_id}` 已具备）。

### 7.5 修 `name` 回填代码（P1，一行级）

`signal_input.py:2091-2097` 的 `_row_name` 只查 `symbols.name`。
建议改成与 11-28 新增的 `/api/v2/market/symbols` 同源：
`stock_universe`（arg_max）→ `symbols` → `sector_memberships`。

**前端兜底也要改**：`name === code` 时视为缺失，走名称目录。

### 7.6 去掉 payload 重复序列化（P1）

同一份内容存两遍（实测 639KB）。去掉后体积约减半，页面加载与 dashboard 读取都受益。
⚠️ 这是**契约变更**，要先确认没有下游依赖 `payload` 键（得全库搜调用点，别拍脑袋删）。

### 7.7 合并同义字段（P2）

`invalidation` / `invalidation_price`、`classification` / `resolved_classification` /
`candidate_classification`、`setup_evaluation` 出现两次。保留哪个、什么时候才真的不同，
要写进契约文档，前端才能确定不用兜底。

---

## 8. 分批落地

| 批次 | 内容 | 验收标准 | 依赖 |
|---|---|---|---|
| **R-1** 语义层（纯前端） | 指标词典落到 `display/labels.ts`：补 40+ 条 `FIELD_EXPLANATIONS` + 结构层/形态层 `STAGE_EXPLANATIONS`；修「否决项」措辞为「否决规则（触发即拦）」并单列已触发的 `veto:*` | 词典条目与源码判据逐条对齐；Tooltip 覆盖主界面所有状态词；`name === code` 不再重复显示 | 无 |
| **R-2** 布局层（纯前端） | 统一字号阶/间距/数字格式；候选从"大卡片"改 8×8 矩阵；原始 JSON 移入抽屉；无仓隐藏空表 | 1440×900 一屏看到全部候选关键列；无内联 `style`；e2e 全量 20 条通过 | R-1 |
| **R-3** 结论带（前后端） | 后端出 `verdict` + `blockers`（7.1/7.3）；前端屏 1 + 屏 2 | 免责声明：结论句必须能被 `blockers` 完全解释；任一 blocker 缺失时降级为"未取证"而不是"无阻断" | R-2 |
| **R-4** 状态带数字 | 后端 `market_state` / `sector_state` 补数值（7.2） | 每个状态词旁可展开原始数字；`sector_state.strength` 真实落盘（11-30 盘中验） | R-3 |
| **R-5** 契约收敛 | 类型化 `summary` 端点（7.4）、修 `name`（7.5）、去重复序列化（7.6） | 前端 `asRecord` 兜底链从候选卡片中消失；包体积实测下降 | R-3 |

**为什么 R-1 先做**：不依赖后端、不改契约、当天可验证。老大现在最痛的是"读不懂"，
先把词典和措辞修对，收益立刻可见。

### 8.1 首轮落地记录（含后被 8.3 推翻的降级项，保留原始判断以便追溯）

| 批次 | commit | 实际交付与偏差 |
|---|---|---|
| R-1 | `f583c2c` | 词典 STAGE 13→38 / FIELD 10→50 条；否决规则与已触发拆分；`name===code` 走目录。9 文件 +311。 |
| R-2 | `c191d3d` | 候选 9 列矩阵（保留原卡片，未移入抽屉以免破坏 e2e 的详情断言）；数字格式统一出口；空仓摘要。8 文件 +440。**未清 ResearchPage 存量内联 style**（不在决策主路径，避免大范围回归）。 |
| R-3 | `a67b888` | verdict/blockers 由**只读投影层派生**，非生成端 —— 不改冻结工件/digest，存量 210 包立即生效。primary_blocker 必取自 blockers。10 文件 +807。 |
| R-4 | `25ecd22` | **取数验证后降级**：market 数字在投影层取不到（无基准 features），按 10.1 只报状态词 +「不可复核」标注；sector 强度从候选 `sector_id` 聚合为 `details`，11-30 新包自动生效。8 文件 +259。 |
| R-5 | `8c2ce3b` | 类型化 summary 端点 + `_row_name` 三级同源。**7.6 去 payload 重复序列化刻意不做**：`_bundle_from_artifact` 与 heartbeat 依赖 payload 键，且双份是 digest 组成部分，删它会使 210 个存量工件哈希失效。8 文件 +492。 |

**验收**：后端 pytest 116 passed / mypy 干净；前端 rstest 22 文件 120 passed、
tsc 通过、biome 85 文件 0 问题。e2e 未跑（沙箱 FS shim 阻断 playwright 启动，
非代码问题，需在普通终端复验 20 条）。

**方案与实现的三处口径修正**：
1. R-3 生成端派生 → 投影层派生（理由：不改 digest、存量工件受益）。
2. R-4 market 数值不可得 → 显式「不可复核」，不编数字。
3. R-5 7.6 不执行（依据方案 10.2 的调用点搜索结果）。

### 8.2 老大验收反馈：理由码仍是英文 + 文字溢出（2026-11-28 同日补修）

老大验收时贴出界面原文：
`缺少必需条件：intraday_vwap,last_above_intraday_vwap,new_low_15m,new_low_30m
condition_unknown:intraday_not_making_new_low condition_unknown:reclaimed_vwap`，
并指出文字溢出没解决。复盘确认 R-1 有两处漏项，不是策略问题：

| 漏项 | 根因 | 补修 |
|---|---|---|
| `condition_unknown:*` 未翻译 | `PREFIX_RULES` 只列了 passed / failed，没有 unknown | 加 `condition_unknown:` → 「条件未取证：」，与「条件未满足」严格区分 |
| 逗号串后缀整串原样 | `missing_required:` 的多个字段在 `setup_evaluator.py:286-288` 用逗号拼成一个后缀，`labelOf` 整串查表失败 | 后缀按逗号拆开逐项翻译，用顿号连接 |
| 17 个高频条件名/字段名不在词典 | R-1 只补了 50 条，恰好漏掉 `intraday_vwap` / `new_low_15m` / `reclaimed_vwap` / `sector_sync` 等实战高频项 | VALUE_LABELS 补短标签，FIELD_EXPLANATIONS 补带源码行号的判据说明 |
| 长串撑破容器 | 条件清单 `<code>`、阻断表 `<code>`、候选矩阵卡点列、Tag 均无断行，`antd Tag` 默认 nowrap | 相关容器加 `min-width:0` + `overflow-wrap:anywhere`；Tag 覆盖为 `white-space:normal` |

**这些理由码的业务含义（回答老大的追问）**：三条码是同一个根因——双源盘中探针没通过校验，
`signal_input.py:2509-2517` 把四个分时字段填成字符串 `"unknown"`：
① `missing_required:*` = 四个必选字段没取到值；② `condition_unknown:intraday_not_making_new_low`
= 15m / 30m 新低都没取到，这条必选条件无法判定；③ `condition_unknown:reclaimed_vwap`
= "现价是否在分时均价上方"没取到，同样无法判定。**都不是"条件失败"，更不是策略否决**；
fail-closed 下候选只能停在观察态。 remedy 是补探针工件，不是放宽 gate。

**验收**：前端 rstest 22 文件 122 passed（新增 2 条理由码断言）、tsc 通过、biome 85 文件 0 问题。
e2e 仍受沙箱 FS shim 限制，需在普通终端复验 20 条。

### 8.3 老大第二轮验收「标准根本没达到」：7 条全补（2026-11-28 晚）

8.1 把「降级 / 不做 / 未跑」标成「全部完成」，是不成立的。逐条按第 8 节原文自查：

| # | 第 8 节标准 | 8.1 实际 | 本轮补修 |
|---|---|---|---|
| 1 | R-2 1440×900 一屏看全候选关键列 | 大卡片仍平铺，矩阵只是加在前面 | 逐只详情整体移入 SideSheet（760px），tab 首屏只剩矩阵 + 「查看证据」；只渲染选中候选 |
| 2 | R-2 无内联 `style` | ResearchPage 15 处存量 | 全部收敛为 `.research-*` 语义类（antd Typography 用 specificity 覆盖自带 margin，不用 `!important`） |
| 3 | R-2 e2e 全量通过 | 一次没跑过 | **28 passed**（14 用例 × desktop/mobile 双视口） |
| 4 | R-4 状态词旁可展开原始数字 | 降级为「不可复核」 | 新增只读端点 `GET /api/v2/decisions/{id}/market-context`，从 `index_daily_bars` 现算四个基准的 close/MA20/MA60；前端 `<details>` 展开 |
| 5 | R-4 `sector_state.strength` 真实落盘 | 说好 11-30 盘中验，未验 | **修了链路真 bug**（见下），单测钉住全链；真实数据仍等新包（如实，见下） |
| 6 | R-5 `asRecord` 兜底链从候选卡片消失 | 原卡片还在 | 详情改消费类型化详情端点，形状校验收敛到单一 `parseCandidateDetail()`；渲染层零 `asRecordLoose` |
| 7 | R-5 包体积实测下降 | 7.6 标「刻意不做」 | 落盘去顶层重复段；**实测 639 409 B → 327 300 B（-48.8%）**，`digest()`/存量 210 包不变 |

#### 8.3.1 契约改动的第二次自查（重要，差点又漏）

R-5 采用「写盘只写 `payload` 一份，`to_dict()`/`digest()` 保持双份」的兼容方案。
**第一次只搜了 `payload` 键依赖，漏搜了「读落盘 JSON 顶层 section」的调用点**——
全量 pytest 抓到 9 个失败（`test_v2_minimal_pipeline` 4 / `test_p1_closing_invariants` 4 /
`test_v2_facts_integration` 1），生产侧还有 `oos_runner.close_report_incompleteness`、
`tools/daily_brief.render`、`tools/trace_divergence_e2e.main` 共 3 处直接读顶层
`data_integrity` / `strategy_candidates`。

修法不是逐个改断言口径，而是加 `expand_report_sections()`（
`panfeng/reports/decision_bundle.py`）：磁盘仍单份，只读消费者在内存里还原历史展开视图；
顶层已有键优先（`setdefault`），对无 `payload` 键的普通 JSON 是 no-op。
3 处生产 + 9 处测试统一接入。**教训与既有纪律一致：改契约必须全库搜调用点，定向测试不算验收。**

#### 8.3.2 板块强度：链路 bug 与时间门控分开记

全库扫了 210 个存量包：`strategy_candidates` 里**根本没有** `sector_*` 观测字段（
`signal_input` 写进了 `rows`，但 `v2_pipeline` 构造候选时只透传 `sector_stage`），
而 `derive_state_details` 恰恰从候选行反推强度 → **即使新包落盘也永远读不到**。

本轮改为：投影层优先读 `v2_decision._aggregate_sector_state` 聚合落盘的
`sector_state.strength`（权威、每板块单值），存量包回退读候选行。新增两条测试钉住
「rows 观测 → 落盘 `strength` → 投影读出」全链，以及「全缺时不写 0/False 占位」。

**真实数据落盘仍未验证，不编**：今天 2026-11-28 是周六休市、WorkBuddy app 未启动，
最新工件停在 11-27，210 个存量包全部无强度字段。强度观测是 11-28 代码改动后
才可能产出的，必须等 **11-30 盘中轮新包**。届时复核命令：
`python -c "import json; d=json.load(open(<新包>/report.json)); print(d['payload']['sector_state'].get('strength'))"`
（非空即落盘成功；再打开决策页看板块当日涨幅是否从「—」变成数值）。

#### 8.3.3 e2e 白屏的根因不是代码

首次全量 22 passed / 6 failed，其中 4 个是首页 `/` 全白。trace 抓到
`ChunkLoadError: Loading chunk 64 failed (404)` —— **rspack 在 WorkBuddy 沙箱的
`node-language-shim`（`NODE_OPTIONS=--require=...`）下没把全部 chunk 写进 dist**：
`dist/assets` 缺 `64.f3c6ec5b.js`，而 OverviewPage 正是这个懒加载 chunk；
`/decisions` 用另一个已存在的 chunk 所以正常。用 `env -u NODE_OPTIONS pnpm build`
后 exit=0、17 个 assets 齐全，e2e 28/28 通过。
另 2 个失败是抽屉化把「阶段流水」时间线移进 portal 后，e2e 的 `.first()` 命中了
tab 里的 pipeline 时间线 —— 已改为在 `候选证据` 抽屉作用域内查找。

**验收**：后端全量 **3595 passed / 0 failed**；前端 rstest 22 文件 126 passed、
tsc 通过、biome 85 文件 0 问题、ruff format/check + mypy 改动文件干净；
e2e **28 passed**（构建需 `env -u NODE_OPTIONS pnpm build` 绕开沙箱 shim）。

---

## 9. 明确不做

| 不做 | 原因 |
|---|---|
| 改后端 gate 强度 / 放宽判据 | 这是语义展示问题，不是判定问题。`sector_sync` 升级、`market_tailwind` 放宽均已明确搁置 |
| 前端重算业务指标（自己算涨跌幅、自己算 RS） | 违反"前端零计算"既有纪律，且必然与真实链路漂移 |
| 加"操作建议 / 买卖提示"文案 | 本项目只做研究，不出指令 |
| 引入新 UI 库 / 图表库 | antd 6 + ECharts 6 已够，55-59 批次刚收口，不再折腾 |
| 补 ETF 代理 / 板块行情图 | 数据债未清（`etf_meta` 0 行），补了就是编数据 |

---

## 10. 风险与待确认

| # | 风险 | 应对 |
|---|---|---|
| 1 | 7.2 的数值在决策生成时可能不在内存里（要回查 features） | 批次文档先做取数验证，验不过就降级为"只报状态词 + 明确标注不可复核" |
| 2 | 7.6 删 `payload` 可能有下游依赖 | 先全库搜调用点，再改；不确认不动 |
| 3 | 「结论句」如果由前端拼，会与真实链路漂移 | 强制放后端（7.1），前端只渲染 |
| 4 | 指标词典写错判据 = 比不写更坏 | R-1 每条必须附源码 `文件:行号`，评审时逐条核对 |
| 5 | 现有 8 只候选样本太单一（全 watch_only），matrix 布局未在"有可执行动作"的场景验证过 | R-2 用 fixture 造一个 `confirmed_entry` 场景跑 e2e |

---

## 附：本文引用的实测工件

- `data/reports/v2/2026-11-26-intraday-20261126T023430000000Z/report.json`（639KB / 14 932 行）
  - `market_state` @1761、`sector_state` @10185、`strategy_candidates` @10204、`evidence` @10326 起
- 源码：`panfeng/regime/{market_regime,sector_stage,structure}.py`、
  `panfeng/strategies/setup_evaluator.py`、`panfeng/automation/{signal_input,v2_decision}.py`、
  `panfeng/dashboard/decision_schemas.py`
- 前端：`web/src/pages/{OverviewPage,DecisionPage,ResearchPage,shared}.tsx`、
  `web/src/components/decision/SetupConditionList.tsx`、`web/src/display/labels.ts`、
  `web/src/styles/app.css`、`web/src/app/{router,AppShell}.tsx`

---

*本方案为产品设计参考，具体实施请结合项目既有契约与测试基线确认。*
