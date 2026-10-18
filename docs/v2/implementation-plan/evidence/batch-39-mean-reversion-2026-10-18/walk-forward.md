# Backtest Research Report

- Mode: walk_forward
- Strategy: mean_reversion_repair

| Label | Trades | Win rate % | Return % | Max drawdown % |
| --- | --- | --- | --- | --- |
| walk_forward_1 | 3 | 66.666667 | -0.069747 | 0.255689 |
| walk_forward_2 | 3 | 33.333333 | 5.028707 | 3.327007 |
| walk_forward_3 | 7 | 28.571429 | -0.201420 | 0.779709 |
| walk_forward_4 | 3 | 33.333333 | -0.890360 | 1.395888 |

## Segment: walk_forward_1

- Trading start: 2023-07-10
- Data span: 2023-04-10 to 2024-04-03

# Backtest Research Report

- Strategy: mean\_reversion\_repair
- Data: 2023-04-10 to 2024-04-03
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 99930.252804 | 99930.252804 | -0.069747 | 0 | 3 | 66.666667 | -23.249065 | 0.255689 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 1 | 4.666667 | 2023-11-15 | 2023-11-23 | - |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2023 | 2 | 50 | -125.87239 | 0.06323 |
| 2024 | 1 | 100 | 56.125194 | -0.132893 |

## By Symbol

| Symbol | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| 000426.SZ | 0 | 0 | 0 | 0 |
| 000603.SZ | 1 | 100 | 57.557851 | 57.557851 |
| 002156.SZ | 0 | 0 | 0 | 0 |
| 002185.SZ | 1 | 100 | 56.125194 | 56.125194 |
| 002837.SZ | 1 | 0 | -183.43024 | -183.43024 |
| 600183.SH | 0 | 0 | 0 | 0 |
| 600584.SH | 0 | 0 | 0 | 0 |
| 601899.SH | 0 | 0 | 0 | 0 |

## By Group

| Group | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| communication\_liquid\_cooling | 1 | 0 | -183.43024 | -183.43024 |
| metals | 1 | 100 | 57.557851 | 57.557851 |
| technology\_holdings | 1 | 100 | 56.125194 | 56.125194 |

## By Market Regime

| Market Regime | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| range | 3 | 66.666667 | -69.747196 | -23.249065 |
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
| trading\_start | 2023-07-10 |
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
| position\_cash\_pct | 0.1 |
| slippage\_perc | 0.001 |
| stamp\_tax\_rate | 0.001 |
| symbol\_limit\_pcts | \{\} |
| trading\_start | 2023-07-10 |
| warmup\_bars | 60 |


## Segment: walk_forward_2

- Trading start: 2024-04-08
- Data span: 2023-12-26 to 2024-12-30

# Backtest Research Report

- Strategy: mean\_reversion\_repair
- Data: 2023-12-26 to 2024-12-30
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 105028.706892 | 105028.706892 | 5.028707 | 0 | 3 | 33.333333 | 1676.235631 | 3.327007 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 2 | 21 | 2024-11-11 | 2024-11-25 | - |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2023 | 0 | 0 | 0 | 0 |
| 2024 | 3 | 33.333333 | 5028.706892 | 5.028707 |

## By Symbol

| Symbol | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| 000426.SZ | 0 | 0 | 0 | 0 |
| 000603.SZ | 0 | 0 | 0 | 0 |
| 002156.SZ | 2 | 50 | 5171.731449 | 2585.865724 |
| 002185.SZ | 1 | 0 | -143.024557 | -143.024557 |
| 002837.SZ | 0 | 0 | 0 | 0 |
| 600183.SH | 0 | 0 | 0 | 0 |
| 600584.SH | 0 | 0 | 0 | 0 |
| 601899.SH | 0 | 0 | 0 | 0 |

## By Group

| Group | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| communication\_liquid\_cooling | 0 | 0 | 0 | 0 |
| metals | 0 | 0 | 0 | 0 |
| technology\_holdings | 3 | 33.333333 | 5028.706892 | 1676.235631 |

## By Market Regime

| Market Regime | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| range | 1 | 100 | 5225.913792 | 5225.913792 |
| trend | 2 | 0 | -197.2069 | -98.60345 |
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
| trading\_start | 2024-04-08 |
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
| position\_cash\_pct | 0.1 |
| slippage\_perc | 0.001 |
| stamp\_tax\_rate | 0.001 |
| symbol\_limit\_pcts | \{\} |
| trading\_start | 2024-04-08 |
| warmup\_bars | 60 |


## Segment: walk_forward_3

- Trading start: 2024-12-31
- Data span: 2024-09-19 to 2025-09-24

# Backtest Research Report

- Strategy: mean\_reversion\_repair
- Data: 2024-09-19 to 2025-09-24
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 99798.580133 | 99798.580133 | -0.20142 | 0 | 7 | 28.571429 | -28.774267 | 0.779709 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 5 | 2.571429 | 2025-04-14 | 2025-06-03 | - |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2024 | 0 | 0 | 0 | 0 |
| 2025 | 7 | 28.571429 | -201.419867 | -0.20142 |

## By Symbol

| Symbol | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| 000426.SZ | 0 | 0 | 0 | 0 |
| 000603.SZ | 0 | 0 | 0 | 0 |
| 002156.SZ | 2 | 0 | -318.077978 | -159.038989 |
| 002185.SZ | 3 | 33.333333 | -384.308659 | -128.102886 |
| 002837.SZ | 0 | 0 | 0 | 0 |
| 600183.SH | 0 | 0 | 0 | 0 |
| 600584.SH | 2 | 50 | 500.96677 | 250.483385 |
| 601899.SH | 0 | 0 | 0 | 0 |

## By Group

| Group | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| communication\_liquid\_cooling | 0 | 0 | 0 | 0 |
| metals | 0 | 0 | 0 | 0 |
| technology\_holdings | 7 | 28.571429 | -201.419867 | -28.774267 |

## By Market Regime

| Market Regime | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| range | 3 | 33.333333 | 453.533485 | 151.177828 |
| trend | 4 | 25 | -654.953352 | -163.738338 |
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
| trading\_start | 2024-12-31 |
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
| position\_cash\_pct | 0.1 |
| slippage\_perc | 0.001 |
| stamp\_tax\_rate | 0.001 |
| symbol\_limit\_pcts | \{\} |
| trading\_start | 2024-12-31 |
| warmup\_bars | 60 |


## Segment: walk_forward_4

- Trading start: 2025-09-25
- Data span: 2025-07-03 to 2026-06-30

# Backtest Research Report

- Strategy: mean\_reversion\_repair
- Data: 2025-07-03 to 2026-06-30
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 99109.639669 | 99109.639669 | -0.89036 | 0 | 3 | 33.333333 | -296.786777 | 1.395888 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 2 | 3 | 2026-06-15 | 2026-06-22 | - |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2025 | 0 | 0 | 0 | 0 |
| 2026 | 3 | 33.333333 | -890.360331 | -0.89036 |

## By Symbol

| Symbol | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| 000426.SZ | 0 | 0 | 0 | 0 |
| 000603.SZ | 1 | 0 | -684.127504 | -684.127504 |
| 002156.SZ | 0 | 0 | 0 | 0 |
| 002185.SZ | 1 | 100 | 216.750638 | 216.750638 |
| 002837.SZ | 0 | 0 | 0 | 0 |
| 600183.SH | 0 | 0 | 0 | 0 |
| 600584.SH | 0 | 0 | 0 | 0 |
| 601899.SH | 1 | 0 | -422.983465 | -422.983465 |

## By Group

| Group | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| communication\_liquid\_cooling | 0 | 0 | 0 | 0 |
| metals | 2 | 0 | -1107.110969 | -553.555484 |
| technology\_holdings | 1 | 100 | 216.750638 | 216.750638 |

## By Market Regime

| Market Regime | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| range | 3 | 33.333333 | -890.360331 | -296.786777 |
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
| trading\_start | 2025-09-25 |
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
| position\_cash\_pct | 0.1 |
| slippage\_perc | 0.001 |
| stamp\_tax\_rate | 0.001 |
| symbol\_limit\_pcts | \{\} |
| trading\_start | 2025-09-25 |
| warmup\_bars | 60 |
