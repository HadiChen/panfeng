# Backtest Research Report

- Mode: split
- Strategy: ma5_pullback_right_side

| Label | Trades | Win rate % | Return % | Max drawdown % |
| --- | --- | --- | --- | --- |
| in_sample | 55 | 40.000000 | 62.360592 | 15.950148 |
| out_of_sample | 0 | 0.000000 | 0.167341 | 0.000000 |

## Segment: in_sample

- Trading start: 2025-01-02
- Data span: 2025-01-02 to 2026-09-08

# Backtest Research Report

- Strategy: ma5\_pullback\_right\_side
- Data: 2025-01-02 to 2026-09-08
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 162360.592003 | 162360.592003 | 62.360592 | 0 | 55 | 40 | 1133.828946 | 15.950148 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 9 | 17.981818 | 2026-01-29 | 2026-04-29 | 2026-05-25 |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2025 | 26 | 42.307692 | 44591.81202 | 49.65085 |
| 2026 | 29 | 37.931034 | 17768.779983 | 8.49293 |

## By Symbol

| Symbol | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| 000426.SZ | 9 | 55.555556 | 21611.656188 | 2401.295132 |
| 000603.SZ | 4 | 0 | -3576.712291 | -894.178073 |
| 002156.SZ | 5 | 60 | 9194.354125 | 1838.870825 |
| 002185.SZ | 5 | 60 | 5027.51319 | 1005.502638 |
| 002837.SZ | 9 | 22.222222 | 10566.431037 | 1174.047893 |
| 600183.SH | 8 | 75 | 14118.873786 | 1764.859223 |
| 600584.SH | 5 | 20 | 7099.176982 | 1419.835396 |
| 601899.SH | 10 | 20 | -1680.701013 | -168.070101 |

## By Group

| Group | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| communication\_liquid\_cooling | 9 | 22.222222 | 10566.431037 | 1174.047893 |
| metals | 23 | 30.434783 | 16354.242883 | 711.054038 |
| technology\_holdings | 23 | 56.521739 | 35439.918083 | 1540.866004 |

## By Market Regime

| Market Regime | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| range | 29 | 34.482759 | 22738.565037 | 784.08845 |
| trend | 26 | 46.153846 | 39622.026966 | 1523.924114 |
| weak | 0 | 0 | 0 | 0 |

## Rejected Orders

| Reason | Count |
| --- | --- |

## Execution Assumptions

| Assumption | Value |
| --- | --- |
| allowed\_market\_regimes | \[&quot;trend&quot;, &quot;range&quot;\] |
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
| allowed\_market\_regimes | \[&quot;trend&quot;, &quot;range&quot;\] |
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

- Trading start: 2026-09-09
- Data span: 2026-06-16 to 2026-09-10

# Backtest Research Report

- Strategy: ma5\_pullback\_right\_side
- Data: 2026-06-16 to 2026-09-10
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 68416.340888 | 100167.340888 | 0.167341 | 2 | 0 | 0 | 0 | 0 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 0 | 0 | 2026-06-16 | 2026-06-16 | - |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2026 | 0 | 0 | 0 | 0.167341 |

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
| allowed\_market\_regimes | \[&quot;trend&quot;, &quot;range&quot;\] |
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
| trading\_start | 2026-09-09 |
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
| allowed\_market\_regimes | \[&quot;trend&quot;, &quot;range&quot;\] |
| commission\_rate | 0.0003 |
| limit\_pct | 0.1 |
| max\_positions | 3 |
| minimum\_commission | 5 |
| position\_cash\_pct | 0.2 |
| slippage\_perc | 0.001 |
| stamp\_tax\_rate | 0.001 |
| symbol\_limit\_pcts | \{\} |
| trading\_start | 2026-09-09 |
| warmup\_bars | 60 |
