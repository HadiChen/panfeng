# 结构判据口径演进对照（2026-10-12）

量化判据批次（TODO:183/184/188，2026-10-10）与序列级证据接入后的**同帧对照**：
同一 `daily_bars` 帧（source=hithink、adjust=forward，21 标的、窗口截至
2026-09-23，共 11442 行），分别用**改动前**（`baseline_structure.py`，git
`4475d15` 版本）与**当前**分类器跑，逐行对照。

```bash
PYTHONPATH=. python3 docs/v2/implementation-plan/end-to-end/evidence/structure-caliber-evolution/replay.py
```

## 1. 结果：判据演进的边际影响极小且方向正确

| 阶段 | 改动前 | 当前 | Δ |
|---|---|---|---|
| base_building | 47 | **59** | **+12** |
| compression_turn | 29 | **28** | **−1** |
| unknown | 6470 | 6459 | −11 |
| breakdown / downtrend / prelaunch / extension / reclaim | 1221 / 821 / 462 / 1507 / 885 | 同左 | 0 |

**迁移矩阵（全部 13 行变更）**：

- `unknown → base_building`：**12 行**——1% → 1.5% 带宽放宽的直接效果：这些行
  距 MA20 落在 1–1.5% 带、MA20 flat、不创新低，旧口径 fail-closed 为 unknown，
  新口径正确识别为筑底观察。方向正确（减少 unknown 空转，不改变任何可执行判定——
  base_building 只路由到观察型 setup）。
- `compression_turn → unknown`：**1 行**——MA60 下行斜率放缓判据收紧：该行
  MA60 仍在加速下行，旧口径误判为见底黏合，新口径 fail-closed。方向正确
  （防下跌中继）。

**两项刻意缺席的判据在本帧无影响**：breakdown 平台层级（无历史筹码数据，
`chip_dense_zone_low` 缺失 → 层级不激活，fail-closed）；与基线（README 第二节
2026-09-23 跑批）的巨大 downtrend 差异（8318 → 821+6459 unknown）来自
**TODO:182 的 downtrend 显式化**（2026-10-09，先于判据批次），同帧对照已剥离
该混杂因素。

## 2. 与旧基线表的关系

`reversal-starter-replay-2026-09-04/README.md` 第二节的表（downtrend 8318 等）
是 2026-09-23 跑批的记录，跑在 downtrend 兜底恒真时代且未单列 breakdown/unknown
——**不与本次对照表直接可比**。本目录的 `baseline_stage_counts` 才是
同代码帧、同输入帧的干净基线。

## 3. 复现

`replay.py`：查 `daily_bars` 全部 hithink/forward 标的 → `build_features` +
`moving_average_slopes` 逐日特征（黏合度按 TODO:180 公式内联）→ 行携带
`low_20` / `previous_close` / `ma60_slope_pct_5d_prev` → 双分类器逐行对照。
窗口与基线一致（≤ 2026-09-23）；universe 21 = 基线 20 + 2026-09-25 持仓覆盖
补抓的 `600360.SH`（只多不影响对照——对照在同帧内完成）。
