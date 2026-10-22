# 批次 29 — 离线 / research_only / 不连券商：第一条总闸门的对抗式证明（第一节）

针对 `TODO.md` 第一节最后一条未勾项之一：

> 所有报告保持本地、离线、`research_only=true`，不连接券商、不创建真实订单、不自动下单。

第一节明确列出了**不能**作为完成证据的东西——模块文件存在、DTO 存在、测试通过等。
所以这份证明不信任其中任何一样，而是三条互相独立的路径，每一条都可能让另一条难堪。

## 1. 契约拒绝撒谎

`ActionPlan.__post_init__` 在 `research_only is not True` 时抛
`ValueError("research_only must remain true")` —— 不是"默认回 True"，是拒绝构造。

## 2. review 中发现并封掉的一个真实漏洞

对抗测试的第一版就抓到了它：**`object.__setattr__(plan, "research_only", False)`
能静默绕过冻结校验，且 `to_dict()` 不再复查。**

这不是理论攻击：本模块自己的 `__post_init__` 正是用 `object.__setattr__` 做字段
归一化的（`contracts.py` 里十处），所以"绕过冻结写入"是代码库里真实存在的模式，
而不是外来技巧。一个被篡改或手工构造的对象可以带着构造器会拒绝的标志走到序列化器。

修复：在 `to_dict()`（**发布边界**）重查同一条件。报告是要发出去的东西，所以声明
必须在报告成立的地方成立。构造时拒绝 + 序列化时再拒，两道。

## 3. 每一份真实工件都说的同一句话

扫描随仓库发布的全部真实工件：

| 工件 | 数量 | `research_only != true` |
|---|---|---|
| `data/reports/v2/*/report.json` | **47** | **0** |
| `data/reports/automation/*/*/heartbeat.json` | **138** | **0** |

另外扫描了报告体内是否出现 `order_id` / `broker_order` / `submission_url` ——
一份报告若长出了 orders 区块，就等于有一条新代码路径在说话。零命中。

这些扫描写成了测试（`tests/test_research_only_invariants.py`），于是**任何未来
违反都会让测试套件变红**，而不是等下一次人工盘点。

## 4. 代码路径的诚实证人：import 图

扫描 `panfeng/` 全部模块，禁止出现下单客户端的 import：

```
easytrader / xtquant / ptrade / ths_trader
```

零命中。代码里出现 "broker" 的地方只有三类：docstring 里的自我声明、
**离线读取用户自己导出的券商对账单**（`portfolio/statement.py`，明确 "no network,
no broker"）、以及测试。读对账单文件与连券商是两回事，前者是模拟账户历史的来源。

## 5. 测试（`tests/test_research_only_invariants.py`，7 条）

- 构造 `research_only=False` → 拒绝
- `object.__setattr__` 篡改后序列化 → 拒绝（本批次封掉的洞）
- 全部 v2 报告 / 全部心跳 `research_only is True`
- 无报告携带 broker/order 区块
- 无模块 import 下单客户端
- 离线声明写在可检查的地方（`statement.py` 的 docstring）

## 6. 门禁

- `pytest` 全量 **2091 passed**、零失败（本批次 +7）
- `ruff` / `mypy` 全清

## 7. 保留缺口（诚实标注）

- **"不自动下单"的证明依赖 import 图扫描**，它验证的是"没有通往券商的库"，而不是
  运行时的每一次网络调用。更强的证明需要网络层断言（如 socket 级拦截），属 P3 运维。
- 扫描的是**随仓库发布的工件**。未来在别的机器上产出的工件由同一测试在本地扫描。
