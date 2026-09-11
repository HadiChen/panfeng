# Backtest Research Report

- Mode: split
- Strategy: trend_breakout_pullback

| Label | Trades | Win rate % | Return % | Max drawdown % |
| --- | --- | --- | --- | --- |
| in_sample | 9 | 100.000000 | 37.360976 | 6.424963 |
| out_of_sample | 0 | 0.000000 | 0.000000 | 0.000000 |

## Segment: in_sample

- Trading start: 2025-01-02
- Data span: 2025-01-02 to 2026-09-02

# Backtest Research Report

- Strategy: trend\_breakout\_pullback
- Data: 2025-01-02 to 2026-09-02
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 137360.976148 | 137360.976148 | 37.360976 | 0 | 9 | 100 | 4151.219572 | 6.424963 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 0 | 55.222222 | 2026-01-28 | 2026-05-06 | 2026-05-26 |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2025 | 5 | 100 | 19955.039197 | 22.230387 |
| 2026 | 4 | 100 | 17405.936951 | 12.378746 |

## By Symbol

| Symbol | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| 000426.SZ | 0 | 0 | 0 | 0 |
| 000603.SZ | 1 | 100 | 1117.177621 | 1117.177621 |
| 002156.SZ | 2 | 100 | 13143.226472 | 6571.613236 |
| 002185.SZ | 2 | 100 | 8106.894007 | 4053.447004 |
| 002837.SZ | 0 | 0 | 0 | 0 |
| 600183.SH | 0 | 0 | 0 | 0 |
| 600584.SH | 2 | 100 | 4023.111804 | 2011.555902 |
| 601899.SH | 2 | 100 | 10970.566244 | 5485.283122 |

## By Group

| Group | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| communication\_liquid\_cooling | 0 | 0 | 0 | 0 |
| metals | 3 | 100 | 12087.743865 | 4029.247955 |
| technology\_holdings | 6 | 100 | 25273.232283 | 4212.205381 |

## By Market Regime

| Market Regime | Trades | Win rate % | Net PnL | Average net PnL |
| --- | --- | --- | --- | --- |
| range | 3 | 100 | 12831.189824 | 4277.063275 |
| trend | 6 | 100 | 24529.786324 | 4088.297721 |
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

- Strategy: trend\_breakout\_pullback
- Data: 2026-06-10 to 2026-09-10
- Source / adjust: hithink / forward
- Scope: research only; no live broker or order-submission path

## Summary

| Start cash | End cash | End value | Return % | Open positions | Trades | Win rate % | Avg net PnL | Max drawdown % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100000 | 100000 | 100000 | 0 | 0 | 0 | 0 | 0 | 0 |

## Risk And Holding

| Max consecutive losses | Average holding days | Peak date | Trough date | Recovery date |
| --- | --- | --- | --- | --- |
| 0 | 0 | 2026-06-10 | 2026-06-10 | - |

## Annual

| Year | Trades | Win rate % | Net PnL | Return % |
| --- | --- | --- | --- | --- |
| 2026 | 0 | 0 | 0 | 0 |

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
