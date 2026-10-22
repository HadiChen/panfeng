# 批次 43 证据：v2 代码级残余三项收口

- 日期：2026-10-19
- 分支/HEAD：提交前工作区（批次 42 `c15d102` + review pass `9e6af3b` 之后）
- 批次文档：`end-to-end/17-batch-43-v2-residuals.md`

## 一、交付内容

1. **TODO:425 执行计划三字段**（`panfeng/reports/execution_plan.py`）：
   - `position_ratio`：分母 = 总权益（现金 + 持仓 lot 成本，`equity_basis:
     "cost_basis"` 显式标注，不冒充市值口径）；参考价 = 入场区间中点（无区间退
     current_price）；成分缺失 → null + `position_ratio_unavailable`。
   - `strategy_conditions`：`SETUP_SPECS` 条件名投影（required/supporting/veto），
     open/add 缺失 → `strategy_conditions_missing` + executable=False。
   - `execution_constraints`：候选层 `ExecutionRisk` 透传，纯报告（测试钉住
     executable/reason_codes 不受影响）。
   - 接线：`v2_pipeline` 调用点经 `_strategy_conditions_for`（SETUP_SPECS 单一
     真源，名字不复制阈值）与 `_execution_constraints_for`。
2. **TODO:426 观察区物化**（`panfeng/risk/observation_zone.py` 新增）：判据 =
   定义性 `low <= ma`（零阈值；行内无 high，真实冻结样本核实）；每条目
   `no_auto_buy: true`；缺均线/low/空代码/非有限值 fail-closed 逐条跳过；
   平台概念不存在 → 从不产出 platform 条目（显式划出）。工件
   `observation-zones.json` 落 run_dir，heartbeat `artifacts` + v2_decision
   step 登记路径；决策链无消费方。
3. **TODO:448 状态变化对比**（`v2_decision.build_position_state_changes`）：
   同源两侧（`previous_position_states` + 本轮 bundle `position_states`）→
   changed/entered/exited/unchanged_count，落 `position-state-changes.json`，
   同样只呈现、无第二状态生产者。

## 二、验证

- 红灯→绿灯：`tests/test_execution_plan.py` +6（含分叉边界：区间中点 ≠
  current_price、缺省键补空、约束不改变 executable）、
  `tests/test_observation_zone.py` +8、`tests/test_heartbeat_offline_mode.py`
  假对象补新字段后通过。
- **真实离线重放**（真实 `tools/heartbeat.py` 入口，非夹具）：

  ```
  python tools/heartbeat.py --date 2026-10-16 --session offline --refresh none \
    --run-id 2026-10-16-offline-20261019T030000000000Z --format json \
    --generated-at 2026-10-19T03:00:00+00:00
  ```

  - `status=completed`、`decision_status=ready`、`final_actions=[]`（8 候选
    watch_or_reject 与批次 42 基线一致）。
  - `observation-zones.json`：000603.SZ 当日 low 27.06 同时低于 ma5 28.28 与
    ma20 31.4995 → 两条显式观察区（close_above_ma=false，no_auto_buy=true）。
  - `position-state-changes.json`：空仓日清单空且结构完整。
  - 信封 `artifacts` 与 v2_decision step `artifact_paths` 均登记两个工件。
  - 注意：原 run-id（`...113000000000Z`）命中已持久化 heartbeat 的幂等重放
    短路，故用新 run-id 重放——幂等机制本身按设计工作。
- 静态：`ruff check/format`、`mypy`（改动 4 个生产文件）全部通过。

## 三、工件与 SHA-256

| 文件 | SHA-256 |
| --- | --- |
| `observation-zones.json` | `39243a9972d78b3c3002733ac0c4cd7da2618728d97955bdc2619f4d0aadf94e` |
| `position-state-changes.json` | `879d1159f20ac73e67e650ba1ea0fa9adb55e5e37d17b2a52657a080e9226fae` |

## 四、已知局限（显式划出）

1. 仓位比例分母按成本口径（快照无持仓市值）；接 broker 市值口径后需新决策。
2. 触及判据只覆盖"当日最低到达均线"；无 high 无法做日内区间穿越口径。
3. "平台"观察区仍不存在（管线无该概念）。
4. 状态变化清单的渲染属展示层（dashboard 已可读工件），前端呈现随 P3-3 迭代。
