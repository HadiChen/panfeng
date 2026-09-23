# 批次 9 — 扩展指标与筹码分布证据（真实字节重放）

本目录保存 **批次 9 绿灯**要求的真实回放证据：从**持久化的真实日线字节**（本地
DuckDB `daily_bars`，`source='hithink'`、`adjust='forward'`）重算每一类扩展指标，
不使用任何合成夹具、不发起网络请求。

## 样本

| 项 | 值 |
|---|---|
| 标的 | `002185.SZ` |
| 口径 | `source=hithink`、`adjustment_mode=forward` |
| 区间 | 2026-04-02 → 2026-09-23（120 个交易日） |
| 输入指纹 | `input_sha256 = 0ea16e64f7217513aa82650e4749a832dcdf8fa54ecddafddb869ee08f7fa111` |
| 重放时间 | 2026-09-23T09:55:59Z |

## 重放结果

| 指标 | producer 算法 | status | confidence |
|---|---|---|---|
| MACD | `macd_ema` | `ok` | 1.0 |
| 布林带 | `bollinger_sma_population_std` | `ok` | 1.0 |
| VWAP | `vwap_typical_price` | `ok` | 1.0 |
| MACD 背离 | `macd_pivot_divergence` | `ok` | 1.0 |
| 顶部结构 | `top_structure_composite` | `ok` | 1.0 |
| 筹码分布 | `triangular_chip_distribution` | `ok` | 1.0 |
| 筹码上下文 | `triangular_chip_distribution`（同口径比较） | `ok` | — |

每个产出的 ``*.json`` 都带完整 provenance：算法、算法版本、参数、窗口、输入切片
摘要、复权口径、数据日期、计算时刻、状态、置信度。

## 本样本的判定

- **背离**：`divergence = none`。摆动点比较执行过且结论是"没有背离"，与"数据不足"
  是两种不同的结论 —— 后者会返回 `unknown` 且不带任何值。
- **顶部结构**：`top_structure = false`、`high_volume_stalling = false`。三个成分
  （窗口内位置、当根收盘位置、量比）都逐项记录在 `top_structure.json` 里，可独立复算。
- **筹码分布**：价格区间 11.278 → 26.810（60 bins）；算法估算密集区
  **15.679 → 19.044**，占全部筹码权重 `54.88%`。
- **筹码上下文**：同口径逐日比较，密集区位移 `stable`，现价 `inside`（落在密集区内）。

## 安全语义（本批次的核心约束）

1. **不伪造主力成本**。产出中没有任何"主力成本 / 持仓成本"字段。最高权重区间只能叫
   `ChipDenseZone`，且强制带 `label="algorithmic_estimate"`。测试通过**递归扫描产出
   全部键名**来钉住这条，而不是检查某个已知字段。
2. **跨来源 / 跨算法 / 跨复权不可直接比较**。`build_chip_context` 会拒绝
   symbol / source / adjustment_mode / algorithm / algorithm_version / bins 任一不一致
   的两个分布。这不是假想风险：同一标的在本库里确实同时存在 `hithink/forward`、
   `akshare/qfq`、`hithink/none` 三组口径。
3. **潜在支撑/压力必须三方确认**。`chip_levels` 只有在价格结构、成交量、VWAP **同时**
   确认时才给价位，且始终带 `algorithmic_estimate` 标签；缺任何一项都返回 `unknown`
   且不带价位。
4. **缺失即不写键，而不是写 `False`**。`bearish_divergence=False` 的含义是"比较过，
   确认没有顶背离"；数据不足时该键**不存在**，表示"无法判定"。风险层用 `is True`
   判定，两者都不会误触发，但下游读到的语义不同。
5. **软指标不单独生成硬动作**。`bearish_divergence` / `high_volume_stalling` 在
   `panfeng/risk/overlay.py` 里属于 `_SOFT_RULES`，只产生证据族降级建议；
   `divergence_grade` 只由背离自身的 DIF 回落幅度分级，不替风险层判断结构破坏。

## 文件

| 文件 | 内容 |
|---|---|
| `macd.json` / `bollinger.json` / `vwap.json` | 已有 producer 的真实产出（此前从未接入生产链） |
| `macd_divergence.json` | 背离（新增 producer） |
| `top_structure.json` | 顶部结构（新增 producer） |
| `chip_distribution.json` | 筹码分布（新增，60 bins + 密集区） |
| `chip_context.json` | 同口径连续比较结果 |
| `row_fields.json` | 适配层产出的 row 字段（pipeline 真正消费的形态） |
| `replay.json` | 输入指纹、区间与各指标状态摘要 |
| `manifest.json` / `SHA256SUMS` | 本目录文件清单与校验和 |

## 接入位置

生产在 `panfeng/automation/signal_input.py::_extended_indicator_fields`，随 signal-input
row 一起冻结。消费侧早已存在：`panfeng/automation/v2_pipeline.py` 的 `_RISK_INPUT_FIELDS`
一直透传 `bearish_divergence` / `divergence_grade` / `high_volume_stalling`，
`panfeng/risk/overlay.py` 与 `panfeng/portfolio/t1.py` 一直在读它们 —— 在本批次之前，
这些字段**没有任何生产者**，因此始终为空。本批次把它们填上了。
