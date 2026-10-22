# 批次 49：止损模块生产链接线 + fail-closed 加固 + 代码质量收敛

日期：2026-10-21。状态：**已完成（代码 + 测试全绿；时间门项见§四）。**

## 零、拍板记录（2026-10-21）

1. **范围**：四项——(A) `_load_tradability` fail-open → fail-closed；(B) 止损模块接进 heartbeat 生产链；(C) 生产代码 assert 改显式 raise + 防 `-O` 机制；(D) duckdb_store 时间戳统一走 `_naive_utc()` 约定。
2. **前提**：不与其他线程未提交的 `panfeng/stop/` 内部改动冲突。已确认冲突窗口仅涉及 `stop/windows.py:209` 的 assert（有意跳过）。
3. **止损接线原则**：只读透传，不改 v2 业务逻辑；`position_stop_state` / `position_action` 是第四独立维度，不覆盖 `action_state`（设计 §2.1）。
4. **fail-closed 语义**：配置了但读坏的证据存储 → raise；未配置/未创建 → None（fresh run 合法场景）。

## 一、项 A：`_load_tradability` fail-open → fail-closed

**问题**：`panfeng/automation/heartbeat.py` 原实现 `except Exception: return None`，语义 = 不阻止交易。注释称"absence of evidence is not the absence of a halt"，但实际是 fail-open——读 DB 失败时当作无停牌处理。

**修复**：
- DB 文件不存在（fresh run）→ 返回 None（合法场景，不阻止）
- DB 文件存在但读失败 → raise，heartbeat 走 fail-closed 降级路径

**对抗测试**：`tests/test_heartbeat_automation.py`
- `test_tradability_load_failure_refuses_the_run_instead_of_guessing`：损坏 DB → raise
- `test_tradability_load_without_database_refuses_nothing`：无 DB → None

## 二、项 B：止损模块接进 heartbeat 生产链

**问题**：批次 48 交付了 `panfeng/stop/` 完整模块 + 96 个测试，但 heartbeat/v2_pipeline 零 import，报告层无 `position_stop_state` / `position_action` 字段。

**接线**：
- `panfeng/automation/heartbeat.py`：新增 `_compute_stop_rulings()` 与 `_stop_ruling_for_symbol()`，在持仓决策段调用 stop 状态机（读模式），产出每个持仓 role 的 `position_stop_state` + `position_action`
- 状态机输入：持仓 role 的 `StopPolicy`（从持仓上下文构造）+ 当日 `SessionSnapshot`（从 minute_bars 聚合）
- 状态历史从 migration 019 的 `stop_state_history` 表读写（append-only，首次触发时间保留）
- 整个 stop 调用包在 try/except 里，异常 → `data_insufficient`，不抛、不打断 heartbeat
- `panfeng/reports/positions.py`：`HoldingView` 新增 `position_stop_state` / `position_action` / `stop_policy_id` / `add_allowed` / `t_allowed` 字段，只读透传

**对抗测试**：`tests/test_stop_heartbeat_wiring.py`（4 个测试）
- stop 状态机异常 → heartbeat 仍产出报告，v2 action_state 不受影响
- position_action 不覆盖 action_state，两字段并存（§2.1）
- migration 019 在 heartbeat DB 路径上已应用
- 无 portfolio binding → stop 模块不运行，heartbeat 正常

## 三、项 C：生产代码 assert → 显式 raise + 防 `-O`

**问题**：26 处生产代码 `assert` 在 `python -O` 下被剥除，不变量保护失效。

**修复**：全部改为 `if ... raise AssertionError(...)` 显式抛出，语义不变但 `-O` 安全。

**防回归**：`.pre-commit-config.yaml` ruff-check 加 `--extend-select S101`，禁止新增生产 assert。

**跳过**：`panfeng/stop/windows.py:209`（其他线程未提交改动范围）。

## 四、项 D：duckdb_store 时间戳统一

**问题**：9 处 `datetime.now()`（naive 本地时间）与项目 `_naive_utc()` 约定不一致。

**修复**：全部改为 `datetime.now(timezone.utc)`（aware UTC），DuckDB 驱动正确处理为 naive UTC 入库。`panfeng/data/normalize.py` 2 处同步修复，`ingested_at` 全链统一。

## 五、时间门（不占本批）

- 止损模块连续 ≥3 个真实交易日在报告中产出 `position_stop_state` / `position_action` 字段 → 时间门
- 实盘前向回放验证、参数校准、基线对比 → 批次 48 已声明时间门
- 候选池 Step 8 真实样本验收 → 批次 47 已声明时间门

## 六、验收门

- [x] 全量测试 3352 passed（含 96 stop 专项 + 4 接线测试 + 2 fail-closed 测试）
- [x] 改动文件 ruff + mypy 干净
- [x] S101 防回归机制就位
- [x] 不与其他线程未提交改动冲突
- [x] 零 commit（用户未要求）
