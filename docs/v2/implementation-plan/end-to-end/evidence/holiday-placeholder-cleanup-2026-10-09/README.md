# 休市占位行清理（2026-10-09）

## 背景

`tools/fetch_hithink.py` 不判断交易日历。在休市日跑抓取时，远端无当日行情，CLI 会走
**快照兜底**：把上一交易日的 OHLCV 原样复制成"当天"的行，`adjust='none'` 写入
`daily_bars` / `index_daily_bars` / `fund_daily_bars`，凭空制造出一个零波动的假交易日。

假交易日会被指标层当真实 bar 消费（MA / RSI / ATR / 布林都会受影响），是脏数据。

## 判别标准（三条同时成立）

1. `trade_date` 不在 `akshare.tool_trade_date_hist_sina()` 的交易日历内；
2. 该日全部行 `adjust='none'`（快照兜底），没有 `forward` / `qfq` 真数据行；
3. OHLCV 与前一交易日逐字段相同。

## 清理范围

| 日期 | 星期 / 节日 | daily_bars | index_daily_bars | fund_daily_bars |
|---|---|---|---|---|
| 2026-09-12 | 周六 | 8 | 4 | 2 |
| 2026-09-25 | 中秋节 | 9 | 4 | 4 |
| **合计** | | **17** | **8** | **6** |

**总计 31 行**，全部 `adjust='none'`（删除前已断言：`adjust <> 'none'` 的行数为 0，
即没有误伤真数据）。

被删行的完整内容留档在 `removed-rows.json`。

## 执行与校验

- 备份：`data/panfeng.duckdb.bak-20261009-pre-holiday-cleanup`（72 MB，清理前快照，未删）。
- 删除在单个事务内完成，语句带 fail-safe 条件 `AND adjust='none'`：
  `DELETE FROM <table> WHERE trade_date IN ('2026-09-12','2026-09-25') AND adjust='none'`。
- 行数变化：`daily_bars` 15074 → 15057、`index_daily_bars` 13853 → 13845、
  `fund_daily_bars` 4622 → 4616（差值 17 / 8 / 6，与清单一致）。
- 清理后复扫：三张表的 `DISTINCT trade_date` 已全部落在交易日历内，**无残留**。
- 邻接交易日完整性未受损：09-11 / 09-14 / 09-24 / 09-28 / 10-09 行数与清理前一致。

## 未清理的部分（有意保留）

`fact_provenance`（09-25 有 31 行 `daily_snapshot`）与 `source_status_history` 中的对应观测
记录**保留不动**。它们是 append-only 的审计链，记录的是"我们在休市日确实发起过抓取并走了
快照兜底"这一事实，本身不参与指标计算。删掉反而丢失审计信息。

保留的代价：若将来有人误用 09-12 / 09-25 作为 `trade_date` 跑决策，时点护栏会看到
`daily_snapshot` 类型的 provenance 而放行。但这两天是休市日，正常流程不会以它们为
决策日；如需彻底封死，应在决策侧也加交易日历校验，而不是删审计记录。

## 根治（2026-10-09 同日实现，老大拍板"加"）

清理只治标。已在抓取侧加交易日历守卫，从源头不再产生占位行：

1. **新模块 `panfeng/data/trading_calendar.py`** —— 交易日判断的唯一真源。
   - 数据源 `akshare.tool_trade_date_hist_sina()`，进程内缓存（一次抓取只问一次）。
   - `trading_days()` / `is_trading_day()` / `previous_trading_day()` / `next_trading_day()`。
   - **fail-closed**：源抛异常、返回空、形状不对 → 统一抛 `TradingCalendarUnavailable`，
     不猜、不默认放行。空日历尤其不能静默当成"全都不是交易日"。
   - `set_calendar_source()` 供离线测试注入固定日历。

2. **`tools/fetch_hithink.py` 两道闸门**
   - **入口闸门**：`--date` 不在日历内 → 直接退出（RC=1）、**不写库**、不发起任何网络请求，
     报错里带上前后交易日方便改日期。日历拿不到同样拒绝。
     调试场景可用 `--allow-non-trading-day` 显式放行（不是默认值）。
   - **写入闸门**：history / snapshot 的行在落库前按 `trade_date` 过滤，落在非交易日的行
     一律丢弃并记入 `errors`（所以休市日即使被显式放行，也不会写占位行）。
     `sector_snapshots` / `limit_up_pool` 同样按 `trade_date` 守卫。

3. **测试** `tests/test_trading_calendar_guard.py`（16 例）钉住：
   - 09-12、09-25 这两天永久不是交易日；
   - 休市日抓取不发起请求、不写库；
   - 日历不可用必须停下；
   - 交易日正常放行（不能误拦）；
   - CLI 返回休市日行时该行被丢弃而非入库。

   同时修正了 `tests/test_hithink_fetch.py` 里一处不合规夹具：它把 **2026-08-30（周日）**
   当历史行日期 —— 闸门拦下它是对的，已改为真实交易日 2026-08-28。

**实测**（真实 akshare 日历）：
`fetch_hithink.py --date 2026-09-25` → RC=1，
`--date 2026-09-25 is not a trading day (previous=2026-09-24, next=2026-09-28)`；
2026-10-09 / 2026-10-12 正常放行，2026-09-12 / 2026-10-10 被拒。

4. **`tools/heartbeat.py` 同款闸门**（老大拍板"Heartbeat 也加"）

   抓数侧的闸门挡不住 heartbeat 的两条旁路：
   - `--refresh none` 根本不抓数，直接跑决策 —— 休市日库里没有当天 bar，会在
     `signal_input` 层以"point-in-time fact provenance is missing"的形式失败，
     根因被埋在下游，还留下一个假的 run_dir；
   - `run_heartbeat()` 被别的入口直接调用时，抓数闸门不参与。

   所以 heartbeat 在算出身份（trade_date / session / run_id）之后、**加载任何配置与
   起任何子进程之前**再问一次日历：

   - `preopen` / `intraday` / `close` 落在非交易日 → 返回一份**合法的失败信封**
     （`status=failed`、`decision_status=unavailable`、`failed_layer=trading_calendar`），
     RC=1，**不写盘、不建 run_dir**。`--format json` / `text` 两种输出都走同一套信封校验。
   - `offline` / `review` **豁免**：它们回放冻结输入，不读实时行情，不存在"把今天当交易日"
     的风险；P0-1 三入口一致性验收走的正是 offline 回放，拦掉等于废掉研究通路。
   - `--allow-non-trading-day` 可显式放行；但**日历拿不到时无论加不加都拒绝** ——
     放行开关只豁免"确认是休市日"这一种知情情况，不豁免"无从判断"。

   **测试** `tests/test_heartbeat_trading_day_guard.py`（16 例）钉住：
   三个市场会话 × 两个休市日全拒、报错带前后交易日、交易日正常放行、offline/review 豁免、
   放行开关生效、日历不可用即使带开关也拒、text 格式同样渲染失败层、
   拒绝时主链/落盘/配置加载器一次都没被调用（守卫早于一切）。

   **变异测试 3/3 被抓**：`MARKET_SESSIONS` 置空 → 11 red；把 offline/review 也纳入 → 3 red；
   日历不可用时改为静默放行 → 1 red。

   **实测**（真实日历）：`heartbeat.py --date 2026-09-25 --session close` → RC=1，
   `failed_layer=trading_calendar`，`errors=[2026-09-25 is not a trading day
   (previous=2026-09-24, next=2026-09-28); refusing to run the close heartbeat on it]`；
   2026-10-10（周六）同样被拒；2026-10-09 / 2026-10-12 放行。
