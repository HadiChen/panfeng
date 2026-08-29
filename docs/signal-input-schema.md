# 非执行型信号输入

`tools/signal_scan.py` 不直接抓行情，也不调用交易接口。它只接受已经通过数据层和第 3 阶段指标层处理的 JSON：

```json
{
  "gates": {
    "daily": {
      "status": "available",
      "allowed": true,
      "reason": "required source coverage is available",
      "observations": [
        {
          "source": "hithink",
          "status": "available",
          "checked_at": "2026-08-25T08:00:00+08:00",
          "last_success_at": "2026-08-25T08:00:00+08:00",
          "provider": "hithink-finance",
          "data_date": "2026-08-25",
          "requested_adjust": "qfq",
          "effective_adjust": "qfq"
        }
      ]
    },
    "intraday": {
      "status": "single_source",
      "allowed": false,
      "reason": "dual-source confirmation is incomplete",
      "observations": [
        {
          "source": "tencent",
          "status": "available",
          "checked_at": "2026-08-25T10:30:00+08:00",
          "last_success_at": "2026-08-25T10:30:00+08:00",
          "data_date": "2026-08-25"
        }
      ]
    }
  },
  "rows": [
    {
      "code": "002185.SZ",
      "name": "fixture",
      "trade_date": "2026-08-25",
      "close": 100,
      "low": 98,
      "ma5": 99,
      "ma20": 95,
      "ma60": 90,
      "rsi6": 58,
      "rsi14": 62,
      "volume_ratio_5": 1.05,
      "distance_ma5_pct": 1.01,
      "distance_ma20_pct": 5.26,
      "high_20": 110,
      "low_20": 88,
      "prior_high_20": 105,
      "market_regime": "range",
      "sector_stage": "right_side_confirmed"
    }
  ]
}
```

`available` gate 必须显式给出布尔值 `allowed`，并携带可追溯的
`observations`；时间戳必须包含时区。日线 gate 必须包含可用的
`hithink` 观测，盘中 gate 必须同时包含可用且来源身份不同的 `tencent`
和 `eastmoney` 观测。仅声明 `status=available`、重复同一来源、错误来源、
空观测、非布尔 `allowed`、缺失/未来/超过一天的成功时间或显式 `null`
的行级 gate 都会 fail-closed。

`available` 观测不能同时携带错误信息；如果声明了 `requested_adjust`，
就必须同时给出与其一致的 `effective_adjust`。这可防止把复权冲突伪装成
可用数据。

每行必须提供 ISO 格式 `trade_date`。日线 `hithink` 观测以及盘中
`tencent`、`eastmoney` 观测都必须携带 `data_date`，且与行的
`trade_date` 一致；检查时间再新，也不能让错误交易日的行情通过 gate。

每个输入标的必须使用规范的六位 `.SH` / `.SZ` 代码，且不能重复。
规则层最多保留 5 个候选，最多 2 个 `today_actionable`。任何缺失 gate、
不可用/过期/单源/冲突状态都会阻止可执行分类；非可执行分类不会携带
入场区间或可买入的 T+1 计划。扫描结果只用于报告，不产生订单。
`pressure` 和 `invalidation` 在非执行分类中仅保留为诊断参考位，不能被
下游当作订单或自动风控指令。
