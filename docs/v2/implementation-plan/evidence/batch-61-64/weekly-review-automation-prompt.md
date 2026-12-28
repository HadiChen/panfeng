# 批次 61.6：每周规则重评 automation（prompt 草案）

> 状态：**草案，待批次 61-64 合并到 main 后创建 automation**。
> 定位：只提名不改池（worktree 分支代码未合并前不可启用）。
> 调度：每周五 19:00（必须晚于 18:30 全市场日线增量补数，否则 screener 用到不完整的全市场日线）。

## prompt 正文

在 panfeng 项目（/Users/huadi/Desktop/panfeng）执行每周 watchlist 规则重评，**只产出 diff 报告，绝不修改任何配置**。
Python 解释器固定用 /Users/huadi/opt/anaconda3/envs/panfeng/bin/python，当天按北京时间（Asia/Shanghai）算。

0. 先确认当天是不是 A 股交易日：
`/Users/huadi/opt/anaconda3/envs/panfeng/bin/python -c "import akshare as ak; d=set(str(x) for x in ak.tool_trade_date_hist_sina()['trade_date']); print('<当天 YYYY-MM-DD>' in d)"`
输出 False 即为休市，直接报告「今日休市」结束。

1. 检查 DuckDB 写锁（18:30 全市场补数可能仍在写）：
`/Users/huadi/opt/anaconda3/envs/panfeng/bin/python -c "import duckdb; c=duckdb.connect('data/panfeng.duckdb', read_only=True); c.close(); print('LOCK_FREE')"`
若冲突，每 60 秒重试一次、最多等 25 分钟；绝对不要杀抓取进程。超时仍冲突则如实报告放弃本轮。

2. 跑规则重评（只读，输出冻结工件）：
`cd /Users/huadi/Desktop/panfeng && caffeinate -i /Users/huadi/opt/anaconda3/envs/panfeng/bin/python tools/pool_screener.py --out data/reports/factors/<当天>/pool-screener.json`

3. 只读查询当前模拟盘持仓代码：
`/Users/huadi/opt/anaconda3/envs/panfeng/bin/python -c "import duckdb; c=duckdb.connect('data/panfeng.duckdb', read_only=True); print(','.join(r[0] for r in c.execute(\"SELECT DISTINCT symbol FROM position_lots WHERE account_id='paper-account-001' AND status='open' AND remaining_quantity>0\").fetchall())); c.close()"`

4. 生成 diff 报告（默认 dry-run，禁止传 --apply / --confirm）：
`/Users/huadi/opt/anaconda3/envs/panfeng/bin/python tools/pool_rotation.py --screener data/reports/factors/<当天>/pool-screener.json --watchlist configs/watchlist.yaml --automation configs/automation.yaml --held '<第3步持仓代码逗号分隔>' --out-diff data/reports/factors/<当天>/pool-rotation-diff.json --out-md data/reports/factors/<当天>/pool-rotation-diff.md`

5. 向老大简报：建议入池 / 建议淘汰 / 保留的计数与代码清单、
   是否命中持仓票（命中则明确标注「持仓票，不得自动淘汰」）、待人工补粗行业标注清单。
   **明确说明本轮只提名、未改任何配置**；如需换血，由老大对 diff 点头后另行执行
   `tools/pool_rotation.py --apply --confirm --held ... --rule-snapshot ...`。

纪律：不改 configs/automation.yaml 与 configs/watchlist.yaml；不传 --apply / --confirm；
不跑 hithink-finance data sync / init；测试/休市判定失败如实报告，不伪造 diff。
