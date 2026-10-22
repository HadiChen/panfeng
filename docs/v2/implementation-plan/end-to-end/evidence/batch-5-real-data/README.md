# 批次 5 真实输入重放验收

## 结论

- 使用 2026-09-15 已持久化、带原始来源和冻结 manifest 的真实 signal input。
- 同一标的 `600183.SH` 的两个真实观察被适配为规范候选并送入当前 v2 pipeline：
  - v2 `trend_reclaim_vwap`：必需分时、市场和板块条件不成立，维持 `watch_only / no_action`。
  - 已持久化的 `acceleration_climax + sector_retreat` 诊断：风险覆盖为 `downgrade`，证据族仅记一次 `sector`。
- 冲突裁决稳定选择 v2 观察候选，保留被压制候选、原因码、证据引用、裁决规则和重新确认条件。
- 最终 `ActionPlan` 为 `watch_only / no_action / executable=false`，没有把真实拒绝样本冒充成 setup 正例。
- 相同输入连续运行两次，`report.json` 和 `report.md` 逐字一致。

## 来源边界

- `signal-input-final.json` SHA-256：`cf996b6a52dbf4e4ff8bc4f2c805a5a104b0d077ad00c707be4fa8df8d6ec816`
- `signal-scan.json` SHA-256：`bbf85257f0a33bc489141f7bb9f46d488441ac5e44fdf3ce2a62d78af401ee35`
- 第二个候选只是把旧扫描中已经存在的真实观察单向适配为规范冲突输入；旧链没有重新成为生产决策入口。
- 本证据验证真实输入下的风险覆盖、证据族、冲突记录和幂等性，不证明真实持仓、可执行交易或 setup 正例。

## 重放命令

```bash
/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng \
  python docs/v2/implementation-plan/end-to-end/evidence/batch-5-real-data/replay.py
```

## 关键工件

- `replay-input.json`：冻结来源摘要和进入冲突层的两个候选。
- `report.json` / `report.md`：完整 v2 DecisionBundle。
- `replay-result.json`：赢家、被压制项、风险覆盖、最终动作和幂等结论。
- `SHA256SUMS`：目录内工件摘要。
