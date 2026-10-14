# P2-4 — 布林/VCP/锚定 VWAP/ATR 真实冻结样本重放

本目录是 `TODO.md` P2-4「每项都有真实样本」验收项的证据（与
`p2-3-chip-real-sample` 同一模式）。数字来自**已持久化的真实日线**
（hithink/forward，生产 DuckDB 只读），无网络、无自造夹具。

## 工件

- `replay_p2_4.py` — 重放脚本：只读 `daily_bars`，对每个标的运行
  `bollinger`（含带宽状态/沿上轨天数）、`vcp_context`（五线索）、
  `anchored_vwap`（事件锚点）、`atr`，写出嵌入输入切片（130 个交易日）的
  JSON，使样本可完全离线重放。
- `p2_4_<symbol>.json` — 每个标的的冻结样本（四个生产者 + 输入切片）。
- `summary.json` / `SHA256SUMS` — 汇总与哈希清单。

## 验收测试

`tests/test_p2_4_frozen_sample.py`：

1. SHA-256 逐一校验；目录与清单互检（陈旧/未固化文件不能逃过重放）。
2. 用嵌入切片重算四个生产者，`values`/`input_digest`/`status`/`error` 与冻结值
   逐字段一致（`calculated_at` 是唯一允许差异）——可重放性即证据。
3. 生产者 `algorithm_version` 与当前代码 pin 一致。
4. 事实性检查：bollinger 无判空结论字段；VCP `clues_met` 与五布尔自洽；
   锚定 VWAP 锚点身份属于五类合法锚点。

## 边界与已知局限

- 覆盖 3 个标的；锚定 VWAP 覆盖实际检出的锚点形态（其余形态由
  `tests/test_p2_4_indicators.py` 的确定性构造用例覆盖）。
- 这些指标进入决策报告/仪表盘属 P3-3 产品输出任务。

## 生成方式

```bash
cd docs/v2/implementation-plan/end-to-end/evidence/p2-4-indicators-real-data
python replay_p2_4.py --db ../../../../../../data/panfeng.duckdb --out .
```
