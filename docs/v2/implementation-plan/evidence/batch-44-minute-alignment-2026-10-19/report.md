# 批次 44 证据：分钟双源一致性实证（数据债①收口）

- 运行：`tools/run_minute_alignment.py --generated-at 2026-10-19T04:00:00+00:00`
  （只读 `data/panfeng.duckdb`，未抓新数；10-19 盘中半成品不进样本）
- 工件：`minute-alignment-20261012-16.json`
  SHA-256 `ed1a23f2ab27d63b9916a5af20be0afe2e6d48ab67e30ba60474a282bd00068a`
- 样本：10-12~10-16 五个完整交易日 × 12 标的 × 双源（akshare/sina + tencent）

## 一、定论

1. **无系统性时间位移**：每个交易日 best_offset = 0；五日全样本 off=0 一致率
   0.9345，off=±1 暴跌至 0.4674/0.4938、off=±2 ≈ 0.35–0.37。批次 40 证据里
   "时间戳语义错位"的归因**已被实证推翻**（该报告已加更正注记）。
2. **差异 = 源粒度取值噪声**：14146 对可比 close（tencent 无 OHLC，只比 close）
   中 tick_consistent（≤10bps）13220（93.5%）、snapshot_noise（10–30bps）914
   （6.5%）、true_anomaly（>30bps）**12（0.085%）**。机制：sina 分钟 bar close =
   分钟内末笔成交，tencent 分时点 = 分钟末快照——两边"这一分钟的最后一口价"
   取值口径不同，波动大时差异放大。
3. **开盘集中成立**：五日 open_30 桶 mismatch 密度（每万对 1145–1528）恒高于
   mid（382–718）与 tail_30（230–694）；与开盘波动率最高一致。
4. **12 条超带宽样本逐条检查**：全部 ≤45.53bps，无连续段、无方向性、不随时间
   累积，形态与末笔/快照取值差一致（含 ETF 最小报价单位 0.001–0.002 元的
   1–2 tick 差）。**不是"对齐"可修复项**——修复它需要更高频数据或第三仲裁源，
   且 0.085% 的量级对研究结论无实质影响。

## 二、数据债处置

- "分钟双源时间戳对齐"子项**实证关闭**（不是时间门控）：不存在需要修复的错位。
- 剩余数据债四项：全市场 universe、行业指数扩充（13/320）、ETF 摄取、
  基本面源、竞价快照源（竞价源同时是批次 40 竞价维度 data-gated 的解锁前提）。
- 跨源消费纪律不变：`read_minute_bars` 单一 provider 选择、
  `intraday_validation` 显式披露不一致，均维持。

## 三、交付物

- `panfeng/screening/minute_alignment.py`：offset_diagnosis /
  session_bucket_density / band_classification（research_only，决策链零消费方）
- `intraday_validation._cross_source` 透传 `alignment` 子块
- `tools/run_minute_alignment.py` + 定论工件
- 测试：`tests/test_minute_alignment.py` 5 条 + 集成 1 条（红灯先行；
  夹具修正两处：趋势斜率换算后仅 1.45bps 的假分叉、band 行索引错位——
  "两种算法碰巧相等"的夹具必须造分叉边界，纪律再次应验）
