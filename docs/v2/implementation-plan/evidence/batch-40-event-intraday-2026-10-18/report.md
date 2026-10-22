# 批次 40 证据：事件、竞价和日内策略（P3-1d，TODO:736–737）

- 日期：2026-10-18
- 数据时点：`limit_up_pool` 2026-10-16（95 事件）；`minute_bars` 2026-10-12 ~ 10-16
  （akshare + tencent 双源 × 12 标的）
- 工件（本目录）：
  - `event-intraday-plan-20261016.json` —— T+1 事件执行计划（observation-only）
  - `intraday-validation-20261016.json` —— 分钟级独立验证（TODO:737）
- 重放：固定 `--generated-at 2026-10-16T19:30:00+00:00` 两次生成，`diff -r` **逐字节一致**。

## 一、事件计划（TODO:736）

- 95 个涨停事件全量生成计划，`rejected_counts` = 空（全部事件行 ingested_at ≤ 决策门，
  无未来信息泄漏；决策时点纪律由 `future_event_row` fail-closed 拒绝路径守护，测试钉死）。
- 每事件三件套齐全：`event_evidence`（封板时间/封单/连板/涨停价）、
  `execution_window`（竞价窗 09:15–09:25 标注"结果待 T+1 09:25 确认" / 观察窗
  09:30–10:00 / 回封确认窗 10:00–14:55）、`intraday_conditions`（3 条分钟级谓词）、
  `fill_plan`（next_open 口径；价格带上限 = 涨停价不追；untradable 走
  `refuse_untradable`）。
- **诚实披露三项覆盖现实**：
  1. `minute_validation` 95/95 = `unavailable`：涨停池 ∩ 分钟线标的 = **空**（12 个分钟
     标的本周零涨停，与板块退潮实况一致），谓词试算无从做起，不猜；
  2. `fill_plan.reference_price` 95/95 = `reference_missing`：`daily_bars` 只覆盖
     watchlist 标的，全市场涨停标的无库内独立收盘价（涨停封板时 close ≡ 涨停价 =
     `last_price`，与价格带上限同值，单列无信息增量，不伪造独立参考价）；
  3. `auction_data_gap` 落工件：库内无集合竞价快照源，竞价结果只标注待 T+1 确认，
     无任何竞价预测字段（测试 grep 钉死）。

## 二、分钟级独立验证（TODO:737，不沿用日线结论）

输入：12 标的 × 5 交易日 × 双源；**时间切分**：train = 10-12~10-15（统计），
holdout = 10-16（只做覆盖核对，240×12 根全在）。5 日样本不宣称统计显著。

- **完整性**：预期 240 根/日。tencent 恒 242（源口径含 2 根边界 bar）；akshare
  233.6~237.5，普遍缺尾盘 2 分钟（14:57→15:00），ETF 159511 有 190 根日（50 分钟缺口）。
  午休 11:31–12:59 零违规。gap_total = 139（工件留样 20 条 + 总数披露）。
- **双源一致性**：可比字段只有 close（11292 bar）——tencent 源 open/high/low 全 NULL
  （`field_comparable_bars` 显式披露，不做"全字段都在比"假象）；close 超容差
  （0.1%）不一致 745 条（6.6%），**集中于开盘 30 分钟**（09:31/09:32/09:36…）——
  当时归因为"两源分钟 bar 时间戳语义错位"（已披露、未静默取一边；对齐列为数据债）。
  **归因更正（2026-10-19，批次 44 实证）**：offset 诊断显示两源时间戳语义同向
  （off=0 一致率 0.93–0.95，±1 分钟暴跌至 ~0.47，不存在系统性位移）；差异实为
  **源粒度取值噪声**（sina 分钟 bar close = 分钟内末笔成交 vs tencent 分时点 =
  分钟末快照），开盘波动放大暴露。见 `evidence/batch-44-minute-alignment-2026-10-19/`。
- **成交假设（分钟级重测，独立于日线 next-open 结论）**：akshare 训练日
  n=11244：次根开盘 vs 信号根收盘价差 p50 = 0.82bps / p90 = 7.29bps / max = 54.84bps。
- **滑点带（bar 内 (high−low)/close，akshare）**：p50 = 20.14bps / p90 = 50.0bps /
  max = 276.17bps。
- **T+1**：独立检查器 `check_t1_violations`，同日买→卖构造用例必拒、次日卖放行
  （测试钉死），与日线回测引擎的 T+1 逻辑完全独立。

## 三、回归与门禁

- `tests/test_event_intraday.py` 10 项 + `tests/test_intraday_validation.py` 8 项，
  红灯先行（先写测试后实现，期望值由测试内参考实现复算）。
- 工件 observation-only：注入 `position_size` → `load_*_artifact` 拒绝（守卫
  `panfeng/screening/guards.py` 共享 forbidden 集合）；research_only/offline 篡改拒绝。
- registry：`event_intraday_plan` candidate（family=event_intraday，
  OutputContract research_only），不进 eligible。
- 全量 pytest / mypy / ruff：见当日提交说明。

## 四、遗留（显式划出）

1. ~~跨源分钟对齐（745 不一致的根因 = bar 时间戳语义错位）~~ **已由批次 44 实证
   关闭（2026-10-19）**：无系统性位移，差异为 tick 级快照取值噪声（真异常率
   0.085%，全部 ≤46bps），非"对齐"可修复项；诊断工具 =
   `panfeng/screening/minute_alignment.py`；
2. 集合竞价快照摄取——竞价维度 data-gated 的解锁前提；
3. 全市场涨停标的的日线/分钟覆盖（当前事件计划 reference 全 missing 的根因）；
4. 事件计划的样本外表现跟踪——待真实轮次（时间门控），5 日分钟样本不足判定任何 alpha。

## 五、Review pass 补充（2026-10-19，独立复查发现并已修）

1. **谓词试算 inf 漏洞（边缘缺陷）**：`_rehearse_predicates` 只查 VWAP NaN，不查
   inf——某分钟 volume=0 而 turnover>0 时累计 VWAP=inf 会被误判 `rehearsed`。修复：
   inf 归一为 NaN 后再判（红灯测试
   `test_rehearsal_fails_on_non_finite_vwap` 钉住）。**真实数据复放验证**：固定
   `--generated-at 2026-10-16T19:30:00+00:00` 重跑，`event-intraday-plan-20261016.json`
   与冻结工件**逐字节一致**（真实数据无零量分钟，修复零影响）。
2. 复跑时 `intraday-validation` 的窗口位移（holdout 10-16→10-19）为 10-19 盘中
   automation 新入库分钟线所致（14 天窗口前移），非代码回归；`intraday_validation.py`
   本次未改动。
3. `factor_rank.py`（批次 37）循环尾部一处死分支（`continue` 位于循环体末尾，无
   效果）在本次复查中一并移除，无行为变化。
