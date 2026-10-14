# P2-3 — 筹码分布真实冻结样本重放（生产者 + 持久化 + 动作不变量）

本目录是 `TODO.md` P2-3「至少使用一个冻结、真实、可重放的样本贯通」验收项的证据。
数字来自**已持久化的真实日线**（hithink/forward，从生产 DuckDB 只读读取），
不含网络请求，也不使用自造测试夹具。

## 工件

- `replay_chip.py` — 重放脚本：只读读取 `daily_bars`，运行
  `build_chip_distribution` + `build_chip_context`（当前 vs 上一交易日，同
  source/同复权/同算法版本/同 bin 数），写出每个标的的 JSON **并嵌入输入切片**
  （130 个交易日的真实 OHLCV），使样本可完全离线重放。
- `chip_<symbol>.json` — 每个标的的冻结样本：输入切片 + 筹码分布 + 密集区 +
  同口径连续比较（`chip_context`）。
- `summary.json` — 汇总（状态、input_digest、密集区、位移）。
- `SHA256SUMS` — 全部 JSON 的 SHA-256 清单，测试会逐一校验。

## 验收测试

`tests/test_p2_3_chip_frozen_sample.py`：

1. SHA-256 逐一校验冻结字节未被改动。
2. 用嵌入切片重算筹码分布与 `chip_context`，必须与冻结值逐字段一致
   （`calculated_at` 时间戳是唯一允许的差异）——可重放性即证据。
3. 生产链路径 `_chip_fields` 摊平结果与冻结密集区一致。
4. 经迁移 011 的 `indicator_snapshots` 列持久化并读回一致。
5. 用真实筹码值做 setup 求值：有筹码 vs 筹码缺失，必需条件、否决、买点触发、
   失效位逐字不变（P2-3 核心动作不变量）。
6. 全部工件不含"主力成本"表述；密集区标签恒为 `algorithmic_estimate`。

## 边界与已知局限

- 覆盖 3 个标的（000426.SZ / 000603.SZ / 002156.SZ）；风险覆盖与冲突裁决层
  由既有 `tests/test_risk_overlay.py` / `tests/test_v2_production_chain.py`
  覆盖（筹码只以非必需支撑证据进入，不参与硬动作）。
- 筹码是三角分布**算法估算**，不是真实持有人成本；上游 AKShare `stock_cyq_em`
  的接口估算适配器见 `panfeng/data/chip_source_akshare.py`
  （原始响应先落盘、SHA-256 可追溯、跨口径比较拒绝）。

## 生成方式

```bash
cd docs/v2/implementation-plan/end-to-end/evidence/p2-3-chip-real-sample
python replay_chip.py --db ../../../../../../data/panfeng.duckdb --out .
```
