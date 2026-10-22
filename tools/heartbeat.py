#!/usr/bin/env python3
"""Run the project-owned research-only heartbeat pipeline."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
import sys
from typing import NoReturn
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.automation.heartbeat import (
    make_heartbeat_result,
    render_heartbeat_text,
    run_heartbeat,
    write_heartbeat_artifacts,
    write_heartbeat_json,
)
from panfeng.automation.signal_input import load_automation_config
from panfeng.config import load_config, load_watchlist
from panfeng.data.trading_calendar import (
    TradingCalendarUnavailable,
    is_trading_day,
    next_trading_day,
    previous_trading_day,
)
from panfeng.reports.artifacts import make_report_id


SHANGHAI = ZoneInfo("Asia/Shanghai")
RUN_ID_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2})-(preopen|intraday|close|offline|review)-(\d{8}T\d{12}Z)$"
)
# 只有这三个会话会读当天的实时行情。offline / review 回放冻结输入，不碰市场数据，
# 休市日也能合法运行（P0-1 的三入口一致性验收就是靠 offline 回放跑的）。
MARKET_SESSIONS = frozenset({"preopen", "intraday", "close"})


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise ValueError(message)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = _Parser(description=__doc__)
    parser.add_argument("--date", default=None)
    parser.add_argument(
        "--session",
        choices=("preopen", "intraday", "close", "offline", "review"),
        default=None,
    )
    parser.add_argument(
        "--refresh", choices=("none", "primary", "all"), default="primary"
    )
    parser.add_argument("--root", default=None)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--generated-at", default=None)
    parser.add_argument("--output-json", default=None)
    parser.add_argument(
        "--watchlist",
        default=None,
        help="watchlist YAML the run should trade (relative paths resolve "
        "against --root); defaults to configs/watchlist.yaml, the release "
        "baseline pool",
    )
    parser.add_argument("--format", choices=("json", "text"), default="text")
    parser.add_argument(
        "--allow-non-trading-day",
        action="store_true",
        help="explicitly run a market session on a non-trading day (debug only; "
        "the date has no live market data, so the decision will not be a real one)",
    )
    return parser.parse_args(argv)


def main(
    argv: list[str] | None = None, *, now: datetime | None = None, runner=None
) -> int:
    try:
        args = parse_args(argv)
        current = now or datetime.now(SHANGHAI)
        if current.tzinfo is None or current.utcoffset() is None:
            raise ValueError("now must be timezone-aware")
        local = current.astimezone(SHANGHAI)
        trade_date = _trade_date(args.date, local)
        session = args.session or _default_session(local)
        generated_at, run_id = _identity(
            args.run_id, args.generated_at, trade_date, session, current
        )
        # 休市日必须先拒，且要早于任何配置加载 / 子进程 / 落盘：跑下去只会在下游
        # 报出"point-in-time fact provenance is missing"这类看不懂根因的错误，还会
        # 留下一个假的 run_dir。（抓取侧已有同款闸门，但 --refresh none 根本不走抓取。）
        refusal = _trading_day_refusal(
            trade_date,
            session,
            allow_non_trading_day=args.allow_non_trading_day,
        )
        if refusal is not None:
            _emit_refusal(
                trade_date=trade_date,
                session=session,
                run_id=run_id,
                generated_at=generated_at,
                refusal=refusal,
                fmt=args.format,
            )
            return 1
        root = (
            Path(args.root).expanduser().resolve()
            if args.root
            else Path(__file__).resolve().parents[1]
        )
        app = load_config(root)
        watchlist_path = _resolve_watchlist_path(args.watchlist, root)
        automation_path = root / "configs" / "automation.yaml"
        watchlist = load_watchlist(path=watchlist_path, root=root)
        automation = load_automation_config(
            automation_path, watchlist=watchlist, project_root=root
        )
        run_dir = automation.output_directory / trade_date.isoformat() / run_id
        result = run_heartbeat(
            trade_date=trade_date.isoformat(),
            session=session,
            refresh=args.refresh,
            root=root,
            db=app.storage.database,
            watchlist=watchlist_path,
            automation_config=automation_path,
            run_dir=run_dir,
            generated_at=generated_at,
            max_probe_candidates=automation.max_probe_candidates,
            history_lookback_calendar_days=automation.history_lookback_calendar_days,
            adjust=app.akshare_adjust,
            runner=runner,
            portfolio_binding=automation.portfolio,
        )
        write_heartbeat_artifacts(run_dir, result, project_root=root)
        if args.output_json:
            destination = Path(args.output_json).expanduser().resolve()
            write_heartbeat_json(destination, result)
        if args.format == "json":
            print(
                json.dumps(
                    result, ensure_ascii=False, separators=(",", ":"), allow_nan=False
                )
            )
        else:
            print(render_heartbeat_text(result), end="")
        return 1 if result["status"] == "failed" else 0
    except Exception as exc:
        print(f"error: {_bounded_error(exc)}", file=sys.stderr)
        return 2


def _trading_day_refusal(
    trade_date: date, session: str, *, allow_non_trading_day: bool
) -> str | None:
    """休市日不该产出一份"今天"的决策 —— 返回错误信息，``None`` 表示放行。

    抓数侧（``tools/fetch_hithink.py``）已经能在休市日拒绝写库，但那挡不住 heartbeat：
    ``--refresh none`` 压根不抓数，会拿着一个没有当天行情的日期往下跑，最终在
    ``signal_input`` 层以"point-in-time fact provenance is missing"的形式失败 ——
    根因被埋在下游，还白留一个假的 run_dir。所以这里再问一次日历。

    offline / review 豁免：它们回放冻结输入，不读实时行情，不存在"把今天当交易日"的问题。
    """

    if session not in MARKET_SESSIONS:
        return None
    try:
        if is_trading_day(trade_date):
            return None
        before = previous_trading_day(trade_date)
        after = next_trading_day(trade_date)
    except TradingCalendarUnavailable as exc:
        # 日历拿不到 = 无从判断这天能不能跑。放行开关只豁免"确认是休市日"这一种知情
        # 情况，不豁免"不知道" —— 那正是抓数侧把 2026-09-12、2026-09-25 污染进库的口子。
        return f"trading calendar unavailable: {_bounded_error(exc)}"
    detail = (
        f"{trade_date.isoformat()} is not a trading day "
        f"(previous={before.isoformat() if before else 'none'}, "
        f"next={after.isoformat() if after else 'none'})"
    )
    if allow_non_trading_day:
        return None
    return f"{detail}; refusing to run the {session} heartbeat on it"


def _emit_refusal(
    *,
    trade_date: date,
    session: str,
    run_id: str,
    generated_at: datetime,
    refusal: str,
    fmt: str,
) -> None:
    """拒绝也要走同一套信封，否则 ``--format json`` 的消费者会拿到畸形输出。

    不写盘：被拒的那一次不算一次运行，没必要在数据目录里留下 run_dir。
    """

    result = make_heartbeat_result(
        trade_date=trade_date.isoformat(),
        session=session,
        run_id=run_id,
        generated_at=generated_at,
        status="failed",
        decision_status="unavailable",
        failed_layer="trading_calendar",
        errors=[refusal],
    )
    if fmt == "json":
        print(
            json.dumps(
                result, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            )
        )
    else:
        print(render_heartbeat_text(result), end="")


def _trade_date(raw: str | None, local: datetime) -> date:
    if raw is None:
        return local.date()
    try:
        value = date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError("date must be an ISO calendar date") from exc
    if value.isoformat() != raw:
        raise ValueError("date must be an ISO calendar date")
    return value


def _resolve_watchlist_path(raw: str | None, root: Path) -> Path:
    """Pick the pool this run trades.

    Paper trading has to be able to trade a pool the release baseline does not
    contain, so the hardcoded ``configs/watchlist.yaml`` gets an override.  The
    default is left byte-identical: release runs still read the baseline file
    and still make the universe manifest cite it.

    An explicit pool must live inside the project root.  The point-in-time
    universe manifest records a root-relative path, and a pool outside the root
    could only be written down as an absolute path -- which would bake this
    machine's layout into a frozen artifact.  Refuse rather than invent.
    """

    if raw is None:
        return root / "configs" / "watchlist.yaml"
    candidate = Path(raw).expanduser()
    resolved = (
        candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
    )
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("watchlist must live inside the project root") from exc
    return resolved


def _default_session(local: datetime) -> str:
    minutes = local.hour * 60 + local.minute
    if minutes < 9 * 60 + 30:
        return "preopen"
    if minutes < 15 * 60:
        return "intraday"
    return "close"


def _identity(
    raw_id: str | None,
    raw_time: str | None,
    trade_date: date,
    session: str,
    now: datetime,
) -> tuple[datetime, str]:
    explicit_time = _aware_timestamp(raw_time) if raw_time else None
    if raw_id is None:
        generated = explicit_time or now.astimezone(timezone.utc)
        return generated, make_report_id(trade_date, session, generated)
    match = RUN_ID_RE.fullmatch(raw_id)
    if (
        match is None
        or match.group(1) != trade_date.isoformat()
        or match.group(2) != session
    ):
        raise ValueError("run_id must match date and session")
    encoded = datetime.strptime(match.group(3), "%Y%m%dT%H%M%S%fZ").replace(
        tzinfo=timezone.utc
    )
    if explicit_time is not None and explicit_time.astimezone(timezone.utc) != encoded:
        raise ValueError("run_id and generated_at must encode the same UTC timestamp")
    return explicit_time or encoded, raw_id


def _aware_timestamp(raw: str) -> datetime:
    try:
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("generated_at must be a timezone-aware ISO timestamp") from exc
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("generated_at must be a timezone-aware ISO timestamp")
    return value


def _bounded_error(exc: Exception) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    text = re.sub(r"(?:[A-Za-z]:)?[/\\][^\s:]+", "<path>", text)
    return text[:240]


if __name__ == "__main__":
    raise SystemExit(main())
