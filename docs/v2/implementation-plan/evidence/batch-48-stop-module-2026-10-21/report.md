# 批次 48 证据：持仓止损决策模块（v2.1 阶段 1–3 + 阶段 4 工具）

日期：2026-10-21。批次文档：`end-to-end/21-batch-47-48-v2.1-completion.md`。
权威设计：`docs/v2.1/position-stop-decision-module.md`。提交：`dd73f97`。

## 一、产出

| 动作 | 文件 | 说明 |
|---|---|---|
| Create | `panfeng/stop/policy.py` | `StopPolicy` 三线契约（warning ≥ structural > disaster）、`derive_disaster_stop`（ATR 距离 clamp，拒绝固定百分比）、`adjust_stop_policy`（浮亏下移结构失效线硬拒绝 + 留痕原因/前后值） |
| Create | `panfeng/stop/lines.py` | 结构失效线三级优先级解析（planned > setup > horizon），全缺失 fail-closed |
| Create | `panfeng/stop/windows.py` | 1m→5m **按 bar 序**聚合（午休 11:30–13:00 不造幻影窗口）、breach/reclaim buffer、五类路径事件 |
| Create | `panfeng/stop/state_machine.py` | 七态状态机；灾难检查在事件消费之后（同拍覆盖）；假跌破收回后回 normal 需周期结构复核；`restore_data` 回最后可信态 |
| Create | `panfeng/stop/actions.py` | 每角色裁决；退出六字段；锁定仓次日三情景（复用 `portfolio/t1`）；跌停/停牌保持风险状态不宣称已退出；账本冲突 `executable="unknown"` |
| Create | `panfeng/stop/persistence.py` + `panfeng/storage/migrations/019_stop_state_history.sql` | append-only 状态历史，按 (account, symbol, role, policy) 四维隔离；首次触发时间不重置 |
| Create | `panfeng/stop/replay.py` + `tools/stop_replay.py` | §16 manifest 十五字段、五基线、五维验收阈值运行前登记；`visible_bars` no-lookahead 硬切 |
| Create | `panfeng/stop/report.py` | §13 用户输出契约渲染器：字段按序齐全、先状态动作后解释、证据 ≤3 条、blocked 退出如实标注"未完成" |
| Modify | `panfeng/storage/duckdb_store.py` | 注册迁移 019 |
| Create | `tests/test_stop_*.py` ×7 | 82 项新增测试 |

## 二、验收门逐条

| 门 | 证据 |
|---|---|
| §7.3 转移表全覆盖；§16 末 9 回放用例钉死 | `test_stop_state_machine.py` 19 项与 9 用例一一对应（touch 不升级、两窗收回假跌破、VWAP 下低置信度、反抽失败+新低确认、开盘/首笔可信价越灾难线不等窗口、快速杀跌只缩短窗口、退出+锁定→次日计划、跌停不宣称退出、分时冲突→数据不足禁 T 禁加仓） |
| 灾难唯一自动入口 = price/opening disaster；快速杀跌只缩短窗口 | `test_disaster_from_any_state_via_price` / `test_untrusted_price_cannot_trigger_disaster` / `test_opening_disaster_does_not_wait_for_windows` / `test_fast_crash_shortens_window_only` |
| 假跌破三件套缺任一不成立 | `test_two_consecutive_reclaims_no_new_low_gives_false_break` / `test_new_low_blocks_false_break` |
| 退出动作六字段齐全；核心/机动分别输出 | `test_stop_actions.py` 13 项（含同标的两角色不同状态共存、locked 仓 blocked_quantity 累计、limit-down exited=False） |
| §14 fail-closed 对抗测试 | `test_data_insufficient_blocks_and_recovers` / `test_data_gap_middle_keeps_last_state_requires_human` + actions 层 `blocked_no_action` 禁 T 禁加仓 |
| 浮亏下移失效线被拒 + 留痕 | `test_stop_policy.py`：下移 structural_stop 拒绝（含"下移"字样断言）、复权提示按 policy 重建、调整记录原因+前后值 |
| append-only + 首次触发时间 | `test_history_append_only_and_first_trigger_preserved`、`test_stop_persistence.py` 5 项 |
| position_action 不覆盖 action_state | `test_stop_replay.py` 中 grep 级断言：`panfeng/stop/*.py` 不得出现 `action_state=` 覆写 |
| 换手率/量比/市值不出现 | 同款 grep 级断言常驻（`panfeng/stop/*.py`） |
| 全量测试绿 + ruff 干净 | **3338 passed**（基线 3256 + 新增 82）；ruff check / format / mypy 全过（pre-commit 钩子） |

## 三、关键设计决策

- **bar 序窗口而非时钟桶**：午休与缺分钟不会生成跨缺口的幻影 5 分钟窗口。
- **灾难检查放在窗口事件之后**：同一次 advance 内先落路径事件，再让可信灾难价
  覆盖到 disaster_stop（灾难是最高优先级裁决）。
- **回 normal 的周期门**：机动仓收回结构位即可；波段/核心仓要求对应周期结构
  未破坏，否则停在 false_break_reclaimed（VWAP 未修复时低置信度禁加仓）。
- **DuckDB timestamptz 会话时区**：持久化测试断言"同一时刻"而非字面 UTC。

## 四、设计偏差

无。§13 渲染器为新增独立模块（设计文档只规定输出契约未规定载体）。

## 四-b、批次后评审修复（2026-10-21 同日复审）

复审发现并已修复 5 项，全部带对抗测试：

1. **§8.2 VWAP 腿未接线（高）**：原 `evaluate_path` 只判结构位事件，"反抽 VWAP 失败"
   路径 2 无对应事件。修复：`evaluate_path` 新增 `session_vwap` 可选参数与
   `failed_vwap_reclaim` 事件；状态机将其与 `failed_reclaim` 等价计入"反抽失败"事实。
   未提供 VWAP 时绝不产生该事件（宁缺毋假）。
2. **同窗口事件被静默吞掉（高）**：新低与反抽失败同窗口时 `failed_reclaim` 被
   `continue_new_low` 的 elif 吞掉，路径 2/3 永远无法触发。修复：`failed_reclaim`
   独立判定；每窗口可按序产出多个事件（结构位事件在前、VWAP 事件在后）。
3. **restore_data 找不到可信态时静默回 normal（中）**：历史缺失时静默回退等于
   "猜测续跑点"。修复：找不到 data_insufficient 记录时 fail-closed 置
   `human_review_required`（§14）。
4. **测试断言与设计矛盾（中）**：`test_break_without_volume_expansion_is_low_confidence`
   要求"跌破未放量即降置信"，与 §8.2"放量仅为提高置信度的 confirming 证据"矛盾。
   修复：改为断言未放量保持 high（未放量不是负面证据）。
5. **跨时段脏 bar 无防线（中）**：午休/盘前盘后 bar 会被 bar 序聚合静默拼进同一窗口。
   修复：`filter_session_bars`（clock-time 剔除时段外 bar）+ `SessionTiming` 契约。

另：`PositionRuling.requested_quantity` 更名 `requested_exit_quantity`，与 §9.1 契约字段逐字对齐。

全量 3352 passed（修复前 3338）；改动文件 ruff 干净。

## 五、状态

- 阶段 1–3 代码：✅ 完成。
- 阶段 4：⏳ 工具就绪（manifest 校验 + no-lookahead + 留痕出口）；真实回放结果、
  参数校准、五基线对比属时间门（需真实历史日线+分钟样本窗）。
- Step 8 真实交易日验收：⏳ 时间门（随自动化补档）。
