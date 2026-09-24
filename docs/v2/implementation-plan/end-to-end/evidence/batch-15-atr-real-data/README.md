# 批次 15 — ATR 生产器（P2-4）与真实数据重放

实现 ATR 与 R 倍数，并用**持久化的真实日线**验证。这个批次同时是 `TODO.md` P1-2
「仓位对波动率归一化」的前置：那条待办要求"以 ATR 作为风险单位"，而 ATR 此前
**尚未存在**（`panfeng/indicators/volatility.py` 里只有布林带）。

## 1. 实现

### 1.1 `atr()` — 走 P2-1 统一指标协议

```python
atr(high, low, close, *, window=14, data_date, adjustment_mode) -> IndicatorResult
```

输出 `atr`、`atr_pct`、`true_range`、`latest_close`，并携带算法身份、参数、窗口、
输入切片摘要、复权口径、数据日期、计算时刻、状态与置信度。

**用 Wilder 原始平滑，不是真实波幅的简单平均**：

```
atr_t = (atr_{t-1} * (n-1) + tr_t) / n        首值 = 前 n 个 TR 的简单平均
```

这不是口味问题。两者常被混为一谈但**不是同一个数**，而 Wilder 形式是原始定义、
也是国内行情软件显示的数值 —— 用 SMA 会与操作员屏幕上看到的数字对不上。实测
（本目录样本，30 根日线、窗口 14）：

| 平滑方式 | ATR |
|---|---|
| Wilder RMA（本实现） | 0.605012 |
| TR 的简单平均 | 0.605714 |

差异 0.000702 —— 小到看起来像舍入误差，这正是它危险的地方，所以测试用
`test_wilder_smoothing_is_not_a_simple_average_of_true_range` 直接钉住"两者必须
不相等"。

**真实波幅需要前一日收盘**，所以 n 日 ATR 需要 **n+1 根** K 线。只给 n 根就返回
`unknown`（并说明预热不足），而不是悄悄用一个更短的种子冒充完整结果。
`test_atr_needs_one_more_bar_than_its_window` 钉住这一条。

数据完整性：high < low 的 K 线被视为损坏数据并拒绝（否则会悄悄压低波动率读数）；
缺失值一律 `unknown`，不做填充。

### 1.2 `risk_units()` — R 倍数与按风险定仓

```python
risk_units(*, entry, invalidation, pressure, risk_budget=None, atr_value=None)
    -> RiskUnits(risk_per_share, reward_per_share, reward_risk_ratio,
                 risk_unit_r, atr_r, sized_quantity, stop_inside_noise)
```

与 `atr()` 分开，因为它消费的是**交易价位**而非时间序列 —— 同一个 ATR 会因为
失效位远近而给出完全不同的仓位。`atr_r` 是把两者连起来的量：**止损到底有几个 ATR
的余量**。

`stop_inside_noise` 在未提供 ATR 时返回 `None` 而不是 `False` —— "没检查"和"检查了
没问题"是两个不同的答案。

`risk_budget` 未提供、或算出的数量不足一手时，`sized_quantity` 为 `None`，不返回 0。

## 2. 真实数据重放

`replay_atr.py` 以**只读**方式直连本地 DuckDB 的 `daily_bars`
（`source=hithink`、`adjust=forward`），对全部有足够历史的标的跑 ATR，产出每标的
JSON + `summary.json` + `SHA256SUMS`。无网络、无合成夹具。

```bash
cd docs/v2/implementation-plan/end-to-end/evidence/batch-15-atr-real-data
conda run -n panfeng python replay_atr.py \
  --db /Users/huadi/Desktop/panfeng/data/panfeng.duckdb --out .
shasum -a 256 -c SHA256SUMS
```

样本：20 个标的、各 1141-1146 个交易日（2022-01-04 → 2026-09-23）。

## 3. 核心发现：为什么固定金额定仓是错的

`summary.json` 里 20 个标的的 **ATR%**（ATR ÷ 收盘价）分布：

| 标的 | close | atr | atr% | 3% 止损 = N 个 ATR |
|---|---|---|---|---|
| 603501.SH | 82.88 | 2.487 | **3.00%** | 1.00 |
| 601899.SH | 31.41 | 1.085 | 3.45% | 0.87 |
| 002185.SZ | 18.37 | 0.833 | 4.53% | 0.66 |
| 000603.SZ | 33.78 | 2.008 | 5.94% | 0.50 |
| 600183.SH | 143.56 | 9.395 | 6.54% | 0.46 |
| 300499.SZ | 38.23 | 2.575 | 6.74% | 0.45 |
| 301018.SZ | 97.86 | 7.321 | **7.48%** | **0.40** |

**ATR% 最低 3.00%、最高 7.48%，相差 2.49 倍** —— 与 `TODO.md` P1-2 记录的实测
3.02% / 7.64% 基本一致（同一批标的的不同取数日）。

更要紧的是最后一列。同一个 **3% 百分比止损**：

- 在 603501.SH 上是 **1.00 个 ATR** —— 刚好在噪声边界；
- 在 301018.SZ 上只有 **0.40 个 ATR** —— **远在噪声区内**。

也就是说，高波动标的上"3% 止损"会被日常波动直接打掉，而低波动标的上同一个 3%
反而是个像样的止损。这从数据上量化了 P1-2 的判断：

> 固定金额对高波动标的过于宽松、对低波动标的过于严格。

`atr_r` 就是把这个差异**显式暴露出来**的量 —— 它让"这个止损在噪声里"变成一个可
报告、可拒绝的事实，而不是藏在百分比后面。

### 附带发现：小资金账户买不起高价股

`002371.SZ`（672.92）与 `688072.SH`（722.46）在 `risk_budget=2000` 下
`sized_quantity` 为 `None`：3% 止损的每股风险约 20 元，2000 ÷ 20 = 99 股，
**不足一手**。实现正确地拒绝了（返回 `None` 而非 0），但这暴露一个业务约束：
高价股在小资金账户上无法按该风险预算建仓。这是账户规模问题，不是实现问题，
记录在此以免日后被误读成 bug。

## 4. 门禁

```bash
conda run -n panfeng python -m pytest tests/test_atr_indicator.py -v   # 26 passed
conda run -n panfeng python -m pytest                                   # 全量
conda run -n panfeng python -m ruff check panfeng/indicators/volatility.py tests/test_atr_indicator.py
conda run -n panfeng python -m mypy panfeng/indicators/volatility.py tests/test_atr_indicator.py
```

## 5. 保留缺口（诚实标注）

**尚未接入生产链。** ATR 现在是"可计算、可重放、可核对"，但 `v2_pipeline.py` 的
`_size_candidate` 仍用固定金额 `risk_budget ÷ |现价 − 失效价|` 定仓，没有消费
`atr` / `risk_units`。

接入需要先解决输入来源：`signal input` 的行里**只有 close，没有 high/low**，因此
ATR 必须在数据准备层（`tools/build_signal_input.py` → `panfeng/automation/signal_input.py`）
从 `daily_bars` 计算并写入行，再透传到候选。本批次不改那两个文件（`signal_input.py`
正由另一条线程修改，避免冲突），因此这条链路留待下一步。

在接入完成前，P1-2 的「仓位对波动率归一化」**不得**标记为完成 —— 工具就绪不等于
生产链已使用。
