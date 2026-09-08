# Backtest Research Report

- Mode: split
- Strategy: ma5_pullback_right_side

| Label | Trades | Win rate % | Return % | Max drawdown % |
| --- | --- | --- | --- | --- |
| in_sample | 51 | 41.176471 | 63.643480 | 15.950148 |
| out_of_sample | 0 | 0.000000 | -0.859075 | 0.859075 |

## Segment: in_sample

- Trading start: 2025-01-02
- Data span: 2025-01-02 to 2026-09-02

# Backtest Research Report

- Strategy: ma5\_pullback\_right\_side
- Data: 2025-01-02 to 2026-09-02
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 89277.479833 | 163643.479833 | 63.64348 | 3 | 51 | 41.176471 | 1234.198906 | 15.950148 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 9 | 18.705882 | 2026-01-29 | 2026-04-29 | 2026-05-25 |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2025 | 26 | 42.307692 | 44591.81202 | 49.65085 |
| 2026 | 25 | 40 | 18352.332185 | 9.350184 |

## By Symbol

| Symbol | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| 000426.SZ | 8 | 62.5 | 21917.142259 | 2739.642782 |
| 000603.SZ | 3 | 0 | -2680.273066 | -893.424355 |
| 002156.SZ | 5 | 60 | 9194.354125 | 1838.870825 |
| 002185.SZ | 5 | 60 | 5027.51319 | 1005.502638 |
| 002837.SZ | 9 | 22.222222 | 10566.431037 | 1174.047893 |
| 600183.SH | 7 | 71.428571 | 12964.19516 | 1852.02788 |
| 600584.SH | 5 | 20 | 7099.176982 | 1419.835396 |
| 601899.SH | 9 | 22.222222 | -1144.395481 | -127.155053 |

## By Group

| Group | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| communication\_liquid\_cooling | 9 | 22.222222 | 10566.431037 | 1174.047893 |
| metals | 20 | 35 | 18092.473711 | 904.623686 |
| technology\_holdings | 22 | 54.545455 | 34285.239456 | 1558.419975 |

## By Market Regime

| Market Regime | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| range | 25 | 36 | 23322.117238 | 932.88469 |
| trend | 26 | 46.153846 | 39622.026966 | 1523.924114 |
| weak | 0 | 0 | 0 | 0 |

## Rejected Orders

| Reason | Count |
| --- | --- |

## Execution Assumptions

| Assumption | Value |
| --- | --- |
| benchmark\_symbol | 000001.SH |
| default\_limit\_pct | 0.1 |
| minimum\_commission | True |
| next\_bar\_open\_execution | True |
| round\_lot\_shares | 100 |
| sealed\_limit\_rejection | True |
| sell\_only\_stamp\_tax | True |
| slippage | True |
| slippage\_perc | 0.001 |
| symbol\_limit\_pcts | \{\} |
| t\_plus\_one | True |
| tradable\_symbols | \[&quot;000426.SZ&quot;, &quot;000603.SZ&quot;, &quot;002156.SZ&quot;, &quot;002185.SZ&quot;, &quot;002837.SZ&quot;, &quot;600183.SH&quot;, &quot;600584.SH&quot;, &quot;601899.SH&quot;\] |
| trading\_start | 2025-01-02 |
| zero\_volume\_rejection | True |

## Data Limitations

- ST metadata is unavailable, so ST-specific filtering and limits are not claimed.
- The default 10% price-limit rule is a conservative proxy unless a symbol override is supplied.
- Daily bar execution is a proxy and cannot prove intraday signal or fill quality.
- This is research-only output and has no live broker or order-submission path.
- Only stock symbols loaded from daily\_bars with source=hithink and adjust=forward are tradable.
- The Shanghai Composite benchmark \(000001.SH\) is read-only market context from index\_daily\_bars.
- Warmup and training bars are included for indicators, but orders before trading\_start are blocked.

## Strategy Parameters

| Parameter | Value |
| --- | --- |
| commission\_rate | 0.0003 |
| limit\_pct | 0.1 |
| max\_positions | 3 |
| minimum\_commission | 5 |
| position\_cash\_pct | 0.2 |
| slippage\_perc | 0.001 |
| stamp\_tax\_rate | 0.001 |
| symbol\_limit\_pcts | \{\} |
| trading\_start | 2025-01-02 |
| warmup\_bars | 60 |


## Segment: out_of_sample

- Trading start: 2026-09-03
- Data span: 2026-06-10 to 2026-09-07

# Backtest Research Report

- Strategy: ma5\_pullback\_right\_side
- Data: 2026-06-10 to 2026-09-07
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 81460.924945 | 99140.924945 | -0.859075 | 1 | 0 | 0 | 0 | 0.859075 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 0 | 0 | 2026-06-10 | 2026-09-07 | - |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2026 | 0 | 0 | 0 | -0.859075 |

## By Symbol

| Symbol | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| 000426.SZ | 0 | 0 | 0 | 0 |
| 000603.SZ | 0 | 0 | 0 | 0 |
| 002156.SZ | 0 | 0 | 0 | 0 |
| 002185.SZ | 0 | 0 | 0 | 0 |
| 002837.SZ | 0 | 0 | 0 | 0 |
| 600183.SH | 0 | 0 | 0 | 0 |
| 600584.SH | 0 | 0 | 0 | 0 |
| 601899.SH | 0 | 0 | 0 | 0 |

## By Group

| Group | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| communication\_liquid\_cooling | 0 | 0 | 0 | 0 |
| metals | 0 | 0 | 0 | 0 |
| technology\_holdings | 0 | 0 | 0 | 0 |

## By Market Regime

| Market Regime | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| range | 0 | 0 | 0 | 0 |
| trend | 0 | 0 | 0 | 0 |
| weak | 0 | 0 | 0 | 0 |

## Rejected Orders

| Reason | Count |
| --- | --- |

## Execution Assumptions

| Assumption | Value |
| --- | --- |
| benchmark\_symbol | 000001.SH |
| default\_limit\_pct | 0.1 |
| minimum\_commission | True |
| next\_bar\_open\_execution | True |
| round\_lot\_shares | 100 |
| sealed\_limit\_rejection | True |
| sell\_only\_stamp\_tax | True |
| slippage | True |
| slippage\_perc | 0.001 |
| symbol\_limit\_pcts | \{\} |
| t\_plus\_one | True |
| tradable\_symbols | \[&quot;000426.SZ&quot;, &quot;000603.SZ&quot;, &quot;002156.SZ&quot;, &quot;002185.SZ&quot;, &quot;002837.SZ&quot;, &quot;600183.SH&quot;, &quot;600584.SH&quot;, &quot;601899.SH&quot;\] |
| trading\_start | 2026-09-03 |
| zero\_volume\_rejection | True |

## Data Limitations

- ST metadata is unavailable, so ST-specific filtering and limits are not claimed.
- The default 10% price-limit rule is a conservative proxy unless a symbol override is supplied.
- Daily bar execution is a proxy and cannot prove intraday signal or fill quality.
- This is research-only output and has no live broker or order-submission path.
- Only stock symbols loaded from daily\_bars with source=hithink and adjust=forward are tradable.
- The Shanghai Composite benchmark \(000001.SH\) is read-only market context from index\_daily\_bars.
- Warmup and training bars are included for indicators, but orders before trading\_start are blocked.

## Strategy Parameters

| Parameter | Value |
| --- | --- |
| commission\_rate | 0.0003 |
| limit\_pct | 0.1 |
| max\_positions | 3 |
| minimum\_commission | 5 |
| position\_cash\_pct | 0.2 |
| slippage\_perc | 0.001 |
| stamp\_tax\_rate | 0.001 |
| symbol\_limit\_pcts | \{\} |
| trading\_start | 2026-09-03 |
| warmup\_bars | 60 |
