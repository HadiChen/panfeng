# 批次 45：行业指数扩充（数据债 #2，13 → 320）

日期：2026-10-19。前置：批次 44（`bcb7a53`）。tracker：`07-hard-work-progress-tracker.md`。

## 一、背景与根因

- 数据债清单（批次 44 后剩 4 项）第 2 项：行业指数日线覆盖 13/320
  （库内 4 宽基 + 9 同花顺概念指数，权威标准行业目录 320 条不在库）。
- **`sector_memberships` 0 行根因（本批查实，勿再挖）**：批次 36 冒烟用的是
  **临时 root + `--max-indices 2`**（39 行落在临时库），生产库全量反查从未跑过。
  批次 36 证据报告 §三写的是冒烟事实，不是生产态——tracker 里"反查落库"只对冒烟成立。

## 二、文件清单

| 动作 | 文件 | 说明 |
|---|---|---|
| Create | `panfeng/screening/hithink_cli.py` | 从 `tools/build_candidate_pool.py` 提取 `_hithink_json`/`_unwrap_cli_envelope`（共用 helper，两工具 import） |
| Modify | `tools/build_candidate_pool.py` | 改 import 提取后的 helper（行为不变） |
| Modify | `tools/fetch_hithink.py` | 新增 `--symbol-source`（默认 `watchlist`，行为不变；回填传 `sector_catalog` 保 dim 表来源诚实） |
| Create | `tools/fetch_sector_indices.py` | catalog → fail-closed 校验 → 派生 watchlist（`data/screening/`，**不碰 configs/watchlist.yaml**）→ subprocess 复用 fetch_hithink 全套机器 |
| Create | `tests/test_fetch_sector_indices.py` | 红灯先行 |
| Modify | `tests/test_candidate_pool.py` / `tools/fetch_hithink.py` 相关测试 | 提取与新参数的回归 |

明确**不做**：不改 `configs/automation.yaml`、`configs/watchlist.yaml`；不接决策链
（行业指数是研究语境数据）；不抓 concept 目录（数据债只点名行业 320）。

## 三、设计要点

1. **复用而非复制**：320 个指数的抓取直接走 `fetch_hithink.py`
   （日历守卫、`normalize_history`、非交易日行剔除、fact_provenance、source_status、
   writer_lease、限流重试全是现成的）。派生 watchlist 是普通 YAML
   （`sector_indices:` 组，.TI 后缀自动归类 sector_index）。
2. **fail-closed 门**：catalog 空/信封异常/count 不符/任一 thscode 非法 → 拒绝并退出 1，
   不写派生 watchlist。派生 watchlist 内容确定性（排序 + 固定组名），重复生成逐字节一致。
3. **盘中半成品防护**：工具本身有日历守卫；回填目标日选**已收盘交易日**，
   当天 bar 在 15:05 后抓取才是成品。当天盘中绝不跑回填（与既有口径一致）。
4. **幂等**：`index_daily_bars` PK 含 (thscode, trade_date, source, adjust)，upsert 重放安全。
5. **来源诚实**：`symbols` 表来源标记 `sector_catalog`（新参数），与 trading watchlist 区分；
   fact_provenance 照常逐 bar 落。
6. **持续新鲜度**：回填只解决存量；增量靠后续把 `tools/fetch_sector_indices.py`
   挂到每个交易日收盘后的调度（WorkBuddy automation，独立于本轮提交）。

## 四、验收门

| 门 | 证据 |
|---|---|
| catalog 解析 fail-closed | 空列表 / 信封缺 ok / count 不符 / 非法 thscode 各一测 |
| 派生 watchlist 确定性、不触碰 configs | 两次生成逐字节一致；文件路径断言在 data/screening/ 下 |
| `--symbol-source` 默认行为不变 | 默认值断言 + fetch_hithink 既有测试全绿 |
| dry-run 不发起任何行情调用 | dry-run 只产 watchlist + 摘要 |
| 全量反查进生产库 | `sector_memberships` 行数 = Σ constituents（320 指数），digest 与工件一致 |
| 320 指数日线落库 | `index_daily_bars` 新增 thscode 数 ≈ 320；抽样 provenance 可溯；非交易日 0 行 |
| 全量测试 | 红灯→绿灯→全量绿 |

## 五、状态

- [x] 代码 + 测试（12 项新测试；全量 3200 passed；ruff/mypy 干净）
- [x] 全量反查落生产库（`sector_memberships` 0 → 10282，320 指数）
- [x] 320 指数日线回填（370,552 行 + 320 snapshot，errors=[]，2022-01-04 → 2026-10-19）
- [x] 证据报告 + tracker（`evidence/batch-45-sector-index-expansion-2026-10-19/`）
