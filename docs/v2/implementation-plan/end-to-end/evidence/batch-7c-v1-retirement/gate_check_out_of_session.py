#!/usr/bin/env python3
"""probe 门禁负向对照：构造越界 quote_time，走**真实**心跳链路。

背景
----
2026-09-21 15:32 的收盘后真实心跳里，腾讯与 akshare 返回的最后一根分钟线都是
15:00:00 收盘 bar，落在门禁窗口 ``13:00–15:00`` 的右端点内，因此 8/8 全部放行。
也就是说：靠数据源自然产生越界标记不可行，负向对照没法靠"等它犯错"跑出来。

这个脚本模拟历史上真实的触发案例（腾讯返回 15:15 标记），把 probe 子进程的
输出时间戳改成 15:15，其余全部走真实路径：

- 真实配置 / 真实 DuckDB / 真实 watchlist（由 ``tools.heartbeat.main`` 加载）
- probe 子进程**真的执行**（``tools/a_share_intraday_probe.py``），
  因此 raw 报文真实落盘、raw_provenance 的 sha256 校验能通过 ——
  拒绝只可能来自时段门禁，不会是"raw 文件缺失"这种假阳性
- 真实落盘前校验（``_validate_probe_artifact`` → 生产加载器）
- 真实 unlink / 真实 ``probe_artifact_rejected`` 记账
- 真实 final input 构建与真实 v2 pipeline

**不修改任何生产代码**，只替换子进程 runner（``run_heartbeat`` 的 ``runner`` 参数
本就是为此设计的注入点）。

用法
----
    /Users/huadi/opt/anaconda3/envs/panfeng/bin/python \
        docs/v2/implementation-plan/end-to-end/evidence/batch-7c-v1-retirement/gate_check_out_of_session.py
"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[6]
sys.path.insert(0, str(ROOT))

from panfeng.automation.heartbeat import CommandResult, SubprocessRunner  # noqa: E402
from tools import heartbeat as heartbeat_cli  # noqa: E402

SHANGHAI = ZoneInfo("Asia/Shanghai")

# 历史真实触发案例：腾讯在收盘后返回 15:15 的行情标记。
OUT_OF_SESSION_QUOTE_TIME = "151500"

PROBE_CLI = "a_share_intraday_probe.py"
TRADE_DATE = "2026-09-21"
SESSION = "close"


class OutOfSessionProbeRunner:
    """Wrap the production runner and rewrite only the probe quote timestamp.

    Everything else is delegated untouched, so the run is a real heartbeat
    except for the one field being tested.
    """

    def __init__(self, *, quote_time: str) -> None:
        self._inner = SubprocessRunner()
        self.quote_time = quote_time
        self.calls: list[list[str]] = []
        self.mutated: list[dict] = []

    def run(self, argv, *, cwd) -> CommandResult:
        argv = list(argv)
        self.calls.append(argv)
        if not any(PROBE_CLI in part for part in argv):
            return self._inner.run(argv, cwd=cwd)
        real = self._inner.run(argv, cwd=cwd)
        if real.returncode != 0:
            return real
        payload = json.loads(real.stdout.decode("utf-8"))
        for source in payload.get("sources") or []:
            if source.get("quote_time"):
                source["quote_time"] = self.quote_time
            for window in (source.get("windows") or {}).values():
                if window.get("end_time"):
                    window["end_time"] = self.quote_time
        self.mutated.append(payload)
        return CommandResult(
            0, json.dumps(payload, ensure_ascii=False).encode("utf-8"), b""
        )


def main() -> int:
    runner = OutOfSessionProbeRunner(quote_time=OUT_OF_SESSION_QUOTE_TIME)
    started = datetime.now(SHANGHAI)
    code = heartbeat_cli.main(
        [
            "--date",
            TRADE_DATE,
            "--session",
            SESSION,
            # 当天已 refresh 过，避免重复写库，也缩短耗时。
            "--refresh",
            "none",
            "--format",
            "json",
            "--output-json",
            str(Path(__file__).with_name("heartbeat-gate-check.json")),
        ],
        now=started,
        runner=runner,
    )
    print(f"\n[gate-check] heartbeat CLI exit={code}")
    print(
        f"[gate-check] probe 子进程被调用 {len(runner.mutated)} 次，"
        f"全部改写为 quote_time={OUT_OF_SESSION_QUOTE_TIME}"
    )

    # 保存被注入的 payload，便于事后复核"注入的到底是什么"。
    injected = Path(__file__).with_name("injected-probes.json")
    injected.write_text(
        json.dumps(runner.mutated, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[gate-check] 注入的 probe payload -> {injected.name}")

    # 记录子进程调用，供"final input 未带 --probe-json"的判定。
    calls_path = Path(__file__).with_name("subprocess-calls.json")
    calls_path.write_text(
        json.dumps(runner.calls, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[gate-check] 子进程调用记录 -> {calls_path.name}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
