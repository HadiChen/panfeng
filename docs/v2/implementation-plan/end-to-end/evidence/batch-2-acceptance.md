# 批次 2：最小失败即拒绝 v2 纵向生产链验收记录

## 范围和身份

- 分支：`codex/v2-implementation`
- 实施基线 HEAD：`1a73789abcf15fbdcca3ee2145e3ce5a8f775a42`
- 状态：本批变更尚未提交。
- 生产入口：`scripts/panfeng-heartbeat.sh -> tools/heartbeat.py -> panfeng.automation.heartbeat.run_heartbeat -> panfeng.automation.v2_pipeline.run_minimal_v2_pipeline`。

## 已完成能力

- 新增唯一最小 v2 应用入口，覆盖 blocked、partial 和健康 no_action。
- 状态机为 `created -> data_checked -> features_ready -> candidates_generated -> risk_covered -> portfolio_resolved -> plan_published -> review_pending`。
- 核心来源只有 `available` 可继续；stale、single_source、diverged、conflict、unavailable、unknown 均在 `data_checked` 失败即拒绝。
- 候选阶段异常产生 partial 并保留已完成 transition，不伪造后续阶段。
- v2 只从冻结 `signal-input-final.json` 的来源闸门和 observation 建立输入身份，不读取 v1 `signal-scan.json` 或 v1 `report.json` 作为动作来源。
- v2 工件写入 `data/reports/v2/<report_id>/report.json` 和 `report.md`；`run_id == report_id`，与现有只读 store 路径一致。
- heartbeat 的 `final_actions` 和 `decision_status` 从 v2 bundle 投影；v1 日报保留为兼容/诊断工件。
- 同一 run ID 已存在完整 heartbeat 时先校验身份并直接返回，禁止重新探针、联网或重算。
- 复用已有 heartbeat 前重新加载并严格验证其 `v2_decision` 路径、schema、run/report ID、状态、镜像 payload 和最终动作；v1-only、缺失或篡改的 v2 引用必须拒绝。
- v1 兼容日报失败但 v2 决策成功时，heartbeat 保留 v2 no_action 并标记 degraded；v1 和 v2 同时失败时返回 failed/unavailable，不触发未初始化变量或回退 v1 动作。
- required observation 缺少 source、provider、data_date、last_success_at 或 adjustment 时输出 `source_identity_incomplete` conflict。

## 真实数据验收

命令：

```bash
/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng \
  python tools/heartbeat.py \
  --date 2026-09-09 \
  --session close \
  --refresh none \
  --run-id 2026-09-09-close-20260909T084200000000Z \
  --generated-at 2026-09-09T08:42:00+00:00 \
  --format json
```

结果：

- heartbeat：`status=degraded`，原因是可选 probe；`decision_status=blocked`。
- v1 兼容日报仍为 `schema_version=1`。
- v2 报告为 `schema_version=2`，状态 `blocked`，阶段停在 `data_checked`。
- 最终动作为 `reject + no_action + executable=false`。
- 来源身份包含 `akshare:stock_zh_a_hist_tx:qfq` 和 `hithink:hithink-finance:forward`。
- observation 同时包含不同数据日和复权来源，因此来源闸门输出 `conflict`，原因码为 `source_date_conflict`、`adjustment_mode_conflict`；聚合 `data_date`、`adjustment_mode` 保持 null，没有伪造统一口径。

工件与 SHA-256：

- `data/reports/v2/2026-09-09-close-20260909T084200000000Z/report.json`：`f8f0a67986d6d7ecbd53b4c6aa0d77d5c0d483bccf3dfc9cbf51dd2a11e24f44`
- `data/reports/v2/2026-09-09-close-20260909T084200000000Z/report.md`：`895659e6520e5dfc46b7b884fe50a844fc6c15d735e9b33b34b9ec2dea9ed933`
- `data/reports/automation/2026-09-09/2026-09-09-close-20260909T084200000000Z/heartbeat.json`：`ab4860fab723c4cc6299602e4ab8893e3e20b8f9a81aaafd26268a22fdc490a7`
- `data/reports/automation/2026-09-09/2026-09-09-close-20260909T084200000000Z/signal-input-final.json`：`c16363900c767d029c47154251b2217d7e4b2ba095c16f747f7d534aacd2567a`

## 幂等验收

- 使用完全相同的日期、session、run ID 和 generated_at 再次运行。
- 第二次运行不执行任何子命令，直接校验并返回不可变 heartbeat。
- heartbeat、v2 JSON 和 v2 Markdown 的 SHA-256 前后一致。
- 使用同一冻结 `signal-input-final.json` 在 `mktemp -d` 临时目录调用当前 `run_minimal_v2_pipeline()`，`cmp` 验证 JSON 和 Markdown 与生产工件逐字一致。

## 测试和门禁

- 全量 pytest：`1133 passed, 1 warning in 75.06s`。
- 警告为既有 Starlette/httpx 弃用提示，不是本批失败。
- 变更文件 Ruff：通过。
- 变更文件 mypy：通过。
- `py_compile`：通过。
- `git diff --check`：通过。
- 端到端实施计划独立复审：`APPROVED`。
- 批次 0-2 独立代码复审：P0/P1/P2 均为 0，结论 `APPROVE`。
- 本轮 review 修复后的独立复审：`APPROVE`。

## 明确未完成

- 当前 candidate provider 只发布空候选；真实 setup、风险、冲突、账户、预算和有动作路径由批次 3-8 补齐。
- 因此本批只证明失败即拒绝和健康 no_action 的最小纵向链，不代表 `v2 Core Ready`，也不代表可执行交易信号已经通过验收。
