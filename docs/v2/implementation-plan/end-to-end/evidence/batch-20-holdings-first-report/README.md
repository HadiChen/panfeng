# 批次 20 — 持仓优先的日报与分层监控（P1-6）

关闭 `TODO.md` P1-6 整节。

## 1. 两条被强制执行的规则

报表先回答**已经持有什么**，再回答**可以买什么**。这个顺序不是排版偏好：一份以新机会
开头的日报会训练操作者先读下半部分，而真正已承担的风险被推到后面处理。两条规则写在
代码里而不是留给渲染层：

1. **持仓永不被打压**。新机会有上限，而上限只作用于机会 —— 候选再多的一天也不能让
   持仓段变短。
2. **缺输入就报缺失**。最危险的不是空字段，而是**旧值被悄悄拿来顶替**。每个无法取到的
   字段都写进 `unknowns`，带 unknowns 的持仓 `executable=False`。

## 2. 实现（`panfeng/reports/positions.py`）

```python
HoldingView                      # 一个持仓批次在报表里的样子
build_holding_view(snapshot, *, symbol, action, evidence) -> HoldingView
order_report(*, holdings, opportunities, max_opportunities=2) -> dict
```

`HoldingView` 覆盖 TODO 要求的全部字段：角色、周期、结构阶段、价格、每股成本、浮动
盈亏、总数量、可卖数量、锁定数量、MA5/MA20/MA60、动作、状态、关键位、次日场景、
监控维度、unknowns。

**报表序列化决策，不制造决策**：`action` 是管线已经发布的结果，直接带入，不在这里
重新推导。

**角色与周期取"最受保护"的那个**（同一持仓可能混合 core 与 trading 批次），与
`position_gate` 的口径一致 —— 报表与决策不能对"这是个什么仓"给出不同答案。

## 3. 分层监控

监控维度按仓位**是什么**决定，而不是全都看：

| 条件 | 监控维度 |
|---|---|
| `cycle_position` | `research_thesis`、`daily_structure` |
| `core_position` | `ma20_ma60`、`sector_relative_strength`、`top_risk` |
| `trading_position` | `vwap`、`ma5`、`volume`、`intraday_low` |
| `locked_quantity > 0` | `t1_unlock`、`gap_risk`、`invalidation` |

顺序固定，两次运行对同一持仓的描述一致。给每个批次都挂上全部检查，只会得到一堵
数字墙，里面的信号反而看不出来。

## 4. unknowns 与监控维度对齐（一处被自己纠正的设计）

初版把**所有**缺失字段都记成 unknown。这看起来很稳妥，实际会把清单撑长到一个程度，
让真正重要的那行被跳过。

改为按监控维度判定：

- 缺 MA20 对**核心仓**是缺口，对战术仓无关紧要；
- 缺 MA5 / VWAP 对**机动仓**是缺口；
- 缺价格对**所有**持仓都是缺口（它同时决定浮盈亏与可执行性）。

`test_unknowns_are_scoped_to_what_the_lot_is_watched_on` 同时断言两个方向：机动仓缺
MA20**不**报，核心仓缺 MA20**要**报。

## 5. 接入心跳

`_build_holdings_report` 在 `run_heartbeat` 里构建报告，写成独立的不可变工件
`holdings.json`，并把路径注册进 `artifacts`：

- **持仓来自持久化账户**，不是信号扫描 —— 这一段讲的是"实际拥有什么"；
- 市场字段取自**冻结的 signal input**（决策读的同一份工件），原样带入；工件没有的
  字段保持缺失，由 `build_holding_view` 转成具名 unknown，而不是复用旧值；
- **未绑定账户时返回 `None`，不产出该工件**：没有持仓就没有持仓段，产出一个空的会
  暗示"这个问题问过了"。

## 6. 测试

`tests/test_holdings_report.py`（28 条）：

- 报表该有的字段齐全（角色/周期/阶段/价格/成本/浮盈亏/数量/均线）
- T+1 反映在可卖/锁定上，而不是只看总数
- 缺价格 / 缺结构阶段 → 具名 unknown 且 `executable=False`
- unknowns 与监控维度对齐（双向断言）
- 四个监控层次各自命中；顺序稳定
- 持仓排在机会之前；上限只作用于机会（3 个持仓 + 10 个机会 → 持仓 3、机会 2、
  抑制 8）；零上限抑制全部但持仓仍在；持仓为空时也列出
- 带 unknowns 的持仓在报告里被点名
- 上限非法值（`-1` / `True` / `"2"` / `1.5`）被拒；`research_only` 恒为真；同输入
  序列化两次一致

`tests/test_heartbeat_portfolio.py` 新增 2 条**真实链路**测试（复用既有心跳 fixture）：

- 绑定账户的运行产出 `holdings.json`，其中持仓数量来自批次账本，且
  `可卖 + 锁定 == 总数`；有锁定批次时监控维度含 `t1_unlock`
- 未绑定账户的运行**不产出** `holdings` 工件

这两条正是 P1-6 的第一条验收标准：真实心跳任务**读取持久化账户和批次**，而不是只
扫描无账户上下文的信号。

## 7. 门禁

- `pytest` 全量 **1947 passed**（新增 28 + 2 条）
- `ruff` 全清、`mypy` 全清

## 8. 保留缺口

- **持仓段的 Markdown 渲染未接**：`holdings.json` 已产出且字段齐全，但
  `render_daily_markdown` 还没有消费它。当前是"数据就绪、样式未接"。
- **关键位与次日场景多为空**：`key_levels` / `next_day_scenarios` 从 `action` 带入，
  而 `report_actions` 只含非 `no_action` 的行 —— 一个静默持有的仓位在报告里没有
  次日场景。要覆盖全部持仓，需要管线输出逐标的的完整动作行而非仅最终动作。
- **板块相对强度与顶部风险只有维度名，没有取值**：它们要求板块指数与顶部结构证据，
  当前 `evidence` 只带入价格与均线。标出维度名是诚实的（它们确实是该看的东西），但
  离"输出状态变化"还有距离。
- **未在真实交易日运行验证**：上述真实链路测试用的是心跳 fixture 的冻结输入，不是
  一次实际收盘运行。下次收盘跑 heartbeat 时应核对 `holdings.json`。
