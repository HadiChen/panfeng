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
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# 直接以 `python tools/scan_p2_7.py` 运行时，把项目根放回 sys.path
# （panfeng.reports.snapshot 依赖 `tools.a_share_intraday_probe` 可导入）。
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from panfeng.reports.anomaly import detect_anomalies  # noqa: E402
from panfeng.reports.review_stats import build_review_statistics  # noqa: E402

REPORTS_DIR = ROOT / "data" / "reports" / "v2"
SCAN_DIR = REPORTS_DIR / "p2-7-scans"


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
        trade_date = _report_trade_date(report)
        if trade_date is None:
            print(f"[warn] 跳过无交易日身份的工件 {path}")
            continue
        run_dir = path.parent.name
        if trade_date not in by_date or run_dir > by_date[trade_date][0]:
            by_date[trade_date] = (run_dir, report)
    return [by_date[key][1] for key in sorted(by_date)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="只打印，不落盘")
    args = parser.parse_args()

    reports = _load_latest_close_reports()
    if not reports:
        print("没有可扫描的 close 报告工件")
        return 1

    anomaly_result = detect_anomalies(reports)
    # 统计层：daily bars 由存储侧接入后补齐；当前无 bars 输入时如实全量降级。
    trading_dates: list[str] = []
    for report in reports:
        signal_date = _report_trade_date(report)
        if signal_date is None:
            # _load_latest_close_reports 已保证非空；此处为双保险，缺身份拒绝扫描。
            print("close 报告缺少交易日身份，拒绝扫描（fail-closed）")
            return 1
        trading_dates.append(signal_date)
    stats_result = build_review_statistics(
        reports,
        realized_bars={},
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
