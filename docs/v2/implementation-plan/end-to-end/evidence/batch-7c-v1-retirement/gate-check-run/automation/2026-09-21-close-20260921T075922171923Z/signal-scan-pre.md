# Panfeng 非执行型信号候选

候选数：`5`
可执行候选数：`0`（仅表示规则层分类，不代表下单）
数据阻断数：`2`

| 代码 | 名称 | 分类 | 阶段 | 动作 | 市场 | 板块 | 禁追 | 数据源 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 600183.SH | 600183.SH | tomorrow_confirm | right_side_confirmed | small_watch | trend | right_side_confirmed | False | daily=available; intraday=unavailable |
| 600584.SH | 600584.SH | tomorrow_confirm | right_side_confirmed | small_watch | trend | right_side_confirmed | False | daily=available; intraday=unavailable |
| 002185.SZ | 002185.SZ | reject | acceleration_climax | no_chase | trend | right_side_confirmed | True | daily=available; intraday=unavailable |
| 000426.SZ | 000426.SZ | reject | retreat | delete | trend | retreat | False | daily=available; intraday=unavailable |
| 000603.SZ | 000603.SZ | reject | retreat | delete | trend | retreat | False | daily=available; intraday=unavailable |

> 本报告不包含订单接口；可执行分类仍必须同时通过日线和盘中 source gate。
