# Backtest Research Report

- Mode: split
- Strategy: sector_prelaunch_starter

| Label | Trades | Win rate % | Return % | Max drawdown % |
| --- | --- | --- | --- | --- |
| in_sample | 15 | 53.333333 | 6.282147 | 7.928608 |
| out_of_sample | 0 | 0.000000 | -0.007157 | 0.007157 |

## Segment: in_sample

- Trading start: 2025-01-02
- Data span: 2025-01-02 to 2026-09-02

# Backtest Research Report

- Strategy: sector\_prelaunch\_starter
- Data: 2025-01-02 to 2026-09-02
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 106282.147021 | 106282.147021 | 6.282147 | 0 | 15 | 53.333333 | 418.809801 | 7.928608 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 4 | 18.133333 | 2025-09-01 | 2026-03-23 | 2026-05-26 |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2025 | 9 | 66.666667 | 3808.563782 | 3.808564 |
| 2026 | 6 | 33.333333 | 2473.583239 | 2.382832 |

## By Symbol

| Symbol | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| 000426.SZ | 2 | 100 | 3759.190082 | 1879.595041 |
| 000603.SZ | 1 | 100 | 1117.177621 | 1117.177621 |
| 002156.SZ | 2 | 50 | 4797.491291 | 2398.745645 |
| 002185.SZ | 2 | 50 | -910.886736 | -455.443368 |
| 002837.SZ | 2 | 0 | -1385.805961 | -692.902981 |
| 600183.SH | 2 | 100 | 326.790141 | 163.39507 |
| 600584.SH | 1 | 100 | 1147.798472 | 1147.798472 |
| 601899.SH | 3 | 0 | -2569.607888 | -856.535963 |

## By Group

| Group | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| communication\_liquid\_cooling | 2 | 0 | -1385.805961 | -692.902981 |
| metals | 6 | 50 | 2306.759815 | 384.459969 |
| technology\_holdings | 7 | 71.428571 | 5361.193167 | 765.884738 |

## By Market Regime

| Market Regime | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| range | 4 | 50 | 6570.451308 | 1642.612827 |
| trend | 11 | 54.545455 | -288.304287 | -26.209481 |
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

- Trading start: 2026-09-03
- Data span: 2026-06-10 to 2026-09-10

# Backtest Research Report

- Strategy: sector\_prelaunch\_starter
- Data: 2026-06-10 to 2026-09-10
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 82937.842888 | 99992.842888 | -0.007157 | 1 | 0 | 0 | 0 | 0.007157 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 0 | 0 | 2026-06-10 | 2026-09-10 | - |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2026 | 0 | 0 | 0 | -0.007157 |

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
| allowed\_market\_regimes | \[&quot;trend&quot;, &quot;range&quot;\] |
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
