# 批次 18 — 业务标注修订通道（P1-1）

关闭 `TODO.md` P1-1 的最后一项：

> `PortfolioRepository` 的 append-only 保护按**整行 digest** 比对，于是
> `role` / `holding_horizon` / `strategy_id` 这类业务标注的修改会被判定为
> `transaction_id conflict`...问题在于**业务标注与交易事实混在同一个 digest 里**
> —— 2026-09-22 修正 `588060.SH` 的 role 标注时只能备份整库后清表重导。

## 1. 问题：两种信息被同一个哈希绑在一起

一笔交易携带两类信息，而它们的规则**相反**：

| | 内容 | 规则 |
|---|---|---|
| **事实** | 交易编号、标的、方向、数量、价格、成交时间、账户、费用、对账来源 | 给定 `transaction_id` 后**永不可变**；不一致就是记录被篡改 |
| **标注** | 仓位角色、持有周期、策略归属、来源动作 | 是**判断**，判断会被修正 |

把它们哈希进一个 digest，意味着"修正 role"和"篡改成交价"在系统看来是**同一件事**。
唯一的修正办法是重建数据库 —— 2026-09-22 修 `588060.SH` 时确实这么做了。

## 2. 实现

### 2.1 拆开两个 digest（`panfeng/portfolio/account.py`）

```python
FACT_FIELDS = (transaction_id, symbol, side, quantity, price,
               executed_at, account_id, fee, reconciliation_source)
ANNOTATION_FIELDS = (role, holding_horizon, strategy_id, source_action_id)

_transaction_facts(t)        # 事实 payload
_transaction_annotations(t)  # 标注 payload
```

`_ensure_transaction_compatible` 据此分流：

- 事实不同 → **`transaction_id conflict`**，写入 `portfolio_transaction_conflicts`
  并拒绝（原保护不变）；
- 事实相同、标注不同 → 报
  `"transaction annotations differ ... use revise_annotations()"`；
- 完全一致 → 幂等。

**第二条是刻意的**。直接接受标注差异会让"误标"与"有意改标"无法区分 —— 那正是单一
digest 犯的错的镜像。改动必须经过显式通道。

### 2.2 append-only 修订表（`006_portfolio_annotations.sql`）

```sql
CREATE TABLE portfolio_annotation_revisions (
    revision_id, account_id, transaction_id, field,
    previous_value, new_value, reason, revised_at, revised_by
);
```

`revise_annotations(...)` **只 INSERT，从不 UPDATE `portfolio_transactions`**，所以
事实保持原样，"这个批次为什么写着 core"永远有答案。

### 2.3 读取生效值

`load_account_payload`（模块级，供只读调用方复用）与 `PortfolioRepository.load`
都应用修订。心跳的账户桥走的是前者，如果只有后者能看到修订，运行与记录会对"这个
批次是什么角色"给出不同答案。

## 3. 实现过程中修正的四个问题

### 3.1 `content_hash` 快速路径在修订后失效（真实缺陷）

原实现开头有：

```python
existing_digest = existing[13]          # 首次保存时写入的 content_hash
if existing_digest == incoming_digest:
    return                               # ← 幂等，直接放行
```

这个哈希是**修订前**写的。修订之后，一个仍匹配旧哈希的 payload 会被当作幂等放行，
**尽管它与当前生效的标注不一致**。测试
`test_after_a_revision_the_original_payload_conflicts_and_says_why` 正是抓住这一点
（初版此测试 DID NOT RAISE）。

修复：去掉该快速路径，一律以 **effective 值**为准判断幂等。

### 3.2 `role` 别名导致「无改动」被记成修订

存储里 role 是 canonical 的 `trading_position`，而调用方自然传 `"trading"`。不归一化
的话，传 `"trading"` 会被判为"改成 trading"，于是**为一件没发生的事写一条审计**。

修复：修订前对 `role` 过 `canonical_position_role`。同时审计里记录的是**生效值**
（canonical），因为记录别名会让审计与记录本身不一致。

### 3.3 必填标注不能被清空

`strategy_id` 在交易契约里是必填 `str`。若允许 `revise_annotations(strategy_id=None)`，
会在**导入器**里以 "strategy_id must be a non-empty string" 失败 —— 一句关于**另一层**
的真话，却是报告一次错误修订的很糟的方式。

修复：在 `revise_annotations` 里就地拒绝，并说明是哪个字段。可选字段
（`source_action_id`）仍可用 `None` 清空。

### 3.4 未提供 vs 清空

"不动这个字段"和"把这个字段清空"必须是两次不同的调用，因此默认值用哨兵
`_UNSET` 而不是 `None`。用 `None` 当默认会让清空**无法表达**。

## 4. 测试（`tests/test_annotation_revisions.py`，19 条）

- **能修正**：role / horizon / strategy / source_action；一次调用多个字段
- **留审计**：前值、新值、原因、时间、操作人；后续修订覆盖生效值但**历史全留**
- **事实不动**：修订后 `portfolio_transactions` 的 quantity/price 原样；数量不一致仍
  拒绝；`revise_annotations` **根本没有**可传事实字段的参数（`TypeError`）
- **不静默**：直接 `save()` 带不同标注被拒且记录不变；修订后重放**修订前**的 payload
  也报错并指向正确通道；与生效标注一致的 payload 可幂等保存
- **语义**：未设置字段不动；可选字段可清空；必填字段清空被拒；同值修订不写审计
- **读取路径**：只读的 `load_account_payload` 也能看到修订
- **守卫**：空 reason、不存在的 transaction、无时区时间戳、非字符串值均被拒

## 5. 门禁

- `pytest` 全量 **1896 passed**（新增 19 条）
- `ruff` 全清、`mypy` 全清
- 相关：`test_annotation_revisions.py` 19、`test_portfolio_persistence.py` 9、
  `test_account.py` 5

## 6. 保留缺口

- **修订没有权限模型**：`revised_by` 是自由文本，任何能打开库的人都能写。本机单用户
  工具下可接受，多用户场景需要真正的身份来源。
- **`portfolio_transactions` 的原始标注列仍存在且不更新**：生效值 = 原始值 + 修订。
  这是刻意的（事实表保持 append-only），但意味着直接 `SELECT role FROM
  portfolio_transactions` 会读到**过期**的值。唯一安全的读法是
  `load_account_payload` / `effective_annotations`。没有为绕过它们的直查加防护。
- **批量修订未提供**：一次只能修一笔交易；迁移场景（例如整批历史 role 修正）需要循环
  调用，每条都留审计。这是刻意的（审计粒度），但批量场景会更啰嗦。
