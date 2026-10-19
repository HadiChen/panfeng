# 批次 44：分钟双源一致性实证——把"对齐"数据债做成可测结论

- **TODO**：数据债①（review 归纳项："分钟双源时间戳对齐"，无 TODO 原文专条）；
  源头 = 批次 40 遗留第 1 条。
- **前置侦察（2026-10-19 实证，data/panfeng.duckdb 只读）**：
  - 覆盖：10-12~10-16 五个完整交易日 × 12 标的 × 双源（10-19 为盘中半成品，排除）。
  - **offset 检验（002837.SZ，10-16）**：tencent 点 t 对 akshare bar t+off 的
    close 匹配率 off=0 → 231/238；off=±1 → 126/124；off=±2 → 90/96。
    **off=0 显著最优 ⇒ 两源时间戳语义同向（都标窗口结束），不存在系统性 1 分钟位移。**
  - 全库 10-16 mismatch（close，>0.1%）：182/2856 对（6.4%），09:30–10:00 段
    51 条（该段密度 ~14%，其余时段 ~4–5%）；**最大相对差 0.26%**——全部为
    tick 级快照取值差（sina bar close = 分钟内末笔成交 vs tencent 分时点 =
    分钟末快照），无一条超 1%。
  - **结论**：批次 40 证据里"时间戳语义错位"是**错误归因**；真实现象 = 源粒度
    取值噪声，开盘波动放大暴露。数据债该子项的正确交付 = 诊断工具 + 实证定论，
    **不是修一个不存在的错位**。
- **交付**：
  1. `panfeng/screening/minute_alignment.py`：
     - `offset_diagnosis`：每 (symbol, day) 测 off∈[-2,+2] 的 close 匹配率，
       聚合最优 offset；`alignment_status` = aligned / shifted / inconclusive。
     - `session_bucket_density`：开盘 30 分 / 盘中 / 尾盘 30 分 mismatch 密度分桶。
     - `band_classification`：容差内 tick_consistent / 超容差 ≤30bps
       snapshot_noise / 超 30bps true_anomaly（真异常逐条列样）。
  2. `intraday_validation._cross_source` 增加 `alignment` 子块并透传出
     `validate_intraday_assumptions`；批次 40 报告归因更正。
  3. 真实运行 10-12~10-16 → `minute-alignment-20261012-16.json` 定论工件；
     若实证支持（0 条 true_anomaly、best_offset=0），TODO 数据债该子项关闭。
- **边界**：只读本地库，不抓新数；10-19 盘中半成品不进样本；research_only 工件；
  5 日样本不宣称统计显著（披露）。
