# Backtrader 研究回测

第 5 阶段用于检验右侧交易规则是否具有继续研究的价值。它只读取本地 DuckDB，使用 Backtrader 模拟成交并生成 JSON/Markdown 报告；不连接券商，也不提交真实订单。

## 数据资格

- 可交易数据只允许来自 `daily_bars` 的规范 A 股代码，当前固定为 `source=hithink`、`adjust=forward`。
- `000001.SH` 从 `index_daily_bars` 读取，只用于标记 `trend`、`range`、`weak` 市场状态，不可交易。
- ETF、指数、板块指数和无法规范化的代码全部 fail-closed，不会静默跳过。
- 每个股票和基准都必须拥有至少 60 个有效预热 bar。分割和滚动模式按数据库中的真实交易日计算预热窗口，不按自然日估算。
- OHLC 必须有限且为正，日期必须严格递增且唯一，成交量不得为负；成交量为零的 bar 可以保留，但该 bar 的订单会被拒绝。
- 单次运行不能混用来源或复权口径。报告保留所用来源、复权、数据区间和标的列表。

## 策略

### `ma5_pullback_right_side`

- `ma5 >= ma20`
- `low <= ma5 * 1.015`
- `ma5 <= close <= ma5 * 1.03`
- `distance_ma20_pct < 8`
- `rsi14 < 80`

### `trend_breakout_pullback`

- 突破阈值使用不含当前 bar 的前 20 个 bar 最高价。
- 突破时要求 `close > prior_high_20`、`distance_ma20_pct < 8`、`rsi14 < 80`。
- 突破后最多保留 10 个 bar；回踩要求 `low <= ma20 * 1.01` 且 `ma20 <= close <= ma20 * 1.03`。
- 一次成功入场会消费本次突破状态，避免退出后复用同一窗口再次入场。

### `sector_prelaunch_starter`

- 必须通过 `--watchlist-groups` 指定股票分组。
- `ma5` 当日严格上穿 `ma20`。
- `ma20 <= close <= ma20 * 1.05`。
- `1.0 <= volume / prior_ma5_volume <= 1.8`。
- `50 <= rsi14 < 75` 且 `distance_ma20_pct < 8`。
- 这是 watchlist 分组和日线指标组成的代理规则，不等同于真实盘中板块确认。

三个策略统一在收盘后产生订单，最早在下一交易日开盘尝试成交；统一退出规则为收盘跌破 MA20 后在下一交易日尝试卖出。

## 成交假设

- A 股 T+1：买入成交当天禁止卖出。
- 买入数量按 100 股整数手向下取整，不允许裸卖空、持仓加仓或超出最大持仓数。
- 默认佣金率 `0.0003`，每笔最低佣金 `5` 元；默认卖出印花税率 `0.001`。
- 默认滑点为 `0`，可通过 `--slippage-perc` 显式设置。
- 默认涨跌停比例为 `0.10`；一字涨停拒绝买入，一字跌停拒绝卖出。
- 可用 `--symbol-limit-pcts 300001.SZ=0.20,688001.SH=0.20` 覆盖单标的涨跌停比例。
- 当前没有逐日 ST、停牌和真实涨跌停元数据。默认 10% 只是保守代理，不能声称已经完成 ST 过滤。

## 命令

所有命令都必须在 `panfeng` Conda 环境中运行。

单区间回测：

```bash
conda run -n panfeng python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy ma5_pullback_right_side \
  --start 2025-08-25 \
  --end 2026-08-24 \
  --symbols 600183.SH \
  --output-json data/reports/backtest.json \
  --output-markdown data/reports/backtest.md
```

按 watchlist 股票分组运行：

```bash
conda run -n panfeng python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy sector_prelaunch_starter \
  --start 2025-08-25 \
  --end 2026-08-24 \
  --watchlist configs/watchlist.yaml \
  --watchlist-groups technology_holdings
```

样本内/样本外分割：

```bash
conda run -n panfeng python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy trend_breakout_pullback \
  --start 2025-08-25 \
  --end 2026-08-24 \
  --symbols 600183.SH \
  --split-date 2026-03-31
```

滚动样本外研究：

```bash
conda run -n panfeng python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy ma5_pullback_right_side \
  --start 2025-08-25 \
  --end 2026-08-24 \
  --symbols 600183.SH \
  --walk-forward-train-days 120 \
  --walk-forward-test-days 20
```

这里的 train/test `days` 按实际可用交易日 bar 计数。训练段只定义窗口和指标预热，不拟合或选择参数；测试窗口互不重叠。

预先声明的敏感性研究：

```bash
conda run -n panfeng python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy ma5_pullback_right_side \
  --start 2025-08-25 \
  --end 2026-08-24 \
  --symbols 600183.SH \
  --sensitivity
```

敏感性模式固定输出 `conservative`、`baseline`、`lenient` 三组参数。程序只并列报告交易数、胜率、收益率和最大回撤，不选择、不标记“最优”参数，也不能把测试区间用于调参。

## 报告与失败行为

JSON 和 Markdown 来自同一报告对象。版本 2 的根对象在单次、样本切分、滚动和敏感性模式下都固定包含 `schema_version`、`research_only`、`mode` 和选择范围。摘要同时区分期末可用现金 `end_cash` 与包含未平仓市值的期末组合权益 `end_value`，总收益率按 `end_value` 计算。报告还包括交易数、胜率、平均净盈亏、最大回撤及最差阶段、最大连续亏损、平均持有天数、年度拆分、按市场状态/分组/标的拆分，以及拒单原因。

非法参数、数据缺失、来源或复权不合格、真实交易 bar 预热不足时，CLI 以非零状态退出并在标准错误输出简明原因，不生成误导性的成功报告。

## 研究限制

- 日线撮合无法证明盘中信号顺序、排队成交或真实滑点质量。
- `sector_prelaunch_starter` 不能替代腾讯/东方财富盘中双源确认。
- 历史回测数据资格与当日信号 source gate 是两个独立边界；回测成功不能绕过实时数据的 `single_source`、`stale`、`conflict` 或缺失 `data_date` 状态。
- 回测结果不是收益承诺，也不是交易指令。下一阶段仍应生成可审计的每日决策报告，由人工做最终判断。
