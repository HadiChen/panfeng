"""v2 close 报告的 signal_review 回看编排（P2-7 生产链接线）。

背景：``build_signal_review``（panfeng.reports.review）与 v1 编排
（tools.review_signals）均已验收，但只认 v1 报告布局；v2 链路每天产出
close 报告却从未被复盘。本工具把 v2 close 报告适配成 v1 review 引擎的
输入形状，复用全部已验收下游（交易日历、bars 装载语义、review_id 幂等、
工件落盘、DuckDB 索引），只做三处显式适配、不修改任何历史工件：

1. ``trade_date`` ← ``source_dates.signal``（v2 报告级日期身份）。
2. ``fixed_watchlist`` ← ``configs/watchlist.yaml``（只读，flatten 后的
   asset_type 是全项目唯一真源，见 panfeng.symbols.classify_watchlist_group）。
3. bars 查询参数 ``source='hithink'`` / ``adjust='forward'``——v2 链路
   daily_bars 落库的实际值（2026-10-14 对 DuckDB 全量核实）；v2 candidate
   不带 source_status，因此不套用 v1 的 observations 推断。

扫描语义（幂等，追加式）：
- 信号日 + horizon 个交易日尚未走完（window 未到期）→ 跳过不写。
- run_dir/reviews/ 已有同 (report, review_date, horizon) 的 review → 跳过。
- 到期未评 → 生成 review 工件（run_dir/reviews/）+ DuckDB 索引行。

用法：
    python tools/review_signals_v2.py [--root ROOT]
        [--report-json PATH] [--review-date ISO] [--evaluation-horizon-trading-days N]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

# 直接执行（python tools/xxx.py）时项目根不在 sys.path，先引导再 import 包。
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from panfeng.config import load_config, load_watchlist  # noqa: E402
from panfeng.reports.artifacts import (  # noqa: E402
    make_review_id,
    project_relative_path,
    validate_review_id,
    write_review_bundle,
)
from panfeng.reports.render import render_review_markdown  # noqa: E402
from panfeng.reports.review import (  # noqa: E402
    build_fixed_watchlist_asset_type_index,
    build_signal_review,
    resolve_fixed_watchlist_asset_type,
)
from panfeng.symbols import flatten_watchlist  # noqa: E402
from panfeng.storage.duckdb_store import DuckDBStore  # noqa: E402
from panfeng.storage.write_coordinator import open_snapshot_store, writer_lease  # noqa: E402
from panfeng.reports.review_support import (  # noqa: E402
    _coerce_sql_date,
    _coerce_sql_datetime,
    _finite_positive_float,
    _load_trading_dates,
    _string,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run signal reviews for due v2 close reports"
    )
    parser.add_argument("--root", default=None, help="project root")
    parser.add_argument("--db", default=None, help="DuckDB path")
    parser.add_argument(
        "--report-json",
        default=None,
        help="review a single v2 close report.json instead of scanning",
    )
    parser.add_argument("--review-date", default=None, help="ISO review date")
    parser.add_argument(
        "--evaluation-horizon-trading-days",
        type=int,
        default=1,
        help="positive trading-day horizon (default: 1)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, *, now: datetime | None = None) -> int:
    args = parse_args(argv)
    project_root = Path(args.root).resolve() if args.root else Path.cwd().resolve()
    config = load_config(project_root)
    db_path = Path(args.db).expanduser() if args.db else config.storage.database
    horizon = args.evaluation_horizon_trading_days
    if not isinstance(horizon, int) or horizon <= 0:
        raise ValueError("evaluation horizon must be a positive integer")
    review_date = (
        date.fromisoformat(args.review_date)
        if args.review_date
        else (now or datetime.now().astimezone()).date()
    )
    generated_at = now or datetime.now().astimezone()
    reports_root = project_root / "data" / "reports" / "v2"

    if args.report_json:
        report_paths = [Path(args.report_json).expanduser().resolve()]
    else:
        report_paths = sorted(reports_root.glob("*-close-*/report.json"))
        report_paths = [p.resolve() for p in report_paths if p.is_file()]

    results: list[dict[str, Any]] = []
    for report_path in report_paths:
        try:
            results.append(
                _review_one(
                    report_path,
                    project_root=project_root,
                    db_path=db_path,
                    review_date=review_date,
                    horizon=horizon,
                    generated_at=generated_at,
                )
            )
        except Exception as exc:  # noqa: BLE001 - 批处理容错：单报告失败不中断整批
            results.append(
                {
                    "report_id": report_path.parent.name,
                    "status": "error",
                    "error": str(exc),
                }
            )
    print(
        json.dumps(
            {"review_date": review_date.isoformat(), "results": results},
            ensure_ascii=False,
        )
    )
    return 0


def adapt_v2_report(report: dict[str, Any], *, project_root: Path) -> dict[str, Any]:
    """把 v2 close 报告适配成 v1 review 引擎的输入形状（纯内存，不改原工件）。"""
    if not isinstance(report, dict):
        raise ValueError("v2 report root must be an object")
    if report.get("schema_version") != 2:
        raise ValueError("v2 report schema_version must be 2")
    if report.get("research_only") is not True:
        raise ValueError("v2 report must be research_only")
    report_id = report.get("report_id")
    if not isinstance(report_id, str) or not report_id.strip():
        raise ValueError("v2 report report_id must be a non-empty string")
    source_dates = report.get("source_dates")
    signal_date = source_dates.get("signal") if isinstance(source_dates, dict) else None
    if not isinstance(signal_date, str) or not signal_date.strip():
        raise ValueError("v2 report must carry source_dates.signal")
    date.fromisoformat(signal_date)

    # v2 报告没有 opportunity_pool 顶层键，候选在 strategy_candidates。
    candidates = report.get("strategy_candidates", [])
    if not isinstance(candidates, list):
        raise ValueError("v2 report strategy_candidates must be a list")

    # watchlist 只读构建 fixed_watchlist：asset_type 全项目唯一真源。
    symbols = flatten_watchlist(load_watchlist(root=project_root))
    fixed_watchlist = [
        {"code": symbol.thscode, "asset_type": symbol.asset_type}
        for symbol in symbols
        if symbol.asset_type in {"stock", "etf"}
    ]
    known_codes = {row["code"] for row in fixed_watchlist}
    for index, item in enumerate(candidates):
        if not isinstance(item, dict):
            raise ValueError(f"v2 candidate[{index}] must be an object")
        code = item.get("code")
        if not isinstance(code, str) or not code.strip():
            raise ValueError(f"v2 candidate[{index}] code must be a non-empty string")
        if code not in known_codes:
            raise ValueError(
                f"v2 candidate code must exist in configs/watchlist.yaml: {code}"
            )

    return {
        **report,
        "trade_date": signal_date,
        "fixed_watchlist": fixed_watchlist,
        # v1 review 引擎从 opportunity_pool.candidates 读候选：映射为同一列表。
        "opportunity_pool": {"candidates": candidates},
        # v2 报告无动作时 final_actions 为 null：归一为空序列（语义等价）。
        "final_actions": report.get("final_actions")
        if isinstance(report.get("final_actions"), list)
        else [],
    }


def _review_one(
    report_path: Path,
    *,
    project_root: Path,
    db_path: Path,
    review_date: date,
    horizon: int,
    generated_at: datetime,
) -> dict[str, Any]:
    report_path = report_path.resolve()
    try:
        report_path.relative_to(project_root.resolve())
    except ValueError as exc:
        raise ValueError(
            f"report must live inside the project tree: {report_path}"
        ) from exc
    run_dir = report_path.parent
    report = _load_v2_report(report_path)
    report_id = str(report["report_id"])

    signal_trade_date = date.fromisoformat(report["source_dates"]["signal"])
    with open_snapshot_store(db_path, owner="review_signals_v2:migrate") as store:
        trading_dates = _load_trading_dates(
            store, start=signal_trade_date, end=review_date
        )
    if signal_trade_date not in trading_dates:
        raise ValueError(
            f"trading calendar does not contain the signal date: {signal_trade_date}"
        )
    # 到期判定必须用真实日历推进：信号日后 horizon 个交易日已走完才评。
    # v1 的 _window_end 在日历不足时回退 review_date（面向人工单次运行），
    # 自动化场景照搬会产生大量永不更新的 pending 工件，因此这里独立计算。
    future_dates = [d for d in trading_dates if d > signal_trade_date]
    if len(future_dates) < horizon:
        return {
            "report_id": report_id,
            "status": "window_not_due",
            "signal_trade_date": signal_trade_date.isoformat(),
            "trading_days_observed": len(future_dates),
        }
    window_end = future_dates[horizon - 1]
    if review_date < window_end:
        return {
            "report_id": report_id,
            "status": "window_not_due",
            "signal_trade_date": signal_trade_date.isoformat(),
            "window_end": window_end.isoformat(),
        }

    existing = _find_existing_review_id(
        run_dir, report_id=report_id, review_date=review_date, horizon=horizon
    )
    if existing is not None:
        return {
            "report_id": report_id,
            "status": "already_reviewed",
            "review_id": existing,
        }

    adapted = adapt_v2_report(report, project_root=project_root)
    review_id = make_review_id(report_id, review_date, horizon, generated_at)
    with open_snapshot_store(db_path, owner="review_signals_v2") as store:
        realized_bars = _load_realized_bars_v2(
            store,
            adapted,
            signal_trade_date=signal_trade_date,
            window_end=window_end,
        )
    review = build_signal_review(
        adapted,
        review_id=review_id,
        review_date=review_date,
        generated_at=generated_at,
        evaluation_horizon_trading_days=horizon,
        trading_dates=trading_dates,
        realized_bars=realized_bars,
    )
    markdown = render_review_markdown(review)
    bundle = write_review_bundle(run_dir, review, markdown)
    index_row = {
        "review_id": review["review_id"],
        "report_id": review["report_id"],
        "review_date": review_date,
        "evaluation_horizon_trading_days": horizon,
        "confirmed_count": review["summary"]["confirmed_count"],
        "missed_count": review["summary"]["missed_count"],
        "false_positive_count": review["summary"]["false_positive_count"],
        "pending_count": review["summary"]["pending_count"],
        "ambiguous_count": review["summary"]["ambiguous_count"],
        "blocked_count": review["summary"]["blocked_count"],
        "json_path": project_relative_path(
            bundle["json_path"], project_root=project_root
        ),
        "markdown_path": project_relative_path(
            bundle["markdown_path"], project_root=project_root
        ),
    }
    with writer_lease(db_path, owner="review_signals_v2"):
        index_store = DuckDBStore(db_path)
        try:
            index_store.index_daily_review(index_row)
        finally:
            close = getattr(index_store, "close", None)
            if callable(close):
                close()
    return {
        "report_id": report_id,
        "status": "reviewed",
        "review_id": review["review_id"],
        "summary": review["summary"],
        "bundle": {
            "json": project_relative_path(
                bundle["json_path"], project_root=project_root
            ),
            "markdown": project_relative_path(
                bundle["markdown_path"], project_root=project_root
            ),
        },
    }


def _load_v2_report(path: Path) -> dict[str, Any]:
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"v2 report must be valid UTF-8 JSON: {path}") from exc
    if not isinstance(content, dict):
        raise ValueError("v2 report root must be an object")
    return content


def _load_realized_bars_v2(
    store: Any,
    adapted_report: dict[str, Any],
    *,
    signal_trade_date: date,
    window_end: date,
) -> dict[str, list[dict[str, Any]]]:
    """装载信号日之后到窗口末的真实日线（形状与 v1 编排逐字段一致）。

    v2 链路 daily_bars 落库的 source='hithink'、adjust='forward'
    （2026-10-14 对 DuckDB 全量核实）；v2 candidate 不带 source_status，
    因此这里直接使用落库常量，不做 observations 推断。
    """
    source = "hithink"
    adjust = "forward"
    fixed_watchlist_asset_types = build_fixed_watchlist_asset_type_index(adapted_report)
    candidates = adapted_report["opportunity_pool"]["candidates"]
    realized: dict[str, list[dict[str, Any]]] = {}
    for item in candidates:
        code = item["code"]
        asset_type = resolve_fixed_watchlist_asset_type(
            code, fixed_watchlist_asset_types=fixed_watchlist_asset_types
        )
        table = "fund_daily_bars" if asset_type == "etf" else "daily_bars"
        rows = store.connection.execute(
            f"""
            SELECT trade_date, open, high, low, close, source, adjust, ingested_at
            FROM {table}
            WHERE thscode = ?
              AND trade_date > ?
              AND trade_date <= ?
              AND source = ?
              AND adjust IS NOT DISTINCT FROM ?
            ORDER BY trade_date ASC
            """,
            [code, signal_trade_date, window_end, source, adjust],
        ).fetchall()
        realized[code] = [
            {
                "trade_date": _coerce_sql_date(row[0], field="trade_date").isoformat(),
                "open": _finite_positive_float(row[1], field="open"),
                "high": _finite_positive_float(row[2], field="high"),
                "low": _finite_positive_float(row[3], field="low"),
                "close": _finite_positive_float(row[4], field="close"),
                "source": _string(row[5], field="source"),
                "adjust": _string(row[6], field="adjust")
                if row[6] is not None
                else None,
                "ingested_at": _coerce_sql_datetime(
                    row[7], field="ingested_at"
                ).isoformat(),
                "provenance": (
                    f"{table}:{_coerce_sql_date(row[0], field='trade_date').isoformat()}"
                ),
            }
            for row in rows
        ]
    return realized


def _find_existing_review_id(
    run_dir: Path,
    *,
    report_id: str,
    review_date: date,
    horizon: int,
) -> str | None:
    """与 v1 编排同语义的幂等检查：已有同键 review bundle 则复用其 id。"""
    review_dir = run_dir / "reviews"
    if not review_dir.exists():
        return None
    prefix = f"{report_id}-review-{review_date.isoformat()}-h{horizon}-"
    matches: list[str] = []
    for json_path in sorted(review_dir.glob(f"{prefix}*.json")):
        review_id = json_path.stem
        validate_review_id(
            review_id,
            report_id=report_id,
            review_date=review_date,
            evaluation_horizon_trading_days=horizon,
        )
        if (review_dir / f"{review_id}.md").exists():
            matches.append(review_id)
    if len(matches) > 1:
        raise ValueError(
            "multiple existing review bundles match the same report, date, and horizon"
        )
    return matches[0] if matches else None


if __name__ == "__main__":  # pragma: no cover
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001 - CLI 边界统一报错
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
