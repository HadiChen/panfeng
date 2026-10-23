# 事件/日内族 Task 0：数据源可行性证据

> 取证日期：2026-10-22
> 取证方式：hithink-finance CLI 实测（95 项 capabilities 全量枚举 + 逐接口调用）、akshare 1.18.94 实测
> 取证目录：`docs/v2/implementation-plan/evidence/event-family/data-feasibility/`
> 状态：**硬门已判定 —— 降级为「前向样本积累」**（详见「预注册规则判定」）

## 结论速览

| # | 问题 | 判定 | 关键证据 |
|---|---|---|---|
| 1 | 竞价快照可得性与历史深度 | ❌ **无历史**，仅当前时刻 | `market.auction-snapshot` 能力声明 `window=today-only`，无任何日期参数 |
| 2 | 分钟线双源覆盖与历史深度 | ⚠️ **hithink 无此能力；akshare 单源且不稳定** | hithink 95 项能力中零分钟线接口；akshare 15 次探测仅 1 次成功 |
| 3 | 涨停/炸板队列与封单可得性 | ✅ **可得，历史到 2020-08 左右** | `special.limit-up-pool --date-ms` 实测 2020-08-21 有数据，2020-07-21 起为 0 |
| 4 | 对 DuckDB 的体积影响 | ⚠️ **5m 约 3.2 GB/年；1m 约 16 GB/年** | 见下方估算表 |

---

## 1. 竞价快照：无历史，不可回补

### 能力声明（权威证据）

```
market.auction-snapshot | market auction-snapshot | /api/a-share/auction/snapshot
  window = today-only
  paging = none
```

### CLI 参数（无日期维度）

```
Usage: hithink-finance market auction-snapshot [options]
  --thscodes <codes>   逗号分隔的 A 股 thscode（最多 100 个原始 token）
  --stage <stage>      auction stage (choices: "live", "final", default: "final")
  --output <path>      将完整 JSON 响应信封写入文件
  --codes-file <path>  从逗号或换行符文件读取 thscode
  --codes-stdin        从标准输入读取 thscode
```

**没有任何 `--date` / `--date-ms` / `--start-ms` 参数**，只能取"响应组装时刻"的竞价快照。

### 实测响应（2026-10-22）

```
{"ok":true,"command":"market.auction-snapshot","data":{"item":[{
  "thscode":"600000.SH","ticker":"600000","name":"浦发银行",
  "auction_price":9.66,"auction_pct":0,"auction_volume":1037,
  "auction_amount":1001742,"auction_unmatched":-12,
  "auction_turnover_pct":0.0003,"auction_yesterday_ratio_pct":0.2242,
  "auction_volume_ratio":0.3868,"pre_close_price":9.66,"open_price":9.66,
  "last_price":9.62,"float_market_cap":320402164446}],
  "auction_phase":"closed","data_status":"final"}}
```

字段粒度**足够**（虚拟撮合价、成交量、未匹配量、竞价换手、昨日量比都有），但**只有当天**。

### akshare 侧

`akshare` 无竞价快照接口。仅有 `stock_zh_a_hist_pre_min_em`（盘前分钟线，含 09:15–09:25），实测同样持续 `ConnectionError`（见第 2 节）。

**裁决：竞价快照历史深度 = 0 天，不可回补。**

---

## 2. 分钟线：hithink 零能力，akshare 单源且不稳定

### hithink 侧：完全没有分钟线能力

对 `hithink-finance capabilities --format json` 返回的 **全部 95 项能力**逐一枚举，匹配 `minute`/`bar`/`tick`/`highfreq` 的结果：

```
（空）
```

`market.history` 只有日线（`--adjust` 三种模式），无 `period`/`freq` 参数：

```
Usage: hithink-finance market history [options]
  --thscode <code>           单只 A 股 thscode
  --start-ms <milliseconds>  开始时间戳
  --end-ms <milliseconds>    结束时间戳
  --adjust <mode>            复权模式 (choices: "none", "forward", "backward")
```

### akshare 侧：函数存在，但稳定性不可接受

`akshare 1.18.94` 提供 `stock_zh_a_hist_min_em`（东财源）。本机存在系统级代理 `http://127.0.0.1:7897`，必须强制直连。

**探测记录：**

| 次 | 时间 | 调用 | 结果 |
|---|---|---|---|
| 1 | 首次 | `period='5'` 默认区间 | ✅ **成功** 1536 行，2026-09-01 → 2026-10-22 |
| 2 | 随后 | `start=2026-09-01` | ❌ ConnectionError |
| 3 | 随后 | `start=2026-06-01` | ❌ ConnectionError |
| 4 | 随后 | `start=2026-01-01` | ❌ ConnectionError |
| 5 | 随后 | `start=2025-06-01` | ❌ ConnectionError |
| 6 | 随后 | `start=2024-01-01` | ❌ ConnectionError |
| 7 | 重试轮 | 默认区间 × 5 次，间隔 2s | ❌ **0/5 成功** |

**唯一一次成功说明**：东财确实提供约 1536 根 5 分钟 K（约 32 个交易日），但服务端会主动断连，无法稳定批量摄取。这**不满足**"双源覆盖"或"可稳定回补"任一条件。

**裁决：分钟线 = 单源（akshare/东财），无第二源校验，且实测成功率 1/15，不可用于建立回测能力。**

---

## 3. 涨停/炸板队列与封单：可得，历史到 2020-08

### 能力声明

```
special.limit-up-pool    | special limit-up-pool    | window=none | paging=page
special.limit-down-pool  | special limit-down-pool  | window=none | paging=page
special.limit-break-pool | special limit-break-pool | window=none | paging=page
special.limit-up-ladder  | special limit-up-ladder  | window=none | paging=none
```

`special.limit-up-pool` **支持 `--date-ms`**（Asia/Shanghai 零点），可按历史交易日查询。

### 字段粒度（实测 2026-10-20）

```json
{"thscode":"603083.SH","name":"剑桥科技","last_price":108.25,
 "price_change_ratio_pct":9.999,"limit_up_time":"09:35",
 "limit_up_reason":"800G/1.6T光模块+CPO预研+...",
 "continue_day_text":"首板","continue_day_cnt":1,
 "seal_money":134500630,"max_seal_money":712198400}
```

**封单额（`seal_money` / `max_seal_money`）、涨停时间、连板数、涨停原因齐全**，可用于涨停质量建模。

### 历史深度实测

| 日期 | 星期 | 返回条数 | 判定 |
|---|---|---|---|
| 2026-10-20 | 周二 | 2（size=2 截断） | ✅ |
| 2024-10-21 | 周一 | 3 | ✅ |
| 2021-10-21 | 周四 | 3 | ✅ |
| **2020-10-21** | 周三 | **2** | ✅ |
| **2020-08-21** | 周五 | **2** | ✅ |
| **2020-07-21** | 周二 | **0** | ❌ 断档 |
| 2020-06-22 | 周一 | 0 | ❌ |
| 2020-04-21 | 周二 | 0 | ❌ |
| 2020-02-21 | 周五 | 0 | ❌ |
| 2019-07-22 | 周一 | 0 | ❌ |
| 2019-10-21 | 周二 | 0 | ❌ |
| 2018-01-22 | 周一 | 0 | ❌ |

**历史深度 ≈ 2020-08-21 至今（约 6.2 年）**，**满足"可回补 ≥ 1 年"**。

---

## 4. DuckDB 体积影响评估

假设：5500 只 × 243 交易日/年，窄表约 50 B/行（含主键索引）。

| 数据 | 行/日 | 行/年 | GB/年 |
|---|---|---|---|
| 5 分钟线 | 264,000 | 64,152,000 | **≈ 3.2 GB** |
| 1 分钟线 | 1,320,000 | 320,760,000 | **≈ 16.0 GB** |
| 竞价快照（每股 1 行） | 5,500 | 1,336,500 | ≈ 0.07 GB |
| 涨停池（约 200 条/日） | 200 | 48,600 | ≈ 0.002 GB |

**评估**：竞价与涨停池的数据量可忽略；**分钟线是数量级增长**（1m 全量一年 16 GB），需独立表 + 分区/压缩策略。当前 `panfeng.duckdb` 体积需先测量基线（本轮被因子族线程锁定，未取得）。

---

## 5. 预注册规则判定

计划文档预注册的三档规则：

> - 竞价快照历史可回补 ≥ 1 年 → 可回测，族继续。
> - 不可回补但可前向摄取 → 族降级为「前向样本积累」，回测器仍建（供未来样本用），文档明示「自摄取日起攒样本，此前无任何历史结论」。
> - 双源均不可得 → 整族挂起，回业务评估文档重议。

### 逐条匹配

**第一档（可回测，族继续）——不成立**：
竞价快照历史深度 = **0 天**（`window=today-only`，无日期参数）。差 1 年，差得不是一个量级。

**第三档（整族挂起）——不成立**：
"双源均不可得"指**完全拿不到数据**。但事实是：
- 竞价快照：hithink **当天可取**（字段齐全，`data_status=final`）。
- 涨停/炸板队列：hithink **可得且有 6.2 年历史**。

数据是"可前向摄取"的，只是没有历史。

**第二档（前向样本积累）——成立**：

| 数据 | 是否可前向摄取 | 说明 |
|---|---|---|
| 竞价快照 | ✅ 可以 | 每日 09:25 后可取当天全市场，需 scheduler 接入 |
| 涨停/炸板/跌停池 | ✅ 可以（且 **有 6.2 年历史可回补**） | 这是意外收获，可立即做历史回测 |
| 分钟线 | ⚠️ 有风险 | akshare 单源成功率 1/15，不能作为验收依据；需先解决稳定性 |

### 最终判定：**降级为「前向样本积累」**

按预注册规则第二条执行，具体口径：

1. **族继续实施**，但**回测能力仅限涨停/炸板队列**（有 6.2 年历史）。
2. **竞价快照自 2026-10-22 起前向积累**，此前无任何历史结论，文档必须明示。
3. **分钟线不纳入本期验收**：单源 + 成功率 1/15，待找到第二源或稳定性修复后另立证据。计划中 Task 1（分钟线摄取）**降级为可选**，不得据此产出任何回测结论。
4. Task 5（分钟级回测器）**保留构建**（供未来样本用），但报告中必须声明"截至 2026-10-22 无分钟级历史回测结论"。

**不得实施后改口径。** 后续若发现新数据源，须新开证据目录并重新走本判定。

---

## 6. 未取得/受阻断的证据（如实披露）

| 项 | 原因 |
|---|---|
| `panfeng.duckdb` 精确体积基线 | 数据库被因子族线程持有写锁（PID 80596） |
| 竞价快照的"最终版"与"实时版"的一致性 | 仅取得当日一次快照，无第二时点对照 |
| 竞价快照历史回补的官方否认 | 仅能从 API 能力声明推断，未取得厂商文档明示 |
| 分钟线长区间（>32 交易日）深度 | akshare 持续断连，无法探测 |
| 涨停池 2020-07 至 2020-08 的精确断点 | 仅测到 07-21 为 0、08-21 有数据，未逐日定位 |
