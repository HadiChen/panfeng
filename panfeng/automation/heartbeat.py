"""Stable, research-only heartbeat result and artifact helpers."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

from panfeng.reports.artifacts import (
    _bundle_lock,
    atomic_write_immutable,
    project_relative_path,
)
from panfeng.reports.decision_bundle import build_decision_bundle
from panfeng.automation.signal_input import load_automation_config
from panfeng.automation.v2_pipeline import (
    build_v2_candidates_from_signal_input,
    frozen_v2_fact_input_from_payload,
    run_frozen_v2_pipeline,
)
from panfeng.config import load_watchlist
from panfeng.symbols import normalize_thscode


AUTOMATION_TYPE = "heartbeat_daily_report"
SCHEMA_VERSION = 1
STATUSES = frozenset({"completed", "degraded", "failed"})
DECISION_STATUSES = frozenset({"ready", "partial", "blocked", "unavailable"})
SESSIONS = frozenset({"preopen", "intraday", "close"})
MAX_ERROR_ITEMS = 20
MAX_TEXT_CHARS = 240
MAX_ACTIONS = 3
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
    "data_refresh": ("coverage", "symbols", "rows_written", "errors", "status"),
    "signal_input": ("artifact_type", "trade_date", "row_count", "output_json"),
    "pre_scan": (
        "artifact_type",
        "trade_date",
        "candidate_count",
        "actionable_count",
        "blocked_count",
        "output_json",
    ),
    "final_scan": (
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


def build_command_plan(
    *,
    trade_date: str,
    session: str,
    refresh: str,
    root: Path,
    db: Path,
    watchlist: Path,
    automation_config: Path,
    output_root: Path,
    run_dir: Path,
    generated_at: datetime,
    history_lookback_calendar_days: int = 400,
    adjust: str = "qfq",
    probe_codes: Sequence[str] = (),
    include_signal: bool = False,
) -> list[list[str]]:
    from datetime import date, timedelta

    target = date.fromisoformat(trade_date)
    start = (target - timedelta(days=history_lookback_calendar_days)).isoformat()
    py = sys.executable
    commands: list[list[str]] = []
    if refresh in {"primary", "all"}:
        commands.append(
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
        )
    if refresh in {"primary", "all"}:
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
    commands.append(
        [
            py,
            "tools/signal_scan.py",
            "--input",
            str(final),
            "--output-json",
            str(run_dir / "signal-scan.json"),
            "--output-markdown",
            str(run_dir / "signal-scan.md"),
        ]
    )
    report = output_root
    report_cmd = [
        py,
        "tools/daily_report.py",
        "--root",
        str(root),
        "--db",
        str(db),
        "--watchlist",
        str(watchlist),
        "--output-root",
        str(report),
        "--date",
        trade_date,
        "--session",
        session,
        "--generated-at",
        generated_at.isoformat(),
        "--report-id",
        run_dir.name,
    ]
    if include_signal:
        report_cmd.extend(["--signal-json", str(run_dir / "signal-scan.json")])
    if probe_codes:
        for code in probe_codes:
            report_cmd.extend(
                ["--probe-json", str(run_dir / "probes" / f"{code}.json")]
            )
    commands.append(report_cmd)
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
        reasons = candidate.get("reason_codes", [])
        code = _canonical_probe_code(candidate.get("code"))
        if code is None or code in seen:
            continue
        source_status = candidate.get("source_status")
        intraday_missing = False
        if isinstance(source_status, Mapping):
            intraday = source_status.get("intraday")
            intraday_missing = (
                isinstance(intraday, Mapping) and intraday.get("allowed") is not True
            )
        primary = (
            candidate.get("classification") == "tomorrow_confirm"
            and isinstance(reasons, list)
            and "intraday_confirmation_missing" in reasons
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
    sectors = {
        row.get("sector_code")
        for row in rows
        if isinstance(row, Mapping) and row.get("code") in result
    }
    for sector in sorted(value for value in sectors if isinstance(value, str)):
        proxy = config.sector_proxy_by_index.get(sector)
        if proxy is not None and proxy not in result:
            result.append(proxy)
        for core in config.core_symbols_by_sector.get(sector, ()):
            if core not in result:
                result.append(core)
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
    output_root: Path,
    run_dir: Path,
    generated_at: datetime,
    max_probe_candidates: int = 0,
    history_lookback_calendar_days: int = 400,
    adjust: str = "qfq",
    runner: Any | None = None,
    clock: Callable[[], datetime] | None = None,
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
    steps: list[dict[str, Any]] = []
    errors: list[str] = []
    failed_layer: str | None = None
    probe_codes: list[str] = []
    persisted_probe_codes: list[str] = []

    def execute(argv: list[str], layer: str) -> CommandResult:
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
            failed_layer = failed_layer or layer
        steps.append(step)
        return result

    # Refresh is optional; all later commands consume local artifacts.
    refresh_plan = build_command_plan(
        trade_date=trade_date,
        session=session,
        refresh=refresh,
        root=root,
        db=db,
        watchlist=watchlist,
        automation_config=automation_config,
        output_root=output_root,
        run_dir=run_dir,
        generated_at=generated_at,
        history_lookback_calendar_days=history_lookback_calendar_days,
        adjust=adjust,
        probe_codes=(),
    )
    refresh_count = 2 if refresh in {"primary", "all"} else 0
    for argv in refresh_plan[:refresh_count]:
        execute(argv, "data_refresh")

    decision_generated_at = generated_at
    if refresh_count:
        refreshed_at = clock() if clock is not None else datetime.now(timezone.utc)
        if refreshed_at.tzinfo is None or refreshed_at.utcoffset() is None:
            raise ValueError("clock must return a timezone-aware datetime")
        if refreshed_at > decision_generated_at:
            decision_generated_at = refreshed_at

    decision_plan = build_command_plan(
        trade_date=trade_date,
        session=session,
        refresh="none",
        root=root,
        db=db,
        watchlist=watchlist,
        automation_config=automation_config,
        output_root=output_root,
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
            ],
            "probe",
        )
        if result.returncode != 0:
            continue
        try:
            json.loads(result.stdout.decode("utf-8"))
            _write_probe_immutable(probe_path, result.stdout)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            errors.append("probe_invalid_output")
            failed_layer = failed_layer or "probe"
            continue
        persisted_probe_codes.append(code)

    can_finalize = pre_result.returncode == 0 and pre_scan_result.returncode == 0
    final_result = CommandResult(1)
    if can_finalize:
        final_builder = build_command_plan(
            trade_date=trade_date,
            session=session,
            refresh="none",
            root=root,
            db=db,
            watchlist=watchlist,
            automation_config=automation_config,
            output_root=output_root,
            run_dir=run_dir,
            generated_at=decision_generated_at,
            history_lookback_calendar_days=history_lookback_calendar_days,
            adjust=adjust,
            probe_codes=persisted_probe_codes,
        )[-3]
        final_result = execute(final_builder, "final_input")
    final_scan_ok = False
    if final_result.returncode == 0:
        final_scan_result = execute(
            build_command_plan(
                trade_date=trade_date,
                session=session,
                refresh="none",
                root=root,
                db=db,
                watchlist=watchlist,
                automation_config=automation_config,
                output_root=output_root,
                run_dir=run_dir,
                generated_at=decision_generated_at,
                history_lookback_calendar_days=history_lookback_calendar_days,
                adjust=adjust,
                probe_codes=persisted_probe_codes,
            )[-2],
            "final_scan",
        )
        final_scan_ok = final_scan_result.returncode == 0
    report_plan = build_command_plan(
        trade_date=trade_date,
        session=session,
        refresh="none",
        root=root,
        db=db,
        watchlist=watchlist,
        automation_config=automation_config,
        output_root=output_root,
        run_dir=run_dir,
        generated_at=decision_generated_at,
        history_lookback_calendar_days=history_lookback_calendar_days,
        adjust=adjust,
        probe_codes=persisted_probe_codes if final_scan_ok else (),
        include_signal=final_scan_ok,
    )
    report_argv = report_plan[-1]
    report_result = execute(report_argv, "daily_report")

    # A provider can return a syntactically valid probe whose timestamp falls
    # outside the exchange session (for example, Tencent's post-close 15:15
    # marker).  Probe evidence is optional and must not prevent the daily
    # report from recording a fail-closed decision, so retry once without it.
    if (
        report_result.returncode != 0
        and persisted_probe_codes
        and _is_probe_rejection(report_result)
    ):
        fallback_plan = build_command_plan(
            trade_date=trade_date,
            session=session,
            refresh="none",
            root=root,
            db=db,
            watchlist=watchlist,
            automation_config=automation_config,
            output_root=output_root,
            run_dir=run_dir,
            generated_at=decision_generated_at,
            history_lookback_calendar_days=history_lookback_calendar_days,
            adjust=adjust,
            probe_codes=(),
            include_signal=final_scan_ok,
        )
        fallback_result = execute(fallback_plan[-1], "daily_report")
        if fallback_result.returncode == 0:
            report_result = fallback_result
            # The first failure is an optional-evidence rejection, not a
            # report-generation failure; preserve the degraded probe signal.
            errors = [error for error in errors if error != "daily_report_failed"]
            errors.append("probe_artifact_rejected")
            if failed_layer == "daily_report":
                failed_layer = "probe"

    report_path = output_root / trade_date / run_dir.name / "report.json"
    report_actions: list[Any] = []
    decision_status = "unavailable"
    data_integrity: Mapping[str, Any] = {}
    report_artifacts: dict[str, Any] = {
        "run_dir": project_relative_path(run_dir, project_root=root)
    }
    if report_result.returncode == 0 and report_path.exists():
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
            if not isinstance(report, Mapping):
                raise ValueError("report artifact must be an object")
            actions = report.get("final_actions", [])
            if not isinstance(actions, list) or len(actions) > MAX_ACTIONS:
                raise ValueError("report final_actions exceed bounded limit")
            decision_value = report.get("decision_status", "blocked")
            if decision_value not in DECISION_STATUSES - {"unavailable"}:
                raise ValueError("invalid report decision_status")
            integrity = report.get("data_integrity", {})
            if not isinstance(integrity, Mapping):
                raise ValueError("report data_integrity must be an object")
            report_actions = actions
            decision_status = str(decision_value)
            data_integrity = integrity
            report_artifacts["report"] = project_relative_path(
                report_path, project_root=root
            )
        except Exception:
            errors.append("daily_report_invalid_artifact")
            failed_layer = failed_layer or "daily_report"
            report_result = CommandResult(1)
    else:
        errors.append("daily_report_missing")
        failed_layer = failed_layer or "daily_report"
        report_result = CommandResult(1)

    final_input_path = run_dir / "signal-input-final.json"
    v2_decision_available = False
    try:
        signal_input_payload = json.loads(final_input_path.read_text(encoding="utf-8"))
        if not isinstance(signal_input_payload, Mapping):
            raise ValueError("signal input artifact must be an object")
        frozen_input = frozen_v2_fact_input_from_payload(
            signal_input_payload,
            project_root=root,
            mode=session,
        )
        if frozen_input.run_id != run_dir.name or frozen_input.trade_date != trade_date:
            raise ValueError("frozen fact input identity mismatch")
        v2_result = run_frozen_v2_pipeline(
            frozen_input=frozen_input,
            generated_at=decision_generated_at,
            output_dir=root / "data" / "reports" / "v2" / run_dir.name,
            candidate_provider=lambda: build_v2_candidates_from_signal_input(
                signal_input_payload
            ),
        )
        v2_payload = v2_result.bundle.to_dict()
        position_actions = v2_payload.get("position_actions", [])
        integrity = v2_payload.get("data_integrity", {})
        if not isinstance(position_actions, list) or not isinstance(integrity, Mapping):
            raise ValueError("v2 decision artifact sections are invalid")
        report_actions = position_actions
        decision_status = v2_result.bundle.status
        data_integrity = integrity
        report_artifacts["v2_decision"] = project_relative_path(
            v2_result.json_path, project_root=root
        )
        v2_decision_available = True
    except Exception:
        errors.append("v2_decision_failed")
        failed_layer = failed_layer or "v2_decision"
        conflicting_v2_path = (
            root / "data" / "reports" / "v2" / run_dir.name / "report.json"
        )
        if conflicting_v2_path.exists():
            report_artifacts["v2_decision_conflict"] = project_relative_path(
                conflicting_v2_path, project_root=root
            )
        report_actions = []
        decision_status = "blocked"
        data_integrity = {
            "status": "blocked",
            "reason_codes": ["v2_decision_failed"],
        }
    status = (
        "failed"
        if report_result.returncode != 0 and not v2_decision_available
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
        artifacts=report_artifacts,
        data_integrity=data_integrity,
        final_actions=report_actions if status != "failed" else [],
        errors=errors,
    )


def _write_immutable(path: Path, content: bytes) -> None:
    _check_immutable(path, content)
    if path.exists():
        return
    atomic_write_immutable(path, content)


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
        normalized = bundle.to_dict()
        if normalized != dict(value):
            raise ValueError("v2 decision mirrored payload is inconsistent")
        if (
            bundle.report_id != heartbeat.get("run_id")
            or bundle.status != heartbeat.get("decision_status")
            or normalized.get("position_actions") != heartbeat.get("final_actions")
        ):
            raise ValueError("heartbeat and v2 decision identity mismatch")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("persisted heartbeat v2 decision is invalid") from exc


def _is_probe_rejection(result: CommandResult) -> bool:
    """Identify report failures caused by optional probe validation only."""
    return b"probe artifact" in result.stderr.lower()


def _write_probe_immutable(path: Path, content: bytes) -> None:
    """Serialize concurrent writers for one persisted probe artifact."""
    with _bundle_lock(path.parent / f".{path.name}.lock"):
        _write_immutable(path, content)


def _check_immutable(path: Path, content: bytes) -> None:
    if path.exists() and path.read_bytes() != content:
        raise ValueError("immutable heartbeat artifact conflict")
