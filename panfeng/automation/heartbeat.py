"""Stable, research-only heartbeat result and artifact helpers."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

from panfeng.portfolio.budget import (
    DEFAULT_MAX_POSITIONS,
    BudgetContext,
    BudgetPolicy,
)
from panfeng.reports.signal_candidate import SignalScanCandidate
from panfeng.contracts import Session
from panfeng.portfolio.ledger import PortfolioSnapshot
from panfeng.portfolio.position_state import StateTransition, record_state
from panfeng.stop.state_machine import SessionSnapshot, StopStateMachine
from panfeng.stop.actions import (
    HoldingContext,
    RoleHolding,
    compute_dynamic_reduce_quantity,
    decide_position_actions,
)
from panfeng.stop.persistence import (
    latest_policy_lines,
    latest_record,
    record_policy_adjustment,
    record_transition,
)
from panfeng.stop.policy import (
    StopPolicy,
    default_trailing_rule,
    derive_disaster_stop,
    evaluate_trailing_stop_raise,
)
from panfeng.stop.lines import RiskLineError, resolve_structural_stop
from panfeng.stop.windows import (
    MinuteBar,
    PathEvent,
    aggregate_completed_windows,
    evaluate_path,
    filter_session_bars,
    path_buffers,
)
from panfeng.portfolio.reduction import plan_reductions
from panfeng.portfolio.resolution import PortfolioBinding, resolve_portfolio
from panfeng.portfolio.tradability import (
    TradabilityEvidence,
    load_tradability,
)
from panfeng.reports.positions import build_holding_view, order_report
from panfeng.reports.artifacts import (
    _bundle_lock,
    atomic_write_immutable,
    project_relative_path,
)
from panfeng.reports.probe_artifact import load_probe_artifact
from panfeng.reports.decision_bundle import build_decision_bundle
from panfeng.automation.signal_input import load_automation_config
from panfeng.automation.v2_decision import _final_actions, run_v2_decision
from panfeng.config import load_watchlist
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.symbols import normalize_thscode


AUTOMATION_TYPE = "heartbeat_daily_report"
SCHEMA_VERSION = 1
STATUSES = frozenset({"completed", "degraded", "failed"})
DECISION_STATUSES = frozenset({"ready", "partial", "blocked", "unavailable"})
# P0-2: the full contracts.Session vocabulary (the transport-level
# "unavailable" decision status stays a deliberate extension of
# contracts.DecisionStatus and is not folded into it).
SESSIONS = frozenset(Session)
# P2-5 研究观察（情绪快照 + 板块 SectorView）按交易日冻结，落库后同版本不可重写
# （``duckdb_store.record_sector_view`` 是纯 INSERT，唯一键 ``view_id`` =
# ``sector_view:<板块>:<交易日>``，不含 session）。盘中轮启用后，preopen/intraday
# 会先占位，权威 close 轮便永远写不进去（2026-10-15 起实测
# ``research_observation_failed``）。因此研究观察只在 close 轮落库：盘中数据是
# 半成品，收盘才是权威口径。更远期方向是把 sector_views 版本化（``version``
# 列已预留），但那需要多日/多时点数据累计后才能定版本与回填口径，见 TODO；
# 在版本化落地前这里保持 fail-closed 的单一写入者，绝不静默放宽。
RESEARCH_OBSERVATION_SESSIONS = frozenset({"close"})
MAX_ERROR_ITEMS = 20
MAX_TEXT_CHARS = 240
# 上限口径：自动止损可同时给出最多 DEFAULT_MAX_POSITIONS 张退出意图，另有
# 新开/加仓意图；取持仓上限的两倍仍是有界的（6 笔退出 + 6 笔开/加），
# 且随持仓上限联动，不再硬编码。
MAX_ACTIONS = 2 * DEFAULT_MAX_POSITIONS
_ABSOLUTE_PATH_RE = re.compile(
    r"(?:^|[\s\"'])/(?:[^\s\"']+)|(?:^|[\s\"'])[A-Za-z]:[\\/]"
)


@dataclass(frozen=True)
class CommandResult:
    """Raw child-process result; stdout/stderr stay bytes until explicitly parsed."""

    returncode: int
    stdout: bytes = b""
    stderr: bytes = b""

    def __post_init__(self) -> None:
        if not isinstance(self.returncode, int):
            raise TypeError("returncode must be an integer")
        if not isinstance(self.stdout, bytes) or not isinstance(self.stderr, bytes):
            raise TypeError("stdout and stderr must be bytes")


def validate_heartbeat_result(value: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and defensively copy the stable envelope."""
    if not isinstance(value, Mapping):
        raise ValueError("heartbeat result must be an object")
    required = {
        "schema_version",
        "automation_type",
        "research_only",
        "trade_date",
        "session",
        "run_id",
        "generated_at",
        "status",
        "decision_status",
        "failed_layer",
        "steps",
        "artifacts",
        "data_integrity",
        "final_actions",
        "errors",
    }
    missing = sorted(required - set(value))
    if missing:
        raise ValueError(
            "heartbeat result missing required fields: " + ", ".join(missing)
        )
    result = json.loads(json.dumps(dict(value), ensure_ascii=False, allow_nan=False))
    if (
        result["schema_version"] != SCHEMA_VERSION
        or result["automation_type"] != AUTOMATION_TYPE
    ):
        raise ValueError("unsupported heartbeat result schema")
    if result["research_only"] is not True:
        raise ValueError("heartbeat result must be research_only")
    if result["status"] not in STATUSES:
        raise ValueError("invalid heartbeat status")
    if result["decision_status"] not in DECISION_STATUSES:
        raise ValueError("invalid heartbeat decision_status")
    if not isinstance(result["trade_date"], str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}", result["trade_date"]
    ):
        raise ValueError("invalid heartbeat trade_date")
    if (
        result["session"] not in SESSIONS
        or not isinstance(result["run_id"], str)
        or not result["run_id"]
    ):
        raise ValueError("invalid heartbeat identity")
    try:
        generated_at = datetime.fromisoformat(
            result["generated_at"].replace("Z", "+00:00")
        )
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("invalid heartbeat generated_at") from exc
    if generated_at.tzinfo is None or generated_at.utcoffset() is None:
        raise ValueError("invalid heartbeat generated_at")
    if not isinstance(result["failed_layer"], (str, type(None))):
        raise ValueError("invalid heartbeat failed_layer")
    if result["status"] == "failed" and result["final_actions"] != []:
        raise ValueError("failed heartbeat result cannot contain final_actions")
    if not isinstance(result["steps"], list) or not isinstance(result["errors"], list):
        raise ValueError("steps and errors must be arrays")
    if not isinstance(result["artifacts"], Mapping) or not isinstance(
        result["data_integrity"], Mapping
    ):
        raise ValueError("artifacts and data_integrity must be objects")
    if (
        not isinstance(result["final_actions"], list)
        or len(result["final_actions"]) > MAX_ACTIONS
    ):
        raise ValueError("heartbeat final_actions exceed bounded limit")
    if len(result["errors"]) > MAX_ERROR_ITEMS:
        raise ValueError("heartbeat errors exceed bounded limit")
    for item in result["errors"]:
        if (
            not isinstance(item, str)
            or len(item) > MAX_TEXT_CHARS
            or _ABSOLUTE_PATH_RE.search(item)
        ):
            raise ValueError("invalid heartbeat error")
    _reject_absolute_paths(result["artifacts"])
    return result


def make_heartbeat_result(
    *,
    trade_date: str,
    session: str,
    run_id: str,
    generated_at: datetime,
    status: str = "completed",
    decision_status: str = "ready",
    failed_layer: str | None = None,
    steps: Sequence[Mapping[str, Any]] = (),
    artifacts: Mapping[str, Any] | None = None,
    data_integrity: Mapping[str, Any] | None = None,
    final_actions: Sequence[Mapping[str, Any]] = (),
    errors: Sequence[Any] = (),
) -> dict[str, Any]:
    if generated_at.tzinfo is None or generated_at.utcoffset() is None:
        raise ValueError("generated_at must be timezone-aware")
    result = {
        "schema_version": SCHEMA_VERSION,
        "automation_type": AUTOMATION_TYPE,
        "research_only": True,
        "trade_date": trade_date,
        "session": session,
        "run_id": run_id,
        "generated_at": generated_at.isoformat(),
        "status": status,
        "decision_status": decision_status,
        "failed_layer": failed_layer,
        "steps": list(steps),
        "artifacts": dict(artifacts or {}),
        "data_integrity": dict(data_integrity or {}),
        "final_actions": [] if status == "failed" else list(final_actions),
        "errors": list(errors)[:MAX_ERROR_ITEMS],
    }
    return validate_heartbeat_result(result)


def render_heartbeat_text(value: Mapping[str, Any]) -> str:
    """Render only persisted JSON facts using the five fixed operator sections."""
    result = validate_heartbeat_result(value)
    lines = [
        "【运行状态】",
        f"status={result['status']} decision_status={result['decision_status']} trade_date={result['trade_date']} session={result['session']}",
        "【失败层】",
        f"{result['failed_layer'] or 'none'}",
        "【数据完整性】",
        _compact_json(result["data_integrity"]),
        "【最终动作】",
    ]
    actions = result["final_actions"]
    if actions:
        for action in actions[:3]:
            lines.append(_action_line(action))
    else:
        lines.append("无可执行动作（报告不存在或未提供）")
    lines.extend(["【工件】", _compact_json(result["artifacts"])])
    return "\n".join(lines) + "\n"


def write_heartbeat_artifacts(
    run_dir: str | Path,
    result: Mapping[str, Any],
    *,
    project_root: str | Path,
) -> dict[str, str]:
    """Write JSON and text projections immutably and return project-relative paths."""
    validated = validate_heartbeat_result(result)
    directory = Path(run_dir)
    json_path = directory / "heartbeat.json"
    text_path = directory / "heartbeat.txt"
    json_bytes = (
        json.dumps(
            validated, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False
        )
        + "\n"
    ).encode("utf-8")
    text_bytes = render_heartbeat_text(validated).encode("utf-8")
    with _bundle_lock(directory / ".heartbeat.lock"):
        _check_immutable(json_path, json_bytes)
        _check_immutable(text_path, text_bytes)
        _write_immutable(json_path, json_bytes)
        _write_immutable(text_path, text_bytes)
    return {
        "json": project_relative_path(json_path, project_root=project_root),
        "text": project_relative_path(text_path, project_root=project_root),
        "json_sha256": hashlib.sha256(json_bytes).hexdigest(),
        "text_sha256": hashlib.sha256(text_bytes).hexdigest(),
    }


def write_heartbeat_json(path: str | Path, result: Mapping[str, Any]) -> None:
    """Write an optional projection with the same per-target immutable lock."""
    destination = Path(path)
    validated = validate_heartbeat_result(result)
    content = (
        json.dumps(
            validated, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False
        )
        + "\n"
    ).encode("utf-8")
    with _bundle_lock(destination.parent / f".{destination.name}.lock"):
        _check_immutable(destination, content)
        _write_immutable(destination, content)


def summarize_command_output(
    result: CommandResult, *, allow: Sequence[str] = ()
) -> dict[str, Any]:
    """Decode bounded JSON output and retain only explicitly allowlisted keys."""
    summary: dict[str, Any] = {"returncode": result.returncode}
    try:
        decoded = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        decoded = None
    if isinstance(decoded, Mapping):
        for key in allow:
            if key in decoded:
                summary[key] = _bounded_value(decoded[key])
    if result.stderr:
        summary["stderr"] = _bounded_text(result.stderr)
    return summary


def _action_line(action: Any) -> str:
    if not isinstance(action, Mapping):
        return _bounded_text(str(action).encode("utf-8"))
    # Preserve the report wording and execution flag; do not reinterpret it.
    text = action.get("text", action.get("summary", action.get("action", "")))
    executable = action.get("executable")
    reason = action.get("reason_codes", action.get("reason"))
    reason_text = _bounded_text(str(reason).encode("utf-8"))
    return f"{_bounded_text(str(text).encode('utf-8'))} executable={executable!r} reason={reason_text}"


def _compact_json(value: Any) -> str:
    rendered = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return _bounded_text(rendered.encode("utf-8"))


def _bounded_text(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace").replace("\x00", "")
    text = re.sub(r"(?:[A-Za-z]:)?[/\\][^\s:]+", "<path>", text)
    return text[:MAX_TEXT_CHARS]


def _bounded_value(value: Any, *, depth: int = 0) -> Any:
    if depth >= 2:
        return "<bounded>"
    if isinstance(value, str):
        return _bounded_text(value.encode("utf-8"))
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, Mapping):
        return {
            str(key)[:64]: _bounded_value(item, depth=depth + 1)
            for key, item in list(value.items())[:20]
        }
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [_bounded_value(item, depth=depth + 1) for item in list(value)[:20]]
    return _bounded_text(repr(value).encode("utf-8"))


def _reject_absolute_paths(value: Any) -> None:
    if isinstance(value, str):
        if _ABSOLUTE_PATH_RE.search(value):
            raise ValueError("heartbeat artifact path must be project-relative")
    elif isinstance(value, Mapping):
        for nested in value.values():
            _reject_absolute_paths(nested)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for nested in value:
            _reject_absolute_paths(nested)


class SubprocessRunner:
    """Production runner with a fixed executable and byte-preserving output."""

    def run(self, argv: Sequence[str], *, cwd: Path) -> CommandResult:
        completed = subprocess.run(
            list(argv),
            cwd=str(cwd),
            shell=False,
            capture_output=True,
            text=False,
            check=False,
        )
        return CommandResult(completed.returncode, completed.stdout, completed.stderr)


_OUTPUT_ALLOWLISTS: dict[str, tuple[str, ...]] = {
    "data_refresh": (
        "coverage",
        "symbols",
        "rows",
        "rows_written",
        "skipped",
        "errors",
        "status",
    ),
    "signal_input": ("artifact_type", "trade_date", "row_count", "output_json"),
    "pre_scan": (
        "artifact_type",
        "trade_date",
        "candidate_count",
        "actionable_count",
        "blocked_count",
        "output_json",
    ),
    "probe": (
        "ok",
        "thscode",
        "trade_date",
        "validation",
        "signal_ready",
        "schema_version",
    ),
    "daily_report": (
        "report_id",
        "trade_date",
        "decision_status",
        "indexed",
        "signal_count",
        "bundle",
    ),
    "research_observation": (
        "artifact_type",
        "trade_date",
        "sentiment_status",
        "sector_views",
        "errors",
    ),
}


def _argv_artifact_paths(argv: Sequence[str], *, project_root: Path) -> list[str]:
    paths: list[str] = []
    options = {"--output-json", "--output-markdown", "--probe-json", "--signal-json"}
    for index, item in enumerate(argv[:-1]):
        if item not in options:
            continue
        try:
            relative = project_relative_path(
                Path(argv[index + 1]), project_root=project_root
            )
        except ValueError:
            continue
        if relative not in paths:
            paths.append(relative)
    return paths


def build_refresh_commands(
    *,
    trade_date: str,
    refresh: str,
    root: Path,
    watchlist: Path,
    history_lookback_calendar_days: int = 400,
    adjust: str = "qfq",
) -> list[list[str]]:
    """The data-refresh commands, in order; empty when ``refresh`` is "none".

    Split out of ``build_command_plan`` so the caller can run exactly these and
    then move on.  It used to slice the combined plan by a hard-coded position
    count, which meant every new refresh command silently had to update a
    number somewhere else in the file.
    """
    from datetime import date, timedelta

    if refresh not in {"primary", "all"}:
        return []
    target = date.fromisoformat(trade_date)
    start = (target - timedelta(days=history_lookback_calendar_days)).isoformat()
    py = sys.executable
    commands: list[list[str]] = [
        [
            py,
            "tools/fetch_hithink.py",
            "--date",
            trade_date,
            "--start-date",
            start,
            "--watchlist",
            str(watchlist),
            "--root",
            str(root),
        ]
    ]
    akshare = [
        py,
        "tools/fetch_akshare.py",
        "--start",
        start,
        "--end",
        trade_date,
        "--watchlist",
        str(watchlist),
        "--root",
        str(root),
        "--adjust",
        adjust,
    ]
    if refresh == "primary":
        akshare.extend(["--asset-type", "etf"])
    commands.append(akshare)
    # Suspensions belong to the refresh stage: a stale calendar would report a
    # suspended lot as sellable, and nothing downstream would catch it.
    commands.append(
        [
            py,
            "tools/fetch_suspension.py",
            "--date",
            trade_date,
            "--root",
            str(root),
        ]
    )
    return commands


def build_command_plan(
    *,
    trade_date: str,
    session: str,
    refresh: str,
    root: Path,
    db: Path,
    watchlist: Path,
    automation_config: Path,
    run_dir: Path,
    generated_at: datetime,
    history_lookback_calendar_days: int = 400,
    adjust: str = "qfq",
    probe_codes: Sequence[str] = (),
) -> list[list[str]]:
    from datetime import date

    target = date.fromisoformat(trade_date)
    py = sys.executable
    commands: list[list[str]] = build_refresh_commands(
        trade_date=trade_date,
        refresh=refresh,
        root=root,
        watchlist=watchlist,
        history_lookback_calendar_days=history_lookback_calendar_days,
        adjust=adjust,
    )
    pre = run_dir / "signal-input-pre.json"
    pre_scan = run_dir / "signal-scan-pre.json"
    commands.append(
        [
            py,
            "tools/build_signal_input.py",
            "--date",
            trade_date,
            "--session",
            session,
            "--root",
            str(root),
            "--db",
            str(db),
            "--watchlist",
            str(watchlist),
            "--automation-config",
            str(automation_config),
            "--output-json",
            str(pre),
            "--generated-at",
            generated_at.isoformat(),
        ]
    )
    commands.append(
        [
            py,
            "tools/signal_scan.py",
            "--input",
            str(pre),
            "--output-json",
            str(pre_scan),
            "--output-markdown",
            str(run_dir / "signal-scan-pre.md"),
        ]
    )
    for code in probe_codes:
        commands.append(
            [
                py,
                "tools/a_share_intraday_probe.py",
                code,
                "--date",
                target.strftime("%Y%m%d"),
                "--period",
                "1",
                "--source",
                "both",
                "--raw-dir",
                str(run_dir / "probes" / "raw" / code),
                "--minute-bars-out",
                str(run_dir / "probes" / "minute-bars" / f"{code}.json"),
            ]
        )
    final = run_dir / "signal-input-final.json"
    final_cmd = [
        py,
        "tools/build_signal_input.py",
        "--date",
        trade_date,
        "--session",
        session,
        "--root",
        str(root),
        "--db",
        str(db),
        "--watchlist",
        str(watchlist),
        "--automation-config",
        str(automation_config),
    ]
    for code in probe_codes:
        final_cmd.extend(["--probe-json", str(run_dir / "probes" / f"{code}.json")])
    final_cmd.extend(
        ["--output-json", str(final), "--generated-at", generated_at.isoformat()]
    )
    commands.append(final_cmd)
    # 盘前预扫只选 probe 名单，不产生交易动作；决策引擎直接读取
    # ``signal-input-final.json``。
    if session in RESEARCH_OBSERVATION_SESSIONS:
        # P2-5 定时研究观察：情绪快照 + 板块 SectorView 落库。只读事实、
        # 不产结论；offline/review 重放冻结工件，绝不拉实时数据，盘中轮
        # 不落库（同交易日工件不可重写，见 RESEARCH_OBSERVATION_SESSIONS）。
        commands.append(
            [
                py,
                "tools/build_research_observation.py",
                "--input",
                str(final),
                "--date",
                trade_date,
                "--root",
                str(root),
                "--db",
                str(db),
                "--watchlist",
                str(watchlist),
                "--automation-config",
                str(automation_config),
                "--output-json",
                str(run_dir / "research-observation.json"),
                "--generated-at",
                generated_at.isoformat(),
            ]
        )
    return commands


def select_probe_candidates(scan: Mapping[str, Any], *, cap: int) -> list[str]:
    selected: list[str] = []
    seen: set[str] = set()
    if cap <= 0:
        return selected
    candidates = scan.get("candidates", [])
    if not isinstance(candidates, list):
        return selected
    deferred: list[str] = []
    for candidate in candidates:
        if not isinstance(candidate, Mapping):
            continue
        view = SignalScanCandidate.from_mapping(candidate)
        code = _canonical_probe_code(view.code)
        if code is None or code in seen:
            continue
        # 原逐键语义：intraday gate 存在但 allowed is not True 才延后；
        # gate 缺失（未知）不延后。
        intraday_missing = (
            view.intraday_gate_present and view.intraday_allowed is not True
        )
        primary = (
            view.classification == "tomorrow_confirm"
            and "intraday_confirmation_missing" in view.reason_codes
        )
        if primary:
            selected.append(code)
            seen.add(code)
        elif intraday_missing:
            deferred.append(code)
        if len(selected) >= cap:
            return selected
    for code in deferred:
        if code in seen:
            continue
        selected.append(code)
        seen.add(code)
        if len(selected) >= cap:
            break
    return selected


def _canonical_probe_code(raw: Any) -> str | None:
    if (
        not isinstance(raw, str)
        or raw != raw.strip()
        or any(char in raw for char in ("/", "\\", ".."))
    ):
        return None
    try:
        return normalize_thscode(raw, "stock").thscode
    except (TypeError, ValueError, KeyError):
        return None


def _expand_sector_probe_codes(
    codes: Sequence[str],
    *,
    signal_input: Mapping[str, Any],
    watchlist_path: Path,
    automation_config_path: Path,
    root: Path,
    db: Path | None = None,
    as_of: date | None = None,
) -> list[str]:
    result = list(dict.fromkeys(codes))
    try:
        watchlist_value = load_watchlist(path=watchlist_path, root=root)
        config = load_automation_config(
            automation_config_path,
            watchlist=watchlist_value,
            project_root=root,
        )
    except (OSError, TypeError, ValueError, KeyError):
        return result
    rows = signal_input.get("rows")
    if not isinstance(rows, list):
        return result
    # 2026-11-28 修正：扩展**所有被评估过的板块**，而不是只扩展"有候选的板块"。
    #
    # 此前条件为 ``row.get("code") in result``，即只有进了 pre-scan 候选的标的
    # 才带动自己板块的 core probe 入列。但 ``sector_sync`` 是**每一行**都要评估
    # 的条件，不是只给候选用的；而 pre-scan 候选被 ``scan_records`` 硬性截到 5
    # 个，于是 8 个板块里永远有 3 个抓不到 probe，它们的 ``sector_sync`` 只能
    # 永远返回 ``unknown``（reason=sector_intraday_probe_missing）。
    #
    # 后果不是"少了个佐证"：``sector_sync`` 在 ``BREAKOUT_FOLLOW`` 里是 required，
    # unknown 直接让该形态不可能通过，而且报告上看不出这是取证链缺口还是判据
    # 不满足。取证成本是每板块 2-3 只、每日一次双源抓取，量级可接受。
    sectors = {
        row.get("sector_code")
        for row in rows
        if isinstance(row, Mapping) and isinstance(row.get("sector_code"), str)
    }
    for sector in sorted(value for value in sectors if isinstance(value, str)):
        proxy = config.sector_proxy_by_index.get(sector)
        if proxy is not None and proxy not in result:
            result.append(proxy)
        for core in config.core_symbols_by_sector.get(sector, ()):
            if core not in result:
                result.append(core)

    # 2026-12-03：配置里每板块只有 watchlist 自己那只票，消费端排除自身后
    # core_probes 恒空。取证侧必须补真实同板块代表股，否则上面扩的 probe
    # 全是白抓。派生失败只是少证据，不能把已有候选 probe 一起丢掉。
    if db is not None:
        try:
            from panfeng.automation.sector_core_probe import select_sector_core_probes
            from panfeng.storage.duckdb_store import DuckDBStore

            with DuckDBStore(db, read_only=True) as store:
                derived = select_sector_core_probes(
                    store,
                    sector_codes=sorted(
                        value for value in sectors if isinstance(value, str)
                    ),
                    excluded_codes={*result, *config.sector_by_symbol},
                    as_of=as_of or date.today(),
                )
        except Exception:
            derived = {}
        for sector in sorted(derived):
            for code in derived[sector]:
                if code not in result:
                    result.append(code)
    return result


def run_heartbeat(
    *,
    trade_date: str,
    session: str,
    refresh: str,
    root: Path,
    db: Path,
    watchlist: Path,
    automation_config: Path,
    run_dir: Path,
    generated_at: datetime,
    max_probe_candidates: int = 0,
    history_lookback_calendar_days: int = 400,
    adjust: str = "qfq",
    runner: Any | None = None,
    clock: Callable[[], datetime] | None = None,
    portfolio_binding: PortfolioBinding | None = None,
) -> dict[str, Any]:
    """Run the safe child-command flow, degrading to an offline report when possible."""
    persisted_path = run_dir / "heartbeat.json"
    if persisted_path.exists():
        try:
            persisted_value = json.loads(persisted_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("persisted heartbeat artifact is invalid") from exc
        persisted = validate_heartbeat_result(persisted_value)
        if (
            persisted["trade_date"] != trade_date
            or persisted["session"] != session
            or persisted["run_id"] != run_dir.name
            or persisted["generated_at"] != generated_at.isoformat()
        ):
            raise ValueError("persisted heartbeat identity conflict")
        _validate_persisted_v2_decision(persisted, root=root)
        return persisted
    active_runner = runner if runner is not None else SubprocessRunner()
    if refresh not in {"none", "primary", "all"}:
        raise ValueError("invalid refresh mode")
    if max_probe_candidates < 0:
        raise ValueError("max_probe_candidates must be non-negative")
    if history_lookback_calendar_days <= 0:
        raise ValueError("history_lookback_calendar_days must be positive")
    run_dir.mkdir(parents=True, exist_ok=True)
    offline_or_review = session in {"offline", "review"}
    steps: list[dict[str, Any]] = []
    errors: list[str] = []
    failed_layer: str | None = None
    probe_codes: list[str] = []
    persisted_probe_codes: list[str] = []

    def execute(argv: list[str], layer: str, *, fatal: bool = True) -> CommandResult:
        nonlocal failed_layer
        result = active_runner.run(argv, cwd=root)
        failed = result.returncode != 0
        step = {
            "layer": layer,
            "status": "succeeded" if not failed else "failed",
            "returncode": result.returncode,
            "reason_code": f"{layer}_failed" if failed else None,
            "started_at": generated_at.isoformat(),
            "finished_at": generated_at.isoformat(),
            "artifact_paths": _argv_artifact_paths(argv, project_root=root),
            "stdout_summary": summarize_command_output(
                result, allow=_OUTPUT_ALLOWLISTS.get(layer, ())
            ),
        }
        if failed:
            step["stderr"] = _bounded_text(result.stderr)
            errors.append(f"{layer}_failed")
            # 辅助层（如研究观察）失败只记账降级：决策链不被观察层污染，
            # 与 minute_bars_ingest 同一口径。
            if fatal:
                failed_layer = failed_layer or layer
        steps.append(step)
        return result

    # Refresh is optional; all later commands consume local artifacts.  Offline /
    # review runs replay a frozen signal input and must never fetch live data.
    refresh_plan = build_refresh_commands(
        trade_date=trade_date,
        refresh=refresh,
        root=root,
        watchlist=watchlist,
        history_lookback_calendar_days=history_lookback_calendar_days,
        adjust=adjust,
    )
    if offline_or_review:
        refresh_plan = []
    for argv in refresh_plan:
        execute(argv, "data_refresh")

    decision_generated_at = generated_at
    if refresh_plan:
        refreshed_at = clock() if clock is not None else datetime.now(timezone.utc)
        if refreshed_at.tzinfo is None or refreshed_at.utcoffset() is None:
            raise ValueError("clock must return a timezone-aware datetime")
        if refreshed_at > decision_generated_at:
            decision_generated_at = refreshed_at

    final_input_path = run_dir / "signal-input-final.json"
    if offline_or_review:
        # Replay the frozen signal input; never fetch live data or rebuild it.
        # The frozen artifact must already exist in the run directory.
        if not final_input_path.exists():
            raise ValueError(
                f"{session} run requires a frozen {final_input_path.name} in {run_dir}"
            )
    else:
        decision_plan = build_command_plan(
            trade_date=trade_date,
            session=session,
            refresh="none",
            root=root,
            db=db,
            watchlist=watchlist,
            automation_config=automation_config,
            run_dir=run_dir,
            generated_at=decision_generated_at,
            history_lookback_calendar_days=history_lookback_calendar_days,
            adjust=adjust,
            probe_codes=(),
        )
        pre_builder = decision_plan[0]
        pre_result = execute(pre_builder, "signal_input")
        pre_scan_result = (
            execute(decision_plan[1], "pre_scan")
            if pre_result.returncode == 0
            else CommandResult(1)
        )
        if pre_scan_result.returncode == 0:
            try:
                pre_scan_path = run_dir / "signal-scan-pre.json"
                pre_scan = json.loads(pre_scan_path.read_text(encoding="utf-8"))
                if isinstance(pre_scan, Mapping):
                    probe_codes = select_probe_candidates(
                        pre_scan, cap=max_probe_candidates
                    )
                    pre_input = json.loads(
                        (run_dir / "signal-input-pre.json").read_text(encoding="utf-8")
                    )
                    if isinstance(pre_input, Mapping):
                        probe_codes = _expand_sector_probe_codes(
                            probe_codes,
                            signal_input=pre_input,
                            watchlist_path=watchlist,
                            automation_config_path=automation_config,
                            root=root,
                            db=db,
                            as_of=date.fromisoformat(trade_date),
                        )
                else:
                    raise ValueError("pre-scan artifact must be an object")
            except Exception:
                failed_layer = failed_layer or "pre_scan"
                errors.append("signal_scan_failed")
                probe_codes = []
                pre_scan_result = CommandResult(1)
        for code in probe_codes:
            probe_dir = run_dir / "probes"
            probe_dir.mkdir(parents=True, exist_ok=True)
            probe_path = (probe_dir / f"{code}.json").resolve()
            try:
                probe_path.relative_to(probe_dir.resolve())
            except ValueError:
                errors.append("probe_path_invalid")
                failed_layer = failed_layer or "probe"
                continue
            result = execute(
                [
                    sys.executable,
                    "tools/a_share_intraday_probe.py",
                    code,
                    "--date",
                    datetime.fromisoformat(trade_date).strftime("%Y%m%d"),
                    "--period",
                    "1",
                    "--source",
                    "both",
                    "--raw-dir",
                    str(run_dir / "probes" / "raw" / code),
                    "--minute-bars-out",
                    str(run_dir / "probes" / "minute-bars" / f"{code}.json"),
                ],
                "probe",
            )
            if result.returncode != 0:
                continue
            try:
                json.loads(result.stdout.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                errors.append("probe_invalid_output")
                failed_layer = failed_layer or "probe"
                continue
            # This is the only time gate between a raw quote and a real decision:
            # ``tools/build_signal_input.py`` forwards ``--probe-json`` into the v2
            # fact input verbatim, so once a bad probe is persisted nothing else
            # re-checks it.  Validate before anyone can consume it.
            try:
                _write_probe_immutable(probe_path, result.stdout)
                _validate_probe_artifact(
                    probe_path, trade_date=date.fromisoformat(trade_date)
                )
            except ValueError:
                # Not applicable to this run (wrong date, out-of-session quote,
                # inconsistent validation block).  Never leave it on disk: a later
                # consumer would trust the file blindly.
                probe_path.unlink(missing_ok=True)
                errors.append("probe_artifact_rejected")
                failed_layer = failed_layer or "probe"
                continue
            persisted_probe_codes.append(code)

        # 分钟线落库（TODO 189 数据基建）：probe 子进程只写 sidecar，这里在
        # 子进程全部结束后、final builder 启动前统一入库（DuckDB 单写者约束
        # 归心跳）。辅助证据：失败只降级记账，不阻断决策链。
        try:
            _ingest_minute_bars(run_dir=run_dir, db=db)
        except Exception:  # noqa: BLE001 - auxiliary evidence must not kill the run
            errors.append("minute_bars_ingest_failed")

        can_finalize = pre_result.returncode == 0 and pre_scan_result.returncode == 0
        if can_finalize:
            final_plan = build_command_plan(
                trade_date=trade_date,
                session=session,
                refresh="none",
                root=root,
                db=db,
                watchlist=watchlist,
                automation_config=automation_config,
                run_dir=run_dir,
                generated_at=decision_generated_at,
                history_lookback_calendar_days=history_lookback_calendar_days,
                adjust=adjust,
                probe_codes=persisted_probe_codes,
            )
            # 按命令特征选择而不是位置索引：计划末尾的研究观察命令加入后，
            # ``[-1]`` 会顶掉 final builder，任何新增命令都不该改变既有语义。
            final_builder = next(
                command
                for command in final_plan
                if "signal-input-final.json" in " ".join(command)
            )
            research_command = next(
                (
                    command
                    for command in final_plan
                    if "build_research_observation.py" in " ".join(command)
                ),
                None,
            )
            execute(final_builder, "final_input")
            if research_command is not None and final_input_path.exists():
                # 辅助观察层：失败只记账降级，不阻断决策链。
                execute(research_command, "research_observation", fatal=False)
        # 盘前预扫只选 probe 名单，不产生交易动作；决策引擎直接读取
        # ``signal-input-final.json``，无需终扫步骤。

    # 决策引擎是唯一决策来源。盘前预扫只选 probe 候选，绝不喂给 final_actions。
    # 决策引擎不可用时整轮降级、不发布动作，不回退任何其他动作来源。
    portfolio_snapshot: PortfolioSnapshot | None = None
    budget_context: BudgetContext | None = None
    budget_policy: BudgetPolicy | None = None
    risk_budget: Decimal | None = None
    if portfolio_binding is not None:
        try:
            (
                portfolio_snapshot,
                budget_context,
                budget_policy,
                risk_budget,
            ) = resolve_run_portfolio(
                database=db,
                binding=portfolio_binding,
                trade_date=date.fromisoformat(trade_date),
                as_of=decision_generated_at,
            )
        except Exception as exc:
            # Bound but unreadable is a loud degradation, never a silent fallback
            # to an unbound run: every action stays blocked behind the portfolio.
            # A raw storage error must not kill the heartbeat either, so the whole
            # read is contained here and reported as a bounded reason.
            errors.append(f"portfolio_resolution_failed: {_portfolio_reason(exc)}")
            failed_layer = failed_layer or "portfolio"
            portfolio_snapshot = budget_context = budget_policy = risk_budget = None
    run_artifacts: dict[str, Any] = {
        "run_dir": project_relative_path(run_dir, project_root=root)
    }
    # v2.1 position-stop ruling (design §2.1 / §14): read-only state machine
    # that produces position_stop_state / position_action per symbol.  The
    # entire call is fail-closed — any exception degrades every symbol to
    # data_insufficient and the v2 action_state is NEVER affected.
    # 2026-12-24：在 v2 决策之前算，把 exit_available 裁决传入管线合成自动
    # 止损卖单（危险时退出不能等下一轮）；异常仍降级为无裁决，不阻断决策。
    stop_rulings: dict[str, dict[str, Any]] = {}
    if portfolio_binding is not None and portfolio_snapshot is not None:
        try:
            # Read signal-input rows for market facts the stop state machine
            # needs (ATR, MAs, close).  Same frozen artifact the v2 decision
            # consumes, so no new data is pulled in here.
            _stop_rows: dict[str, Mapping[str, Any]] = {}
            try:
                _si_payload = json.loads(final_input_path.read_text(encoding="utf-8"))
                if isinstance(_si_payload, Mapping):
                    for _row in _si_payload.get("rows") or ():
                        if isinstance(_row, Mapping):
                            _code = _row.get("code")
                            if isinstance(_code, str) and _code:
                                _stop_rows[_code] = _row
            except Exception:
                _stop_rows = {}
            _stop_profiles = (
                _load_position_profiles(db, account_id=portfolio_binding.account_id)
                if portfolio_binding is not None
                else None
            )
            stop_rulings = _compute_stop_rulings(
                portfolio_snapshot=portfolio_snapshot,
                database=db,
                account_id=portfolio_binding.account_id,
                trade_date=trade_date,
                signal_input_rows=_stop_rows,
                profiles=_stop_profiles,
                now=decision_generated_at,
                risk_budget=risk_budget,
                session=session,
            )
        except Exception as exc:
            # §14 fail-closed: a problem in the stop module must never break
            # the heartbeat, but must be visible in errors (bounded, path-free).
            errors.append(f"stop_rulings_failed: {_portfolio_reason(exc)}")
            stop_rulings = {}
    v2 = run_v2_decision(
        final_input_path=final_input_path,
        root=root,
        trade_date=trade_date,
        session=session,
        run_dir=run_dir,
        generated_at=decision_generated_at,
        portfolio_snapshot=portfolio_snapshot,
        budget_context=budget_context,
        budget_policy=budget_policy,
        risk_budget=risk_budget,
        sector_by_symbol=(
            portfolio_binding.sector_by_symbol
            if portfolio_binding is not None
            else None
        ),
        correlation_by_symbol=(
            portfolio_binding.correlation_by_symbol
            if portfolio_binding is not None
            else None
        ),
        tradability=_load_tradability(db, trade_date=trade_date),
        previous_position_states=(
            _load_position_states(db, account_id=portfolio_binding.account_id)
            if portfolio_binding is not None
            else None
        ),
        stop_rulings=stop_rulings if stop_rulings else None,
    )
    if v2.available and portfolio_binding is not None and v2.position_states:
        # Persist after the decision, never before: a state is what the run
        # concluded, and writing one for a run that then failed would leave the
        # next run reasoning from an outcome that never happened.
        _persist_position_states(
            db,
            account_id=portfolio_binding.account_id,
            states=v2.position_states,
        )
    if v2.available:
        report_actions = v2.report_actions
        decision_status = v2.decision_status
        data_integrity = v2.data_integrity
        run_artifacts["v2_decision"] = v2.v2_decision_path
        # 批次 43：观察区（TODO:426）与状态变化清单（TODO:448）工件——纯呈现，
        # 不进 final_actions，不影响任何动作判定。
        if v2.observation_zones_path:
            run_artifacts["observation_zones"] = v2.observation_zones_path
        if v2.position_state_changes_path:
            run_artifacts["position_state_changes"] = v2.position_state_changes_path
        v2_decision_available = True
    else:
        errors.append("v2_decision_failed")
        failed_layer = failed_layer or "v2_decision"
        if v2.v2_decision_conflict_path is not None:
            run_artifacts["v2_decision_conflict"] = v2.v2_decision_conflict_path
        report_actions = []
        decision_status = "blocked"
        data_integrity = v2.data_integrity
        v2_decision_available = False
    # TODO.md:83 — record the v2 decision layer as an explicit heartbeat step so
    # the artifact proves the decision layer ran and links the run/candidate/
    # action/report IDs for layer-by-layer traceability.  Observability only; the
    # decision product is unchanged.
    _decision_step: dict[str, Any] = {
        "layer": "v2_decision",
        "status": "succeeded" if v2.available else "failed",
        "started_at": decision_generated_at.isoformat(),
        "finished_at": decision_generated_at.isoformat(),
        "artifact_paths": (
            [project_relative_path(v2.v2_decision_path, project_root=root)]
            if v2.v2_decision_path
            else []
        )
        + (
            [
                path
                for path in (
                    v2.observation_zones_path,
                    v2.position_state_changes_path,
                )
                if path
            ]
        ),
    }
    if v2.v2_decision_path:
        try:
            _bundle_doc = json.loads(
                (Path(root) / v2.v2_decision_path).read_text(encoding="utf-8")
            )
            _pl = _bundle_doc.get("payload", _bundle_doc)
            _decision_step["report_id"] = _bundle_doc.get("report_id") or _pl.get(
                "run_id"
            )
            _decision_step["candidate_ids"] = [
                c.get("candidate_id")
                for c in _pl.get("strategy_candidates", [])
                if isinstance(c, Mapping)
            ]
            _decision_step["action_plan_ids"] = [
                a.get("action_plan_id")
                for a in _pl.get("position_actions", [])
                if isinstance(a, Mapping)
            ]
        except (OSError, ValueError):
            pass
    steps.append(_decision_step)
    # ML 观察层（研究探针 / 风控过滤器观察模式）：冻结模型给当日候选打分并写入
    # ml_shadow_ledger，同时回填历史 T+N 前向收益。只写观察账本，不进入决策链、
    # 不改变 final_actions；close 轮随决策一起执行，不新增定时任务。辅助层失败
    # 只记账降级（与 research_observation / minute_bars_ingest 同一口径）。
    ml_step: dict[str, Any] | None = None
    if (
        session in RESEARCH_OBSERVATION_SESSIONS
        and v2.available
        and v2.v2_decision_path
        and Path(db).exists()
    ):
        try:
            from panfeng.ml.observation import record_ml_observation

            ml_summary = record_ml_observation(
                db_path=Path(db),
                trade_date=trade_date,
                report_path=Path(root) / v2.v2_decision_path,
                generated_at=decision_generated_at,
            )
            ml_path = run_dir / "ml-observation.json"
            _write_immutable(
                ml_path,
                json.dumps(
                    ml_summary,
                    ensure_ascii=False,
                    sort_keys=True,
                    allow_nan=False,
                ).encode("utf-8"),
            )
            run_artifacts["ml_observation"] = project_relative_path(
                ml_path, project_root=root
            )
            ml_step = {
                "layer": "ml_observation",
                "status": "succeeded",
                "artifact_paths": [run_artifacts["ml_observation"]],
                "candidate_rows": ml_summary.get("candidate_rows"),
                "scored_rows": ml_summary.get("scored_rows"),
                "outcomes_updated": ml_summary.get("outcomes_updated"),
                "model_version": ml_summary.get("model_version"),
            }
        except Exception as exc:  # noqa: BLE001 - auxiliary layer must not block decisions
            errors.append("ml_observation_failed")
            ml_step = {
                "layer": "ml_observation",
                "status": "failed",
                "reason_code": "ml_observation_failed",
                "stderr": _bounded_text(str(exc).encode("utf-8")),
            }
    if ml_step is not None:
        steps.append(ml_step)
    # Holdings are described from the persisted account, not from the signal
    # scan: the point of the section is what is actually owned.  Written as its
    # own artifact so the rendering layer reads a frozen document rather than
    # recomputing a view from live inputs.
    holdings_report = _build_holdings_report(
        portfolio_snapshot=portfolio_snapshot,
        report_actions=report_actions,
        signal_input_path=final_input_path,
        profiles=(
            _load_position_profiles(db, account_id=portfolio_binding.account_id)
            if portfolio_binding is not None
            else None
        ),
        stop_rulings=stop_rulings if stop_rulings else None,
    )
    if holdings_report is not None:
        holdings_path = run_dir / "holdings.json"
        _write_immutable(
            holdings_path,
            json.dumps(
                holdings_report, ensure_ascii=False, sort_keys=True, allow_nan=False
            ).encode("utf-8"),
        )
        run_artifacts["holdings"] = project_relative_path(
            holdings_path, project_root=root
        )

    # The v2 decision is the only decision source, so its absence is fatal:
    # reporting "completed" without a v2 bundle would publish a run whose
    # actions never existed.
    status = (
        "failed"
        if not v2_decision_available
        else ("degraded" if failed_layer else "completed")
    )
    return make_heartbeat_result(
        trade_date=trade_date,
        session=session,
        run_id=run_dir.name,
        generated_at=generated_at,
        status=status,
        decision_status=decision_status if status != "failed" else "unavailable",
        failed_layer=failed_layer if status != "completed" else None,
        steps=steps,
        artifacts=run_artifacts,
        data_integrity=data_integrity,
        final_actions=report_actions if status != "failed" else [],
        errors=errors,
    )


def _ingest_minute_bars(*, run_dir: Path, db: Path) -> int:
    """probe sidecar 的归一化分钟行写入 ``minute_bars``（同键覆盖，内容幂等）。

    probe 子进程从不直接开 DuckDB（单写者约束归心跳）；本函数在全部 probe
    子进程结束后被调用。辅助证据管道：空 sidecar/无行直接返回 0。
    """

    sidecar_dir = run_dir / "probes" / "minute-bars"
    sidecars = sorted(sidecar_dir.glob("*.json")) if sidecar_dir.is_dir() else []
    if not sidecars:
        return 0
    import pandas as pd

    from panfeng.storage.duckdb_store import DuckDBStore

    rows: list[Mapping[str, object]] = []
    for path in sidecars:
        content = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(content, Mapping) and isinstance(content.get("rows"), list):
            rows.extend(row for row in content["rows"] if isinstance(row, Mapping))
    if not rows:
        return 0
    frame = pd.DataFrame(rows)
    # sidecar 里 timestamp 是 ISO 字符串（JSON 无 datetime），还原为 TIMESTAMP。
    frame["timestamp"] = pd.to_datetime(frame["timestamp"])
    # ingested_at 由写入方（心跳）盖章：sidecar 是纯证据，落库时刻不属于它。
    frame["ingested_at"] = datetime.now(timezone.utc)
    with DuckDBStore(db) as store:
        return store.write_dataframe(
            "minute_bars",
            frame,
            ["thscode", "timestamp", "source"],
        )


def _load_tradability(
    database: Path | str | None, *, trade_date: str
) -> Mapping[str, TradabilityEvidence] | None:
    """Whether each symbol can be traded on this date, from stored evidence.

    A halted name or one sealed at the limit cannot be filled, so no risk
    verdict downstream can rescue it.  A configured store that cannot be read
    raises: trading from a guess about halts is worse than refusing the run.
    A missing store is the absence of evidence and refuses nothing.
    """
    if database is None or not Path(database).exists():
        return None
    with DuckDBStore(database, read_only=True) as store:
        return load_tradability(store.connection, trade_date=trade_date)


def _write_immutable(path: Path, content: bytes) -> None:
    _check_immutable(path, content)
    if path.exists():
        return
    atomic_write_immutable(path, content)


_PORTFOLIO_PATH_TOKEN_RE = re.compile(r"\S*[/\\]\S*")


def _portfolio_reason(exc: Exception) -> str:
    """Bounded, path-free reason text: heartbeat errors may not carry paths."""

    text = _PORTFOLIO_PATH_TOKEN_RE.sub("<path>", str(exc).strip())
    return (text or exc.__class__.__name__)[:200]


def _has_portfolio_schema(connection: Any) -> bool:
    row = connection.execute(
        """SELECT COUNT(*) FROM information_schema.tables
           WHERE table_name IN ('holding_accounts', 'portfolio_transactions')"""
    ).fetchone()
    return bool(row and row[0] == 2)


def resolve_run_portfolio(
    *,
    database: str | Path,
    binding: PortfolioBinding,
    trade_date: date,
    as_of: datetime,
) -> tuple[PortfolioSnapshot, BudgetContext, BudgetPolicy, Decimal]:
    """Read the persisted real account and return the pipeline's portfolio inputs.

    The risk budget rides along because sizing a position needs it: without a
    risk unit there is nothing to divide by.
    """

    if not isinstance(binding, PortfolioBinding):
        raise ValueError("binding must be a PortfolioBinding")
    path = Path(database)
    if not path.is_file():
        raise ValueError(
            "portfolio database is missing; import an account snapshot before binding it"
        )
    with DuckDBStore(path, read_only=True) as store:
        if not _has_portfolio_schema(store.connection):
            raise ValueError(
                "portfolio schema is missing; run the account import entry point once"
            )
        resolution = resolve_portfolio(
            connection=store.connection,
            binding=binding,
            trade_date=trade_date,
            as_of=as_of,
        )
    return (
        resolution.snapshot,
        resolution.budget_context,
        resolution.budget_policy,
        resolution.risk_budget,
    )


def _compute_stop_rulings(
    *,
    portfolio_snapshot: PortfolioSnapshot | None,
    database: str | Path,
    account_id: str,
    trade_date: str,
    signal_input_rows: Mapping[str, Mapping[str, Any]],
    profiles: Mapping[str, Mapping[str, Any]] | None,
    now: datetime,
    risk_budget: Any = None,
    session: str = "intraday",
) -> dict[str, dict[str, Any]]:
    """Run the v2.1 position stop state machine for every held position.

    Read-only from the v2 action chain's perspective: this function emits
    ``position_stop_state`` and ``position_action`` per symbol and never
    touches ``action_state`` (design §2.1).  Fail-closed per §14: any
    exception, missing data, or unbuildable policy falls back to
    ``data_insufficient`` with adds and T forbidden, and the v2 decision
    chain is unaffected.

    Returns a dict keyed by symbol; each value carries the fields that
    :func:`build_holding_view` reads as ``stop_ruling``.
    """
    rulings: dict[str, dict[str, Any]] = {}
    if portfolio_snapshot is None:
        return rulings

    # Open the store only once; missing stop_state_history /
    # stop_policy_adjustments tables are expected on legacy databases and
    # degrade safely rather than blowing up.
    has_stop_table = False
    has_adjustments_table = False
    try:
        path = Path(database)
        if path.is_file():
            with DuckDBStore(path, read_only=True) as store:
                row = store.connection.execute(
                    """SELECT table_name FROM information_schema.tables
                       WHERE table_name IN ('stop_state_history', 'stop_policy_adjustments')"""
                ).fetchall()
                tables = {r[0] for r in row}
                has_stop_table = "stop_state_history" in tables
                has_adjustments_table = "stop_policy_adjustments" in tables
    except Exception:
        has_stop_table = False
        has_adjustments_table = False

    for position in portfolio_snapshot.positions:
        symbol = position.symbol
        try:
            ruling = _stop_ruling_for_symbol(
                position=position,
                database=database,
                account_id=account_id,
                trade_date=trade_date,
                signal_row=signal_input_rows.get(symbol),
                profile=(profiles or {}).get(symbol),
                now=now,
                has_stop_table=has_stop_table,
                has_adjustments_table=has_adjustments_table,
                risk_budget=risk_budget,
                session=session,
            )
            rulings[symbol] = ruling
        except Exception:
            # §14 fail-closed: never let a per-symbol problem kill the run.
            rulings[symbol] = {
                "position_stop_state": "data_insufficient",
                "position_action": "blocked_no_action",
                "stop_policy_id": None,
                "add_allowed": False,
                "t_allowed": False,
                "role": None,
                "strategy_id": None,
                "executable_quantity": 0,
                "requested_exit_quantity": 0,
                "blocked_quantity": 0,
                "blocked_reason": None,
                "ledger_conflict": False,
                "current_price": None,
                "warning_price": None,
                "trailing_reference": None,
                "trailing_adjustments": [],
                "stop_raised_from_initial": False,
            }
    return rulings


def _stop_ruling_for_symbol(
    *,
    position: Any,
    database: str | Path,
    account_id: str,
    trade_date: str,
    signal_row: Mapping[str, Any] | None,
    profile: Mapping[str, Any] | None,
    now: datetime,
    has_stop_table: bool,
    has_adjustments_table: bool = False,
    risk_budget: Any = None,
    session: str = "intraday",
) -> dict[str, Any]:
    """Compute the stop ruling for one held symbol.

    Raises on any failure so the caller can wrap it with fail-closed.
    """
    # --- Build a StopPolicy from the best available inputs --------------
    planned_invalidation = None
    if profile and profile.get("planned_invalidation"):
        from decimal import Decimal as _Dec

        try:
            planned_invalidation = _Dec(str(profile["planned_invalidation"]))
        except Exception:
            planned_invalidation = None

    roles_here = {lot.role for lot in position.lots}
    primary_role = (
        "core_position" if "core_position" in roles_here else "trading_position"
    )
    raw_horizon = getattr(position, "holding_horizon", None) or (
        getattr(position.lots[0], "holding_horizon", None) if position.lots else None
    )
    holding_horizon = str(raw_horizon) if raw_horizon else "swing_position"

    horizon_reference = None
    if signal_row is not None:
        from decimal import Decimal as _Dec

        ma20 = signal_row.get("ma20")
        ma60 = signal_row.get("ma60")
        # Horizon-matched MA: core → MA60, trading → MA20.  Ledger ``Position``
        # carries lots (no ``primary_role`` attribute); 持仓含核心仓时按核心仓
        # 口径取 MA60，否则按机动仓取 MA20。
        ref_val = ma60 if primary_role == "core_position" else ma20
        if ref_val is not None:
            try:
                horizon_reference = _Dec(str(ref_val))
            except Exception:
                horizon_reference = None

    try:
        structural_stop = resolve_structural_stop(
            planned_invalidation=planned_invalidation,
            setup_invalidation=None,
            horizon_reference=horizon_reference,
        )
    except RiskLineError:
        return {
            "position_stop_state": "data_insufficient",
            "position_action": "blocked_no_action",
            "stop_policy_id": None,
            "add_allowed": False,
            "t_allowed": False,
            "role": None,
            "strategy_id": None,
            "executable_quantity": 0,
            "requested_exit_quantity": 0,
            "blocked_quantity": 0,
            "blocked_reason": None,
            "ledger_conflict": False,
            "current_price": None,
            "warning_price": None,
            "trailing_reference": None,
            "trailing_adjustments": [],
            "stop_raised_from_initial": False,
        }

    from decimal import Decimal as _Dec

    initial_structural_stop = structural_stop
    trailing_ref, trailing_act = default_trailing_rule(
        holding_horizon, primary_role=primary_role
    )

    atr_value = signal_row.get("atr") if signal_row else None
    atr14 = _Dec("0")
    if atr_value is not None:
        try:
            atr14 = _Dec(str(atr_value))
        except Exception:
            atr14 = _Dec("0")
    if atr14 <= 0:
        # No ATR → fall back to 2% of structural_stop as a conservative
        # buffer; fail-closed would also be acceptable but we'd rather
        # have a working state machine with a known approximation than
        # skip every position.
        atr14 = structural_stop * _Dec("0.02")

    # Restore previously raised lines within the current open-lot lifecycle so
    # a structural stop raised on a prior heartbeat/day never drifts back down
    # (and a reopened position after full exit never inherits stale lines).
    earliest_open = (
        min(lot.executed_at for lot in position.lots) if position.lots else None
    )
    persisted_lines: dict[str, _Dec] = {}
    if has_adjustments_table and earliest_open is not None:
        try:
            path = Path(database)
            if path.is_file():
                with DuckDBStore(path, read_only=True) as store:
                    persisted_lines = latest_policy_lines(
                        store.connection,
                        account_id=account_id,
                        symbol=position.symbol,
                        position_role=primary_role,
                        since=earliest_open,
                    )
        except Exception:
            persisted_lines = {}

    persisted_structural = persisted_lines.get("structural_stop")
    if persisted_structural is not None and persisted_structural > structural_stop:
        structural_stop = persisted_structural

    try:
        disaster_stop = derive_disaster_stop(
            structural_stop=structural_stop,
            atr14=atr14,
            k=_Dec("1.5"),
            min_buffer=structural_stop * _Dec("0.01"),
            max_buffer=structural_stop * _Dec("0.05"),
        )
    except Exception:
        disaster_stop = structural_stop * _Dec("0.97")
    persisted_disaster = persisted_lines.get("disaster_stop")
    if (
        persisted_disaster is not None
        and persisted_disaster > disaster_stop
        and persisted_disaster < structural_stop
    ):
        disaster_stop = persisted_disaster

    warning_price = structural_stop + atr14 * _Dec("0.5")
    if warning_price <= structural_stop:
        warning_price = structural_stop * _Dec("1.01")
    persisted_warning = persisted_lines.get("warning_price")
    if persisted_warning is not None and persisted_warning > warning_price:
        warning_price = persisted_warning

    stop_policy_id = f"heartbeat:{trade_date}:{position.symbol}"
    policy = StopPolicy(
        stop_policy_id=stop_policy_id,
        created_at=now.isoformat(),
        setup_type="heartbeat_derived",
        holding_horizon=holding_horizon,
        warning_price=warning_price,
        structural_stop=structural_stop,
        disaster_stop=disaster_stop,
        breach_atr_factor=_Dec("0.3"),
        reclaim_atr_factor=_Dec("0.2"),
        confirmation_window_minutes=30,
        affected_roles=tuple(sorted(roles_here)) or ("trading_position",),
        thesis_invalidation=(
            profile.get("thesis_id") or "no_thesis_recorded"
            if profile
            else "no_thesis_recorded"
        ),
        trailing_reference=trailing_ref,
        trailing_activation=trailing_act,
    )

    # --- Build SessionSnapshot from minute bars (best-effort) -------
    current_price = None
    price_trusted = False
    opening_price = None
    opening_trusted = False
    new_low_15m = False
    new_low_30m = False
    above_session_vwap = False
    session_closed = session == "close"

    # Try minute bars; fall back to daily close from signal input.
    bars: list[MinuteBar] = []
    filtered: list[MinuteBar] = []
    try:
        path = Path(database)
        if path.is_file():
            with DuckDBStore(path, read_only=True) as store:
                source, frame = store.read_minute_bars(
                    thscode=position.symbol, trade_date=trade_date
                )
                if frame is not None and len(frame) > 0:
                    from decimal import Decimal as _DecLocal

                    for _, row in frame.iterrows():
                        ts = row["timestamp"]
                        if hasattr(ts, "to_pydatetime"):
                            ts = ts.to_pydatetime()
                        bars.append(
                            MinuteBar(
                                timestamp=ts,
                                open=_DecLocal(str(row["open"])),
                                high=_DecLocal(str(row["high"])),
                                low=_DecLocal(str(row["low"])),
                                close=_DecLocal(str(row["close"])),
                                volume=int(row["volume"])
                                if row["volume"] is not None
                                else 0,
                            )
                        )
    except Exception:
        bars = []

    if bars:
        filtered = filter_session_bars(bars)
        if filtered:
            current_price = filtered[-1].close
            price_trusted = True
            opening_price = filtered[0].open
            opening_trusted = True
            # 15m / 30m new lows: check the last 3 / 6 5-min windows
            windows = aggregate_completed_windows(filtered, window_minutes=5)
            completed = [w for w in windows if w.completed]
            if len(completed) >= 3:
                recent_lows = [w.low for w in completed[-3:]]
                new_low_15m = min(recent_lows) == completed[-1].low and all(
                    completed[-1].low < w.low
                    for w in completed[-4:-3]
                    if len(completed) >= 4
                )
            if len(completed) >= 6:
                recent_lows_30 = [w.low for w in completed[-6:]]
                new_low_30m = min(recent_lows_30) == completed[-1].low
            # Session VWAP
            total_pv = sum(
                (w.open + w.high + w.low + w.close) / 4 * w.volume for w in completed
            )
            total_v = sum(w.volume for w in completed)
            if total_v > 0 and current_price is not None:
                vwap = total_pv / total_v
                above_session_vwap = current_price > vwap
    elif signal_row is not None and signal_row.get("close") is not None:
        from decimal import Decimal as _DecLocal

        try:
            current_price = _DecLocal(str(signal_row["close"]))
            price_trusted = True
        except Exception:
            pass

    # --- Evaluate monotonic trailing stop raise on close -------------
    trailing_adjustments: tuple[Any, ...] = ()
    if (
        session_closed
        and signal_row is not None
        and price_trusted
        and current_price is not None
        and position.lots
    ):
        total_qty = sum(lot.quantity for lot in position.lots)
        average_cost = None
        if total_qty > 0:
            try:
                average_cost = (
                    sum(_Dec(str(lot.price)) * lot.quantity for lot in position.lots)
                    / total_qty
                )
            except Exception:
                average_cost = None
        ref_key = policy.trailing_reference
        trailing_raw = signal_row.get(ref_key) if ref_key else None
        trailing_price = None
        if trailing_raw is not None:
            try:
                trailing_price = _Dec(str(trailing_raw))
            except Exception:
                trailing_price = None
        if average_cost is not None and trailing_price is not None:
            policy, trailing_adjustments = evaluate_trailing_stop_raise(
                policy,
                current_price=current_price,
                average_cost=average_cost,
                trailing_price=trailing_price,
                atr14=atr14,
                adjusted_at=now.isoformat(),
                reason_detail=f"trade_date={trade_date}",
            )
            if trailing_adjustments:
                structural_stop = policy.structural_stop
                disaster_stop = policy.disaster_stop
                warning_price = policy.warning_price
                if has_adjustments_table:
                    try:
                        path = Path(database)
                        if path.is_file():
                            with DuckDBStore(path) as store:
                                for adj in trailing_adjustments:
                                    record_policy_adjustment(
                                        store.connection,
                                        account_id=account_id,
                                        symbol=position.symbol,
                                        position_role=primary_role,
                                        adjustment=adj,
                                        adjusted_at=now,
                                    )
                    except Exception:
                        pass

    trailing_adjustments_payload = [
        {
            "field": adj.field,
            "previous_value": str(adj.previous_value),
            "new_value": str(adj.new_value),
            "reason": adj.reason,
            "adjusted_at": adj.adjusted_at,
        }
        for adj in trailing_adjustments
    ]
    stop_raised_from_initial = policy.structural_stop > initial_structural_stop

    # --- Build one RoleHolding per role (with active lines) ----------
    role_lots: dict[str, list[Any]] = {}
    for lot in position.lots:
        role_lots.setdefault(lot.role, []).append(lot)

    role_holdings = []
    for role, lots in role_lots.items():
        # Ledger ``Lot`` 无 ``sellable`` 属性（原写法必抛 AttributeError 被外层
        # 吞成 data_insufficient，止损状态机恒不可用）；T+1 可卖看 is_sellable_at。
        sellable = sum(lot.quantity for lot in lots if lot.is_sellable_at(now))
        locked = sum(lot.quantity for lot in lots if not lot.is_sellable_at(now))
        role_holdings.append(
            RoleHolding(
                role=role,
                stop_policy_id=policy.stop_policy_id,
                holding_horizon=getattr(lots[0], "holding_horizon", "swing_position"),
                sellable_quantity=sellable,
                locked_quantity=locked,
                structural_stop=structural_stop,
                disaster_stop=disaster_stop,
            )
        )

    if not role_holdings:
        return {
            "position_stop_state": "data_insufficient",
            "position_action": "blocked_no_action",
            "stop_policy_id": policy.stop_policy_id,
            "add_allowed": False,
            "t_allowed": False,
            "role": None,
            "strategy_id": None,
            "executable_quantity": 0,
            "requested_exit_quantity": 0,
            "blocked_quantity": 0,
            "blocked_reason": None,
            "ledger_conflict": False,
            "current_price": (
                float(current_price) if current_price is not None else None
            ),
            "warning_price": float(policy.warning_price),
            "trailing_reference": policy.trailing_reference,
            "trailing_adjustments": trailing_adjustments_payload,
            "stop_raised_from_initial": stop_raised_from_initial,
        }

    holding = HoldingContext(symbol=position.symbol, roles=tuple(role_holdings))

    # --- Resume from history (or start fresh) -----------------------
    resume_role = role_holdings[0].role
    previous_state = "normal"
    if has_stop_table:
        try:
            path = Path(database)
            with DuckDBStore(path, read_only=True) as store:
                prev = latest_record(
                    store.connection,
                    account_id=account_id,
                    symbol=position.symbol,
                    position_role=resume_role,
                    stop_policy_id=policy.stop_policy_id,
                )
                if prev is not None and isinstance(prev.get("state"), str):
                    previous_state = prev["state"]
        except Exception:
            previous_state = "normal"

    snapshot = SessionSnapshot(
        current_price=current_price,
        price_trusted=price_trusted,
        opening_price=opening_price,
        opening_price_trusted=opening_trusted,
        new_low_15m=new_low_15m,
        new_low_30m=new_low_30m,
        above_session_vwap=above_session_vwap,
        session_closed=session_closed,
    )

    # --- Run the state machine --------------------------------------
    machine = StopStateMachine(
        structural_stop=structural_stop,
        disaster_stop=disaster_stop,
        confirmation_window_minutes=policy.confirmation_window_minutes,
        window_minutes=5,
        holding_horizon=policy.holding_horizon,
        horizon_structure_intact=True,
    )
    # Restore previous state (best-effort resume).
    if previous_state != "normal" and previous_state in {
        "warning",
        "suspected_breakdown",
        "false_break_reclaimed",
        "confirmed_breakdown",
        "disaster_stop",
        "data_insufficient",
    }:
        # Mark as the previous state; without full event history we
        # conservatively stay at that state for this heartbeat rather
        # than guessing transitions.  The first-trade-of-day will be
        # normal on a new policy id, which is fine — the policy id
        # carries the structural-stop identity.
        machine.state = previous_state

    # Run path evaluation on completed windows if we have bars.
    if bars and filtered:
        try:
            windows = aggregate_completed_windows(filtered, window_minutes=5)
            breach_buf, reclaim_buf = path_buffers(
                tick=_Dec("0.01"),
                atr14=atr14,
                breach_atr_factor=policy.breach_atr_factor,
                reclaim_atr_factor=policy.reclaim_atr_factor,
            )
            session_vwap: _Dec | None = None
            completed = [w for w in windows if w.completed]
            total_pv = sum(
                (w.open + w.high + w.low + w.close) / 4 * w.volume for w in completed
            )
            total_v = sum(w.volume for w in completed)
            if total_v > 0:
                session_vwap = _Dec(str(total_pv / total_v))
            events = evaluate_path(
                windows,
                structural_stop=structural_stop,
                breach_buffer=breach_buf,
                reclaim_buffer=reclaim_buf,
                session_vwap=session_vwap,
            )
            machine.advance(events=list(events), now=now, snapshot=snapshot)
        except Exception:
            # Path evaluation failure → keep the resumed/fresh state.
            pass
    elif session_closed and price_trusted and current_price is not None:
        try:
            breach_buf, _ = path_buffers(
                tick=_Dec("0.01"),
                atr14=atr14,
                breach_atr_factor=policy.breach_atr_factor,
                reclaim_atr_factor=policy.reclaim_atr_factor,
            )
            if current_price < structural_stop - breach_buf:
                machine.advance(
                    events=[
                        PathEvent(
                            kind="break_structural",
                            window_index=0,
                            window_end=now,
                            close=current_price,
                        )
                    ],
                    now=now,
                    snapshot=snapshot,
                )
            elif current_price <= structural_stop:
                machine.advance(
                    events=[
                        PathEvent(
                            kind="touch_structural",
                            window_index=0,
                            window_end=now,
                            close=current_price,
                        )
                    ],
                    now=now,
                    snapshot=snapshot,
                )
        except Exception:
            pass

    # Also feed the end-of-session snapshot for disaster and confirmation checks.
    machine.advance(events=[], now=now, snapshot=snapshot)

    state = machine.state

    # --- Decide actions per role ------------------------------------
    account_risk_budget = None
    if risk_budget is not None:
        try:
            candidate_budget = _Dec(str(risk_budget))
            if candidate_budget > 0:
                account_risk_budget = candidate_budget
        except Exception:
            account_risk_budget = None
    rulings_list = decide_position_actions(
        state=state,
        holding=holding,
        now=now,
        current_price=current_price,
        risk_budget=account_risk_budget,
    )

    # Pick the most severe ruling as the per-symbol reporting value.
    # The symbol-level action is the strongest action across roles;
    # per-role detail lives inside PositionRuling (future work).
    worst_ruling = rulings_list[0] if rulings_list else None
    for ruling in rulings_list:
        # We can't easily compare, so use the first core role if present,
        # else the first one.  This is a report simplification; the full
        # per-role detail is available in the list.
        if ruling.role == "core_position":
            worst_ruling = ruling
            break

    if worst_ruling is None:
        return {
            "position_stop_state": state,
            "position_action": "blocked_no_action",
            "stop_policy_id": policy.stop_policy_id,
            "add_allowed": False,
            "t_allowed": False,
            "role": None,
            "strategy_id": None,
            "executable_quantity": 0,
            "requested_exit_quantity": 0,
            "blocked_quantity": 0,
            "blocked_reason": None,
            "ledger_conflict": False,
            "current_price": (
                float(current_price) if current_price is not None else None
            ),
            "warning_price": float(policy.warning_price),
            "trailing_reference": policy.trailing_reference,
            "trailing_adjustments": trailing_adjustments_payload,
            "stop_raised_from_initial": stop_raised_from_initial,
        }

    # 退出裁决的可执行数量：单张卖单只能声明一个 (role, strategy_id)，多组
    # 持仓（不同角色/策略）不由自动止损拆单——fails closed，记录原因交回人工。
    exit_rulings = [
        ruling for ruling in rulings_list if ruling.position_action == "exit_available"
    ]
    reduce_rulings = [
        ruling
        for ruling in rulings_list
        if ruling.position_action == "prepare_reduce_trading"
        and ruling.role == "trading_position"
    ]
    exit_role: str | None = None
    exit_strategy: str | None = None
    executable_quantity = 0
    requested_exit_quantity = 0
    blocked_quantity = 0
    blocked_reason: str | None = None
    ledger_conflict = False
    reduce_sizing_dict: dict[str, Any] | None = None
    if exit_rulings:
        requested_exit_quantity = sum(
            ruling.requested_exit_quantity or 0 for ruling in exit_rulings
        )
        blocked_quantity = sum(ruling.blocked_quantity or 0 for ruling in exit_rulings)
        blocked_reason = next(
            (
                ruling.blocked_reason
                for ruling in exit_rulings
                if ruling.blocked_reason is not None
            ),
            None,
        )
        ledger_conflict = any(ruling.ledger_conflict for ruling in exit_rulings)
        exit_roles = {ruling.role for ruling in exit_rulings}
        exit_lots = [lot for lot in position.lots if lot.role in exit_roles]
        groups = sorted({(lot.role, lot.strategy_id) for lot in exit_lots})
        if ledger_conflict:
            blocked_reason = blocked_reason or "ledger_conflict"
        elif len(groups) == 1:
            exit_role, exit_strategy = groups[0]
            # 与预算层同口径（position.sellable_quantity_for 用 snapshot_at，
            # 与 now 同步）：卖单数量不能超过该组实际可卖。
            executable_quantity = position.sellable_quantity_for(
                role=exit_role, strategy_id=exit_strategy
            )
        elif len(groups) > 1:
            blocked_reason = "mixed_role_strategy_position"
            if blocked_quantity == 0:
                blocked_quantity = sum(lot.quantity for lot in exit_lots)
    elif reduce_rulings:
        blocked_quantity = sum(
            ruling.blocked_quantity or 0 for ruling in reduce_rulings
        )
        blocked_reason = next(
            (
                ruling.blocked_reason
                for ruling in reduce_rulings
                if ruling.blocked_reason is not None
            ),
            None,
        )
        ledger_conflict = any(ruling.ledger_conflict for ruling in reduce_rulings)
        reduce_lots = [lot for lot in position.lots if lot.role == "trading_position"]
        groups = sorted({(lot.role, lot.strategy_id) for lot in reduce_lots})
        if ledger_conflict:
            blocked_reason = blocked_reason or "ledger_conflict"
        elif (
            len(groups) == 1
            and current_price is not None
            and current_price > 0
            and blocked_reason is None
        ):
            exit_role, exit_strategy = groups[0]
            live_sellable = position.sellable_quantity_for(
                role=exit_role, strategy_id=exit_strategy
            )
            sizing = compute_dynamic_reduce_quantity(
                sellable_quantity=live_sellable,
                current_price=current_price,
                structural_stop=policy.structural_stop,
                disaster_stop=policy.disaster_stop,
                risk_budget=account_risk_budget,
            )
            executable_quantity = sizing.quantity
            requested_exit_quantity = sizing.quantity
            reduce_sizing_dict = sizing.to_dict()
        elif len(groups) > 1:
            blocked_reason = "mixed_role_strategy_position"
            executable_quantity = 0

    # --- Persist the transition (append-only) -----------------------
    if has_stop_table and previous_state != state:
        try:
            path = Path(database)
            with DuckDBStore(path) as store:
                record_transition(
                    store.connection,
                    account_id=account_id,
                    symbol=position.symbol,
                    position_role=resume_role,
                    stop_policy_id=policy.stop_policy_id,
                    state=state,
                    previous_state=previous_state,
                    confidence=machine.confidence,
                    first_triggered_at=machine.first_triggered_at,
                    trigger_evidence=(
                        machine.history[-1]["evidence"]
                        if machine.history
                        else "heartbeat_resume_or_initial"
                    ),
                    human_review_required=machine.human_review_required,
                    recorded_at=now,
                )
        except Exception:
            # Persistence failure must not affect the decision.
            pass

    return {
        "position_stop_state": state,
        "position_action": worst_ruling.position_action,
        "stop_policy_id": policy.stop_policy_id,
        "add_allowed": worst_ruling.add_allowed,
        "t_allowed": worst_ruling.t_allowed,
        "positive_t_allowed": worst_ruling.positive_t_allowed,
        "reverse_t_allowed": worst_ruling.reverse_t_allowed,
        "role": exit_role or worst_ruling.role,
        "strategy_id": exit_strategy,
        "executable_quantity": executable_quantity,
        "requested_exit_quantity": requested_exit_quantity,
        "blocked_quantity": blocked_quantity,
        "blocked_reason": blocked_reason,
        "ledger_conflict": ledger_conflict,
        "current_price": (float(current_price) if current_price is not None else None),
        "warning_price": float(policy.warning_price),
        "structural_stop": float(policy.structural_stop),
        "disaster_stop": float(policy.disaster_stop),
        "reduce_sizing": reduce_sizing_dict,
        "trailing_reference": policy.trailing_reference,
        "trailing_adjustments": trailing_adjustments_payload,
        "stop_raised_from_initial": stop_raised_from_initial,
    }


def _build_holdings_report(
    *,
    portfolio_snapshot: PortfolioSnapshot | None,
    report_actions: Sequence[Mapping[str, Any]],
    signal_input_path: Path,
    profiles: Mapping[str, Mapping[str, Any]] | None = None,
    stop_rulings: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Describe every held position for the report, holdings first.

    ``None`` when no account is bound: without holdings there is no holdings
    section, and emitting an empty one would suggest the question was asked.

    Market fields come from the frozen signal input, the same artifact the
    decision read.  They are passed through as-is: a field the input does not
    carry stays absent, and ``build_holding_view`` turns that into a named
    unknown rather than a reused old value.

    ``profiles`` carries the persisted position files (P1-1 TODO:303) keyed by
    symbol; a symbol with no profile simply contributes no file fields.
    """
    if portfolio_snapshot is None:
        return None
    rows: dict[str, Mapping[str, Any]] = {}
    try:
        payload = json.loads(signal_input_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        payload = None
    if isinstance(payload, Mapping):
        for row in payload.get("rows") or ():
            if isinstance(row, Mapping):
                code = row.get("code")
                if isinstance(code, str) and code:
                    rows[code] = row

    actions: dict[str, Mapping[str, Any]] = {}
    for action in report_actions:
        if not isinstance(action, Mapping):
            continue
        symbol = action.get("symbol")
        if isinstance(symbol, str) and symbol:
            actions[symbol] = action

    holdings = []
    for position in portfolio_snapshot.positions:
        row = rows.get(position.symbol, {})
        holdings.append(
            build_holding_view(
                portfolio_snapshot,
                symbol=position.symbol,
                action=actions.get(position.symbol),
                evidence={
                    "price": row.get("close"),
                    "ma5": row.get("ma5"),
                    "ma20": row.get("ma20"),
                    "ma60": row.get("ma60"),
                    "vwap": row.get("vwap_20"),
                    "structure_stage": row.get("structure_stage"),
                },
                profile=(profiles or {}).get(position.symbol),
                stop_ruling=(stop_rulings or {}).get(position.symbol),
            )
        )
    report = order_report(holdings=holdings, opportunities=[])
    # The order lots would be cut in if the book went over a limit.  Emitted
    # unconditionally as a standing answer rather than only when a breach is
    # detected: the operator deciding how to get back under a cap should not
    # have to wait for the system to notice, and the order does not depend on
    # how far over the book is.
    report["reduction_order"] = plan_reductions(portfolio_snapshot).to_dict()
    return report


def _load_position_profiles(
    database: str | Path, *, account_id: str
) -> dict[str, dict[str, Any]]:
    """The persisted position file (P1-1 TODO:303) of every position.

    Empty when the schema is missing or nothing was ever recorded: a position
    with no file reports no thesis and no invalidation, which is the honest
    answer - the fields stay absent rather than defaulted.
    """
    path = Path(database)
    if not path.is_file():
        return {}
    with DuckDBStore(path, read_only=True) as store:
        if not _has_portfolio_schema(store.connection):
            return {}
        # 016 是后加的迁移：只读打开的老库可能没有 position_profiles 表，
        # 缺表即无档案，不是错误。
        table = store.connection.execute(
            """SELECT COUNT(*) FROM information_schema.tables
               WHERE table_name = 'position_profiles'"""
        ).fetchone()
        if not (table and table[0] == 1):
            return {}
        rows = store.connection.execute(
            """SELECT symbol, thesis_id, planned_invalidation,
                      last_action, last_action_date
               FROM position_profiles WHERE account_id = ?""",
            [account_id],
        ).fetchall()
    profiles: dict[str, dict[str, Any]] = {}
    for symbol, thesis_id, invalidation, last_action, last_action_date in rows:
        profiles[str(symbol)] = {
            "thesis_id": thesis_id,
            "planned_invalidation": invalidation,
            "last_action": last_action,
            "last_action_date": last_action_date,
        }
    return profiles


def _load_position_states(database: str | Path, *, account_id: str) -> dict[str, str]:
    """The last recorded state of every position in the account.

    Empty on a first run, which is exactly right: a position with no history has
    no previous state, and inventing ``established`` is what persistence is here
    to stop.
    """
    path = Path(database)
    if not path.is_file():
        return {}
    with DuckDBStore(path, read_only=True) as store:
        if not _has_portfolio_schema(store.connection):
            return {}
        rows = store.connection.execute(
            """SELECT symbol, state FROM position_state_history
               WHERE account_id = ?
               ORDER BY trade_date, recorded_at, record_id""",
            [account_id],
        ).fetchall()
    # Later rows win, so the last write per symbol is the state in force.
    states: dict[str, str] = {}
    for symbol, state in rows:
        states[str(symbol)] = str(state)
    return states


def _persist_position_states(
    database: str | Path,
    *,
    account_id: str,
    states: Sequence[Mapping[str, Any]],
) -> None:
    """Append this run's position states to the history.

    A transition whose previous state was not actually known is skipped: storing
    it would turn an assumption into history, and the next run would then treat
    it as a record.  The first run on a position therefore records nothing, and
    the second one has something real to reason from.
    """
    path = Path(database)
    if not path.is_file():
        return
    with DuckDBStore(path) as store:
        if not _has_portfolio_schema(store.connection):
            return
        for item in states:
            if item.get("previous_state_known") is not True:
                continue
            symbol = item.get("symbol")
            trade_date = item.get("trade_date")
            if not isinstance(symbol, str) or not isinstance(trade_date, str):
                continue
            record_state(
                store.connection,
                account_id=account_id,
                symbol=symbol,
                transition=StateTransition(
                    previous=str(item.get("previous_state") or ""),
                    current=str(item.get("state") or ""),
                    trade_date=trade_date,
                    trigger_facts=tuple(item.get("trigger_facts") or ()),
                    evidence=tuple(item.get("trigger_facts") or ()),
                    lot_references=tuple(item.get("lot_references") or ()),
                ),
            )


def _validate_persisted_v2_decision(
    heartbeat: Mapping[str, Any], *, root: Path
) -> None:
    try:
        artifacts = heartbeat.get("artifacts")
        if not isinstance(artifacts, Mapping):
            raise ValueError("heartbeat artifacts are invalid")
        reference = artifacts.get("v2_decision")
        if not isinstance(reference, str) or not reference:
            raise ValueError("heartbeat v2 decision reference is missing")
        report_path = (root / reference).resolve()
        report_path.relative_to(root.resolve())
        value = json.loads(report_path.read_text(encoding="utf-8"))
        if not isinstance(value, Mapping):
            raise ValueError("v2 decision must be an object")
        payload = value.get("payload")
        if not isinstance(payload, Mapping):
            raise ValueError("v2 decision payload is missing")
        bundle = build_decision_bundle(
            report_id=value.get("report_id"),  # type: ignore[arg-type]
            schema_version=value.get("schema_version"),  # type: ignore[arg-type]
            input_manifest_hash=value.get("input_manifest_hash"),  # type: ignore[arg-type]
            status=value.get("status"),  # type: ignore[arg-type]
            payload=payload,
            strategy_identity=value.get("strategy_identity"),  # type: ignore[arg-type]
            lifecycle_scope=value.get("lifecycle_scope"),  # type: ignore[arg-type]
            preregistration_artifact=value.get("preregistration_artifact"),  # type: ignore[arg-type]
            research_only=value.get("research_only"),  # type: ignore[arg-type]
            offline=value.get("offline"),  # type: ignore[arg-type]
        )
        # 存量工件顶层平铺 payload 段，新工件只有 payload 键。两种形状都
        # 合法，但顶层段若存在就必须与 payload 一致（fail-closed）。
        normalized = bundle.to_dict()
        top_level_mirror = {
            key: item
            for key, item in dict(value).items()
            if key in bundle.payload and key != "payload"
        }
        if top_level_mirror and top_level_mirror != {
            key: bundle.payload[key] for key in top_level_mirror
        }:
            raise ValueError("v2 decision mirrored payload is inconsistent")
        if "payload" not in value and dict(value) != bundle.to_storage_dict():
            raise ValueError("v2 decision artifact shape is invalid")
        mirrored_actions = normalized.get("position_actions")
        if not isinstance(mirrored_actions, list):
            raise ValueError("v2 decision position actions are missing")
        if (
            bundle.report_id != heartbeat.get("run_id")
            or bundle.status != heartbeat.get("decision_status")
            or _final_actions(mirrored_actions) != heartbeat.get("final_actions")
        ):
            raise ValueError("heartbeat and v2 decision identity mismatch")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("persisted heartbeat v2 decision is invalid") from exc


def _validate_probe_artifact(path: Path, *, trade_date: date) -> None:
    """Re-apply the production probe contract to a freshly persisted probe.

    The probe is validated by the same production probe loader used by signal
    input construction, so the two paths cannot drift apart.
    """
    load_probe_artifact(path, trade_date=trade_date)


def _write_probe_immutable(path: Path, content: bytes) -> None:
    """Serialize concurrent writers for one persisted probe artifact."""
    with _bundle_lock(path.parent / f".{path.name}.lock"):
        _write_immutable(path, content)


def _check_immutable(path: Path, content: bytes) -> None:
    if path.exists() and path.read_bytes() != content:
        raise ValueError("immutable heartbeat artifact conflict")
