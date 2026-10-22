# correlation_groups 数据驱动分析（2026-10-12）

TODO:347 相关性收口的最后一步：用户无人工分组输入，改为**从本地历史数据测量
"实际联动"**（2022-01-05 ~ 2026-10-12，21 标的、1152 根日线日收益）。

## 结论：不需要声明 correlation_groups

- 跨板块日收益相关 ≥ 0.75 的对：**0 个**；
- 同板块过阈值的对：仅 **1 对**（同板块内的高相关是平凡的——板块上限已经约束）；
- union-find 归组结果：**空**（无 ≥2 成员的跨板块组）。

即当前 21 个标的相关结构 genuinely 分散，**板块指数兜底（现网已生效）就是充分
口径**：correlation_cap 的语义 = 板块级集中度的第二道闸（与 sector_cap 分层、
数值可不同），不损失对既有持仓的约束力。`automation.local.yaml` 保持分组接口
注释状态即可，无需填写。

## 何时需要重新分析

未来持仓/自选池引入**跨板块联动**标的（例如两只分属不同板块但同受算力链驱动
的票）时，重跑：

```bash
PYTHONPATH=. python3 docs/v2/implementation-plan/end-to-end/evidence/correlation-groups/analysis.py
```

把输出的 `suggested_groups` 抄进 `configs/automation.local.yaml` 的
`correlation_groups` 段即可（键为组 id，值为成员列表；解析端已做重复成员/
形状校验）。阈值 0.75 可在脚本顶部调整。

## 复现

`analysis.py`：`daily_bars` pivot 成日收益矩阵 → `corr(min_periods=90% bars)`
→ 过滤同板块对 → union-find 归组 → `analysis-result.json`。
