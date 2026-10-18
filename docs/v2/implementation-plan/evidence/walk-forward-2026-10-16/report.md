# Backtest Research Report

- Mode: walk_forward
- Strategy: ma5_pullback_right_side

| Label | Trades | Win rate % | Return % | Max drawdown % |
| --- | --- | --- | --- | --- |
| walk_forward_1 | 18 | 22.222222 | 13.461893 | 5.023000 |
| walk_forward_2 | 12 | 41.666667 | 1.815587 | 8.454263 |
| walk_forward_3 | 15 | 26.666667 | 22.905509 | 7.405408 |
| walk_forward_4 | 24 | 45.833333 | 25.376759 | 13.495807 |
| walk_forward_5 | 18 | 33.333333 | 5.878974 | 14.201982 |

## Segment: walk_forward_1

- Trading start: 2024-01-30
- Data span: 2023-11-06 to 2024-08-08

# Backtest Research Report

- Strategy: ma5\_pullback\_right\_side
- Data: 2023-11-06 to 2024-08-08
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 113461.89304 | 113461.89304 | 13.461893 | 0 | 18 | 22.222222 | 747.882947 | 5.023 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 7 | 19.777778 | 2024-04-12 | 2024-06-03 | - |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2023 | 0 | 0 | 0 | 0 |
| 2024 | 18 | 22.222222 | 13461.89304 | 13.461893 |

## By Symbol

| Symbol | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| 000426.SZ | 2 | 50 | 6340.96235 | 3170.481175 |
| 000603.SZ | 0 | 0 | 0 | 0 |
| 002156.SZ | 4 | 25 | -809.70448 | -202.42612 |
| 002185.SZ | 3 | 0 | -1375.33928 | -458.446427 |
| 002837.SZ | 1 | 0 | -410.91305 | -410.91305 |
| 600183.SH | 3 | 0 | -1086.86 | -362.286667 |
| 600584.SH | 3 | 33.333333 | 2564.7265 | 854.908833 |
| 601899.SH | 2 | 50 | 8239.021 | 4119.5105 |

## By Group

| Group | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| communication\_liquid\_cooling | 1 | 0 | -410.91305 | -410.91305 |
| metals | 4 | 50 | 14579.98335 | 3644.995837 |
| technology\_holdings | 13 | 15.384615 | -707.17726 | -54.398251 |

## By Market Regime

| Market Regime | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| range | 13 | 30.769231 | 16359.79657 | 1258.44589 |
| trend | 5 | 0 | -2897.90353 | -579.580706 |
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
| slippage\_perc | 0 |
| symbol\_limit\_pcts | \{\} |
| t\_plus\_one | True |
| tradable\_symbols | \[&quot;000426.SZ&quot;, &quot;000603.SZ&quot;, &quot;002156.SZ&quot;, &quot;002185.SZ&quot;, &quot;002837.SZ&quot;, &quot;600183.SH&quot;, &quot;600584.SH&quot;, &quot;601899.SH&quot;\] |
| trading\_start | 2024-01-30 |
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
| slippage\_perc | 0 |
| stamp\_tax\_rate | 0.001 |
| symbol\_limit\_pcts | \{\} |
| trading\_start | 2024-01-30 |
| warmup\_bars | 60 |


## Segment: walk_forward_2

- Trading start: 2024-08-09
- Data span: 2024-05-16 to 2025-02-20

# Backtest Research Report

- Strategy: ma5\_pullback\_right\_side
- Data: 2024-05-16 to 2025-02-20
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 63393.987429 | 101815.587429 | 1.815587 | 3 | 12 | 41.666667 | 134.882286 | 8.454263 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 4 | 19.083333 | 2024-11-11 | 2025-01-03 | - |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2024 | 7 | 28.571429 | 1813.451955 | 2.312353 |
| 2025 | 5 | 60 | -194.864526 | -0.485538 |

## By Symbol

| Symbol | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| 000426.SZ | 1 | 0 | -181.372 | -181.372 |
| 000603.SZ | 1 | 0 | -672.926 | -672.926 |
| 002156.SZ | 1 | 100 | 3115.208 | 3115.208 |
| 002185.SZ | 1 | 0 | -1034.0868 | -1034.0868 |
| 002837.SZ | 2 | 50 | -677.894071 | -338.947036 |
| 600183.SH | 2 | 100 | 1494.5394 | 747.2697 |
| 600584.SH | 2 | 0 | -691.502 | -345.751 |
| 601899.SH | 2 | 50 | 266.6209 | 133.31045 |

## By Group

| Group | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| communication\_liquid\_cooling | 2 | 50 | -677.894071 | -338.947036 |
| metals | 4 | 25 | -587.6771 | -146.919275 |
| technology\_holdings | 6 | 50 | 2884.1586 | 480.6931 |

## By Market Regime

| Market Regime | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| range | 4 | 50 | -354.011371 | -88.502843 |
| trend | 8 | 37.5 | 1972.5988 | 246.57485 |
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
| slippage\_perc | 0 |
| symbol\_limit\_pcts | \{\} |
| t\_plus\_one | True |
| tradable\_symbols | \[&quot;000426.SZ&quot;, &quot;000603.SZ&quot;, &quot;002156.SZ&quot;, &quot;002185.SZ&quot;, &quot;002837.SZ&quot;, &quot;600183.SH&quot;, &quot;600584.SH&quot;, &quot;601899.SH&quot;\] |
| trading\_start | 2024-08-09 |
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
| slippage\_perc | 0 |
| stamp\_tax\_rate | 0.001 |
| symbol\_limit\_pcts | \{\} |
| trading\_start | 2024-08-09 |
| warmup\_bars | 60 |


## Segment: walk_forward_3

- Trading start: 2025-02-21
- Data span: 2024-11-20 to 2025-08-22

# Backtest Research Report

- Strategy: ma5\_pullback\_right\_side
- Data: 2024-11-20 to 2025-08-22
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 63265.04712 | 122905.508658 | 22.905509 | 3 | 15 | 26.666667 | 30.054423 | 7.405408 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 10 | 16.866667 | 2025-03-14 | 2025-04-28 | 2025-07-01 |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2024 | 0 | 0 | 0 | 0 |
| 2025 | 15 | 26.666667 | 450.816351 | 22.905509 |

## By Symbol

| Symbol | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| 000426.SZ | 4 | 50 | 4699.9674 | 1174.99185 |
| 000603.SZ | 2 | 0 | -2556.72 | -1278.36 |
| 002156.SZ | 2 | 0 | -1885.89644 | -942.94822 |
| 002185.SZ | 1 | 0 | -231.32 | -231.32 |
| 002837.SZ | 1 | 0 | -257.455609 | -257.455609 |
| 600183.SH | 1 | 100 | 1379.12 | 1379.12 |
| 600584.SH | 0 | 0 | 0 | 0 |
| 601899.SH | 4 | 25 | -696.879 | -174.21975 |

## By Group

| Group | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| communication\_liquid\_cooling | 1 | 0 | -257.455609 | -257.455609 |
| metals | 10 | 30 | 1446.3684 | 144.63684 |
| technology\_holdings | 4 | 25 | -738.09644 | -184.52411 |

## By Market Regime

| Market Regime | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| range | 8 | 25 | -1796.74844 | -224.593555 |
| trend | 7 | 28.571429 | 2247.564791 | 321.080684 |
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
| slippage\_perc | 0 |
| symbol\_limit\_pcts | \{\} |
| t\_plus\_one | True |
| tradable\_symbols | \[&quot;000426.SZ&quot;, &quot;000603.SZ&quot;, &quot;002156.SZ&quot;, &quot;002185.SZ&quot;, &quot;002837.SZ&quot;, &quot;600183.SH&quot;, &quot;600584.SH&quot;, &quot;601899.SH&quot;\] |
| trading\_start | 2025-02-21 |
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
| slippage\_perc | 0 |
| stamp\_tax\_rate | 0.001 |
| symbol\_limit\_pcts | \{\} |
| trading\_start | 2025-02-21 |
| warmup\_bars | 60 |


## Segment: walk_forward_4

- Trading start: 2025-08-25
- Data span: 2025-05-30 to 2026-03-06

# Backtest Research Report

- Strategy: ma5\_pullback\_right\_side
- Data: 2025-05-30 to 2026-03-06
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 101931.759248 | 125376.759248 | 25.376759 | 1 | 24 | 45.833333 | 1104.755489 | 13.495807 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 7 | 17.625 | 2025-10-13 | 2025-11-21 | 2026-01-26 |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2025 | 15 | 40 | 16877.768206 | 21.5589 |
| 2026 | 9 | 55.555556 | 9636.363542 | 3.140749 |

## By Symbol

| Symbol | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| 000426.SZ | 5 | 60 | 15564.7739 | 3112.95478 |
| 000603.SZ | 2 | 50 | 2544.1122 | 1272.0561 |
| 002156.SZ | 1 | 100 | 7132.15836 | 7132.15836 |
| 002185.SZ | 2 | 50 | 1600.54088 | 800.27044 |
| 002837.SZ | 5 | 20 | -3273.394692 | -654.678938 |
| 600183.SH | 4 | 75 | 2136.4491 | 534.112275 |
| 600584.SH | 1 | 0 | -379.121 | -379.121 |
| 601899.SH | 4 | 25 | 1188.613 | 297.15325 |

## By Group

| Group | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| communication\_liquid\_cooling | 5 | 20 | -3273.394692 | -654.678938 |
| metals | 11 | 45.454545 | 19297.4991 | 1754.3181 |
| technology\_holdings | 8 | 62.5 | 10490.02734 | 1311.253418 |

## By Market Regime

| Market Regime | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| range | 9 | 33.333333 | 8054.140654 | 894.904517 |
| trend | 15 | 53.333333 | 18459.991094 | 1230.666073 |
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
| slippage\_perc | 0 |
| symbol\_limit\_pcts | \{\} |
| t\_plus\_one | True |
| tradable\_symbols | \[&quot;000426.SZ&quot;, &quot;000603.SZ&quot;, &quot;002156.SZ&quot;, &quot;002185.SZ&quot;, &quot;002837.SZ&quot;, &quot;600183.SH&quot;, &quot;600584.SH&quot;, &quot;601899.SH&quot;\] |
| trading\_start | 2025-08-25 |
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
| slippage\_perc | 0 |
| stamp\_tax\_rate | 0.001 |
| symbol\_limit\_pcts | \{\} |
| trading\_start | 2025-08-25 |
| warmup\_bars | 60 |


## Segment: walk_forward_5

- Trading start: 2026-03-09
- Data span: 2025-12-03 to 2026-09-07

# Backtest Research Report

- Strategy: ma5\_pullback\_right\_side
- Data: 2025-12-03 to 2026-09-07
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 88198.974269 | 105878.974269 | 5.878974 | 1 | 18 | 33.333333 | 373.307154 | 14.201982 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 5 | 13.833333 | 2026-05-26 | 2026-09-07 | - |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2025 | 0 | 0 | 0 | 0 |
| 2026 | 18 | 33.333333 | 6719.528769 | 5.878974 |

## By Symbol

| Symbol | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| 000426.SZ | 2 | 0 | -724.83 | -362.415 |
| 000603.SZ | 1 | 0 | -941.088 | -941.088 |
| 002156.SZ | 3 | 66.666667 | 3016.0479 | 1005.3493 |
| 002185.SZ | 3 | 66.666667 | 1951.9146 | 650.6382 |
| 002837.SZ | 2 | 0 | -1143.277231 | -571.638615 |
| 600183.SH | 1 | 100 | 602.975 | 602.975 |
| 600584.SH | 3 | 33.333333 | 6129.0559 | 2043.018633 |
| 601899.SH | 3 | 0 | -2171.2694 | -723.756467 |

## By Group

| Group | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| communication\_liquid\_cooling | 2 | 0 | -1143.277231 | -571.638615 |
| metals | 6 | 0 | -3837.1874 | -639.531233 |
| technology\_holdings | 10 | 60 | 11699.9934 | 1169.99934 |

## By Market Regime

| Market Regime | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| range | 14 | 35.714286 | 9318.488769 | 665.606341 |
| trend | 4 | 25 | -2598.96 | -649.74 |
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
| slippage\_perc | 0 |
| symbol\_limit\_pcts | \{\} |
| t\_plus\_one | True |
| tradable\_symbols | \[&quot;000426.SZ&quot;, &quot;000603.SZ&quot;, &quot;002156.SZ&quot;, &quot;002185.SZ&quot;, &quot;002837.SZ&quot;, &quot;600183.SH&quot;, &quot;600584.SH&quot;, &quot;601899.SH&quot;\] |
| trading\_start | 2026-03-09 |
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
| slippage\_perc | 0 |
| stamp\_tax\_rate | 0.001 |
| symbol\_limit\_pcts | \{\} |
| trading\_start | 2026-03-09 |
| warmup\_bars | 60 |
