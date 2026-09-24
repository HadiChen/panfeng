# 批次 16 — P1-2 闭环：仓位按波动率归一化

关闭 `TODO.md` P1-2 的「仓位对波动率归一化」。批次 15 交付了 ATR 与 `risk_units`
但**未接入生产链**；本批次把整条链路接通。

## 1. 完整链路

```
daily_bars (真实 OHLCV)
  └─ signal_input._extended_indicator_fields()
        atr() → row["atr"], row["atr_pct"] + provenance["atr"]
  └─ v2_pipeline.build_v2_candidates_from_signal_input()
        candidate["atr"], candidate["atr_pct"]
  └─ v2_pipeline._size_candidate()
        _volatility_floor() → effective_risk → desired_quantity
```

### 1.1 数据层（`signal_input.py`）

ATR 挂在已有的 `_extended_indicator_fields` 里 —— 那是批次 9 建立、MACD / 布林 /
VWAP / 背离 / 顶部结构 / 筹码已经在用的接入点，它已经持有 H/L/C/V 序列和 provenance
摊平机制。ATR 走同一条路，不新增旁路。

数据不足时**不写该键**（与同函数里既有的 `bearish_divergence` 规则一致）：`atr=0`
的含义是"波动率为零"，键缺失的含义是"没算出来"。下游据此回退而不是消费一个假值。

### 1.2 定仓（`_volatility_floor`）

```python
effective_risk = per_share_risk                    # 默认：保持原行为
if atr 可用 and per_share_risk < 1 ATR:
    effective_risk = 1 ATR                          # 只在止损过近时才替换
by_risk = risk_budget / effective_risk
```

**只收紧**：止损距离已经大于 1 个 ATR 时保持原值。把更大的止损距离再放大就是
**发明风险**而不是测量风险。

## 2. 为什么这样做：数据本身

批次 15 从真实日线算出的事实（20 个标的）：

| | ATR% | 同一个 3% 止损 = N 个 ATR |
|---|---|---|
| 603501.SH（最平静） | 3.00% | 1.00 |
| 301018.SZ（最活跃） | 7.48% | **0.40** |

同一个 3% 止损，在高波动标的上只有 0.40 个 ATR —— 落在日常噪声里，会被"什么都没
说明"的波动打掉。而旧公式 `risk_budget ÷ |现价 − 失效价|` **只看价格距离，不看波动**，
于是给最容易被打掉的交易配了**同样甚至更大**的仓位。

## 3. 效果可以被直接算出来

新增测试 `test_the_same_trade_without_an_atr_is_much_larger` 把这个差异写成断言：

| 场景 | 每股风险 | 有效风险 | `risk_budget=1000` 下的仓位 |
|---|---|---|---|
| 无 ATR（旧公式） | 0.10 | 0.10 | **10000 股** |
| 有 ATR=0.5（归一化后） | 0.10 | 0.50 | **2000 股** |

同一组价位、同一个预算，**五倍差异**，且落在最需要收缩的那一侧。

## 4. 缺输入时降级为原行为，并说明原因

`atr` 缺失（`None` / `0` / 负数 / 非数值 / 布尔）时：保持旧公式，并写
`volatility_normalised=False`、`volatility_normalisation_reason="atr_unknown"`。

不臆造 ATR、不把缺失当 0。四个原因值都可审计：
`atr_unknown`、`stop_inside_one_atr`、`stop_wider_than_one_atr`。

## 5. 测试（`tests/test_volatility_normalisation.py`，17 条）

- 止损在 1 ATR 内 → 收缩（0.2 ATR 的场景收缩 5 倍）
- 止损大于 1 ATR → 不变；恰好 1 ATR → 不变（边界含等号）
- **`test_normalisation_never_increases_a_position`**：横扫 0.05 → 3.0 的止损距离，
  断言归一化后的仓位**从不超过**归一化前 —— 方向性是这条待办的全部保证，所以直接测
- 缺 ATR / 非正 / 非数值 / 布尔 → 回退且记录原因
- 原有守卫未被破坏（无价格、无失效位、零风险距离仍拒绝；现金上限仍生效）
- 数据层：正常发布 `atr` + provenance；历史不足或缺 OHLC 时**不写键**

`test_the_data_layer_omits_the_atr_when_there_is_not_enough_history` 顺带验证了
provenance 仍记录"尝试过且失败"，所以缺失可追溯，不是静静消失。

## 5.1 端到端贯通验证（真实字节）

不只停在单元测试：从本地 DuckDB 读**真实日线**，走完整链路
（`daily_bars` → `_extended_indicator_fields` → 候选 → `_volatility_floor`），
在同一个假设的 3% 止损下对比两端：

| 标的 | close | ATR | ATR% | 3% 止损每股风险 | 归一化后有效风险 | 触发原因 |
|---|---|---|---|---|---|---|
| 603501.SH（最平静） | 82.88 | 2.4866 | 3.00% | 2.4864 | 2.4866 | `stop_inside_one_atr` |
| 301018.SZ（最活跃） | 97.86 | 7.3205 | 7.48% | 2.9358 | **7.3205** | `stop_inside_one_atr` |

读法：

- **301018.SZ 的仓位收缩到原来的 40%**（2.9358 ÷ 7.3205）—— 这正是"同一个百分比
  止损在高波动标的上是噪声"的代价，现在被计入了仓位。
- **603501.SH 几乎不变**（2.4864 → 2.4866）—— 3% 恰好略小于它的 1 个 ATR，所以只
  被修正了 0.0002。低波动标的不会被无谓地砍仓。

两端都落在 `stop_inside_one_atr` 是有意义的：3% 对这批标的整体而言偏紧，而这正是
实现要暴露的事实 —— 而不是让百分比看起来合理就当作合理。

## 6. 门禁

- `pytest` 全量 **1834 passed**、`ruff` 全清、`mypy` 全清
- 本批次新增 17 条；相关链路 164 条（含 ATR、signal input、v2 pipeline）全绿

## 7. 与其他线程的协作（重要）

本批次工作时，**P0-1 线程正在同一文件 `v2_pipeline.py` 上修改阶段推进逻辑**
（`_stages_after_risk` 重构）并同步修改 `tests/test_v2_setup_integration.py`。

因此：
- 本提交用 `git apply --cached` **只把本批次的 3 个 hunk 放进 index**，
  P0-1 的改动原封不动留在工作区；
- 期间一度看到 `tests/test_v2_setup_integration.py` 3 条失败，用 `git stash` 隔离后
  确认**与本次改动无关**（stash 掉本批次改动后同样失败），随后 P0-1 线程自行修复；
- 未触碰 P0-1 的文件。

## 8. 保留缺口

- `risk_units()`（批次 15 交付）尚未被 `_size_candidate` 直接调用 —— 当前
  `_volatility_floor` 只用了 ATR 噪声地板这一个概念。`reward_risk_ratio`、
  `sized_quantity` 进入**决策报告与仪表盘**属 P3-3 产品输出任务。
- ATR 的窗口固定为生产者默认（14 日）。按策略分别配置窗口需要候选携带策略参数，
  属 P2-1 的统一参数化任务；当前单一窗口是明确记录的选择，不是遗漏。
