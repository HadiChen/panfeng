# MA5 Scoped Promotion 预注册设计规格

## 1. 目标

为 `ma5_pullback_right_side@1.0.0` 建立独立、不可变、可哈希绑定的生命周期适用范围预注册工件，并让 backtest、OOS、decision、settlement、paper 和 lifecycle 使用同一个注册 scope。该链路只解决“证据是否属于事先声明的研究范围”，不降低晋级门槛，也不把历史 aggregate 结果改写为 scoped 结果。

## 2. 首个预注册范围

```json
{
  "strategy_id": "ma5_pullback_right_side",
  "strategy_version": "1.0.0",
  "scope": {
    "kind": "strategy_lifecycle_scope",
    "promotion_eligible": true,
    "market_regime": "trend_or_range",
    "sector_stage": "not_applicable",
    "setup": "ma5_pullback_right_side",
    "position": "starter_only"
  },
  "registration_date": "2026-09-08",
  "evidence_boundary": {
    "freeze_date": "2026-09-08",
    "forward_start_after": "2026-09-08"
  }
}
```

`registration_date` 和 `freeze_date` 是声明边界，不依赖文件系统时间。实现同时记录包含相同文件字节的本地 Git commit SHA 和 `%cI`，并要求该审计时间早于冻结日 15:30；Git 查询会清除继承的 `GIT_*` 仓库选择变量并校验 project root/worktree 元数据关联。该时间仍是本机操作者可控制的审计元数据，不是第三方可信时间戳；本项目的已批准威胁模型是本机单人、离线研究。后续 freeze manifest、validation manifest、backtest/OOS、decision、settlement、paper 和 lifecycle 工件共同引用同一路径、文件 SHA-256 和本地 Git 审计锚点。

## 3. 工件合同

预注册 JSON 必须满足：

- `schema_version == 1`
- `purpose == "task7_lifecycle_scope_preregistration"`
- `research_only == true`
- `offline == true`
- `strategy_id`、`strategy_version` 与注册表及所有下游证据一致
- `scope.kind == "strategy_lifecycle_scope"`
- `scope.promotion_eligible == true`
- `scope` 只含 `kind`、`promotion_eligible`、`market_regime`、`sector_stage`、`setup`、`position`
- `registration_date <= evidence_boundary.freeze_date`
- `evidence_boundary.forward_start_after == evidence_boundary.freeze_date`
- validation manifest 的 `freeze_date` 必须等于预注册 `freeze_date`
- OOS 交易起点、decision 交易日、settlement 信号日和 paper 证据日必须严格晚于 `forward_start_after`

预注册工件不内嵌自引用 digest。引用方使用同一个规范化 binding：`path`、`sha256`、`strategy_id`、`strategy_version`、`registration_date`、`freeze_date`、`forward_start_after`、`git_commit_sha`、`git_commit_time` 和四字段 `lifecycle_scope`。每个新 promotion-eligible decision、settlement、paper source ref、paper 顶层、validation manifest 和 lifecycle 输出都必须携带并重新验证同一个 binding；任一路径逃逸、符号链接逃逸、缺失文件、哈希漂移、仓库重定向或跨工件不一致都 fail closed。

## 4. Scope 语义分离

`strategy_candidates[*].market_regime` 和 `strategy_candidates[*].sector_stage` 保持当天的原始观测含义，不允许改写成预注册范围。注册范围通过 decision bundle 顶层的独立字段传递：

```json
{
  "strategy_identity": {
    "strategy_id": "ma5_pullback_right_side",
    "strategy_version": "1.0.0"
  },
  "lifecycle_scope": {
    "market_regime": "trend_or_range",
    "sector_stage": "not_applicable",
    "setup": "ma5_pullback_right_side",
    "position": "starter_only"
  },
  "preregistration_artifact": {
    "path": "docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json",
    "sha256": "<64 lowercase hex>",
    "strategy_id": "ma5_pullback_right_side",
    "strategy_version": "1.0.0",
    "registration_date": "2026-09-08",
    "freeze_date": "2026-09-08",
    "forward_start_after": "2026-09-08",
    "lifecycle_scope": {
      "market_regime": "trend_or_range",
      "sector_stage": "not_applicable",
      "setup": "ma5_pullback_right_side",
      "position": "starter_only"
    }
  }
}
```

Paper/settlement 优先读取顶层注册 identity/scope/binding，并从 binding 路径重新读取预注册字节；旧工件缺少这些字段时才允许回退到 candidate。旧 fallback 可以重放，但没有独立预注册 binding 时不能获得新的 promotion-eligible 资格。

## 5. Scoped Backtest

`BacktestConfig.allowed_market_regimes` 是真正的入场过滤参数，默认值保持 `("trend", "range")` 以兼容现有行为。策略只能在当前 benchmark regime 属于该集合时创建买单；真实买单继续记录 `entry_regime`，closed trades 和 `by_regime` 必须从该真实入场上下文派生。

报告必须披露允许的 regime 集合。生命周期不能把 aggregate 指标重新贴上 scope；新的 MA5 scoped baseline 必须由带显式 `allowed_market_regimes=trend,range` 的回测实际重跑产生。

## 6. Freeze 与 Validation Manifest

`tools/scoped_promotion.py freeze` 生成不可变 `task7_scoped_promotion_freeze` 工件，至少包含：

- 预注册完整 binding
- `freeze_date`、`database_path`、`source=hithink`、股票 `adjust=forward`
- watchlist 路径、SHA-256、三个组和展开后的 8 个股票代码
- benchmark `000001.SH`、`adjust=none`
- 股票与 benchmark 从 `2025-01-02` 到冻结日的列合同、行数、逐切片 SHA-256 和 combined slice SHA-256
- 每个股票和 benchmark 在冻结日的 `fact_provenance.raw_path/raw_content_hash/checked_at/reason_codes`
- scoped backtest JSON 的项目相对路径、SHA-256、strategy/version 和 `allowed_market_regimes`

Freeze 只能在 `Asia/Shanghai` 冻结日 15:30 后执行。每个标的都必须存在 `data_date=freeze_date`、盘后 `checked_at`、空 reason codes、项目根目录内的 raw 文件及匹配的原始字节哈希；任一条件不满足时命令非零退出且不创建 freeze manifest。相同内容二次运行幂等，不同内容不能覆盖。

`tools/scoped_promotion.py validation-manifest` 在 09-09 及以后从 freeze manifest 派生完整的 `task7_forward_validation_input`：重新验证 freeze manifest 的字节和内部 binding，不修改 freeze 文件；重新计算到 `evaluation_end` 的数据切片和当日 raw provenance；绑定 scoped backtest、split OOS、paper input manifest、paper report 和 daily monitoring reports 的路径/SHA。`evaluation_end` 必须严格晚于 `freeze_date`，所有新 promotion evidence 必须携带同一个预注册 binding。

## 7. 兼容与迁移

- `docs/v2/implementation-plan/evidence/task7-forward/` 和 `forward-append-2026-09-07/` 保持逐字不变。
- 旧 validation manifest 不含 `preregistration_artifact` 且 CLI 不传 `--preregistration-artifact` 时继续可重放，但 scope 保持原语义；aggregate scope 继续不可晋级。
- 新 promotion-eligible manifest 必须同时包含预注册引用，并要求 CLI 显式传入同一路径。
- 新 decision、settlement、paper 和 lifecycle report 增加相同的 `preregistration_artifact` binding，并把它纳入各自 report ID 或 artifact digest。
- `tools/lifecycle_report.py` 和 `panfeng/validation/paper_evidence.py` 只在旧无预注册证据上使用兼容冻结日 `2026-09-02`；新证据的冻结边界必须从验证后的 binding 派生。
- 不修改既有阈值：至少 50 笔 backtest、20 笔 OOS、10 笔策略归属 paper、2 个盈利样本，并继续应用回撤、假阳性率及证据完整性门槛。

## 8. 时间边界

- `2026-09-08`：可以先创建预注册工件；仅在当日收盘数据完整后创建冻结数据切片和 scoped backtest/in-sample 基线。当天不得生成 scoped OOS、settlement、paper 或 lifecycle 晋级证据。
- `2026-09-09` 及以后：才允许累计可晋级的 OOS、decision、settlement 和 paper 证据。
- 若 09-08 数据尚未完整，生成流程必须停止为 `partial`/`blocked`，不得回退到 09-07 后再声称 09-08 已冻结。

## 9. 验收攻击矩阵

以下情况必须失败：

- 缺失预注册文件、路径逃逸、符号链接逃逸或哈希漂移
- validation manifest 与预注册 strategy/version/scope 不一致
- 注册日晚于冻结日、冻结日不一致、forward 证据日期未严格晚于冻结边界
- backtest 配置声明 scoped，但真实 closed trade 含不允许的 entry regime
- decision candidate 的观测 market/sector 与注册 scope 不同后，下游错误使用观测字段
- 修改预注册文件后 lifecycle report ID/digest 不变化
- settlement/paper 缺少预注册引用，或引用 path/SHA 与 decision/validation manifest 不一致
- 09-08 decision/OOS/paper/settlement 被接受，或 `evaluation_end == freeze_date` 被当作 forward 证据
- 盘前/盘中 provenance、缺失 raw 文件、raw hash 漂移或非空 reason codes 仍能生成 freeze manifest
- validation manifest 改写 freeze manifest，或不重新验证 freeze/backtest/OOS/paper/daily report 引用
- 仅修改 aggregate 报告标签即可得到 promotion-eligible scope

## 10. 非目标

- 不证明 MA5 已有效或可晋级。
- 不补造 09-08 之前的 scoped OOS/paper/settlement。
- 不引入券商、订单、账户 mutation 或自动交易。
- 不修改其它策略的 scope；它们继续保留 aggregate/candidate 状态，直到各自形成独立预注册规格。
