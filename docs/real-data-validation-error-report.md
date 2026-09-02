# Panfeng 真实数据验证错误报告

## 报告信息

- 验证日期：2026-09-02
- 验证对象：`/Users/huadi/Desktop/panfeng`
- 验证方式：读取当前 DuckDB、运行真实数据 CLI、检查实际输出
- 验收范围：数据层、指标层、信号扫描、日报/复盘、Backtrader 回测和自动化链路
- 不纳入本报告：第 8 阶段 UI 的视觉和无障碍问题
- 当前状态：存在阻断固定金属股票回测的代码缺陷，暂不能称为核心功能全部通过

## 结论摘要

当前项目不是测试用例层面的“全通过”。真实数据验证得到以下结论：

1. 本地数据可读，主要标准化行情表有真实记录，OHLC 基本质量检查通过。
2. 真实指标可以从 Hithink 前复权日线重新计算，固定股票有足够的日线长度。
3. 真实信号扫描可以生成候选；当盘中证据缺失时，系统将候选降级为 `watch_only`，没有伪造可执行买点。
4. 真实日报会因市场数据来源日期证据不一致输出 `partial`，数据闸门行为符合 fail-closed 设计。
5. Backtrader 对 `000xxx` 股票代码存在真实功能缺陷，导致 `000426.SZ`、`000603.SZ` 无法回测。
6. 同一个 DuckDB 文件不能被多个回测进程并行打开，当前回测入口实际需要串行运行。

## P1：000xxx 股票被识别为指数

### 现象

使用真实数据库和 watchlist 的 `metals` 分组运行回测：

```bash
conda run -n panfeng python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy ma5_pullback_right_side \
  --start 2025-08-25 \
  --end 2026-09-02 \
  --watchlist configs/watchlist.yaml \
  --watchlist-groups metals \
  --source hithink \
  --adjust forward
```

实际失败：

```text
error: stock feeds require a stock symbol, got 000426.SZ (index)
```

直接显式传入股票代码也失败：

```bash
conda run -n panfeng python tools/backtest.py \
  --db data/panfeng.duckdb \
  --strategy ma5_pullback_right_side \
  --start 2025-08-25 \
  --end 2026-09-02 \
  --symbols 000426.SZ,000603.SZ \
  --source hithink \
  --adjust forward
```

### 数据证据

当前 `symbols` 表明确记录：

```text
000426.SZ -> asset_type=stock
000603.SZ -> asset_type=stock
```

当前 `daily_bars` 表也有真实数据：

```text
000426.SZ -> 540 rows
000603.SZ -> 539 rows
```

因此这不是数据缺失，而是回测入口对股票代码的类型推断错误。

### 根因

`normalize_thscode()` 在没有显式 `asset_type` 时，会把所有以 `000` 开头的代码推断为指数。回测和行情 feed 又重复使用了不带类型约束的调用：

- `panfeng/backtesting/engine.py:954`
- `panfeng/backtesting/feeds.py:38`
- `panfeng/backtesting/brokers.py:263`

这些位置的 `_normalize_stock_symbol()` 应明确要求 `asset_type="stock"`，否则 `000426.SZ` 和 `000603.SZ` 会被当成指数。

### 影响

- 金属分组无法完成真实回测。
- 依赖显式 `--symbols 000xxx` 的回测无法运行。
- 涉及用户固定跟踪的 `000426.SZ`、`000603.SZ`，影响不是边缘场景。
- 当前科技分组中的 `002xxx`、`600xxx` 可以运行，不能据此推断整个固定池可用。

### 修复建议

1. 在回测 engine、feed 和 broker 的股票规范化入口统一使用显式股票类型。
2. 增加真实代码形态的回归用例：`000426.SZ`、`000603.SZ`、`600183.SH`。
3. 用真实 `metals` 分组重新运行三种回测策略，确认不再只通过夹具。

## P2：同一 DuckDB 不支持并行回测

### 现象

同时运行两个真实数据回测时，一个进程失败：

```text
IO Error: Could not set lock on file
data/panfeng.duckdb: Conflicting lock is held
```

单个回测串行运行可以完成。当前 `DuckDBStore` 使用普通读写连接，即使回测业务本身只读取行情，也会竞争数据库文件锁。

### 影响

- 自动化或批量验证不能直接并行启动多个回测。
- 不影响单进程顺序运行。
- 如果未来调度器并行跑多个策略，可能出现间歇性失败。

### 修复建议

优先在业务层明确回测串行队列；如果确实需要并行，再设计只读连接或每个任务使用只读数据库副本，并补充并发运行验证。不能仅通过忽略锁错误来处理。

## 数据质量与 fail-closed 结果

### 数据表实际状态

从当前 `data/panfeng.duckdb` 读取到：

```text
daily_bars:        4299 rows, 2025-07-24 .. 2026-09-02
fund_daily_bars:   1862 rows, 2025-07-24 .. 2026-09-02
index_daily_bars:  3523 rows, 2025-07-24 .. 2026-09-02
sector_snapshots:    45 rows, 2026-08-25 .. 2026-09-02
limit_up_pool:      340 rows, 2026-08-24 .. 2026-09-02
raw_ingestions:    1857 rows
source_status:       57 rows
```

股票、ETF 和指数标准化表的实际检查结果：

```text
空 OHLC：0
高低开收关系异常：0
非正收盘价：0
负成交量：0
```

### 已观察到的来源问题

当前 `raw_ingestions` 中有 97 次失败抓取，主要包括 Hithink 对部分基金行情接口返回不支持。原始失败记录仍被保留，没有使用猜测值补齐。

2026-09-02 最新日报的真实状态为：

```text
decision_status=partial
blocked_sections=[market_state]
reason_codes=[source_gate_unverified]
final_actions.executable=false
```

具体原因是 `market:000001.SH:daily` 的来源日期证据不一致。系统因此没有放行市场状态和可执行动作，这是正确的阻断结果，不应通过放宽来源闸门修复。

## 真实信号扫描结果

使用已落盘的真实 `signal-input-final.json` 执行扫描，得到：

```text
candidate_count=5
actionable_count=0
```

候选包含 `000426.SZ`、`000603.SZ`、`002156.SZ`、`002185.SZ`、`600183.SH`，均为：

```text
classification=watch_only
action_strength=small_watch
executable=false
```

盘中证据缺失时降级为观察状态，符合项目的研究安全边界。

## 真实回测结果与边界

不含 `000xxx` 股票的科技/通信液冷分组可以使用真实 Hithink 前复权日线运行：

### MA5 回踩策略

```text
交易笔数：24
胜率：45.83%
净收益：23325.47
最大回撤：13.78%
```

### 趋势突破策略

```text
交易笔数：4
胜率：100%
净收益：14873.36
最大回撤：7.86%
```

### 预启动策略

```text
交易笔数：5
胜率：40%
净收益：3600.71
最大回撤：5.13%
```

这些结果只证明真实数据可以驱动研究回测，不能证明策略已经有效。样本量有限，日线成交是下一根 K 线开盘的代理，默认滑点为 0，且项目明确缺少 ST 元数据和完整的盘中成交质量模拟。

## 验收状态

```text
真实数据读取：通过
标准化行情质量：通过基础 OHLC 检查
真实指标计算：通过
真实信号扫描：通过，缺盘中证据时正确降级
日报数据闸门：通过，来源冲突时正确阻断
科技/液冷分组回测：可运行
金属固定池回测：失败，000xxx 类型识别缺陷
并行回测：不支持，存在 DuckDB 文件锁冲突
UI：不纳入本次验收
```

## 后续优先级

1. 修复三个股票规范化入口的 `000xxx` 类型误判，并用真实金属分组回归。
2. 明确回测调度为串行，或者设计只读副本后再考虑并行。
3. 保持来源日期和复权口径闸门，不为了得到 `ready` 而放宽数据证据要求。
4. 在固定池可完整回测后，再扩大样本、加入滑点敏感性和样本外验证；暂不根据当前少量真实回测结果调整策略参数。

