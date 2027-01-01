# 长远复利最大化策略升级计划（P0a → P0b → P1 → P2）

> 日期：2027-01-02
> 性质：**规划文档与分阶段实施路线**（本文只定义背景、完整实证依据、目标架构、实施步骤、衔接关系与验收门禁；**未修改业务代码、未改动配置文件、未触碰生产数据库或账本，不宣称规划能力已进入生产代码**）。
> 纪律：遵循 `research-only`、`fail-closed`、零前视回测门禁、逐笔双向对账；严格区分「已实现 / 已实证」与「规划中 / 待验证」。
> 优化目标：**最大化 3–5 年以上长远几何复利（$\text{CAGR} \approx \mu - \frac{1}{2}\sigma^2 - \text{交易摩擦}$）**，而非短期开发省力或单期高回撤赌博。

---

## §0 一页总览：核心结论与现状 vs 目标对照

一句话结论：**过去 5 年信号族 PIT 裁决 + 3 年动态池集成回测 + 2027-01-02 G3/G4 消融实验共同证明——当前系统长期收益不及预期的首要病根是上游 `pool_screener.py` 的 `R60` 追强换血漏斗；原版 G4（浮盈即加、不限次数、反金字塔敞口放大）即便在上游极强时也会炸裂回撤，必须改造成 `G4 v2`；原版 G3（波段正反 T）的反 T 逻辑为负毛期望、正 T 被 A 股摩擦吃穿且破坏大波段持仓凸性，应战略性退役。与此同时，`V4（G1 + G2a + G2b）` 防守体系、大盘环境闸（`trend / range / weak`）与低频突破回踩（`trend_breakout_pullback`）已通过实证验证。**

| 维度 | 现状（2027-01-02 实测） | 目标（本计划完成态） |
| --- | --- | --- |
| **上游核心发动机** | `tools/pool_screener.py` 按 `R60 超额` 排 Top 4 + 行业动量追强；去掉事后偏差后 4 个动态池等权 3 年全亏（`-8.01% ~ -60.15%`） | **Core–Satellite 双引擎**：Core（行业/宽基 ETF 趋势轮动 + 大盘择时）负责稳健复利底座；Satellite（去 `R60` 追强的低波收敛/中期刚启动个股）负责进攻弹性 |
| **组合结构与摩擦** | 纯个股池（卖出印花税 + 佣金 + 滑点），易受单票暴雷与高换手磨损 | Core 占比 50%–60%（**ETF 免印花税**、无退市暴雷、低换手）+ Satellite 占比 40%–50%（低频突破、拉长持仓周期） |
| **入场策略节奏** | 高频 `ma5_pullback_right_side` 仍在回测和观察中占主流，震荡市反复止损磨损 | 主用低频 **`trend_breakout_pullback` / 收敛突破**；大盘 `weak` 禁止新开仓，强化强弱板块分层过滤 |
| **防守持仓底座（G1+G2a+G2b）** | 已落地且实证有效；但 `G2a` 全程统一用 `MA20` 移动止损，高 β 牛市容易被中途洗出（Pool B `V3 +67.17%` vs `V0 +98.95%`） | 保留 **`V4（G1 + G2a + G2b）`**；规划 **G2a 双层追踪止损**（建仓期 `MA20` 严控亏损，大浮盈且已 G2b 部分兑现的剩余核心底仓切换 `MA60` 宽止损拿主升浪） |
| **加仓模块（G4）** | `panfeng/automation/position_add.py`（默认关闭观察）；无浮盈安全垫、无冷却/次数上限、反金字塔（20%→35%，组合 60%→100%），动态池 4/4 拖累业绩、回撤暴涨 `+6 ~ +21pp` | 重构为 **`G4 v2`（`v2b_trend_clean`）**：保本止损或 `≥max(1×ATR14, 3%)` 浮盈垫 + 仅大盘 `trend` 市 + 排除高位加速/走弱 + 单生命周期限加 1 次 & ≥5 日冷却 + `0.5x` 金字塔（上限 30%）；**上游稳定达到 `PF ≥ 1.15–1.20` 后才解锁实跑** |
| **波段做 T（G3）** | `panfeng/automation/swing_t.py`（默认关闭观察）；复用 G2b 走弱证据却强制 `14:57` 买回，123 股全库毛亏 `-35.0 bps`、扣费亏 `-¥20,106`；正 T 仅 `+5.9 bps` 过不了成本线 | **禁用走弱反 T（全部归口 G2b 直接减仓），战略性退役 G3 作为收益引擎**，维持 `allow_swing_t_execution=False` 与 `expand_t_legs=False` |
| **执行层摩擦控制** | 基准价（`open`/`close`）± 固定 `0.1%` 滑点成交，无委托价与触达判定 | 协同 [paper-limit-order-pricing-plan.md](paper-limit-order-pricing-plan.md) 推进**限价单定价与触达撮合**，压缩无谓滑点磨损 |
| **长期 α 数据底座** | `valuation_snapshots` 仅 4 个截面；`fundamentals_snapshots` 2026 抓取不全；`industry_etf_map` / `etf_meta` 为 0 行 | P0b 按需补齐精选 ETF 映射与历史日线；P2 并行持续积累**估值历史分位 + 真 PIT 业绩预告 / 盈利预期修正** |

---

## §1 完整前因后果与历史实证基线（为什么走到这一步）

本节把仓库已归档的研究裁决、三年回测报告和 2027-01-02 新跑的 G3/G4 只读消融实测串成完整因果链，确保每一步改造都有硬数据支撑，避免拍脑袋或重复踩坑。

### 1.1 既有 5 年信号族 PIT 研究裁决（4/6 族已证伪）

1. **族 1 & 族 2（MA 结构 × 大盘环境 / 板块动量）** —— 见 [verdict-batch1.md](evidence/signal-family-research/verdict-batch1.md)（2022-01 ~ 2026-12，358 只有效标的，T+20 往返成本 `0.276%`）：
   - `production` 口径裸信号全部为负：MA 回踩净均 **`-2.05%`**（胜率 `37.1%`）、突破净均 **`-3.20%`**（胜率 `33.2%`）；`simple` 对照口径亦为负（`-0.16%` / `-0.05%`）。
   - **真变量是分层差，而不是开仓信号**：大盘 MA20 上方 vs 下方分层差 **`+1.25% ~ +1.90%`**；强板块 vs 弱板块回踩分层差 **`+1.62% ~ +4.28%`**。
   - **定性**：大盘环境与板块强弱是真实的**避险 / 减仓过滤器**，不是独立产生正 α 的开仓发动机；2024 全正、2022/2026 全负，呈现强年份 β。

2. **族 3（全市场横截面动量 / 反转，196/196 退市股 PIT 终审）** —— 见 [probe-cross-section-momentum.md](evidence/signal-family-research/probe-cross-section-momentum.md)：
   - 20 日 / 60 日横截面动量（Q5 − Q1 毛价差）：**5/5 年全负**（全量 196 只退市股并入后分别为 **`-1.57% / -1.41%`**，五档单调相关 **`-0.859 / -0.879`**）。
   - 反转方向（买弱 Q1）：经幸存者修正后扣费净收益为 **`+0.90%`（20 日）/ `+1.15%`（60 日）**，但相对等权市场超额毛仅 `+0.44% / +0.52%`（扣费净超额仅 **`+0.16% / +0.24%`**），**不达 `+1%` 通过线且与已证死的「抄底暴跌股」同构**。
   - **定性**：A 股全市场 20–60 日横截面主导结构是**反转而非动量**——直接解释了为什么 `pool_screener.py` 按 `R60` 追强选股必然系统性接盘。

3. **族 4a（质量与成长因子预检）** —— 见 [verdict-quality-factor.md](evidence/signal-family-research/verdict-quality-factor.md)（5,191 只财务覆盖票，57 期月度再平衡）：
   - `roe_weighted` **负单调**（T+20/T+60 的 Q5 − Q1 毛价差 **`-0.60% / -1.91%`**，单调相关 **`-0.70 / -0.75`**）。
   - 最好因子 `revenue_yoy` 表面扣费净 `+1.16% / +2.30%`，但相对 tile3 等权超额净仅 **`+0.37% / +0.35%`**，且 2023/2026 结构性为负（加上退市股财务覆盖为 0，表面值偏高）。
   - **定性**：在 20–60 日纯日线 OHLCV 与静态 ROE/增速口径下，短周期选个股 α 已基本穷尽。继续在同一批日线价量字段上换排列组合，边际收益极低。

### 1.2 2026-12-29 三年回测与集成漏斗回测结论

见 [position-action-3y-validation.md](evidence/position-action-3y-backtest-2026-12-29/position-action-3y-validation.md) 与 [integrated-pool-action-3y.md](evidence/position-action-3y-backtest-2026-12-29/integrated-pool-action-3y.md)（2024-01-02 ~ 2026-12-29，同期上证指数 **`+19.90%`**）：

1. **选股漏斗去未来函数后全线亏损（核心病根）**：
   - 把 `2026-12-28` 静态池 A（`+43.42%`，含事后赢家偏差）改为严格实时的 `pool_screener.py` 动态漏斗后，等权 3 年净值全面转负，且**换血越快、全市场追强范围越大，回撤越惨**：
     - `Mode1_Fixed8_Weekly`（固定 8 板块周频）：**`-8.01%`**（最大回撤 `29.84%`）
     - `Mode2_Fixed8_Monthly`（固定 8 板块月频）：**`-9.96%`**（最大回撤 `29.99%`）
     - `Mode3_DynTop8_Monthly`（90 行业动态 Top 8 月频）：**`-43.95%`**（最大回撤 `58.12%`）
     - `Mode4_DynTop8_Weekly`（90 行业动态 Top 8 周频）：**`-60.15%`**（最大回撤 `60.24%`）
2. **`V4（G1 + G2a + G2b）` 与低频 `trend_breakout_pullback` 实证显著正贡献**：
   - `G2b`（高位走弱兑现减仓）在静态池 A/B 与动态池 `Mode1/3/4` 中全面显著降低回撤、提升胜率与盈亏比（动态池相对 `V3` 分别 `+5.06pp`、`+16.10pp`、`+23.50pp`）。
   - `trend_breakout_pullback + V4` 在自身暴跌 `-43.95%` 的 `Mode3_DynTop8_Monthly` 里仅微亏 **`-0.59%`**（最大回撤 `13.89%`，胜率 `40.00%`，防守超额 **`+43.36pp`**）。
3. **暴露出 `G2a` 统一 `MA20` 移动止损的右尾短板**：
   - 在高 β 大牛股静态池 B 中，`V3（含 MA20 移动止损）` 收益 `+67.17%`，显著低于不提前移线的 `V0（+98.95%`；原因是在真正的主升浪里，`MA20` 太紧容易把核心底仓中途震出，丢掉后半段翻倍行情）。

### 1.3 2027-01-02 G4 / G3 代码级病根与只读消融实测

为回答「G3/G4 不如预期到底是策略本身问题还是上游池问题，以及优化后是否有效」，于 2027-01-02 在严格只读（`DuckDB read_only=True`）、零前视、双向对账（`误差 < 1e-4`）条件下完成两组消融实验。

#### （一）G4（`panfeng/automation/position_add.py`）—— 4 个代码级硬伤与三年消融表

**现行代码硬伤**：
1. **浮盈门槛形同虚设**（[position_add.py](../../../panfeng/automation/position_add.py#L186-L191)）：只校验 `current_price <= average_cost`，哪怕仅浮盈 1 分钱（未覆盖双边费率）即放行加仓，回调瞬间打穿底仓成本。
2. **触发条件过松、反复加仓**（[position_add.py](../../../panfeng/automation/position_add.py#L203-L230)）：只要 `stage`/`setup` 属回踩类且满足 `last_above_vwap` / `price >= ma20` / `close_above_ma` 任一即触发；3 年回测单模型触发 `140–594` 次、实际加仓 `34–127` 次。
3. **缺少保本止损锁垫、市场环境与高位排雷**：不要求 `G2a` 移动止损先上移到成本上方；不排除 `overextended` / `acceleration_risk` / 走弱证据；在 `range`（震荡市）下经 [regime_gate.py](../../../panfeng/portfolio/regime_gate.py#L24-L28) 仍放行半仓加仓。
4. **反金字塔敞口放大**：单票上限从 20% 抬至 35%（组合总敞口 60%→100%），在轮动见顶期变成高位加杠杆接盘。

**测试变体定义**（统一叠在 `V4_base = G1 + G2a + G2b` 上；初始 ¥100,000、单票 20%、最大 3 只、佣金 3bp 最低 ¥5、卖印花税 10bp、滑点 10bp、100 股整手、T+1 次日开盘成交）：
- `V4_base`：无加仓基线
- `V5_orig`：现行原版 G4（单票上限 35%，不限加仓次数）
- `V5_v2a_breakeven`：保本止损线或 `≥max(1×ATR14, 3%)` 浮盈垫 + 最多加 1 次 + ≥5 交易日冷却 + `0.5x` 金字塔（单票上限 30%）
- `V5_v2b_trend_clean`：`v2a` + **仅大盘 `market_regime == "trend"`** + 排除 `overextended` / `acceleration_risk != "none"` / 任意走弱证据族（`len(weak_fams) >= 1`）
- `V5_v2c_strict_zero_risk`：`v2b` + **硬要求 `structural_stop >= avg_cost`**（零额外本金风险）+ `close > prev_high` 确认

**表 1A：6 组无事后偏差动态选股池（2024-01-02 ~ 2026-12-29）**

| 池 / 入场策略 | `V4_base`（收益 / DD / PF） | `V5_orig`（收益 / DiffV4 / DDDiff / Adds） | `V5_v2a_breakeven`（收益 / DiffV4 / DDDiff） | `V5_v2b_trend_clean`（收益 / DiffV4 / DDDiff / Adds） | `V5_v2c_strict_zero_risk`（收益 / DiffV4 / DDDiff / Adds） |
| --- | --- | --- | --- | --- | --- |
| `Mode1_Fixed8_Weekly \| ma5` | `-38.44% / 45.88% / 0.501` | `-51.85%` (`-13.41pp`, DD `+15.38pp`, `113/436`) | `-40.24%` (`-1.80pp`, DD `+4.12pp`) | `-38.97%` (`-0.53pp`, DD `+1.99pp`, `19/21`) | `-39.93%` (`-1.49pp`, DD `+1.38pp`, `14/14`) |
| `Mode2_Fixed8_Monthly \| ma5` | `-29.99% / 34.43% / 0.639` | `-28.29%` (`+1.69pp`, DD `+7.73pp`, `106/347`) | `-33.89%` (`-3.90pp`, DD `+4.70pp`) | `-31.65%` (`-1.66pp`, DD `+2.04pp`, `19/19`) | `-31.96%` (`-1.97pp`, DD `+1.42pp`, `10/10`) |
| `Mode3_DynTop8_Monthly \| ma5` | `-30.27% / 36.30% / 0.670` | `-31.58%` (`-1.31pp`, DD `+10.73pp`, `99/272`) | `-31.64%` (`-1.37pp`, DD `+0.43pp`) | `-32.40%` (`-2.13pp`, DD `-0.81pp`, `10/11`) | **`-29.71%`** (`+0.55pp`, DD `-0.31pp`, `6/6`) |
| `Mode4_DynTop8_Weekly \| ma5` | `-25.44% / 36.90% / 0.753` | `-45.45%` (`-20.01pp`, DD `+16.26pp`, `93/229`) | `-29.05%` (`-3.61pp`, DD `+4.61pp`) | `-27.77%` (`-2.33pp`, DD `+2.49pp`, `13/13`) | `-26.65%` (`-1.21pp`, DD `+1.84pp`, `9/9`) |
| `Mode1_Fixed8_Weekly \| trend` | `-5.90% / 19.95% / 0.876` | `-10.99%` (`-5.09pp`, DD `+9.02pp`, `76/268`) | `-7.24%` (`-1.34pp`, DD `+1.45pp`) | `-8.07%` (`-2.17pp`, DD `+0.51pp`, `15/17`) | `-8.92%` (`-3.02pp`, DD `+0.57pp`, `11/11`) |
| **`Mode3_DynTop8_Monthly \| trend`** | **`+3.29% / 21.88% / 1.072`** | `+0.76%` (`-2.53pp`, DD `+0.13pp`, `34/140`) | **`+3.44%`** (`+0.15pp`, DD `-0.04pp`) | **`+3.30%`** (`+0.01pp`, DD `-0.02pp`, `4/4`) | `+1.80%` (`-1.50pp`, DD `-0.49pp`, `2/2`) |

**表 1B：3 组静态对照池（检验“假设上游选股已经很强”时 G4 vs G4 v2 的表现）**

| 池 / 入场策略 | `V4_base`（收益 / DD / PF） | `V5_orig`（收益 / DiffV4 / DDDiff / Adds） | `V5_v2a_breakeven`（收益 / DiffV4 / DDDiff） | `V5_v2b_trend_clean`（收益 / DiffV4 / DDDiff / PF） | `V5_v2c_strict_zero_risk`（收益 / DiffV4 / DDDiff / PF） |
| --- | --- | --- | --- | --- | --- |
| `PoolA_Static33 \| ma5` | `+0.17% / 17.98% / 0.879` | `+13.79%` (`+13.62pp`, DD `+8.00pp`, `127/594`) | `-2.13%` (`-2.30pp`, DD `+4.98pp`) | `-0.26%` (`-0.43pp`, DD `+1.59pp`, PF `0.879`) | `-2.14%` (`-2.32pp`, DD `+2.05pp`, PF `0.841`) |
| **`PoolA_Static33 \| trend`** | `-0.44% / 23.49% / 0.908` | `-10.27%` (**`-9.82pp`**, DD **`+11.77pp`**, `100/375`) | `-3.47%` (`-3.03pp`, DD `+0.94pp`) | **`+3.28%`** (`+3.73pp`, DD `+1.37pp`, PF `0.962`) | **`+0.31%`** (`+0.76pp`, DD `+0.13pp`, PF `0.924`) |
| **`PoolB_Static8 \| ma5`** | `+67.38% / 21.19% / 1.867` | `+150.46%` (`+83.08pp`, DD **`+11.83pp`→`33.02%`**, `77/257`) | `+94.23%` (`+26.85pp`, DD `+3.80pp`) | **`+87.65%`** (`+20.27pp`, DD **`+2.15pp`**, PF **`2.021`**) | **`+83.86%`** (`+16.48pp`, DD **`+0.96pp`**, PF **`1.991`**) |

> **G4 核心定性**：
> 1. **即便上游选股达到天花板（`PoolB_Static8` 或 `PoolA trend`），原版 G4 依然不能用**——它把回撤拉爆 `+11.77pp ~ +11.83pp`，或在 `PoolA trend` 上直接把收益打亏 `-9.82pp`。
> 2. **`G4 v2`（`v2b_trend_clean` / `v2c_strict_zero_risk`）成功把回撤增量压到 `0~2pp`，在正期望趋势池里显著提高收益和 PF（`PoolB` PF `1.867 → 2.021`）**。
> 3. **`G4 v2` 也无法在负期望上游池里无中生有**，因此必须**先改代码为 G4 v2、继续保持默认关闭，等上游新引擎稳定达到 `PF ≥ 1.15–1.20` 后再解锁实跑**。

#### （二）G3（`panfeng/automation/swing_t.py` & `panfeng/portfolio/t1.py`）—— 4 个硬伤与真实 1 分钟线消融表

**现行代码硬伤**：
1. **无成本经济学门槛**：没有最小单腿成交额门（低价股 200 股触发双边 ¥5 最低佣金，直接吞掉 >100 bps），也没有波动率/振幅门槛（低波权重股天然做不出覆盖往返摩擦的价差）。
2. **正 T 买点太晚**（[swing_t.py](../../../panfeng/automation/swing_t.py#L168-L180)）：要求 `day_low <= ma5/ma20` 且 `last_above_vwap`，等价格弹回 VWAP 上方才买，日内价差所剩无几。
3. **反 T 与 G2b 逻辑冲突且自伤**（[swing_t.py](../../../panfeng/automation/swing_t.py#L153-L161)、[t1.py](../../../panfeng/portfolio/t1.py#L577-L584)）：复用 `profit_reduce._weakening_evidence`（高位多族走弱）却挂 `BuybackCommitment` 强制 `14:57` 买回，等于在走弱日强行接回筹码。
4. **按钟表撮合**（`10:30` 开 / `14:30` 平）：抹杀日内极值，无法按限价条件退出。

**表 2A：`Watchlist28` 子集（2026-11-05 ~ 2026-12-31，436 标的日，对标 12-29 报告）**

| 变体 | 次数 N | 毛胜率 | 毛均 bps | 10bp印+0滑 | 5bp印+0滑 | 5bp印+5滑 | 5bp印+10滑 | 总盈亏(5bp+5滑) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `01_G3_orig_all_200sh` | 180 | 57.2% | +17.9 | -11.9 | -6.9 | -16.9 | -26.9 | -¥9,652 |
| `02b_G3_orig_inv_only_200sh` | 47 | **42.6%** | **-8.2** | -34.4 | -29.4 | -39.4 | -49.4 | **-¥19,184** |
| `02_G3_orig_pos_only_200sh` | 133 | 62.4% | +27.1 | -4.0 | +1.0 | -9.0 | -19.0 | +¥9,531 |
| `02c_G3_orig_pos_30k_allvol` | 133 | 62.4% | +27.1 | +11.1 | +16.1 | +6.1 | -3.9 | +¥6,299 |
| `03_G3_v2a_orig_pos_30k_atr3` | 41 | 53.7% | +27.9 | +11.9 | +16.9 | +6.9 | -3.1 | +¥1,971 |
| `04_G3_v2b_dip12_probe1430` | 22 | 59.1% | +13.9 | -2.1 | +2.9 | -7.1 | -17.1 | -¥105 |
| `05_G3_v2c_dip12_cond_vwap` | 22 | 59.1% | +39.5 | +23.4 | +28.4 | +18.4 | +8.5 | +¥1,434 |
| `06_G3_v2c_dip15_cond_vwap` | 7 | 57.1% | +15.0 | -1.0 | +4.0 | -6.0 | -16.0 | -¥118 |
| `07_G3_v2c_dip05atr_cond` | 3 | 100.0% | +141.1 | +125.0 | +130.1 | +120.1 | +110.1 | +¥1,120 |
| `09_G3_v2d_inv_spike20_cond` | 9 | 55.6% | +19.9 | +3.9 | +8.9 | -1.1 | -11.1 | -¥429 |

**表 2B：`AllMinuteUniverse` 样本外扩大检验（123 股，2026-10-12 ~ 2026-12-31，1,205 标的日）**

| 变体 | 次数 N | 毛胜率 | 毛均 bps | 10bp印+0滑 | 5bp印+0滑 | 5bp印+5滑 | 5bp印+10滑 | 总盈亏(5bp+5滑) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `01_G3_orig_all_200sh` | 354 | 51.4% | **-4.4** | -41.2 | -36.2 | -46.2 | -56.2 | -¥13,548 |
| `02b_G3_orig_inv_only_200sh` | 89 | **41.6%** | **-35.0** | -70.3 | -65.3 | -75.3 | -85.3 | **-¥20,106** |
| `02_G3_orig_pos_only_200sh` | 265 | 54.7% | +5.9 | -31.4 | -26.4 | -36.4 | -46.4 | +¥6,558 |
| `02c_G3_orig_pos_30k_allvol` | 265 | 54.7% | +5.9 | -10.1 | -5.1 | **-15.1** | -25.1 | **-¥8,234** |
| `03_G3_v2a_orig_pos_30k_atr3` | 119 | 43.7% | -13.6 | -29.6 | -24.6 | -34.6 | -44.6 | -¥11,288 |
| `04_G3_v2b_dip12_probe1430` | 123 | 43.9% | +7.1 | -8.9 | -3.9 | -13.9 | -23.9 | -¥3,733 |
| `05_G3_v2c_dip12_cond_vwap` | 123 | 53.7% | +11.9 | -4.1 | +0.9 | **-9.1** | -19.1 | **-¥3,295** |
| `06_G3_v2c_dip15_cond_vwap` | 77 | 44.2% | **-21.3** | -37.2 | -32.2 | -42.2 | -52.2 | -¥9,811 |
| `07_G3_v2c_dip05atr_cond` | 23 | 56.5% | +30.1 | +14.1 | +19.1 | **+9.1** | -0.9 | +¥704 |
| `09_G3_v2d_inv_spike20_cond` | 65 | 55.4% | +7.3 | -8.7 | -3.7 | -13.7 | -23.7 | -¥3,333 |
| `10_G3_v2d_inv_spike25_cond` | 45 | 57.8% | +11.5 | -4.5 | +0.5 | -9.5 | -19.5 | -¥1,500 |

> **注**：`02_G3_orig_pos_only_200sh` 等权净 bps 为负但绝对总盈亏为正，是固定 200 股导致高价股（如茅台）名义权重远大于低价股（佣金畸变）的统计假象，放大到统一 ¥3 万单腿（`02c`）后在全库立即显现真实亏损 `-¥8,234`。
>
> **G3 核心定性**：
> 1. **原版反 T 已被彻底证伪**（全库 123 股毛亏 `-35.0 bps`、净亏 `-¥20,106`），必须立即禁用。
> 2. **上游选股变好救不了 G3**——如果上游转向低波/稳健趋势标的，日内振幅反而更小，毛边际更薄；且全库仅 `07_负偏 0.5×ATR + 条件退出` 在 5bp+5bp 滑点下微正（`+9.1 bps`，N=23），滑点升至 10bp 即转负（`-0.9 bps`），不具备实盘稳健性。
> 3. **反偏态损害长远复利**：日内做 T 赚的是 `+0.3%` 的小钱，冒的却是在主升浪启动日卖飞、丢失 `+30%~100%` 大波段的风险。从长远最大收益视角看，**应战略性退役 G3 作为收益引擎**。

---

## §2 本地数据与系统基建现状盘点（2027-01-02 实查）

为避免“规划假设数据齐全、动手发现空表返工”，先列出 `data/panfeng.duckdb` 与代码基建的实查结果：

### 2.1 DuckDB 核心表覆盖清单（只读实查）

| 表名 | 行数 | 关键覆盖范围 | 对本计划的意义与边界 |
| --- | ---: | --- | --- |
| `daily_bars` | `6,036,734` | `hithink/forward`：`2022-01-04 ~ 2026-12-31`（5,381+ 只个股，`delisted_daily_bars` 另表含 196 只退市股） | **P0a 立即可用**：完整支持 5 年零前视个股池回测 |
| `index_daily_bars` | `403,335` | `000001.SH` 及 **90 个 `881xxx.TI` 行业指数**：`2022-01-04 ~ 2026-12-31` | **P0a 立即可用**：可按 ETF 免印花税口径代理验证 Core 行业轮动 |
| `sector_memberships` | `30,856` | `industry` 320 板块 / 5,580 股，最新快照 `2026-11-04` | 可用，需在报告中声明“不含历史成分变更”边界 |
| `minute_bars` | `618,304` | `2026-10-12 ~ 2026-12-31`，123 股（30 天以上 10 只、15–29 天 29 只） | 已支撑 G3 证伪结论；不再为 G3 扩抓历史分钟线 |
| `fund_daily_bars` | `4,754` | **仅 7 只 ETF**，`2023-02-08 ~ 2026-12-31` | **偏薄**：仅够初步校验跟踪误差，需在 **P0b** 按需补齐 |
| `industry_etf_map` | **`0`** | 空表 | **空表**：严格遵守 [etf.py](../../../panfeng/rotation/etf.py) 人工核验约束（`manually_verified=true`），**P0b** 按需录入 |
| `etf_meta` | **`0`** | 空表 | **空表**：**P0b** 按验证通过的目标 ETF 列表补齐 |
| `valuation_snapshots` | `21,723` | **仅 4 个日期截面**（`2026-10-22 ~ 2026-12-31`） | **不可历史回测**：归入 **P2** 持续前向攒样本 |
| `fundamentals_snapshots` | `77,217` | 含 `roe_weighted` / `net_profit_yoy` / `revenue_yoy`；2026 抓取不全（静态重述口径） | **P2** 补齐 2026 缺口并规划真 PIT 业绩预期数据源 |

### 2.2 已就位、可直接复用的代码基建

- 行业轮动与 ETF 导入底座：[panfeng/rotation/etf.py](../../../panfeng/rotation/etf.py)、`panfeng/strategies/rotation/`（含 `ranking.py`、`drilldown.py`、`backtest.py`）。
- 决策与执行主链：[panfeng/automation/v2_pipeline.py](../../../panfeng/automation/v2_pipeline.py)（已集成 `stop_exit`、`stop_reduce`、`profit_reduce`、`position_add`、`swing_t`）、[panfeng/portfolio/regime_gate.py](../../../panfeng/portfolio/regime_gate.py)。
- 持仓动作与止损底座：[panfeng/automation/profit_reduce.py](../../../panfeng/automation/profit_reduce.py)、[panfeng/automation/position_add.py](../../../panfeng/automation/position_add.py)、[panfeng/automation/swing_t.py](../../../panfeng/automation/swing_t.py)、[panfeng/stop/policy.py](../../../panfeng/stop/policy.py)、[panfeng/automation/heartbeat.py](../../../panfeng/automation/heartbeat.py)。
- 选池与撮合演进：[tools/pool_screener.py](../../../tools/pool_screener.py)、[docs/v2/implementation-plan/paper-limit-order-pricing-plan.md](paper-limit-order-pricing-plan.md)。

**为什么 P0 必须拆成 P0a → P0b**：因为 `industry_etf_map`、`etf_meta` 目前为空表且 `fund_daily_bars` 仅 7 只 ETF。如果一上来就盲目抓几百只 ETF 元数据与历史日线，既耗时又容易做无用功；先用库内现成的 **90 个 `881xxx.TI` 行业指数（5 年完整数据）** 跑完 **P0a** 验证逻辑，过门禁后再只为验证通过的核心方向补 **P0b** 真实 ETF 数据，零返工、衔接最顺。

---

## §3 目标架构蓝图与策略断舍离

### 3.1 Core–Satellite 双引擎目标架构

```text
                    ┌─────────────────────────────────────────┐
                    │   大盘环境总闸 (trend / range / weak)    │
                    │   (000001.SH MA20/MA60，唯一已证正贡献)   │
                    └───────────────────┬─────────────────────┘
                                        │
            ┌───────────────────────────┴───────────────────────────┐
            ▼                                                       ▼
┌────────────────────────────────────┐    ┌────────────────────────────────────┐
│  Core 核心仓（50%–60% 资金）        │    │  Satellite 进攻仓（40%–50% 资金）   │
│  ──────────────────────────────    │    │  ──────────────────────────────    │
│  • 行业/宽基 ETF 中长周期趋势轮动   │    │  • 废除 R60 追强换血               │
│  • 月/季低频调仓 + 波动率倒数加权   │    │  • 强行业内低波收敛/中期多头刚启动 │
│  • 免印花税 / 无退市暴雷 / 低磨损   │    │  • 低频 trend_breakout_pullback    │
│  • weak 市切换空仓/宽基防御         │    │  • P2 逐步叠加估值分位/业绩预期修正 │
└───────────────────┬────────────────┘    └───────────────────┬────────────────┘
                    └───────────────────┬─────────────────────┘
                                        ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│                 统一持仓管理与风控链（复用现有 v2_pipeline）                   │
│  • G1 动态减仓（suspected_breakdown 梯度减仓，保护本金）                       │
│  • G2a 双层追踪止损（建仓期 MA20 严防亏；大浮盈+已兑现核心底仓切 MA60 宽止损） │
│  • G2b 高位走弱兑现减仓（多族证据反双计，已全面实证正贡献）                     │
│  • G4 v2 正金字塔加仓（保本垫+trend市+高位排雷+限1次+0.5x，PF≥1.15 后解锁）    │
│  • G3 禁用走弱反 T，战略性退役（不介入主链收益决策）                           │
└───────────────────────────────────────┬──────────────────────────────────────┘
                                        ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│     执行与结算护城河（协同 paper-limit-order-pricing-plan.md 限价触达撮合）    │
│     低频交易 + ETF 免印花税 + 限价减少滑点 ⇒ 每年稳健节省 3%–5% 复利磨损       │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 3.2 明确断舍离清单（不再投入研发时间）

1. **停用 `pool_screener.py` 的 `R60 超额` 追强排序作为自动换血依据**（保持「仅提名、人工审核」边界，直到被 P0 新口径替代）。
2. **禁用 G3 走弱反 T，退役 G3 作为收益引擎**（不扩抓历史分钟线、不研发盘中做 T 撮合引擎、不放开 `allow_swing_t_execution` 与 `expand_t_legs`）。
3. **不重复检验已被 5 年 PIT 证伪的方向**：纯日线 OHLCV 的 20/60 日横截面动量/反转、MA 裸结构条件排列组合、静态 ROE 选股。
4. **不在未通过上游门禁前放开 `G4` 实盘执行**（即便重构为 `G4 v2`，也须等新上游 `PF ≥ 1.15–1.20` 达标后才拍板解锁）。

---

## §4 分阶段详细实施步骤与衔接门禁（P0a → P0b → P1 → P2）

### 与此前两个局部选项的关系说明

| 此前局部选项 | 在本计划中的归属 | 为什么要按当前顺序执行 |
| --- | --- | --- |
| **选项 2**（替换上游选股漏斗回测） | **升级为 P0a**（并剔除已被证伪的静态 ROE / 纯反转，聚焦 ETF 趋势轮动 + 去 `R60` 低频突破） | 先确认发动机能否长期正复利，避免先灌数或先调执行层最后发现底层仍亏 |
| **选项 1**（`G4 v2` 落代码 + 禁 G3 反 T） | **纳入 P1**（并补上 G2a 大浮盈切 `MA60` 宽止损） | 上游通过后再做结构化装配；即使 `G4 v2` 提前落代码，也仍保持默认关闭等待上游过门禁 |
| **新增 P2**（估值分位 + 业绩预期修正） | **长期独立并行轨** | 突破“纯日线 OHLCV 信息已穷尽”天花板，不阻塞 P0/P1 上线 |

---

### 阶段 P0a：上游核心发动机零前视只读回测（零新数据债）

**目标**：在不改动生产代码/数据库、不补新外部数据的前提下，验证 Core 与 Satellite 两台新发动机的 3–5 年真实复利能力。

- **P0a-1：Core 行业/宽基趋势轮动回测**
  - **数据**：库内 90 个 `881xxx.TI` 行业指数（`2022-01-04 ~ 2026-12-31` 全 5 年 + `2024-01-02 ~ 2026-12-29` 近 3 年对照）+ 现有 7 只 ETF（`fund_daily_bars`）做跟踪偏差抽检 + `000001.SH` 大盘择时。
  - **摩擦口径**：按 ETF 真实费率（佣金 3bp 最低 ¥5、**免印花税**、单边滑点 5bp / 10bp 双档敏感性），次日开盘成交、零前视。
  - **对比变量**：
    - 调仓频率：月频 vs 季频（检验降低换手对复利的贡献）；
    - 选行业方式：中长趋势滤波（如站上 `MA60`/`MA120` + 排除短期过热暴涨行业）vs 现行短期 `R60` 排名；
    - 权重方式：等权 vs 波动率倒数加权（控制单行业回撤贡献）；
    - 择时总闸：无闸 vs 大盘 `weak` 市降仓/空仓防御切换。
- **P0a-2：Satellite 去 `R60` 追强个股选池回测**
  - **数据**：`daily_bars`（5,381 只个股，`2022–2026` 5 年 + `2024–2026` 3 年），尽量声明行业成分快照边界。
  - **对比方案**：对比现行 `R60 超额` 排序 vs **剔除 R20/R60 过热拥挤组后的「强行业内低波收敛 / 中期多头刚启动」排序**，统一配对低频 `trend_breakout_pullback` + `V4（G1+G2a+G2b）`（并对照 `G4 v2`）。
- **P0a-3：Core + Satellite 组合级联合回测与归因**
  - 按 `60/40` 与 `50/50` 配比跑联合净值、年化 CAGR、最大回撤、Calmar、逐年收益（2022/2023/2024/2025/2026）、盈亏比 PF 与换手率，必须通过期末资产与逐笔盈亏双向对账断言（`误差 < 1e-4`）。
  - 输出报告归档至 `docs/v2/implementation-plan/evidence/`（新目录，不覆盖历史证据）。

**硬门禁 `Gate P0a → P0b/P1`（全部满足才放行）**：
1. 3 年与 5 年零前视均跑赢上证指数及原 `Mode1~4`；
2. 联合组合盈亏比 **`PF ≥ 1.15–1.20`**，最大回撤 **`≤ 18%–20%`**；
3. 逐年稳健（不依赖某单一高 β 年份或单一幸运个股），且双档滑点下仍保持正超额。

---

### 阶段 P0b：按需补齐精选 ETF 数据底座

**前置**：`Gate P0a` 通过。

- **步骤**：
  1. 仅针对 P0a-1 验证通过的宽基与高频入选行业方向，人工核验生成对应映射文件（严格遵守 [panfeng/rotation/etf.py](../../../panfeng/rotation/etf.py) 规范：填实 `confidence` 与 `manually_verified=true`，拒绝跨分类体系自动猜名）。
  2. 导入 `etf_meta`、`industry_etf_map`，拉取对应完整历史前复权 `fund_daily_bars`（剔除规模过小/日成交额不足的僵尸 ETF）。
  3. 用真实 ETF 日线复跑 P0a-1，校验指数代理 vs 真实 ETF 的跟踪误差、折溢价及流动性参与率，误差可接受后再进入 P1 接线。

---

### 阶段 P1：持仓增强与风控模块工程落地

> 每个代码批次严格遵循：**红灯单测 → 最小完整实现 → 定向 pytest + 全量回归 + `ruff` / `mypy` → 真实数据副本回放 → 进度 tracker 更新**。

- **P1-1：重构 `G4 v2`（`v2b_trend_clean`）**
  - **涉及文件**：[panfeng/automation/position_add.py](../../../panfeng/automation/position_add.py)、[tests/test_position_add.py](../../../tests/test_position_add.py)、[web/src/display/labels.ts](../../../web/src/display/labels.ts)。
  - **改动要点**：
    1. 将原 `current_price > average_cost` 升级为 **`structural_stop >= average_cost` 或浮盈垫 `≥ max(1×ATR14, 3%)`**；
    2. 新增硬闸：仅 `market_regime == "trend"` 放行（`range` / `weak` / `unavailable` 全部 fail-closed 拦截）；
    3. 排除高位风险：`overextended`、`acceleration_risk != "none"` 或 `len(_weakening_evidence) >= 1` 一律拒加；
    4. 生命周期约束：单次持仓最多加仓 **1 次**、距上次买入至少 **≥ 5 个交易日**冷却；
    5. 正金字塔定仓：加仓量 `≤` 初始底仓的 **50%**，单票上限从 35% 收紧为 **30%**（仍严格受总在场本金风险帽 3% 约束）；
    6. **默认开关保持 `allow_position_add_execution=False`**（观察计数模式），待新上游实跑过门禁后由老大拍板开启。
- **P1-2：禁用 G3 走弱反 T 并战略性降级 G3**
  - **涉及文件**：[panfeng/automation/swing_t.py](../../../panfeng/automation/swing_t.py)、[tests/test_swing_t.py](../../../tests/test_swing_t.py)、[docs/v2.1/position-action-strategies.md](../../../docs/v2.1/position-action-strategies.md)。
  - **改动要点**：高位走弱全部归口 G2b（`profit_reduce`）直接减仓，明确关闭走弱触发的 `INVERSE_T` 产出（避免与 `BuybackCommitment` 自伤冲突）；保留既有契约/账本测试兼容，`allow_swing_t_execution=False` 与 `expand_t_legs=False` 保持永久默认关闭并在文档中注明“战略性退役为观察项”。
- **P1-3：预研并验证 `G2a` 双层追踪止损（右尾凸性增强）**
  - **涉及文件**：[panfeng/stop/policy.py](../../../panfeng/stop/policy.py)、[panfeng/automation/heartbeat.py](../../../panfeng/automation/heartbeat.py)（先做只读消融回测，确认显著提升 Calmar 再改生产代码）。
  - **核心设计**：建仓初期沿用 `MA20` 移动止损严防回撤；当持仓达到结构性大浮盈（且 G2b 已在高位兑现减掉部分机动仓锁定利润）后，剩余核心底仓自动切换至 **`MA60` 或宽 ATR 追踪止损**，严格保持「只上移不下移」和 `StopPolicyAdjustment` 全量审计，解决牛市被 `MA20` 过早洗出的痛点。
- **P1-4：上游新引擎接入扫描与决策链**
  - 将 P0a/P0b 验证通过的 Core ETF 轮动与 Satellite 去 `R60` 选池逻辑接入 [tools/pool_screener.py](../../../tools/pool_screener.py) 与 [panfeng/automation/v2_pipeline.py](../../../panfeng/automation/v2_pipeline.py)（初期维持「仅提名、人工审核」边界，不急于开 `pool_auto_apply`）。
  - 与 [paper-limit-order-pricing-plan.md](paper-limit-order-pricing-plan.md) 的限价触达撮合协同落地，观察真实滑点改善幅度。

---

### 阶段 P2：长期数据与新信息源护城河（并行推进，不阻塞 P0/P1）

目的：突破“纯日线 OHLCV 信息已穷尽”的长期天花板，为 Satellite 个股仓培育真正的非量价 α。

- **P2-1：历史估值分位持续积累**
  - 建立 `valuation_snapshots` 日/周度稳定前向采集与完整性监控（PE_TTM、PB_MRQ、PS_TTM、PCF_TTM，后续评估股息率与自由现金流），攒够截面后支持估值历史分位过滤（避开极端估值拥挤区）。
- **P2-2：基本面质量修复与真 PIT 预期数据规划**
  - 补全 `fundamentals_snapshots` 2026 缺失期（修复新鲜度）；调研并规划**真 PIT 业绩预告 / 财报超预期 / 卖方盈利预期上修（Consensus Revision）**数据源（严格带真实披露时间戳，杜绝重述前视）。
- **P2-3：按预注册纪律重启剩余信号族名额（5/6、6/6）**
  - 只有当新信息源样本达标后，才按 [signal-family-evaluation-plan.md](strategy-families/signal-family-evaluation-plan.md) 预注册判据开启新族验证，杜绝事后挑参数。

---

## §5 风险控制、红线与明确不做事项

1. **硬边界（全程生效）**：
   - `research-only`、`fail-closed`：永远不直连券商、不自动真实下单、证据缺口不猜默认值。
   - **未获明确拍板，不修改 `configs/automation.yaml`、`configs/watchlist.yaml` 或生产账本**。
   - 所有研究回测必须使用 `DuckDB read_only=True`，不写生产库；实盘模拟数据变更仅走既定迁移与回放验收流程。
   - 每个代码改动批次必走 TDD 红灯→绿灯、定向 pytest + 全量回归、`ruff` / `mypy` 零新增问题。
2. **反过拟合与验证纪律**：
   - 所有 P0a/P1-3 策略检验必须同时覆盖 **2022–2026（含熊市、震荡、结构牛）** 与 **2024–2026** 双窗口。
   - 必须通过**期末权益 vs 逐笔已实现+未实现盈亏−费用**双向对账断言（误差 `< 1e-4`）。
   - 必须显式披露残余数据边界（如 `sector_memberships` 非历史 PIT 快照、退市覆盖、停牌与涨跌停近似、滑点双档敏感性）。
   - 任何单一年度/单一标的贡献过大（如剔除 Top 3 盈利回合后净值为负）的方案一律判不稳健，不得晋升。

---

## §6 建议的下一步执行顺序（可直接开工清单）

1. **立刻开工（P0a-1）**：编写只读回测脚本，用库内 90 个 `881xxx.TI` 行业指数 + 现有 7 只 ETF + `000001.SH` 大盘择时，跑完 **Core 趋势轮动（月/季频 × 均线滤波 × 波动率倒数 × 大盘闸 × 双档滑点）** 3 年与 5 年对比报告并归档至 `docs/v2/implementation-plan/evidence/`。
2. **紧接着（P0a-2 & P0a-3）**：跑完 **Satellite 去 `R60` 追强选池 + `trend_breakout_pullback` + `V4` / `G4 v2`** 消融，以及 **Core + Satellite 联合组合回测**，对照 `Gate P0a` 做去伪存真裁决。
3. **过门禁后推进 P0b + P1**：按需灌入精选 ETF 映射与历史日线；同期落地 **G4 v2 重构（`position_add.py`）**、**禁用 G3 走弱反 T（`swing_t.py`）** 与 **G2a 双层追踪止损消融**。
4. **并行启动 P2**：在调度日常任务中固化 `valuation_snapshots` 前向采集与基本面缺口修补，持续积累长周期护城河。

---

## 附：本次引用证据与关键源码索引

- 信号族研究裁决：[verdict-batch1.md](evidence/signal-family-research/verdict-batch1.md)、[probe-cross-section-momentum.md](evidence/signal-family-research/probe-cross-section-momentum.md)、[verdict-quality-factor.md](evidence/signal-family-research/verdict-quality-factor.md)、[signal-family-evaluation-plan.md](strategy-families/signal-family-evaluation-plan.md)
- 2026-12-29 三年回测证据：[position-action-3y-validation.md](evidence/position-action-3y-backtest-2026-12-29/position-action-3y-validation.md)、[integrated-pool-action-3y.md](evidence/position-action-3y-backtest-2026-12-29/integrated-pool-action-3y.md)
- 持仓动作设计与执行价格方案：[position-action-strategies.md](../../v2.1/position-action-strategies.md)、[paper-limit-order-pricing-plan.md](paper-limit-order-pricing-plan.md)
- 涉及生产源码：[tools/pool_screener.py](../../../tools/pool_screener.py)、[panfeng/rotation/etf.py](../../../panfeng/rotation/etf.py)、[panfeng/automation/position_add.py](../../../panfeng/automation/position_add.py)、[panfeng/automation/swing_t.py](../../../panfeng/automation/swing_t.py)、[panfeng/automation/profit_reduce.py](../../../panfeng/automation/profit_reduce.py)、[panfeng/automation/v2_pipeline.py](../../../panfeng/automation/v2_pipeline.py)、[panfeng/automation/heartbeat.py](../../../panfeng/automation/heartbeat.py)、[panfeng/stop/policy.py](../../../panfeng/stop/policy.py)、[panfeng/portfolio/regime_gate.py](../../../panfeng/portfolio/regime_gate.py)、[panfeng/portfolio/t1.py](../../../panfeng/portfolio/t1.py)
