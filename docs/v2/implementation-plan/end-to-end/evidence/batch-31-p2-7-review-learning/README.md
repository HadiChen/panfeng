# 批次 31：P2-7 复盘统计、异常检测与失败腿补偿——验收记录

日期：2026-10-14（同日追加：signal_review 生产链接线完成，见下文"生产链接线"）

## 范围与实现

批次计划：`docs/v2/implementation-plan/end-to-end/06-batch-31-p2-7-review-statistics-and-anomaly.md`。

| 切片 | 文件 | 测试 | 状态 |
|---|---|---|---|
| 31a 异常检测引擎（8 条规则） | `panfeng/reports/anomaly.py` | `tests/test_anomaly_detection.py`（22 项） | 完成 |
| 31b 统计聚合层（MFE/MAE/胜率/盈亏比/账户级） | `panfeng/reports/review_stats.py` | `tests/test_review_stats.py`（14 项） | 完成 |
| 31c 失败腿补偿核算 | `panfeng/portfolio/leg_compensation.py` | `tests/test_leg_compensation.py`（11 项） | 完成 |
| 只读扫描 CLI | `tools/scan_p2_7.py` | 实跑验证 | 完成 |
| 31d signal_review 生产链接线 | `tools/review_signals_v2.py` | `tests/test_review_signals_v2.py`（8 项） | 完成（同日追加） |

全部为新增文件，不改既有模块。静态检查（ruff format/check、mypy）全绿。

## 生产链接线（2026-10-14 追加）

`tools/review_signals_v2.py` 把 v2 close 报告接入已验收的 v1 review 引擎
（`panfeng.reports.review.build_signal_review` + v1 编排的下游函数），复用
全部已验收设施（交易日历装载、review_id 幂等、`write_review_bundle`、
`daily_reviews` 索引），只在输入端做适配、不修改任何历史工件：

1. `trade_date` ← `source_dates.signal`（v2 报告级日期身份）；
2. `fixed_watchlist` ← `configs/watchlist.yaml`（只读；asset_type 唯一真源
   `panfeng.symbols.classify_watchlist_group`）；
3. bars 查询参数 `source='hithink'`/`adjust='forward'` ← v2 daily_bars 落库
   实测值（v2 candidate 不带 `source_status`，不套用 v1 observations 推断）；
4. `opportunity_pool.candidates` ← `strategy_candidates`（v2 无前者的顶层键）；
5. `final_actions: null` → `[]`（v2 无动作时为 null，语义等价）；
6. `schema_version` 校验取 2（真实 v2 工件值）。

到期判定按真实交易日日历推进（信号日后 horizon 个交易日走完才评），**不沿用**
v1 `_window_end` 的 review_date 回退语义——那会在自动化场景产出永不更新的
全 pending 工件（真实事故：10-14 信号在 10-14 评审产出 8 条 pending，已删除
并补回归测试 `test_scan_marks_undated_window_as_not_due`）。

实弹结果（2026-10-14，review_date=2026-10-14，horizon=1）：35 个历史 close
报告 → 21 already_reviewed（幂等）+ 13 reviewed + 1 window_not_due，0 error；
34 个 signal_review 工件落盘各 run_dir/reviews/ 并写入 `daily_reviews` 索引
（索引行数 = 磁盘工件数 = 34，逐条路径校验存在）。结论分布：近期信号全部
`not_missed`（压力位未触及且未失效）；9 月中旬数批 `blocked`（bars 缺失，
如实拒绝）。

运维注意：运行该工具必须把 stdout 重定向到文件，禁止管道接 `head`/`tail`
截断——SIGPIPE 会杀进程使 `writer_lease` 的 finally 不执行、留下残留锁
（2026-10-14 实测事故；探针验证 59 acquire/59 release 全配对，锁本身无泄漏）。

## 真实工件适配记录（冒烟测试抓出，非假设）

1. 报告交易日身份在 `source_dates.signal`（顶层无 `trade_date`）；
2. `position_action` 标的身份在 `candidate_id` 首段；账户级汇总行
   `candidate_id=None` 且 `action_type=no_action`——无身份非交易行跳过，
   无身份交易行拒绝（结构残缺不可归属）；
3. 老 schema（9 月工件）candidate 无 `strategy_id`：策略分组规则跳过
   （避免跨 schema 混组假抖动），候选级规则照常运行；
4. 多族证据共享 `fact:`/`probe:` 溯源锚是工件设计使然，"相关指标重复计入"
   判据 = 同候选内同 `(kind, source)` 证据条目重复。

## 实弹验证（2026-10-14）

`tools/scan_p2_7.py` 扫描 13 个真实交易日（2026-09-07 ~ 2026-10-14）：

- 发现 5 个 `state_jitter` 异常（000426.SZ / 000603.SZ / 600183.SH / 600584.SH /
  601899.SH），均为 structure_stage 的 A→B→A 反复。人工抽核 000426.SZ：
  10-08 breakdown → 10-09 downtrend → 10-12 breakdown，确认真实。
- 首个扫描工件：`data/reports/v2/p2-7-scans/2026-10-14/p2-7-scan-20261014T112855Z.json`。

## 口径决策（fail-closed）

- MFE/MAE 基准 = 信号次日 open；窗口 1/3/5 交易日；缺 bar → pending，不外推。
- 次日缺口阈值默认 ±0.5%（可配置），统计口径，非门禁。
- 样本下限 20：任一分组 n<20 输出 `insufficient_sample`，禁止输出结论性数字
  （TODO 859 行：禁止从小样本选参数）。
- 失败腿补偿：已成交腿照常入账（T+1 不豁免）、现金按实际结算不虚拟补偿、
  未对冲暴露记 `SECOND_LEG_UNFILLED` 事件；第一腿未成交时第二腿不得已成交（禁伪造）。
- 费用语义（含费成本/部分成交费用摊销）为既有未决策项，31c 不引入费用字段。

## 已知边界与未决项

1. ~~**v2 链路尚未持久化 `signal_review` 工件**~~（已关闭：同日完成生产链接线，
   见上文"生产链接线"；每日 18:05 自动化跑 `tools/review_signals_v2.py` +
   `tools/scan_p2_7.py` 两步管线）。
2. **`tools/scan_p2_7.py` 的统计段当前无 daily bars 输入**，MFE/MAE 在扫描工件中
   全量 `insufficient_sample`。bars 接入后同结构自动补齐。
3. 对抗测试 `SABOTAGES` 尚未为 `anomaly.py`/`review_stats.py`/`leg_compensation.py`
   增加破坏案例。

## 时间门控验收（不可提前勾选）

TODO 688 行："连续多个真实交易日验证异常监控能发现状态抖动、互斥动作、T+1 错误、
误报、漏报、踏空和长期无信号。"

- 本批完成的是**监控代码与采集管道**（每日 18:05 自动扫描，追加式工件）；
- 验收勾选需真实交易日样本自然累积，且 8 条规则中互斥动作/T+1 错误类规则
  需要真实成交出现后才可能被触发（当前真实成交 0 笔）；
- 样本不足期间不得勾选该验收项，不得宣称 P2-7 完成。
