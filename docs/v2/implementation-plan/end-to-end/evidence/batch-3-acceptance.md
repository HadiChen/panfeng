# 批次 3：事实、来源、资产类型和历史时点输入验收记录

## 范围和基线

- 分支：`codex/v2-implementation`。
- 实施基线 HEAD：`a640d6b8d33aed9b660ab27006fe559035468239`。
- 基线工作树：干净。
- 规格：`TODO.md` 的 P0-3，以及 `docs/v2/implementation-plan/end-to-end/04-batches-3-to-12.md` 的批次 3。
- 目标：让生产 heartbeat 只消费已冻结、可验证、point-in-time 的事实与 universe 输入，并从 v2 报告反向追踪到 `fact_provenance` 和 raw 响应。

## RED 记录

- 首轮命令：`conda run --no-capture-output -n panfeng python -m pytest -q tests/test_v2_facts_integration.py tests/test_facts.py tests/test_source_status.py tests/test_time_context.py`。
- 结果：`7 failed, 69 passed`。
- 6 个失败来自缺少 `freeze_v2_fact_input` / `run_frozen_v2_pipeline`，覆盖资产类型冲突、raw 哈希漂移、point-in-time 截止、冻结 watchlist 和 fact/raw 报告引用。
- 1 个失败证明 `filter_point_in_time_rows()` 错误使用市场收盘 `as_of` 而不是实际审计 `checked_at`，导致同日收盘后已知事实被错误排除。
- 第二组 signal input 红灯：`2 failed, 51 deselected`，失败原因为 `build_signal_input()` 尚不接受 `generated_at`，也没有冻结 universe 和 fact provenance。
- 所有红灯均为预期业务缺口，没有 pytest 收集、语法或夹具错误。

## GREEN 和真实数据验收

- 新增 `FrozenV2FactInput`、`freeze_v2_fact_input()`、`frozen_v2_fact_input_from_payload()` 和 `run_frozen_v2_pipeline()`；生产 heartbeat 不再使用 hash-only `run_minimal_v2_pipeline`。
- `build_signal_input.py` 冻结显式资产类型、point-in-time universe、source history、facts、raw request identity 和规范 `SourceGate`。相同日期 universe 不同内容拒绝覆盖；历史日期无 snapshot 时失败即拒绝。
- 新增 migration `003_point_in_time_inputs.sql`：`source_status_history` append-only，`source_status` 仅保留当前缓存；`universe_snapshots` 按日期不可变保存完整 manifest。
- `read_fact_provenance_as_of()` 和 `read_source_status_as_of()` 都按审计截止查询；后写事实和未来 source outage 不进入历史运行。截止前 unavailable/conflict 等状态保留在 frozen gate，不会被成功事实洗成 available。
- raw 校验覆盖路径约束、SHA 漂移、来源、接口类型、标的、请求日期和 requested_at；请求身份同时进入冻结 `raw_requests` 和最终报告。
- 生产资产类型来自 watchlist group/catalog；新增 `canonical_thscode()` 后，signal mapping 不再通过代码前缀猜资产类型。

真实数据：

- 使用 09-10 已验证 fact/raw 显式回填 23 条 source history；重复回填前后数量均为 23。
- 最终 run `2026-09-10-close-20260910T123000000000Z` 为 `completed/ready/no_action`，生成真实 `schema_version=2` v2 report。
- 冻结事实为 8 stock、2 ETF、1 index、4 sector_index，共 15 条；universe 为 15 active + 8 excluded。
- fact input manifest 为 `sha256:951d55fe306f52e660008205b0345ce702f3df772ea110b5ae981a23ef010e6d`；universe manifest 为 `sha256:852f30d4fd331009e72b6a1b8966f29ee834c7c1aa515a301413ea9e89133adf`。
- `validate_facts.py --date 2026-09-10` 返回 10 个股票/ETF事实且 `issues=[]`。
- 同一 heartbeat run ID 二次执行哈希不变；冻结 signal input 在临时目录重放得到与证据目录逐字相同的 v2 JSON/Markdown。
- 真实工件、命令、SHA 和限制见 `batch-3-real-data/README.md`。

盘中失败证据：

- 实际保存的 08-31 probe 证明 Eastmoney `curl` 退出码 52 时只剩 Tencent 单源，`allowed_for_signal=false`。
- Tencent `16:00:54` 与最后 `15:30` 分钟线冲突已绑定精确回归；因旧实现未保存原 HTTP 响应，事故记录明确声明为非 raw，不伪造来源追溯。

验证：

- 批次 3 定向回归当前为 `212 passed`。
- 最终全量回归为 `1167 passed`，仅有 1 条既有 FastAPI/Starlette `httpx` 弃用警告。
- Ruff、changed-file mypy、核心 Pyright（不含项目既有 pandas 动态类型噪声的 `signal_input.py`）、`py_compile`、pre-commit、证据 JSON 解析和 `git diff --check` 全部通过。
- T1230 核心工件 SHA：signal input `62212f5835ee3f1aa3abe7617ff2b303eb92ff28d6000282ee6f8518562553e9`、v2 JSON `0e8cfb3901bf2454cb50985c3abf23df3e1ae47131667c6ff73e7de657cd728f`、v2 Markdown `93cfaf99d8541e4d2f5bc737687d934d668b6c79b40c237d067ce848b25ac83a`、heartbeat `4279f0faba25e7e427e9ff94c507ba3c3d289f29b643a535a067e8729da8bc86`。
- 同一 T1230 heartbeat 二次执行前后四个核心工件 SHA 不变；冻结 signal input 离线重放的 JSON/Markdown 与证据目录逐字一致。
- 受保护旧证据仍为 52 文件，递归 inventory digest 为 `f8118e6d81fc8529d239fad29834dcb40d2e1ddf2052f7844313568921b356f5`。
- 独立规格审查最终结论为 `APPROVE`；代码质量审查发现的两项 P0 和三项 P1/P2 已逐项修复，并通过最终静态与回归门禁。

当前结论：生产能力、真实工件、规格审查和工程门禁已满足批次 3 业务边界；TODO 的 P0-3 条目已更新，后续可进入批次 4。
