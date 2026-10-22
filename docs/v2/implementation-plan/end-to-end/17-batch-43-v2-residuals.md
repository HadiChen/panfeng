# 批次 43：v2 代码级残余三项收口（:425 / :426 / :448）

- 日期：2026-10-19
- 状态：已完成
- 前置：批次 42 终审 + 10-19 review pass（`9e6af3b`）；P2-3 误报已更正
  （TODO:875–884 为历史镜像块，权威状态在 :496–534，P2-3 已实现）。
- 纪律：红灯→绿灯；fail-closed 不编造；报告层只呈现不升级动作；
  `ruff/mypy` 只对改动文件跑；全量 pytest 后才提交。

## 一、范围（TODO 原文缺口）

1. **TODO:425 执行计划三字段**：计划已有动作/触发/入场区间/禁追/压力/失效/仓位
  （股数）/方向/可卖/锁定/分时/次日处理，仍缺三项真实来源——
   a. **仓位比例**：需定分母。**本批次拍板：分母 = 总权益 = 现金余额 + 持仓市值**。
      快照持仓只有成本口径（LotPosition.cost_basis），无市场价格，故权益按
      **成本口径**计算并显式标注 `equity_basis: "cost_basis"`（不冒充市值口径）；
      计划名义值 = size × 参考价（买单取入场区间中点，其余取 current_price）。
      任一成分缺失 → `position_ratio: null` + reason code，不猜。
   b. **加仓条件**：属策略语义。来源 = `SETUP_SPECS`（required/supporting/veto
      字段名，单一真源），按计划的 setup_type 投影条件名清单
      `strategy_conditions`，只带名字不带臆造阈值。
   c. **成交限制**：把候选层已有的 `execution_risk`（`assess_execution_risk`
      产出：涨跌停板 + T+1 锁定下的"止损不可避损失"）透传进执行计划块
      `execution_constraints`，纯报告、不参与 executable 判定（模块头明文：
      resize 与否是调用方政策问题）。
2. **TODO:426 观察区物化**：触及 MA5 / MA20（平台概念仍不存在，如实划出）只能
   形成显式**观察区条目**，不得自动生成买单。新增 `panfeng/risk/observation_zone.py`
   纯函数物化器 + 接进 v2 决策 payload；每条目自带 `no_auto_buy: true`，标注
   `zone_basis`（ma5/ma20）与触及证据（收盘价、均线值、偏离幅度）；均线缺失 →
   该条目不生成（不编造均线）。
3. **TODO:448 状态变化对比呈现**：v2 决策链已加载 `previous_position_states`
   并持久化新状态（批次 19），但从未输出"相对上次的变化清单"。新增
   `position_state_changes` 块：逐标的 {symbol, previous_state, current_state,
   changed}，新仓位 previous_state=null；进 v2 payload 与日报渲染，
   只呈现不改变任何动作。

## 二、文件清单

| 文件 | 变更 |
| --- | --- |
| `panfeng/reports/execution_plan.py` | ExecutionPlan 增 `position_ratio` / `strategy_conditions` / `execution_constraints` 三字段（fail-closed） |
| `panfeng/automation/v2_pipeline.py` | 调用点传参：setup 语义、execution_risk、快照权益 |
| `tests/test_execution_plan.py` | 三字段红灯→绿灯（含分叉边界用例） |
| `panfeng/risk/observation_zone.py` | 新增：观察区物化纯函数 |
| `panfeng/automation/v2_decision.py` | payload 增 `observation_zones` 与 `position_state_changes` |
| `tests/test_observation_zone.py` | 新增：触及/未触及/均线缺失/no_auto_buy 守卫 |
| `tests/test_v2_payload_residuals.py` | 新增：两块 payload 形状与只呈现不变量 |
| `TODO.md` | :425 / :426 / :448 勾选 + 收口注记 |
| `docs/v2/implementation-plan/end-to-end/07-hard-work-progress-tracker.md` | 批次 43 行 |
| `evidence/batch-43-v2-residuals-2026-10-19/` | report.md + 真实 payload 抽样 |

## 三、验收

1. 三字段全部有红灯测试钉住：缺失成分 → null + reason code，不抛不猜。
2. `no_auto_buy` 守卫：观察区条目进入 payload 后，任何买单判定路径不读它
   （测试断言 payload 层面观察区与 action 解耦）。
3. `position_state_changes` 与 `record_state` 持久化同源同轮，不重复生产者。
4. 真实 payload 抽样：用最近一次 close 工件跑离线重放，两块内容可见且
   research_only 恒真。
5. 全量 pytest + ruff/mypy（改动文件）通过。
