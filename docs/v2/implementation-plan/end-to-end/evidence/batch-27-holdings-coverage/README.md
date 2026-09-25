# 批次 27 — 持仓标的行情覆盖缺口（P1-2，行 343）

关闭 `TODO.md` 行 343。两件事都做了：授权抓取，以及把缺口放进报告。

## 1. 先纠正 TODO 自己写错的一个事实

行 343 说"5 只真实持仓中仅 `600183.SH` 有本地行情"。**不准确**：`159516.SZ` 一直是
有行情的，只是落在 `fund_daily_bars`（ETF 表）而不是 `daily_bars`（股票表）。

这个差别不是细节——按 `daily_bars` 单一口径统计，会把一只数据完整的 ETF 报成缺失，
同时**掩盖真正哪儿都没有的那些**。所以工具按资产类型查对应的表：

| 资产类型 | 表 |
|---|---|
| stock | `daily_bars` |
| etf | `fund_daily_bars` |
| index / sector_index | `index_daily_bars` |

## 2. 抓取：独立本地清单，不动默认 watchlist

显而易见的修法是往 `configs/watchlist.yaml` 里加三行 —— 而这正是**不能做**的事：
该文件被绑定进冻结证据清单（`evidence/task7-forward/input-slice-manifest.json`），
一改则 lifecycle CLI 拒绝复现（`watchlist hash mismatch`），行 340 记录过。

所以 `tools/fetch_holdings_coverage.py` 生成一份**独立的、持仓范围的** watchlist，
经 `fetch_hithink.py` 已有的 `--watchlist` 选项喂进去。默认文件一个字节都不动，
冻结证据保持可复现。

生成的清单必须按资产类型分组正确 —— `flatten_watchlist` 由**组名**推导资产类型，
ETF 不放在 `etfs` 组下就会被当成股票写进错误的表。测试钉住了这一点。

### 抓取结果（真实执行，2026-09-25）

| 标的 | 类型 | 抓取前 | 抓取后 |
|---|---|---|---|
| `159516.SZ` | ETF | 1331（一直有） | 1331 |
| `600183.SH` | 股票 | 1427（一直有） | 1427 |
| `513330.SH` | ETF | **0** | 244 |
| `588060.SH` | ETF | **0** | 243 |
| `600360.SH` | 股票 | **0** | 242 |

5 只全部满足 `min_rows=60`。

## 3. 一个我自己写出来的缺陷，值得记下来

第一版把"覆盖"定义为 `COUNT(*) > 0`。后果：`600360.SH` 首次只抓到 19 根（一次小
范围试抓），随后就被判定为"已覆盖"而从后续抓取中排除，**永远补不齐**。

`MA60` 需要 60 根平均值，19 根算不出结构分类器要的价位，而表格计数会显示"有数据"。
改为 `--min-rows`（默认 60，注释写明理由：结构分类器最长用 MA60）后重跑才补齐到
242 根。测试用 19 根的情形钉住了这个陷阱。

## 4. 撞到并（正确地）被拦下的一次溯源失败

第一次以 `--date 2026-09-24` 抓取时失败：

```
ValueError: raw envelope request_key must cover the fact data_date
```

原因：请求窗口止于 09-24，但返回数据里含 **09-25**（当天）的 bar，事实日期落在请求
窗口之外。溯源校验按 fail-closed 拒绝——这是它该做的，不是 bug。改用当天日期即成功。
记录在此，因为这是"看起来像抓取工具坏了、实际是门禁在正确工作"的一类。

## 5. 缺口进报告

`tools/data_coverage.py` 的覆盖报告新增 `holdings_coverage` 段，复用同一个
`build_report`（一个定义，两个消费者，报告与抓取工具不会各说一套）。

表格计数看不出这件事：它知道有多少行，不知道**账户真正持有的标的在不在里面**。
没有 bar 的持仓无法定价，持仓侧的决策就无从下手，而上面的计数什么都不会说。

## 6. 测试（`tests/test_holdings_coverage.py`，7 条）

- ETF 查 `fund_daily_bars`、股票查 `daily_bars`（错表就会误报）
- 无 bar → missing；**19 根 → `insufficient_history` 而非已覆盖**
- 生成的清单里 ETF 落在 `etfs` 组、股票落在 `holdings_stocks` 组（否则写错表）
- 冻结清单存在且绑定 watchlist —— 这条约束逼出了"独立本地清单"的方案
- 报告可序列化为 JSON

schema 取自 `DuckDBStore.initialize()` 的真实迁移，不在测试里手写 DDL —— 手写的列
会静默偏离生产，然后去测一个不存在的形状。

## 7. 门禁

- `pytest` 全量 **2047 passed**、零失败（本批次 +7）
- `ruff` / `mypy` 全清

## 8. review 后追加的修正

- **已平仓批次不再索求行情**：初版用 `SELECT DISTINCT symbol FROM position_lots`，
  而完全卖出的批次作为历史仍留在表里 —— 一个已不存在的持仓会让该标的**永远留在缺口
  里**。改为按 `remaining_quantity > 0` 判定（真正"仍持有"的条件，不依赖 status 的
  命名）。当前 8 个批次全是 open 所以问题尚未暴露，属 latent 缺陷。

## 9. 保留缺口（诚实标注）

- `configs/watchlist.holdings.local.yaml` 是**生成物**，随持仓变化重新生成；它不在
  版本控制里，重跑工具即可重建。
- 抓取只在**本次被显式授权**时执行。工具的默认行为是**只报告不抓取**（`--fetch`
  才动手），避免任何未预期的联网。
