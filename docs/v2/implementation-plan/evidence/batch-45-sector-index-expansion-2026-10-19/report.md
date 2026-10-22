# 批次 45 证据：行业指数扩充（数据债②，13 → 320）

日期：2026-10-19（周一，交易日，收盘后抓取）。批次文档：`19-batch-45-sector-index-expansion.md`。

## 一、`sector_memberships` 0 行根因（查实）

批次 36 的"反查落库"冒烟用的是**临时 root + `--max-indices 2`**（39 行落在临时库），
生产库全量反查从未执行。本批为首次全量落生产。

## 二、执行记录

| 步骤 | 命令 | 结果 |
|---|---|---|
| ① 全量反查 | `python tools/build_candidate_pool.py sector-map --as-of 2026-10-19` | 320 指数 / **10282 memberships 插入生产库**，0 冲突；耗时 18m47s（321 次 CLI 调用） |
| ② 派生 watchlist | `python tools/fetch_sector_indices.py --date 2026-10-16 --dry-run`（先行） | 320 thscode 全部通过 fail-closed 校验（信封 ok / meta.count=320 一致 / 全 .TI / 无重复）；文件写入 `data/screening/`（不碰 configs） |
| ③ 日线回填 | `python tools/fetch_sector_indices.py --date 2026-10-19 --start-date 2022-01-04` | **370,552 行 history + 320 snapshot，errors=[]**，0 拒写；耗时 1h13m（640 次调用，复用 fetch_hithink 限流/重试/日历守卫） |

## 三、工件与 SHA-256

| 文件 | SHA-256 |
|---|---|
| `sector-map-summary.json` | `eee27e56085e762c54bb2785f8275205739a0051e978451b9cc875bd5144e972` |
| `fetch-summary.json` | `aa1fa1fc0e11ed4d33028bf515ecd7957dc9652b35a10415f09913a5311a62d1` |
| `data/screening/sector-map-20261019.json`（冻结工件） | `65a2d28ed31e69b15acee4ca3ed29698fbec0d28a0292ff39bef9789e2492e7d` |
| `data/screening/sector-index-watchlist-industry.yaml`（派生 watchlist） | `60c49ac8d19975043fcbf898556ada216ee40513faf3bf27bd816bb3fc2c2368` |

sector-map 工件内嵌 digest：`sha256:ed7aa9cbc08282fcc8356b46e83acf0f85169bea07f5a3f825b226be1bb4475d`。

## 四、库内验收（回填后实测）

| 断言 | 实测 |
|---|---|
| `index_daily_bars` 覆盖 | **384,475 行 / 333 指数**（13 旧 + 320 新），2022-01-04 → 2026-10-19 |
| 抽查新覆盖 | 884010.TI 等 1158 行（≈4.7 年全窗）；最短 886073.TI 624 行（2024-03 上市，上游即如此） |
| `sector_memberships` | **10282 行 / 320 板块 / 5575 只股票**（0 → 全量） |
| 非交易日 | 2026-10-17（六）/10-18（日）0 行 |
| `symbols` 表来源 | 320 条 `sector_catalog` + 9 条 `watchlist`（来源诚实，不冒充交易 watchlist） |
| provenance | 当日新增 373,171 条 facts / 329 指数；抽样 raw 文件存在且 sha256 与 `raw_content_hash` 逐字节匹配（3/3） |

## 五、验收门对照（批次文档 §四）

- catalog 解析 fail-closed：12 项测试（信封/count/后缀/重复/空）+ 真实 320 条通过 ✅
- 派生 watchlist 确定性：dry-run 两次生成逐字节一致（`unchanged`）✅
- `--symbol-source` 默认行为不变：默认 `watchlist`，既有测试全绿 ✅
- dry-run 不发起行情调用：测试断言 + 实跑只写 watchlist ✅
- 全量反查进生产库：10282 行 + digest 一致 ✅
- 320 指数日线落库：333 指数 / 0 错误 / 0 非交易日行 ✅
- 全量测试：**3200 passed**（红灯→绿灯，改动文件 ruff/mypy 干净）✅

## 六、局限与后续

- **增量新鲜度**：存量已回填；增量需每交易日收盘后重跑
  `tools/fetch_sector_indices.py --date <当日>`（~35 分钟/次）。已建议挂 WorkBuddy
  automation（16:35，节假日由日历守卫拒绝，fail-closed）。
- **concept 目录未抓**（数据债只点名行业 320；885/886 概念指数 9 只已在库）。
- 上游最短历史（886073.TI 2024-03 起）为目录本身年龄，非抓取缺陷。
- 池构建（批次 36 Step 8）与板块强弱的 live 消费仍按原时间门控推进。
