# 批次 47 前置确认：退市股是否出现在 `symbol list`（设计 §九-B/附录 B 一次性确认）

日期：2026-10-21（周三，交易日盘中）。命令：
`scripts/hithink-finance.sh symbol list --asset-type a-share --limit 6000`（单次取完，request_id `c8a0c469…`）。

## 结果

- 全集 5580 只，无截断（`truncated: false`）。
- 5 只已知退市股抽查——`000418.SZ`（小天鹅A）、`002147.SZ`（新光圆成）、`600145.SH`（*ST新亿）、
  `300104.SZ`（乐视网）、`600485.SH`（信威集团）——**全部不在列表中**。
- `end_date` 字段：全部为空；`last_trade_date` 字段：全部为空。

## 结论

**退市股不出现在 `symbol list` 当日快照** → L0 无需额外退市守卫代码，
依赖 universe 全集本身即可。设计文档附录 B 的未决项按"不返回"分支关闭。
