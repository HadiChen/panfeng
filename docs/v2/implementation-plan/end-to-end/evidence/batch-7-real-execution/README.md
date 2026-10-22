# 批次 7：真实执行工件验收（batch-7-real-execution）

日期：2026-09-21

## 验收的四个场景

`replay.py` 用冻结行情与合成账户重放批次 7 要求的四个场景，结果落在
`report.json`：

| 场景 | 判定/结果 | 关键断言 |
| --- | --- | --- |
| 正 T（先买后卖旧仓） | `positive_t` | 两腿依次为 buy 200 / sell 200；双腿成交 → `completed`；**第二腿未成交 → `second_leg_failed` 且带补救** `carry_second_leg_to_next_session` |
| 反 T（先卖后确认买回） | `inverse_t` | 两腿依次为 sell 200 / buy 200；第一腿不超过可卖量（500） |
| exit（结构失效） | 不产生 T | `classified_as=null`、`produced_a_t=false` —— 结构失效是退出，不是 T |
| 禁追（价位不成立） | `rejected` | 入场区间倒置 → `entry_band_inverted`，不是"悄悄修正后执行" |

## 账户与数据来源

- **账户为合成账户**（`synthetic_replay`，起始现金 20000，前一日买入 500 股）。
  按批次 7 的澄清：验证 T+1 与两腿语义不需要真实资金，真实账户快照只用于"让
  日报反映现实"，不是系统能力的前提。
- **行情为冻结输入**，不联网、不连券商，`research_only=true`。

## 复现

```bash
cd /Users/huadi/Desktop/panfeng
/Users/huadi/opt/anaconda3/envs/panfeng/bin/python \
  docs/v2/implementation-plan/end-to-end/evidence/batch-7-real-execution/replay.py
```

## 已知局限（如实记录，不要当成已覆盖）

1. **信封级 `execution_plan` 只代表第一个可行动作。** `v2_pipeline._payload`
   目前把执行计划挂在信封根级，多标的运行时它取的是第一个非 `no_action` 的
   动作，并不覆盖该次运行的全部动作。逐标的执行计划仍属于后续工作。
2. **尚未验证"第二腿未满足时现金与批次账本对账"。** 本次证明了第二腿失败是
   独立状态且带补救，但把腿成交真正回写到账本、并逐笔核对现金与批次，
   属于结算闭环（P2-6 / 批次 10）的范围，未在本批次完成。
3. 分类器层面不区分核心仓：若可卖量全部是核心仓，`classify_t_action` 仍会
   给出 T 判定，随后由 `build_t_action_plan`（`sellable_core`）拒绝。结果偏保守
   （拒绝），但两层口径尚未统一到分类器内。
