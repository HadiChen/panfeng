# 诊断说明：模拟盘为何持续 0 动作，以及操作验证何时开始

- 日期：2026-09-28
- 作者：狗蛋（基于实际运行产物 + 源码核对）
- 范围：① 解释 2026-09-28（及近期）heartbeat 为何 0 动作；② 说明"模拟盘操作验证"的计划状态与卡点。

---

## 0. TL;DR（结论先行）

1. **当前模拟盘空仓**：`paper-account-001` 自初始化以来 `transactions=[]`，`cash_available == total_equity == 100000`，最近三次 heartbeat（09-24 / 09-25 / 09-28）的 `holdings.json` 全部 `holdings=[]`，且 `research_only=true`。系统默认研究模式，不下单。
2. **今天（09-28）0 动作的根因 = 板块级 prelaunch 门禁（`sector_prelaunch`）**：自选池标的所属板块整体处于"启动前（pre_launch）"阶段，v1 的 `sector_prelaunch_starter` 策略把所有该板块个股候选统一判为 `watch_only / small_watch`，刻意只观察、不开仓。这**不是**数据缺失、**不是**系统故障、**也不是**个股 MA 条件卡住。
3. **前两轮的措辞需修正**（见 §3）：我此前把"盘中数据 unavailable"和"个股 REVERSAL_STARTER 的 ma60_slope"当成今天的根因，那是把 09-23 历史回放的统计误用到今天的实际情况上了。今天的实际 reason code 是 `sector_prelaunch`。
4. **"操作验证"没有钉死的日历日期**。计划口径（老大 09-22 拍板）：v2 Core Ready 之后，**先跑几个月模拟盘积累 consistent history，真实账户只做最后一步验证**。⚠️ 本档此前称"P2-6 大量 `[ ]`、离得远"——**已复核修正**：实际 git HEAD 已到批次 33，P2-6 的四大支柱（回测 / 样本外 / 模拟成交 / 生命周期）零件已落地（`panfeng/backtesting/`、`panfeng/validation/`、`tools/paper_execute.py`），但 **research_only 硬墙仍在（`heartbeat.py:101-102`）且 paper_execute 未接入 heartbeat**，端到端自动闭环还没通。详见 §4.2~4.5（2026-09-28 16:23 复核）。

---

## 1. 今天（2026-09-28）0 动作：实际证据

运行产物：`data/reports/automation/2026-09-28/2026-09-28-close-20260928T072111128871Z/`

| 文件 | 关键事实 |
|---|---|
| `heartbeat.json` | `status=completed`、`decision_status=ready`、`final_actions=[]`（长度 0）、`research_only=true`、`failed_layer=none` |
| `heartbeat.txt` | "最终动作：无可执行动作（报告不存在或未提供）"；失败层 none；数据完整性正常 |
| `signal-scan-pre.md` | 候选数 5，**可执行候选数 0**；全部 `watch_only / pre_launch / small_watch`；数据源 `intraday=unavailable` |
| `signal-scan-pre.json` | 5 个候选 `reason_codes` 均为 `['sector_prelaunch']` |
| `holdings.json` | `holdings=[]`、`opportunities=[]`、`research_only=true` |

**链路**：`heartbeat(close)` → v1 `pre_scan` 选探针（当天 10 个标的，5 个进入候选）→ v1 `sector_prelaunch_starter` 分类 → 全部 `watch_only/sector_prelaunch` → 这些 rows 交给 v2 pipeline → v2 也 0 可执行 → `final_actions=[]`。

---

## 2. `sector_prelaunch` 到底是什么（源码核对）

位置：`panfeng/strategies/rules.py:556-567`（v1 `signal_scan.py` 的 `sector_prelaunch_starter` 策略）。

```python
if sector == "pre_launch":
    return _candidate(
        row,
        ...,
        signal_stage="pre_launch",
        setup="sector_prelaunch",
        base_classification="watch_only",
        base_strength="small_watch",
        reason_codes=("sector_prelaunch",),
        priority=60,
    )
```

语义：**板块（sector）整体处于 `pre_launch` 阶段时，该板块下所有个股候选被刻意降级为 watch_only**——板块还没确认启动，个股即使有局部结构也不开仓。这是板块级门禁，刻意为之，不是 bug。

配套事实：
- `classify_structure`（`panfeng/regime/structure.py`）的 stage 完全由**日线结构特征**（ma5/ma20/ma60 斜率、收盘价位置关系）决定，不依赖盘中数据。
- `SETUP_STRUCTURE_MAP`（`setup_evaluator.py:147`）把 `prelaunch_turn`/`compression_turn` → `REVERSAL_STARTER`，但今天的候选**根本没走到个股 REVERSAL_STARTER 评估**——它们在更上游的板块门禁就被统一判成 `sector_prelaunch/watch_only` 了。
- `signal-scan-pre.md` 自身也声明："本报告不包含订单接口；可执行分类仍必须同时通过日线和盘中 source gate。" 即 v1 pre_scan 只是选探针，**最终可执行与否由 v2 决定**；而 v2 今天同样 0 动作。

---

## 3. 对前两轮分析的修正（诚实标注）

| 我之前说的 | 实际情况（核对后） |
|---|---|
| "close 模式 + 盘中数据 unavailable 把候选判死" | 盘中 `intraday=unavailable` 在 close 模式是常态，但今天的判定根本不走"需要盘中数据"的路径——板块 `pre_launch` 直接 `watch_only`。盘中数据缺**不是**今天 0 动作的主因。 |
| "个股 REVERSAL_STARTER 的 ma60_slope > -0.25 卡住" | 那是 **09-23 历史回放**的统计结论（全历史 290 通过、193 条卡在 ma60_slope），**不是**今天 09-28 的实际 reason。今天的实际 reason 是 `sector_prelaunch`（板块级）。 |
| 隐含"今天有标的进了 turn 但被门禁杀" | 今天 5 个候选全部 `pre_launch` 阶段，连个股 `turn` 都没进；是板块层面统一 prelaunch，比"个股 turn 被拒"更靠前。 |

结论不变的一点：**0 动作 ≠ 数据缺失 ≠ 策略层空 ≠ 系统坏了**，而是"行情结构本身还没到可交易阶段"。

---

## 4. 模拟盘"操作验证"的计划状态与卡点

### 4.1 当前状态
- 模拟盘 `paper-account-001`：虚拟 10 万、空仓、`risk_budget=2000`（`data/account/paper-account-snapshot.json`，version 1）。
- 系统默认 `research_only=true`、`configs/automation.yaml` 的 `portfolio:` 段默认注释（无账户绑定）→ 不连券商、不下单，设计如此。

### 4.2 实际进度（2026-09-28 16:23 复核，基于 git HEAD）

⚠️ **重要修正**：本档 §4.2~4.4 此前基于 TODO.md 的 checkbox 判断，而 TODO.md 的 checkbox **严重滞后于代码**。实际 git HEAD 已到 **批次 33（2026-09-28 16:03 提交）**，远不是文档显示的"P0 收口阶段"。重新核对如下：

- **P0（生产链 / 契约 / 硬不变量）**：基本完成。P0-8（不可变 DecisionBundle + 真实日报）在批次 31-33 收尾；P0-1/P0-2 收口此前已做。
- **P1（账户 / 账本 / 预算 / T+1 / 执行语义）**：基本完成。批次 17-30 覆盖了执行可行性（涨跌停 / T+1）、两腿 T、入场区间、预算削减顺序、持仓持久化、持仓优先日报与分层监控、可交易性门禁（停牌 / 涨停真正拒绝）、持仓标的行情覆盖等。
- **P2-1~P2-5（扩展指标 / 研究 / 板块）**：代码大量推进，但 TODO checkbox 仍未勾（文档滞后，不反映真实进度）。
- **P2-6 零件已落地（关键）**：`panfeng/backtesting/`（engine / feeds / strategies / analyzers，analyzers 已能算 `win_rate_pct`）、`panfeng/validation/`（preregistration 预注册 / lifecycle 生命周期 / paper_evidence）、`tools/paper_execute.py`（模拟成交入账，带同花顺费率模型：佣金 `max(5, 额×0.00025)`、印花税 `0.05%` 仅卖出、过户费 `0.001%` 仅沪市）——**P2-6 的四大支柱（回测 / 样本外验证 / 模拟交易 / 生命周期）不是从零开始，骨架已在**。

### 4.3 距离 P2-6「完成 / 能验证胜率」还差什么

P2-6 零件虽在，但以下两层还没通：

1. **P2-6 严验收门槛（TODO 全 `[ ]`）**：预注册 SHA-256 审计链、冻结日边界、生命周期晋级门槛（回测 ≥50 笔 / 样本外 ≥20 笔 / 策略归属模拟 ≥10 笔、盈利样本 ≥2）、结算从真实复盘重派生、验证清单幂等、复盘闭环。这些是硬仗，实现 + 真实样本累积都未过关。
2. **端到端自动闭环未接通（最关键）**：
   - `heartbeat.py:101-102` 仍写死 `if result["research_only"] is not True: raise ValueError(...)`——**research_only 硬墙仍在**，heartbeat 自动跑的报告强制 research_only。
   - heartbeat **没有调用** `tools/paper_execute.py`——模拟成交是**独立手动工具**，自动化链路不会自动把决策变成模拟成交去累积持仓与胜率。
   - 即：**即使 P2-6 零件齐了，系统也不会"自动"每天把决策变成模拟成交**。要让模拟盘自动跑起来验证胜率，还得把这层自动闭环接通（解 research_only 自动闭环 + 把 paper_execute 串进 heartbeat / 调度）。

### 4.4 计划 / 验证层（重述）

- 老大方向（09-22）不变：**先跑几个月模拟盘积累 consistent history，真实账户只做最后一步验证**。
- 模拟交易 / 操作验证属于 **P2-6**。此前本档称"P2-6 大量 `[ ]` 未完成、离得远"——**那是基于滞后文档 checkbox 的旧判断，已不准确**：P2-6 零件已落地，缺的是严验收与端到端自动闭环。
- 规则仍在：`未完成独立验证和生命周期晋级的策略保持 disabled / candidate / research_only`；`禁止用历史回填或系统级零动作清单代替`。

### 4.5 何时能看到模拟盘第一次有持仓

分两条路线：
- **手动 / 半自动（零件已支持）**：现在就能用 `tools/paper_execute.py` 把某天 `executable=true` 的决策手工模拟成交入账（需先解 research_only 才能产出 executable 决策），但**不会自动累积**。
- **自动闭环（需补工程）**：把 paper_execute 串进 heartbeat 自动跑 + 解 research_only 自动闭环 + 行情把板块 / 个股推过 prelaunch 进入可执行阶段。
- **没有钉死的日历日期**——取决于行情结构演化与"自动闭环"是否接通，而非固定排期。

---

## 5. 下一步建议（待老大拍板）

1. 若想尽快看到"有动作可验证"：先确认当前自选池板块是否长期 `pre_launch`（若是，则任何一天都 0 动作，与系统无关，纯粹是行情阶段问题）；可考虑扩充 / 调整 watchlist 使其覆盖已进入 turn 的板块。
2. 若要做"操作验证"落地：按顺序打通 ① 解除 research_only + 绑定 paper 账户（注意 5 日陈旧度护栏，需定期刷新快照）② 验证批次 7 执行计划在 paper 账户下的落定。
3. 文档滞后项：建议把 `04-batches-3-to-12.md` 批次 7 的 checkbox 与实际代码状态对齐（另一线程已落地但文档未勾），避免后续排期误判。

---

## 附：核对所用的关键文件 / 代码锚点

- 运行产物：`data/reports/automation/2026-09-28/2026-09-28-close-20260928T072111128871Z/{heartbeat.json,heartbeat.txt,signal-scan-pre.md,signal-scan-pre.json,holdings.json}`
- 模拟账户快照：`data/account/paper-account-snapshot.json`
- 板块门禁：`panfeng/strategies/rules.py:556`（`sector_prelaunch_starter`）
- 结构分类：`panfeng/regime/structure.py`（`classify_structure` / `_stage_from_rule`）
- 路由表：`panfeng/strategies/setup_evaluator.py:147`（`SETUP_STRUCTURE_MAP`）、`:165`（`setup_for_stage`）
- 分流逻辑：`panfeng/automation/v2_pipeline.py:147-196`（classify → route → evaluate → classification）
- 计划文档：`docs/v2/implementation-plan/end-to-end/04-batches-3-to-12.md`、`05-batch-7-8-scope-and-prerequisites.md`
