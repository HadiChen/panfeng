# Panfeng v2 业务文档导航

## 定位

Panfeng v2 是一个面向 A 股的多策略、分层式、T+1-aware 研究与交易决策支持系统。

v2 的业务目标不是把所有指标合成一个买卖分数，也不是让某一个回测框架决定交易方法，而是把以下过程组织成可复盘的决策链：

```text
市场与产业研究
    -> 策略族选择
        -> 个股结构与机会识别
            -> 组合与持仓决策
                -> 执行计划
                    -> 复盘与策略校准
```

## 阅读顺序

1. [Panfeng 多策略业务架构](00-business-architecture.md)：定义系统的业务高度、分层和策略协作关系。
2. [v2 业务决策框架](business-decision-framework.md)：定义市场、板块、个股、风险和动作的核心决策顺序。
3. [宏观与板块研究参考底座](macro-research-foundation.md)：说明研究资料如何帮助选择方向，不直接生成个股买点。
4. [策略族目录与适用边界](strategy-family-catalog.md)：说明趋势、因子、轮动、反转、事件和机器学习各自解决什么问题。
5. [远近斜率交易架构](slope-regime-classifier.md)：定义看长做短、MA60/20/5、结构阶段和交易 setup。
6. [指标冲突优先级与背离风控](signal-conflict-and-divergence.md)：处理背离、顶部结构、资金逃逸和价格结构冲突。
7. [持仓管理与跟踪框架](position-management-and-monitoring.md)：处理已有仓位、批次、正T、反T和暂时撤离。
8. [组合与资金配置业务规则](portfolio-and-capital-allocation.md)：处理多策略、多股票和账户层的资金分配。
9. [执行与交易计划](execution-and-trading-plan.md)：把研究结论转换为可执行的入场、持有、减仓和次日计划。
10. [验证与策略学习闭环](validation-and-learning.md)：定义策略启用、降权、暂停和复盘机制。

## 文档边界

- `00-business-architecture.md` 是多策略业务总纲，不替代具体策略规则。
- `business-decision-framework.md` 是 v2 核心交易决策总纲，不是整个量化平台的策略目录。
- `slope-regime-classifier.md` 是远近斜率趋势结构策略，不是所有策略的统一买点规则。
- 宏观研究是方向参考；个股技术结构、风险覆盖、持仓状态和执行条件分别承担自己的职责。
- Backtrader、PyBroker、AKShare 是数据或研究执行工具，不是 Panfeng 的业务架构。

## 当前业务状态

当前 Panfeng 已形成 v2 的核心交易和持仓方法论，主要覆盖宏观/板块边界、远近斜率、指标冲突、背离风控和持仓管理。

仍处于业务设计或待验证状态的部分包括：

- 多策略目录和策略启停机制。
- 多策略之间的组合和资金分配。
- 多股票、多批次、正T/反T的统一账户决策。
- 竞价、日内和机器学习策略的业务边界。
- 按市场阶段、策略族和持仓动作进行复盘校准。

v1 的 Backtrader 回测能力只能代表其中的日线规则验证范围，不能等同于 v2 全部业务已经实现。
