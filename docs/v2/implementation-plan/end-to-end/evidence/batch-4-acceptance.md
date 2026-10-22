# 批次 4 验收记录

## 基线与规格

- 分支：`codex/v2-implementation`
- 基线：`b8bbd8343cf2abc9a5869ab6e033dc4e30ed24fa`
- 工作树：开发前干净；本记录对应批次 4 新增修改。
- 规格：`docs/v2/slope-regime-classifier.md`、`docs/v2/business-decision-framework.md`、`docs/v2/implementation-plan/end-to-end/04-batches-3-to-12.md`。

## Review 修复

1. source observation 在 signal input 构建时显式绑定 `TimeContext.checked_at`，独立调用无法绕过未来来源检查。
2. 历史 lookback 同时约束 `requested_at`、`checked_at`、`as_of`；事实同一时间身份冲突拒绝写入。
3. 结构阶段不再被 VWAP 或 15/30 分钟创新低改写；这些事实留在 setup/risk 层。

## 批次 4 实现

- signal input 持久化 MA5/MA20/MA60、五日斜率、黏合度和结构 provenance。
- `classify_structure` 按 breakdown 优先顺序输出唯一结构阶段。
- `evaluate_setup` 对七类 setup 输出 required/supporting/veto、逐条件 `passed/failed/unknown`、触发价、失效价和原因码。
- `reversal_starter` 在下行均线、板块退潮等必需条件失败时拒绝；分时创新低作为降级/风险证据，不制造结构阶段。
- heartbeat 使用冻结 signal input 调用同一 v2 pipeline，报告候选包含结构和 setup；候选不生成账户动作。
- 盘中 probe 已升级为 schema v2：保存 provider raw response、SHA-256、endpoint、请求参数、采集时间和相对 raw 路径；加载器会重新读取并校验 raw 字节。
- `sector_sync` 已实现配置化板块代理 ETF/核心股绑定、heartbeat 关联 probe 扩展、同日期/同 15/30 分钟窗口校验和三态输出；日线板块退潮只能拒绝，不能冒充盘中同步通过。
- 生产盘中双源已收敛为腾讯 + AKShare `stock_zh_a_minute`；东方财富不再参与新采集、信号 gate 或执行证据。AKShare 返回分钟数据后仍必须与腾讯进行一致性校验，差异超过阈值时输出 `conflict` 而不是放行。

## 验证

```text
批次 4 相关定向：135 passed
全量：1202 passed, 1 warning
Ruff：All checks passed
mypy：Success: no issues found in 5 source files
py_compile：通过
git diff --check：通过
```

真实数据命令：

```bash
/Users/huadi/opt/anaconda3/condabin/conda run --no-capture-output -n panfeng \
  python tools/heartbeat.py --date 2026-09-10 --session close --refresh none \
  --generated-at 2026-09-10T20:08:00+08:00 \
  --run-id 2026-09-10-close-20260910T120800000000Z
```

结果：`status=completed`、`decision_status=ready`、失败层为空；v2 最终动作 `executable=false`。真实文件与哈希见 `batch-4-real-data/README.md`。

## 结论

批次 4 的结构/setup 与 `sector_sync` 工程生产链已接入，价格、成交量、VWAP、板块同步和未知值 fail-closed 语义已由代码和测试覆盖。真实 2026-09-14、2026-09-15 已完成个股双源盘中拒绝验收；当前板块阶段为退潮或弱势，因此没有形成真实 `synchronized` 证据，也没有满足全部 required 的真实 setup 正例。真实正例属于持续追加的经验验收项，不能用 fixture 替代；批次 4 的工程门禁在全量测试和静态检查通过后关闭。此前东方财富工件仅作历史审计保留，不能重新进入 signal gate。

## 2026-09-15 真实追加

- 恢复 `scripts/hithink-finance.sh` 后，以真实 Hithink 日线和腾讯 + AKShare
  盘中双源重新运行 primary 与 no-refresh heartbeat。
- 两次运行均为 `status=completed`、`decision_status=ready`、`failed_layer=none`，
  最终动作 `no_action` 且 `executable=false`。
- 8 个 probe 中 4 个双源一致、4 个因高低点差异为 `conflict`；冲突 probe 没有
  进入可执行信号。
- 板块代理 ETF/核心股已自动扩展并写入 `sector_sync_evidence_refs`，确认标的
  未进入交易候选。
- 当天候选处于弱势、退潮或加速拒绝状态，没有完整 required 条件成立的真实
  setup 正例；批次 4 真实正例门槛仍未关闭。

冻结工件见 `batch-4-intraday-2026-09-15/`。批次 4 工程门禁已关闭，真实 setup 正例验收项仍保持未完成，后续批次继续追加 OOS/盘中证据。

本次复核还发现并修复了一个窗口边界缺口：旧逻辑只裁剪共同结束分钟，
`159652.SZ` 的两源 15m/30m 起点仍可能不同。修复后按共同时间戳裁剪，并把
窗口身份校验扩展为点数、起点、终点三者一致；最终冻结运行的 8 个 probe 均通过
窗口边界一致性检查。修复后工件位于
`batch-4-intraday-2026-09-15/production-intraday-20260915T043656488840Z/`。
