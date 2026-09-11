# 批次 3 真实数据证据

## 范围

- 交易日：`2026-09-10`，时区 `Asia/Shanghai`。
- 最终生产 run：`2026-09-10-close-20260910T123000000000Z`。
- 模式：本机、离线、`research_only=true`；不连接券商，不创建真实订单。
- 市场时点：`2026-09-10T15:05:00+08:00`；审计截止：`2026-09-10T19:10:00+08:00`。

## 来源历史回填

旧库的 `source_status` 只保留最新缓存，因此先从已经验证的 append-only `fact_provenance` 和 raw 文件显式回填 09-10 历史观察：

```bash
conda run --no-capture-output -n panfeng python tools/backfill_source_history.py \
  --db data/panfeng.duckdb \
  --date 2026-09-10 \
  --checked-at 2026-09-10T11:05:00+00:00
```

- 处理 23 条事实、23 个标的；每条历史 observation 绑定 source、provider、checked/last-success、数据日、复权和 raw content hash。
- 相同命令第二次运行前后，09-10 `source_status_history` 数量均为 23，证明回填幂等。
- 回填只写 `source_status_history`，不改写当前 `source_status` 缓存。

## 真实生产命令

```bash
conda run --no-capture-output -n panfeng python tools/heartbeat.py \
  --date 2026-09-10 \
  --session close \
  --refresh none \
  --run-id 2026-09-10-close-20260910T123000000000Z \
  --generated-at 2026-09-10T12:30:00+00:00 \
  --format json
```

结果为 `status=completed`、`decision_status=ready`，最终动作是不可执行的 `no_action`。heartbeat 真实调用：

`build_signal_input.py -> point-in-time universe/source history/fact provenance -> frozen fact_input -> run_frozen_v2_pipeline -> schema_version=2 report -> heartbeat final_actions`

## 冻结输入

- source gate：`available`。
- source identity：`hithink:hithink-finance:forward`、`hithink:hithink-finance:none`。
- fact input manifest：由最终 T1140 signal input 绑定，SHA 见下方工件和验收矩阵。
- universe manifest：`sha256:852f30d4fd331009e72b6a1b8966f29ee834c7c1aa515a301413ea9e89133adf`。
- watchlist version：`sha256:25cf0e461599e11beb8a17f7adf4bfc3090a4a472f9597c5c4177c7baf1e3a88`。
- universe：15 个 active 输入成员，8 个未参与自动映射的观察池成员以 `not_required_by_automation_mapping` 记录于 `excluded`，不会被静默丢弃。
- 事实：8 个 stock、2 个 ETF、1 个 index、4 个 sector_index，共 15 条。
- 每条事实记录显式资产类型、数据日、时区、来源、复权、requested/checked/as-of、raw path/hash；`raw_requests` 不可变记录 source、endpoint、request key、requested_at 和 content hash。
- v2 pipeline 重读 raw 字节并重新验证 source、endpoint 类型、标的、请求日期覆盖、requested_at 和 SHA-256。

## 工件哈希

- `signal-input-final.json`：`62212f5835ee3f1aa3abe7617ff2b303eb92ff28d6000282ee6f8518562553e9`。
- `report.json`：`0e8cfb3901bf2454cb50985c3abf23df3e1ae47131667c6ff73e7de657cd728f`。
- `report.md`：`93cfaf99d8541e4d2f5bc737687d934d668b6c79b40c237d067ce848b25ac83a`。
- `heartbeat.json`：`4279f0faba25e7e427e9ff94c507ba3c3d289f29b643a535a067e8729da8bc86`。
- `intraday-failure-2026-08-31.json`：`6ce9bb2347d382bda13a4d2402ad8df4fe01f146bdea2b27e8111d22fcde529a`。

同一 heartbeat run ID 二次执行前后上述生产工件 SHA 不变。将冻结 `signal-input-final.json` 读取到临时目录后重新调用 `run_frozen_v2_pipeline()`，生成的 JSON/Markdown 与本目录 `report.json/report.md` 逐字一致。

## 2026-08-31 盘中失败样本

- `intraday-failure-2026-08-31.json` 是实际持久化 probe：Tencent 单源可用，Eastmoney `curl` 退出码 52，结果为 `single_source`、`allowed_for_signal=false`。
- `tencent-window-mismatch-2026-08-31.json` 保存当日已记录的 `16:00:54` provider quote 与最后 `15:30:00` 分钟线不一致事件，并绑定回归测试。
- 原 Tencent HTTP 响应没有被旧实现持久化，因此 mismatch 文件明确标记为 `documented_incident_record`、`raw_response_available=false`；它不冒充 raw 证据。
- 两类失败均保持失败即拒绝；没有为了产生信号放宽时间或双源门禁。

## 结论和限制

- 新生产路径不再用当前 `source_status` 决定历史输入；来源、复权和日报 gate 都按 `checked_at` 截止读取 append-only history。
- 历史日期没有已持久化 universe snapshot 时拒绝重建；只有运行时真实日期与目标交易日一致时，CLI 才允许首次冻结 snapshot。
- 相同交易日 snapshot 内容不同会报告 `immutable point-in-time universe conflict`，后续 watchlist 修改不能改写旧决策输入。
- 当前 universe 没有实际退市成员；合同已保存 `valid_from/valid_to/listed/excluded reason`，后续真实退市数据必须按同一不可变 snapshot 写入，不能推断或伪造。
- `run_minimal_v2_pipeline` 只保留批次 2 兼容；生产 heartbeat 已只调用冻结事实入口。
