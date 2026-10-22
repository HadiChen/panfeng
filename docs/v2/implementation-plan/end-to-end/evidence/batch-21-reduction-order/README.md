# 批次 21 — 组合超限时的削减顺序（P1-2）

关闭 `TODO.md` P1-2 验收标准：

> 组合超限时优先削减机动仓和高相关仓，不随机卖出核心仓。

## 1. `allocate_budget` 与削减顺序是两个问题

`allocate_budget` 决定**谁拿到钱**；这里决定**谁把钱交回来**。后者才是会出事的那一步：
"组合超了上限"**不是**卖出一个长期仓位的理由，而一个"先碰到谁就削谁"的系统迟早会为了
满足板块上限而卖掉研究论点真正想留的那一批。

所以顺序是**固定**的，不是调出来的：

1. **机动仓优先** —— 那本来就是设计上可动的那部分；
2. **机动仓内部，相关性最高的优先** —— 削最相关的批次每卖一股减少的暴露最多，而相关性
   上限讲的正是暴露；
3. **核心仓不自动削** —— 核心仓是在**风险层**判定其结构失效时才被削，而不是因为某个
   上限被触碰。如果除此之外没有别的可削，本模块报告"需要人工决定"，而不是挑一个核心仓
   把数字凑上。

模块**不执行任何动作**，只返回目标与理由。

## 2. 实现（`panfeng/portfolio/reduction.py`）

```python
plan_reductions(snapshot, *, correlation_by_symbol=None, correlation_exposure=None)
    -> ReductionOrder(targets, needs_human_decision, reason_codes)
```

三条刻意的判定：

- **只列可卖批次**。当日买入或不可卖的批次不进目标 —— 列进去等于承诺一个卖不出去的
  卖出。一个全锁定的组合返回空目标，且 `needs_human_decision=False`（没有可削的，也就
  不存在需要决定的削减，这与"只有核心仓"是两回事）。
- **没有相关性分组时用标的自身作分组**（`correlation_by_symbol` 缺省），这与
  `TODO.md` 记录的"`correlation_id` 暂无真实来源、退化为单票口径"一致，不是新引入的
  近似。
- **同级暴露按 symbol / strategy 排序**，因此两次运行不会挑不同的批次。

`needs_human_decision` 只在**没有任何机动仓可削、但确实持有核心仓**时为真 —— 此时下行
通道必然经过核心仓，那是决定而不是计算。

## 3. 接入

`_build_holdings_report` 把 `reduction_order` 附进 `holdings.json`：

```python
report["reduction_order"] = plan_reductions(portfolio_snapshot).to_dict()
```

**无条件输出**而不是只在检测到超限时输出：操作者决定如何回到上限之内时不该等系统先
发现，而且这个顺序**不依赖超出多少**。等真超限再算是把最需要预案的时刻留给了最紧张的
时刻。

## 4. 测试

`tests/test_position_reduction.py`（15 条）：

- 机动仓排在核心仓之前；只有核心仓时 `needs_human_decision=True` 且理由为
  `core_lot_requires_risk_evidence`；有可动仓时不要求人工
- 相关性最高的机动仓最先（9000 → 5000 → 1000 的暴露顺序被复现）；无分组时用标的自身；
  暴露相同时按 symbol 稳定排序
- **当日买入的批次不是目标**（T+1）；同一标的中只把可卖数量列为目标；全锁定组合返回空
- 序列化带理由；同输入同结果；策略身份随目标传递（削减必须知道在减哪个策略的暴露）

`tests/test_heartbeat_portfolio.py` 新增 1 条真实链路测试：绑定账户的心跳产出的
`holdings.json` 里含 `reduction_order`。

## 5. 门禁

- `pytest` 全量 **1965 passed**（新增 16 条）
- `ruff` 全清、`mypy` 全清

## 6. 保留缺口

- **削减数量未计算**：本模块只说"削哪个"，不说"削多少"。削多少取决于超出上限多少，
  那需要 `BudgetContext` 的暴露与 `BudgetPolicy` 的上限，而当前调用点（心跳的
  holdings 报告）不判定是否超限 —— 它输出的是**预案**而非**触发**。要真正闭环，需要在
  预算层检测超限后调用本模块并给出数量。
- **`correlation_id` 仍无真实来源**：沿用 `TODO.md` 已记录的退化（回退成 symbol），
  因此"高相关仓优先"在数据具备之前等价于"按 symbol 排序"。
- **未验证超限场景的端到端**：测试覆盖了顺序本身，但"预算超限 → 触发削减 → 报告"这条
  链尚未在真实心跳中跑过（因为没有超限的账户状态）。
