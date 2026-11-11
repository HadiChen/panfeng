# 指标与技术正确性审计（2026-11-11）

> 只读审计，未修改任何生产代码 / 配置 / 数据；未联网抓数、未连券商。
> 方法：三路并行静态审查 + 本地 DuckDB 只读查询 + 独立参考实现复算。
> 解释器：`/Users/huadi/opt/anaconda3/envs/panfeng/bin/python`。
> 复算脚本：`/tmp/pf_verify.py`（本人复核）、`/tmp/panfeng_audit.py`、`/tmp/panfeng_audit_mini.py`（子代理）。
> 三路明细：`/tmp/pf_audit_indicators.md`、`/tmp/pf_audit_pipeline.md`。

## 复核范围

| 维度 | 覆盖 |
|---|---|
| A 指标/因子/统计量 | `panfeng/indicators/*`、`ml/features.py`、`screening/*`、`factors/*`、`backtesting/analyzers.py`、`automation/signal_input.py`、`tools/analysis/*` 共 22 个模块 |
| B 回测/成本/撮合 | `panfeng/backtesting/*`、`tools/backtest.py`、`docs/backtesting.md`、对应测试 |
| C 决策链/数据口径/paper | `signal_input`、`time_context`、`trading_calendar`、`execution/*`、`tools/paper_round.py`、`tools/heartbeat.py`、`configs/*.yaml`、148 份 v2 冻结报告 |
| D 质量门 | `docs/quant-standards-and-limits.md` 自定标准、过拟合检验四件套、多重检验、容量、合规、测试基线 |

---

## 一、成立（有数值/行号证据）

**指标数学层**（独立复算逐值比对，全部 MATCH）

1. SMA/MA：`ma.py:19`，40 根逐值一致，`min_periods=window` 保证预热不伪造值。
2. RSI(Wilder) `rsi.py:26-64`：种子=前 14 个 delta 的 SMA、`(prev*13+g)/14` 递推，末值 73.649397 与手写一致；无亏损→100、全平→50。
3. MACD `momentum.py:46,56,129`：`α=2/(n+1)`、首值种子、`hist=2*(dif-dea)`，复算 `dif=1.1865515 / dea=1.1296325 / hist=0.1138380` 全 MATCH。
4. ATR(Wilder) `volatility.py:201,276-289`：TR 含前收、要求 `window+1` 根才出值，`atr=0.893530 / atr_pct=0.0516491` MATCH。
5. 布林 `volatility.py:56,126-140`：population std(ddof=0)，middle/upper/lower/%B 全 MATCH；`span=0` 回退 0.5。
6. 日线 VWAP `volume.py:20,98-118`：`Σ(typical·vol)/Σ(vol)`，15.383032 MATCH；零成交→`unknown`（fail-closed）。
7. Pearson/Spearman/平均秩 `factor_rank.py:185-219`、`sector_strength.py:256-268`：`_pearson=0.9268688`、`_spearman=0.9030303` 与手写一致；`var<=0→None`。
8. 最大回撤 `analyzers.py:189-202`：running-peak，`[100,110,120,90,130,100,140]→25.0%` MATCH。
9. 跨标的隔离 `ml/features.py:52,69,79,87`：所有 `shift/rolling` 均 `groupby("thscode")`，TR 前收按标的 shift，构造 A/B 无串标的。
10. 逐日分位排名 `ml/features.py:139-152`：`groupby("trade_date").rank(pct=True)`，只用当日横截面。
11. 前瞻收益 `factor_rank.py:71-84`、`ml/features.py:102-121`：`shift(-horizon)` **仅用于 label** 且在白名单，特征侧无前视。
12. 累计 VWAP `tools/a_share_intraday_probe.py:560-572`：`Σturnover/Σvolume`，零量→None、inf/NaN 拦截。
13. 前 20 日高低 `signal_input.py:859-871`：`close.shift(1).rolling(20)`，不含当日。
14. 复权冲突检测 `v2_pipeline.py:1176-1202`：多口径→`adjustment_mode_conflict`，仅单一口径落地。
15. 预热诚实协议 `protocol.py:97-102`：`unknown` 禁止携带 `values`。

**回测/撮合层**（8 根 K 线迷你场景，手算与输出差额 `0.00000000`）

1. 信号 bar N 收盘 → bar N+1 **开盘**成交；`engine.py:703` 未开 `cheat_on_open`；`tests/test_backtest_strategies.py:662-664` 断言 03-05 信号 / 03-06 成交 @113.0。
2. A 股 T+1 买入当日禁卖 `brokers.py:147-155,185-188`；100 股整手 `:43-52`；禁裸卖空/融资 `:173-183` + `comminfo.py:129 leverage=1`。
3. 资金不足→`Margin` 拒单并落盘 `analyzers.py:452-456`，非静默丢单；最低佣金 5 元、印花仅卖边 `:70-81`。
4. 停牌 / 一字涨停拒买 / 一字跌停拒卖 `:157-179,190-213`；未拒卖涨停、未拒买跌停，方向正确。
5. 样本内外 / walk-forward / 敏感性隔离 `engine.py:283-337,340-411`，测试窗不重叠；敏感性预声明 "never selected from results"。
6. 信号层无前视：`base.py:317-329` 只取 `[-1..-20]`；`engine.py:1115-1132` 全 trailing；基准状态用 `bisect_right` 只取 ≤ 当日。
7. 数据资格 fail-closed `feeds.py:109-182`（OHLC 有限/为正、日期严格递增、source/adjust 单一、warmup 60 bar）。
8. 回撤基于逐日 `broker.getvalue()`；胜率按含费 `net_pnl>0`；`total_return` 含现金+未平仓市值。

**决策链/数据口径层**

1. PIT 三重门 `signal_input.py:1909-1921` + `time_context.py:168-178` 双截断 + `:1363-1385` 精确 fact 匹配；close 把 `as_of` 钉在 15:05 北京且要求 `generated_at` 当天。
2. 三表分派 `signal_input.py:735/804/827-829/938`：指数→`index_daily_bars`、ETF→`fund_daily_bars`、个股→`daily_bars`，全程 `thscode`，无跨表 join 错位。
3. 主链假 K 防护 `trading_calendar.py`（唯一真源 akshare、fail-closed）+ `fetch_hithink.py:154-184`（落库前无条件丢弃，与 `--allow-non-trading-day` 解耦）+ `heartbeat.py:98`（早于配置加载/落盘）。
4. paper 成交价时点 `broker.py:434-451` `decision_after_close` 门禁 + `round.py:403-407` 当日 close 不消费 + `:485-497` 无 15:05 fresh bar 拒单。
5. 内容寻址幂等 `orders.py:513-524`（排除 `created_at`）、`broker.py:530-537`、多重去重。
6. 冻结报告 `paper_round.py:78-95` 每 session 取最新一份 + sha256 严格比对；`pnl.py:278-309` FIFO + 费用份额残差 + 零 pnl 计亏损防胜率虚高。
7. execution 链费率**无硬编码**，`automation.local.yaml:21-25` → `broker.py:507-525` / `orders.py:885` / `v2_pipeline.py:1942-1952`。
8. 配置契约完整（`candidate_pool` 等新段同步 optional_keys + 解析 + 校验 + 测试）；`market_regime.py:20-24` / `sector_stage.py:34-42` 只读当行，与 `docs/technical-architecture.md:91-102` 一致。

---

## 二、不成立（会导致信号/结论失真）

### 严重 · 必修

| # | 结论 | 证据 | 影响 |
|---|---|---|---|
| P1 | **RSI14 有两套互不一致的实现** | `rsi.py:26-64` Wilder(SMA 种子) vs `engine.py:1125-1131` `ewm(alpha=1/14, adjust=False)` 首值种子。本人独立复算：同 40 根样本 Wilder=86.461230 / ewm=87.281077，差 −0.819847；子代理样本末值差 −1.704583、逐值最大差 **11.245519** | 回测与生产信号链的 RSI 不是同一个数，可跨过 70 超买线；回测结论无法复现生产信号 |
| P2 | **ATR 三套口径混用，`atr_pct_20` 名不符实** | `volatility.py:287-289` Wilder RMA(14) vs `ml/features.py:78-84` `TR.rolling(20).mean()/close*100` vs `tools/analysis/stop_baseline_replay.py:427` `TR.rolling(14).mean()`。本人复算 Wilder14=0.727948 / SMA20=0.741500（+1.86%）；子代理波动突变样本差 **+10.3% ~ +37.1%**。`volatility.py:19-30` 文档自己写明「混杂会与桌面端不一致」 | 止损位、`atr_r`、波动率归一化阈值、replay 基准全不一致 |
| B1/F8 | **回测用项目已明文作废的旧费率，且两套并存** | `brokers.py:14-16` `0.0003` / `0.001`；`engine.py:122,124`、`tools/backtest.py:84,90`、`oos_runner.py:224-249` 均沿用。权威 `automation.local.yaml:21-25` = 买 `0.00026`/最低5、卖 `0.0005`、滑点 `0.001`；`paper-trading-landing-plan.md:98-101` 明文「原计划佣金万3/印花千1 是旧口径…**不得另设一套常量**」；`budget.py:46-64` 为唯一真源 | 回测 walk-forward 结论与模拟盘/三方对账**不在同一费率口径**；卖边成本 2.6 倍 |
| B2 | **CLI 默认滑点 0.0，报告却硬编码声称 `slippage=true`** | `tools/backtest.py:49` `default=0.0`；`docs/backtesting.md:59-66` 示例不带该参数；`analyzers.py:241-251` `DEFAULT_ASSUMPTIONS["slippage"]=True`；`engine.py:804-812` 传的键名不同，无法覆盖布尔；`reports.py:166-174` 原样渲染；`test_backtest_analyzers.py:215-216` 把误导写进断言。本人复算：单次 5000 股往返，`旧口径(滑点0)=−1079.50`、`旧口径(滑点0.001)=−1179.45`、`BudgetPolicy=−1137.88`；**默认相对权威虚高 58.38 元（+0.1156% 名义额）**，仅滑点开关差额 99.95 元 | 直接违反 `docs/quant-standards-and-limits.md`「要报告手续费和滑点」；默认 CLI **高估收益** + 报告误导 |
| C1 | **三个能写 bar 表的 fetch 入口没有交易日历守卫 / 落库前丢弃** | 守卫只在 `fetch_hithink.py`(10 处)、`fetch_sector_indices.py`(2 处)、`heartbeat.py`；`fetch_akshare.py:229-234` 写 `fund_daily_bars`/`daily_bars`、`fetch_universe_bars.py:179`→`bars_ingest.py:115-116` 写 `daily_bars`、`fetch_factor_benchmark.py:76-77` 写 `index_daily_bars`，三者 grep 命中 **0**。已亲自核对写入语句 | 休市日跑会写入零波动假 K，与 `trading_calendar.py:5-12` 记载的 09-12/09-25 已发生污染同型，直接污染 MA/RSI/ATR |

### 中等 · 应修

| # | 结论 | 证据 |
|---|---|---|
| P3 | **量比分母含当日，系统性低估放量** | `volume.py:144,150` 与 `ml/features.py:87-89` 用 `values / values.rolling(N).mean()`（含当日）。本人复算 `[100×5, 500]`：项目 **2.777778** vs 标准（不含当日）**5.000000**，低估 **44.44%** |
| P4 | 停牌零成交量 → `inf` 未拦截 | `volume.py:151`、`ml/features.py:87-89` 无分母 masking；`[0×10,100×5]` 末值 `inf`，污染下游 rank |
| P5 | 板块相关性窗口 off-by-one（声称 20 日实为 19 日） | `sector_strength.py:233-237` `range(len-20+1, len)` 恒取 19 个收益；本人复算确认 19 vs 20。应为 `range(len-CORRELATION_WINDOW, len)` |
| P7 | 日内 VWAP 分子/分母 bar 集合不一致 | `intraday_vwap.py:62-68` turnover 累加所有非 None，volume 只累加 >0；`volume=[100,0,100] / turnover=[1000,500,1200]` → 13.5 vs 正确 11.0（+22.7%） |
| B6 | 涨跌停判定读执行 bar **全日 OHLC**（时点错配）+ 不覆盖 ST 5% | `brokers.py:157-179,190-213` 仅 `open==high==low==close` 才拒。实测 ST 5% 一字涨停 `Completed @10.50`、非一字涨停开盘 `Completed @11.00`（用收盘后才知道的"盘中打开过"允许开盘成交） |
| B5 | 前复权序列无复权锚点、分红送转不处理、强制 forward 无法交叉校验 | `engine.py:117,173-174`；`feeds.py:232-244` 无复权因子表；项目 `07-hard-work-progress-tracker.md:302` 自认为未修项 |
| C2 | `paper_round.py --date` 无交易日/未来校验，日历从 `daily_bars` 循环论证 | `paper_round.py:45-47,136,171-175`；`trading_calendar.py:14-15` 明确「拿它当日历是循环论证」；对比 `heartbeat.py:98` 有守卫 |
| C3 | 148 份冻结报告中 **60 份缺 sha256 sidecar**，缺时仅 warning | 本人只读复现：`报告总数 148 / 有 sidecar 88 / 缺 60`；`paper_round.py:86-99` `accepted unverified` 不阻断 |
| C4 | 结算 mark 允许用未过 15:05 的半成品 bar（**存疑，未独立复验**） | `round.py:570-578` `stale_marks` 只 warning；子代理只读查询称当日 `daily_bars` 8 行全为 14:32 盘中、≥15:05 为 0 行。成交侧拒单正确，但持仓 mark / `used_risk_budget` 用盘中价。⚠️ 本次复核时生产库被 PID 94003 独占，该数据证据**未能独立复验**（见第三节），按质量门维持「存疑」 |

### 轻微 / 口径不一致

- P6 同名 `relative_strength` 两种口径：`features.py:29` / `factors.py:128-130` 差值 vs `sector_strength.py:170-172` 比率（+10% vs +5% → 5.000000 vs 4.761905）。
- P8 波动率 std ddof 与量纲不一致：`factors.py:102` ddof=0 ×100 vs `ml/features.py:63-65` ddof=1 不乘（差 2.60% / 量纲 100 倍）。
- P9 MACD `histogram_state` 用 `abs()` 判扩张（`momentum.py:154-156`），柱 +2→−3 被判 expanding。
- P10 同名 `win_rate` / `max_drawdown` 跨模块符号单位不同；`holding_days` 用自然日（`analyzers.py:113`）。
- P11 复权口径跨工具混用：主链 `qfq` 前复权 vs replay/池子 `forward`。
- B3 印花税 0.001 是 2023-08-28 前的旧税率（现行卖出单边 0.05%）；B4 过户费无独立科目，成本科目无法逐项对账。
- B7 报告缺夏普/年化/波动率，年度收益未年化且混排（`analyzers.py:212-229,300-304`）。
- C5 `heartbeat.py --date` + `--generated-at` 可生成任意历史交易日的「市场会话」冻结报告（PIT 过滤仍生效，不会用未来数据，但会放大 C2/C3）。
- C6 `ingested_at` 时区靠 DuckDB 隐式转换（`round.py:138-153` naive 比较），当前 `Asia/Shanghai` 正确，容器 TZ=UTC 会系统性误判 stale。
- C7 费率注释/示例仍写 `0.00025`（`automation.yaml:86`、`budget.py:23`），生效值 `0.00026`，易误导。

### 缺口（非 bug，但按机构标准是缺项）

- **P12**：全仓库 Grep `sharpe|sortino|calmar|annualiz|risk_free|monte carlo|deflated sharpe|bonferroni|fdr` → 除一处测试注释外**零实现**。故不存在"夏普口径错误"，属功能缺口。
- **过拟合检验四件套**：样本内/外切分 ✅、参数敏感性预设 ✅、成本敏感性（费率/滑点参数可配）✅、**蒙特卡洛 / Deflated Sharpe ❌**。
- **多重检验校正**：项目有 IC / 因子排名（`factor_rank.py:87-152`），但未登记尝试因子总数、无 Bonferroni / BH-FDR 校正。
- **容量评估**：`liquidity_participation_rate=0.10`（单笔 ≤ 近 5 日均量 10%）是参与率上限 ✅，但无冲击成本曲线、无「目标规模 ÷ 容量上限」占比。
- **Step 0 五要素**：标的池/市场（watchlist + sector_indices）✅、交易频率（日线 T+1）✅、资金规模（10 万虚拟）✅、回测区间与成本假设 ✅、禁杠杆做空 ✅ —— 齐备，但成本假设因 B1/B2 **口径不自洽**。
- **合规**：`research_only` / 不连券商 / 不下单在 `orders.py`、`engine.py:837`、`docs/backtesting.md:3` 及 UI 页面均有声明；未见荐股/目标价/收益承诺。红涨绿跌配色未在本次范围逐项核。

---

## 三、测试基线与复现性（本次实跑）

命令：`/Users/huadi/opt/anaconda3/envs/panfeng/bin/python -m pytest --no-header -p no:cacheprovider --basetemp=$(mktemp -d /tmp/pf.XXXXXX) -q`

结果：**3534 passed / 3 failed / 1 warning，613.16s**。

3 个失败：
- `tests/test_lifecycle_evidence_bridge.py::test_lifecycle_cli_requires_and_binds_frozen_strategy_manifest` → `lifecycle report blocked: validation database cannot be opened read-only`
- `tests/test_min_repro_gaps.py::test_gap19_extended_indicator_producers_exist` → `duckdb.IOException: Conflicting lock ... PID 94003`
- `tests/test_raw_evidence_traceability.py::test_every_raw_citation_resolves_to_a_real_file` → 同上

**VERDICT：不成立（作为代码缺陷）· 环境性失败**。单独串行重跑这 3 个用例，仍以同样 3 个错误失败（1.41s）。根因唯一且身份已确认：`data/panfeng.duckdb.writer.lock.json` 记 `owner=fetch_universe_bars / pid=94003 / started_at=2026-11-11T08:42:50Z`（北京 16:42:50），即 **16:40 全市场日线增量自动化 `e3dfa80c` 的生产补数进程**；`lsof` 显示它以读写模式持有 `data/panfeng.duckdb`（FD 3u）并持续写 WAL（16:57 仍 1.7 MB）。DuckDB 单写者锁使所有 `read_only=True` 连接被拒。**这是生产补数任务，不要杀**；在它释放前 17:30 的 close 轮（校验库 + daily_brief + paper_round）同样会被挡。运维建议：把 16:40 增量挪到 18:30（收盘轮之后），或给 17:30 加「等锁释放再跑」容错。

**但这里有一条真实技术债（T1，中等）**：这 3 个测试直接连**真实生产库**做只读校验，不走 fixture / 临时库。只要存在任何常驻写连接（automation、dashboard、另一个 pytest），基线就全线红，且报错看起来像「代码坏了」。建议改为校验 `tmp_path` 里的库副本，或加统一的 `writer_lease` 协调。这也解释了为什么本次 C4 的数据证据无法独立复验。

---

## 四、自动不放行触发项与最终判定

按 `reality-check` 质量门口径，命中：

1. **成本口径与报告不一致**（B1/B2）：代码口径、成本参数与报告「逐项一致」不成立 → 不放行。
2. **过拟合四件套缺项**（蒙特卡洛 / Deflated Sharpe）→ 不放行。
3. **多重检验未校正**（因子 IC 结论）→ 不放行。
4. **容量评估不完整**（无冲击成本曲线）→ 不放行。

**但需区分对象**：本项目 `docs/quant-standards-and-limits.md` 自我定位为「量化辅助执行，不假装机构级量化系统」，其自定反过拟合规则只要求 train/test 切分、参数敏感性、按状态/板块报告、报告最差阶段——**这些项目基本具备**。因此：

- 若把 `walk-forward +88.5%` 之类的结论当作**可交付的策略研究报告 / 可直接外推的收益证据** → **不放行**。
- 若作为**研究决策支持系统的内部计算引擎** → **有条件交付**：底层数学、PIT、T+1、撮合时点、幂等结算均成立；但必须先修下列门禁，且在修完前不得把回测结论与模拟盘/实盘做三方对账。

**交付后需跟进（按优先级）**

1. 统一 RSI 到 Wilder（`engine.py:1125-1131` 复用 `rsi.py`）；统一 ATR 到 Wilder（`ml/features.py:78-84`、`stop_baseline_replay.py:427`）。
2. 删除 `brokers.py:14-16` 自设常量，回测从 `BudgetPolicy` 取费率；`tools/backtest.py:49` 默认滑点改 `0.001`；`analyzers.py:241-251` assumptions 由实际 config 生成并修 `test_backtest_analyzers.py:215-216` 的固化断言；`docs/backtesting.md:46-47,59-66` 同步。
3. 给 `fetch_akshare.py` / `fetch_universe_bars.py`(含 `bars_ingest.py`) / `fetch_factor_benchmark.py` 复用 `_guard_target_date` + `_drop_non_trading_days`。
4. 量比分母改 `shift(1).rolling(N).mean()`，分母为 0 输出 NaN；修 `sector_strength.py:236` 的 off-by-one。
5. `paper_round.py --date` 加 `is_trading_day` fail-closed + 拒绝未来日期，日历走 `trading_calendar.trading_days()`；补齐 60 份存量 sha256 sidecar 或回放时强制拒绝缺失。
6. `brokers.py:190-213` 涨跌停改为只用 `open[0]` 与 `close[-1]` 判开盘封板，按板块/ST 提供 `limit_pct`；`round.py:570-578` stale mark 升级为不重估。
7. 补夏普/年化/波动率，登记因子尝试总数并做多重检验校正，补冲击成本曲线（若要把研究结论对外）。
8. **测试隔离与调度（T1）**：3 个直连生产库的用例改走 `tmp_path` 副本；把 16:40 全市场增量挪到 18:30（收盘轮之后）或给 17:30 加等锁容错 —— 当前 `fetch_universe_bars`(pid 94003) 长时间持写锁，17:30 收盘轮有拿不到库的风险。

---

## 五、一句话结论

**底层指标数学和决策链 PIT 是可信的（15+11+10 项确认成立），但项目存在系统性的「同名指标多套口径」与「回测成本口径自成一套」问题：量比把 5 倍放量算成 2.78 倍、RSI 回测与生产差最多 11 点、ATR 三套差 10~37%、默认回测少计滑点却报告已计、且 3 个写库入口没有休市日守卫。这些不是风格问题，是会直接改变信号和收益结论的实质错误。全量测试 3534/3537 通过，3 个失败均为 DuckDB 单写者锁造成的环境性失败，非代码缺陷。**

*注：本次为只读审计，未运行 `data sync` / `data init` / 任何 `fetch_*`；未修改任何生产代码 / 配置 / 数据，唯一新增文件为本报告。测试基线 3534 passed / 3 failed（环境锁冲突，见第三节）。*
