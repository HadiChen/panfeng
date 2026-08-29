# 给智能体的实现简报

当你开启一个新的 Codex/AI 实现线程时，请使用这份简报。

## 任务

把 Panfeng 实现为一个本地 A 股 T+1 量化辅助决策系统。

不要先做网页仪表盘，也不要先做自动交易机器人。先做一个可靠的 CLI 数据与信号流水线。

## 环境约定

使用 Anaconda，不要使用系统 Python。

```bash
conda create -n panfeng python=3.11 -y
conda activate panfeng
pip install akshare pandas numpy duckdb pyarrow pyyaml backtrader matplotlib rich typer pytest
```

自动化安全的运行方式：

```bash
conda run -n panfeng python <script>
```

## 第一阶段里程碑

只先完成第 1 阶段和第 2 阶段：

- 项目脚手架
- 配置加载
- 复制盘中探针
- DuckDB 初始化
- hithink 固定池抓取器
- AKShare 日线抓取器
- 原始缓存的基本布局

在数据层验证通过之前，不要实现策略逻辑。

## 里程碑 1 必需文件

```text
pyproject.toml or requirements.txt
configs/watchlist.yaml
configs/data_sources.yaml
tools/a_share_intraday_probe.py
tools/fetch_hithink.py
tools/fetch_akshare.py
tools/init_db.py
panfeng/config.py
panfeng/storage/duckdb_store.py
panfeng/symbols.py
tests/
```

## 自选池基线

请在 `configs/watchlist.yaml` 中包含以下分组：

```yaml
indices:
  - 000001.SH
  - 399001.SZ
  - 399006.SZ
  - 000688.SH

etfs:
  - 159652.SZ
  - 159516.SZ

metals:
  - 000603.SZ
  - 000426.SZ
  - 601899.SH

technology_holdings:
  - 002185.SZ
  - 600183.SH
  - 600584.SH
  - 002156.SZ

communication_liquid_cooling:
  - 002837.SZ
```

## 数据完整性验收标准

只有满足以下条件，第一阶段才算完成：

- 命令必须通过 `conda run -n panfeng` 运行。
- 原始 hithink 响应包必须保存下来。
- 标准化后的 DuckDB 表必须写入成功。
- 必须保存 source、timestamp 以及前复权/不复权状态。
- ETF 默认必须用 `hithink-finance fund` 抓取，而不是 `market`；若 Hithink 对具体基金明确返回不支持行情，可使用 AKShare 受控 fallback，但必须记录实际 source/adjust/date 并继续执行完整 source gate。
- 某个数据源失败时必须返回清晰错误，不能填造假数据。
- 至少验证一只股票、一只 ETF、一个指数和一个板块指数的端到端链路。

## 建议的 CLI 形态

```bash
conda run -n panfeng python tools/init_db.py
conda run -n panfeng python tools/fetch_hithink.py --date 2026-08-24 --watchlist configs/watchlist.yaml
conda run -n panfeng python tools/fetch_akshare.py --start 2024-01-01 --end 2026-08-24 --watchlist configs/watchlist.yaml
conda run -n panfeng python tools/a_share_intraday_probe.py 002837 --date 20260824 --pretty
```

## 实现警告

- 不要使用系统 Python 3.14。
- 不要全局安装依赖。
- 不要添加券商下单功能。
- 不要跳过原始缓存持久化。
- 不要在没有显式转换工具的情况下，混用 `.SZ`/`.SH` thscode、腾讯 `sz000001` 和东方财富 `0.000001`。
- 在日线和源完整性不可靠之前，不要先做 Backtrader。

## 完成标准

当新的智能体能够执行一串命令，并得到以下结果时，里程碑 1 才算完成：

- `data/raw/` 下有原始文件，
- `data/panfeng.duckdb` 中有标准化表，
- 有一份简短的数据覆盖摘要，
- 缺失源会清晰报错，
- 没有任何手工编造的市场数据。
