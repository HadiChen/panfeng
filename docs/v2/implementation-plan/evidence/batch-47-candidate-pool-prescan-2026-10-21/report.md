# 批次 47 证据：候选池 Step 7 —— pre_scan 附加观察池接线

日期：2026-10-21。批次文档：`end-to-end/21-batch-47-48-v2.1-completion.md`。
权威设计：`docs/v2.1/candidate-pool-construction.md` §七 Step 7、§九-1/附录 B。

## 一、前置一次性确认（设计 §九-B，硬要求）

`delisted-symbol-list-check.md`：`symbol list` 全集 5580 只、无截断；
5 只已知退市股（000418.SZ / 002147.SZ / 600145.SH / 300104.SZ / 600485.SH）
**全部不在列表中** → 按"不返回"分支关闭未决项，**L0 无需退市守卫代码**。

## 二、产出

| 动作 | 文件 | 说明 |
|---|---|---|
| Modify | `panfeng/automation/signal_input.py` | `CandidatePoolConfig`（enabled 默认 False + screening_root）；`_validate_candidate_pool` 注册进 unknown-key 白名单；`_candidate_pool_observation` 读最近交易日冻结工件并挂 `candidate_pool_observation` 字段 |
| Modify | `configs/automation.local.yaml` | 注释形式的开关段样例（默认关闭，未启用） |
| Create | `tests/test_candidate_pool_prescan.py`（10 项） | 配置解析 + 观察池全部分支 |

## 三、验收门逐条

| 门 | 证据 |
|---|---|
| 退市实测关闭未决项 | `delisted-symbol-list-check.md`（不返回分支，无守卫代码） |
| 开关默认关闭、off 时主链零变化 | off → `_candidate_pool_observation` 返回 None，payload 不携带任何候选池字段（`test_switch_off_returns_none`）；全量 3256 条既有测试零改动通过，含 signal_input 既有套件 |
| 工件缺失/blocked/过期 → 显式降级不阻断 | `test_missing_artifact_degrades_without_blocking`（missing）、`test_blocked_pool_propagates_as_blocked`、`test_stale_artifact_is_not_consumed`（as_of 必须恰为最近交易日，防旧池冒充+防未来函数） |
| 不生成 action、不进 watchlist、不碰风险预算 | 复用批次 36 `validate_pool_is_observation_only`；`test_tampered_artifact_degrades_not_crashes`（注入 buy 字段 → rejected 降级）；`test_attached_pool_carries_members` 对抗断言成员无动作语义键 |
| 篡改工件不崩溃 | 拒绝异常收敛为 unavailable + reason，主链继续 |
| 全量测试 | 3256 passed（含本批新增 10 项） |

## 四、设计偏差

无。`v2_pipeline.py` 未改动——signal_input payload 已沿既有 run_id 链路透传，
附加字段随 `signal-input-*.json` 工件自然流转，无需额外接线。

## 五、状态

- Step 7：✅ 完成（开关默认关闭，等真实交易日生成冻结池工件后可在 local 配置启用）。
- Step 8：⏳ 时间门（连续 ≥3 真实交易日验收，随自动化补档）。
