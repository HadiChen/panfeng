#!/usr/bin/env python
"""P2-7 只读复盘扫描：异常检测 + 统计聚合，产出追加式扫描工件。

只读：只消费 data/reports/v2/<date>-close-*/report.json（同一交易日取最后
一批，即收盘轮覆盖语义），从不改写历史工件、不联网、不触发管线。
产出：data/reports/v2/p2-7-scans/<scan-date>/p2-7-scan-<UTC 时间戳>.json
（append-only，重跑生成新文件不覆盖旧文件）。

用法：
    python tools/scan_p2_7.py            # 全量扫描并落盘
    python tools/scan_p2_7.py --dry-run  # 只打印不落盘
退出码：0 = 正常（含发现异常）；非 0 = 内部错误。发现异常不是错误，
是复盘计量层的正常输出。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

# 直接以 `python tools/scan_p2_7.py` 运行时，把项目根放回 sys.path
# （panfeng.reports.snapshot 依赖 `tools.a_share_intraday_probe` 可导入）。
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from panfeng.config import load_config  # noqa: E402
from panfeng.reports.anomaly import detect_anomalies  # noqa: E402
from panfeng.reports.review_stats import build_review_statistics  # noqa: E402
from panfeng.storage.duckdb_store import DuckDBStore  # noqa: E402

REPORTS_DIR = ROOT / "data" / "reports" / "v2"
SCAN_DIR = REPORTS_DIR / "p2-7-scans"

#: MFE/MAE 最长窗口（交易日）。加载 realized bars 时按最长窗口留足余量：
#: 信号次日为基线，窗口含次日起 N 个交易日。
_MAX_MFE_WINDOW_DAYS = 5


def _report_trade_date(report: Mapping[str, Any]) -> str | None:
    """报告的交易日期身份：`source_dates.signal` 优先，回退顶层 `trade_date`。

    两类键都缺失或非字符串时返回 None——缺身份不伪造，由调用方
    fail-closed 跳过/拒绝（v2 真实工件日期在 `source_dates.signal`）。
    """
    source_dates = report.get("source_dates")
    if isinstance(source_dates, Mapping):
        signal = source_dates.get("signal")
        if isinstance(signal, str) and signal.strip():
            return signal
    trade_date = report.get("trade_date")
    if isinstance(trade_date, str) and trade_date.strip():
        return trade_date
    return None


def _unwrap_report(report: dict[str, Any]) -> dict[str, Any]:
    """兼容两代 close 报告布局，返回业务字段在顶的只读视图。

    新 schema（2026-11-27 起的 payload 信封布局）顶层只剩
    ``input_manifest_hash / offline / payload / report_id / research_only /
    schema_version / status``，``source_dates``、``strategy_candidates``、
    ``position_actions`` 等业务字段全部挪进 ``payload`` 嵌套层；旧布局业务
    字段在顶层。扫描器与下游（detect_anomalies / build_review_statistics）
    都按顶层读，这里把新布局解包：payload 做底、顶层字段覆盖（
    ``research_only`` 恒以顶层为准，不得被 payload 内的同名键翻转）。
    无 ``payload`` 键的旧布局原样返回，不做任何改写。
    """
    payload = report.get("payload")
    if not isinstance(payload, Mapping):
        return report
    view: dict[str, Any] = dict(payload)
    for key, value in report.items():
        if key != "payload":
            view[key] = value
    return view


def _load_latest_close_reports() -> list[dict]:
    """按交易日取最后一批 close 报告（收盘轮覆盖语义），按日期升序。"""
    by_date: dict[str, tuple[str, dict]] = {}
    for path in sorted(REPORTS_DIR.glob("*-close-*/report.json")):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            print(f"[warn] 跳过不可读工件 {path}: {exc}")
            continue
        if report.get("research_only") is not True:
            print(f"[warn] 跳过缺少 research_only 标志的工件 {path}")
            continue
        report = _unwrap_report(report)
        trade_date = _report_trade_date(report)
        if trade_date is None:
            print(f"[warn] 跳过无交易日身份的工件 {path}")
            continue
        run_dir = path.parent.name
        if trade_date not in by_date or run_dir > by_date[trade_date][0]:
            by_date[trade_date] = (run_dir, report)
    return [by_date[key][1] for key in sorted(by_date)]


def _signal_codes(reports: Sequence[Mapping[str, Any]]) -> set[str]:
    codes: set[str] = set()
    for report in reports:
        candidates = report.get("strategy_candidates")
        if not isinstance(candidates, Sequence) or isinstance(candidates, (str, bytes)):
            continue
        for candidate in candidates:
            if isinstance(candidate, Mapping):
                code = candidate.get("code")
                if isinstance(code, str) and code.strip():
                    codes.add(code)
    return codes


def _signal_dates(reports: Sequence[Mapping[str, Any]]) -> list[str]:
    dates = [_report_trade_date(report) for report in reports]
    return sorted({value for value in dates if value is not None})


def _load_realized_inputs(
    reports: Sequence[Mapping[str, Any]], db_path: Path
) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """从本地库读 MFE/MAE 与次日缺口所需的已实现日线和交易日历。

    只读：``DuckDBStore(read_only=True)`` 不初始化、不写库。缺库、缺表、
    无候选 → ``({}, [])``——调用方如实降级，不伪造 bars。

    两条口径纪律：

    - **同一 code 的 adjust 必须一致**：前复权序列按最新因子重算，与报告里
      的信号价混口径会让 MFE/MAE 失去意义；出现混杂 adjust 的 code 整体
      不用（fail-closed）。
    - **同一 (code, trade_date) 多行取 ingested_at 最新**：覆盖写语义，
      且 ``review_stats`` 拒绝重复交易日。

    交易日历取库内覆盖报告日期范围的 DISTINCT trade_date（stock + fund 两表
    并集）：报告日期只是"有报告的交易日"，拿它当窗口步进的日历会让 1/3/5
    日窗口按报告密度漂移。
    """
    codes = _signal_codes(reports)
    signal_dates = _signal_dates(reports)
    if not codes or not signal_dates or not db_path.is_file():
        return {}, []
    window_start = date.fromisoformat(signal_dates[0])
    # 末信号日之后还要容纳最长窗口；自然日余量宽松取 2 周，真实裁剪由
    # 交易日历负责。
    window_end = date.fromisoformat(signal_dates[-1])
    try:
        window_end = date.fromordinal(window_end.toordinal() + 14)
    except ValueError:
        pass
    bars: dict[str, dict[str, dict[str, Any]]] = {}
    calendar: set[str] = set()
    try:
        with DuckDBStore(db_path, read_only=True) as store:
            connection = store.connection
            for table in ("daily_bars", "fund_daily_bars"):
                exists = connection.execute(
                    """SELECT COUNT(*) FROM information_schema.tables
                       WHERE table_name = ?""",
                    [table],
                ).fetchone()
                if not (exists and exists[0] == 1):
                    continue
                rows = connection.execute(
                    f"""SELECT thscode, CAST(trade_date AS VARCHAR),
                              open, high, low, close, source, adjust,
                              CAST(ingested_at AS VARCHAR)
                       FROM {table}
                       WHERE thscode IN ({",".join("?" for _ in codes)})
                         AND trade_date BETWEEN ? AND ?
                       ORDER BY thscode, trade_date, ingested_at""",
                    [*sorted(codes), window_start, window_end],
                ).fetchall()
                for row in rows:
                    (
                        thscode,
                        trade_date,
                        open_price,
                        high,
                        low,
                        close,
                        source,
                        adjust,
                        ingested_at,
                    ) = row
                    if not all(
                        isinstance(value, (int, float))
                        and not isinstance(value, bool)
                        and value > 0
                        for value in (open_price, high, low, close)
                    ):
                        # 坏点（停牌无成交等产生的空/负价）丢弃，不进序列。
                        continue
                    code_bars = bars.setdefault(str(thscode), {})
                    key = str(trade_date)
                    existing = code_bars.get(key)
                    if existing is not None and existing["_ingested_at"] > str(
                        ingested_at
                    ):
                        continue
                    code_bars[key] = {
                        "trade_date": key,
                        "open": float(open_price),
                        "high": float(high),
                        "low": float(low),
                        "close": float(close),
                        "_source": str(source),
                        "_adjust": adjust if adjust is None else str(adjust),
                        "_ingested_at": str(ingested_at),
                    }
    except Exception as exc:  # 只读降级：库不可用不中断扫描
        print(f"[warn] realized bars 加载失败，本批降级为无 bars：{exc}")
        return {}, []

    realized: dict[str, list[dict[str, Any]]] = {}
    for code, by_date in bars.items():
        adjusts = {bar["_adjust"] for bar in by_date.values()}
        if len(adjusts) > 1:
            # 混口径：整体不用该 code（fail-closed）。
            print(f"[warn] {code} adjust 口径混杂 {sorted(adjusts)}，本批不用其 bars")
            continue
        ordered = [by_date[key] for key in sorted(by_date)]
        for bar in ordered:
            bar.pop("_ingested_at")
        realized[code] = ordered
        calendar.update(by_date)

    # 交易日历 = 已加载 bars 覆盖的 DISTINCT trade_date；报告日期本身也是
    # 交易日（有信号就开着盘），并入保证 signal_date 可 index。
    calendar.update(signal_dates)
    return realized, sorted(calendar)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="只打印，不落盘")
    args = parser.parse_args()

    reports = _load_latest_close_reports()
    if not reports:
        print("没有可扫描的 close 报告工件")
        return 1

    anomaly_result = detect_anomalies(reports)
    # 统计层：realized bars 与交易日历由本地库只读接入；缺库/缺表时如实
    # 全量降级——bars 为空即 pending，不伪造。
    report_dates = _signal_dates(reports)
    if not report_dates:
        print("close 报告缺少交易日身份，拒绝扫描（fail-closed）")
        return 1
    db_path = Path(load_config(ROOT).storage.database)
    if not db_path.is_absolute():
        db_path = (ROOT / db_path).resolve()
    realized_bars, store_calendar = _load_realized_inputs(reports, db_path)
    # 交易日历：库内日历（覆盖报告范围的全部交易日）优先；报告日期只是
    # "有报告的交易日"，拿它当 1/3/5 日窗口步进会按报告密度漂移。
    trading_dates = store_calendar or report_dates
    if realized_bars:
        print(f"realized bars：{len(realized_bars)} 个标的（库 {db_path.name}）")
    else:
        print("[warn] 无 realized bars，MFE/MAE 与缺口统计全量 pending（如实降级）")
    stats_result = build_review_statistics(
        reports,
        realized_bars=realized_bars,
        trading_dates=trading_dates,
    )

    now = datetime.now(timezone.utc)
    scan_date = anomaly_result["scan_date"]
    artifact = {
        "schema_version": 1,
        "report_type": "p2_7_scan",
        "research_only": True,
        "offline": True,
        "scan_generated_at": now.isoformat(),
        "scan_date": scan_date,
        "reports_scanned": anomaly_result["reports_scanned"],
        "anomaly": anomaly_result,
        "statistics": stats_result,
        # MFE/MAE 与次日缺口的输入 provenance：加载了几个标的、库是谁；
        # 降级时 codes=0，"全量 pending" 与"有 bars 但样本不足"可区分。
        "realized_bars_provenance": {
            "status": "loaded" if realized_bars else "degraded",
            "codes": len(realized_bars),
            "database": db_path.name,
        },
    }

    summary = anomaly_result["summary"]
    active = {rule: count for rule, count in summary.items() if count}
    print(f"扫描 {anomaly_result['reports_scanned']} 个交易日（截至 {scan_date}）")
    if active:
        print("异常事件：")
        for row in anomaly_result["anomalies"]:
            detail = json.dumps(row.get("detail", {}), ensure_ascii=False)
            print(
                f"  - {row['rule_id']} {row['code']} {row['trade_date']} {detail[:120]}"
            )
    else:
        print("无异常事件")

    if args.dry_run:
        print("dry-run：不落盘")
        return 0

    out_dir = SCAN_DIR / scan_date
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"p2-7-scan-{now.strftime('%Y%m%dT%H%M%S')}Z.json"
    out_path.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"工件已写入 {out_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
