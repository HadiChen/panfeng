# ML 判别力重评证据（as_of 2026-12-29）

- 入库：2026-12-31
- 数据时点：`--date 2026-12-29`（`daily_bars adjust='forward'`，加载截断 `trade_date <= 2026-12-29`；第三折测试区间截至 2026-12-28）
- 工件：`ml-readiness-20261229.json`（research-only，`rows=[]`）
- SHA-256：`732ed03db1a43024023067e5f3ec645d955078803ab2f67c0b5c966dcd5e10da`
- 入口：`tools/run_ml_readiness.py --date 2026-12-29 --feature-mode rank`（全市场前复权日线约 600 万行；三折时间窗）
- `generated_at`：`2026-12-29T11:23:33.874066+00:00`

## 读数（工件原值）

| 字段 | 值 |
|---|---|
| `readiness.ready` / `failed_gates` | `true` / `[]` |
| `feature_mode` | `rank` |
| `label_definition` | forward 5d return > 3.00%（horizon 5） |
| `discrimination.aucs` / `auc_mean` / `auc_min` | `[0.5652, 0.555, 0.5681]` / `0.5628` / `0.52` |
| `permutation_verdict` | `ok` |
| `discrimination.top_quantile_lift` / `lift_mean` / `lift_min` | `[-0.0005, 0.0005, -0.0026]` / `-0.000854` / `0.0` |
| `failed_checks` / `passed` / `verdict` | `["top_quantile_lift"]` / `false` / `insufficient_signal` |
| `model_status` | `enabled but insufficient signal: research-only` |
| `rows` | `[]` |

三折（训练 → 测试）：

| 折 | 训练区间 | 测试区间 | n_train | n_test |
|---|---|---|---|---|
| 1 | 2022-01-04 ~ 2023-03-24 | 2023-04-04 ~ 2024-07-03 | 1,340,800 | 1,503,092 |
| 2 | 2022-01-04 ~ 2024-06-25 | 2024-07-04 ~ 2025-09-25 | 2,842,144 | 1,550,357 |
| 3 | 2022-01-04 ~ 2025-09-17 | 2025-09-26 ~ 2026-12-28 | 4,391,762 | 1,573,679 |

## 与上一份工件（batch-50，as_of 2026-10-16）的关系

- 上一份：`docs/v2/implementation-plan/evidence/batch-50-ml-rank-2026-10-22/ml-readiness-20261016.json`
  （as_of 2026-10-16，AUC 均值 0.563、lift 均值 -0.000129、同样 `failed_checks=["top_quantile_lift"]`）。
- 本份在更新到 2026-12-28 的数据上重跑同一 `rank` 口径，**结论不变**：
  AUC 仍过门（0.5628 ≥ 0.52），置换对照 ok；未过的仍是头部 20% 分位 lift（均值 −0.000854 ≤ 0），
  `verdict=insufficient_signal`、`rows=[]`。
- 该工件是手动研究重评、**不在任何定时调度里**；仪表盘 `GET /api/v2/research/ml-readiness`
  按 `(as_of_date, generated_at)` 取 `evidence/` 下最新工件，因此从此页面显示「评估截至 2026-12-29」，
  而不是停在 10-16 的 batch-50 读数。

## 为什么之前页面停在 2026-10-16

12-29 的这次重跑当时输出到了 `data/reports/ml-readiness/2026-12-29/`；
仪表盘 `ResearchArtifactStore.evidence_root` 指向 `docs/v2/implementation-plan/evidence/`，
只扫描该目录下的 `*/ml-readiness-*.json`，所以读不到 `data/reports/` 下的新工件，
继续展示 10-16 的 batch-50（`batch-41` 与 `batch-50` 同为 2026-10-16，取 `generated_at` 更新的 batch-50）。
本目录即把 12-29 工件纳入仪表盘读取的证据目录，`data/reports/ml-readiness/` 原副本保留不动（`.gitignore` 忽略）。
