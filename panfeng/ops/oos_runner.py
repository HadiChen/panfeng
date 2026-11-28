"""``panfeng-oos`` automated forward-validation task (P3-2 / TODO:755-759).

Orchestrates one forward-append batch per fully-closed trading day:

- Eligibility gate: A-share trading day, ``date >= 2026-09-09``, complete close
  report (v2, ``ready``, research_only/offline, intact sidecar digest), no
  existing batch for the date.  Anything else only records a skip reason and
  never creates ``forward-append-*`` artifacts.
- Fixed preregistered binding from ``configs/oos_runner.yaml``: MA5 split
  2026-09-08 (+ preregistration artifact), legacy splits 2026-09-02, fixed
  regimes ``trend,range``, forward-adjusted Hithink stocks, ``000001.SH``
  benchmark, original watchlist groups and cost assumptions.  Parameters are
  never tuned against observed results.
- Idempotent replay: rerunning the same date re-executes the deterministic
  backtests into a temp directory and requires byte-identical outputs; any
  difference is an immutable-bundle conflict, never an overwrite.
- Protected history: recursive SHA-256 manifests of the protected evidence
  directories are recomputed before and after every run and must match
  verbatim.  No git operations, no broker connection, no protected-file edits.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
import hashlib
import json

from panfeng.reports.decision_bundle import expand_report_sections
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any

import yaml

from panfeng.data.trading_calendar import is_trading_day

RUNNER_BINDING_PATH = "configs/oos_runner.yaml"
EVIDENCE_ROOT = "docs/v2/implementation-plan/evidence"
FORWARD_APPEND_PREFIX = "forward-append-"
INDEX_NAME = "forward-append-index.json"
SKIP_DIR = "data/reports/oos/skips"
BATCH_README_NAME = "README.md"
OOS_DIR_PREFIX = "forward-oos-"
TOOL_BACKTEST = "tools/backtest.py"

PROTECTED_EVIDENCE_DIRS = (
    "forward-append-2026-09-07",
    "forward-append-2026-09-10",
    "task7-forward",
    "walk-forward-2026-10-16",
    "ma5-scoped-freeze-2026-09-08",
)

_CLOSE_REPORT_ROOT = "data/reports/v2"


class OOSRunnerError(RuntimeError):
    """Raised when the automated OOS task cannot proceed safely."""


@dataclass(frozen=True)
class SkipDecision:
    reason_code: str
    reason: str


@dataclass(frozen=True)
class StrategyBinding:
    strategy_id: str
    split_date: date
    scope: str
    preregistration_artifact: str | None


@dataclass(frozen=True)
class RunnerBinding:
    schema_version: int
    db: str
    watchlist: str
    backtest_start: date
    benchmark: str
    benchmark_adjust: str
    stock_adjust: str
    slippage_perc: float
    allowed_market_regimes: tuple[str, ...]
    watchlist_groups: tuple[str, ...]
    min_trade_date: date
    baseline_date: date
    strategies: tuple[StrategyBinding, ...]


@dataclass
class OOSRunOutcome:
    trade_date: str
    decision: str  # "ran" | "skipped"
    reason_code: str | None = None
    reason: str | None = None
    batch_dir: str | None = None
    skip_record_path: str | None = None
    created_paths: list[str] = field(default_factory=list)
    report_digests: dict[str, str] = field(default_factory=dict)
    protected_manifest: dict[str, str] = field(default_factory=dict)


def load_runner_binding(path: str | Path) -> RunnerBinding:
    raw_path = Path(path)
    try:
        payload = yaml.safe_load(raw_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise OOSRunnerError(f"cannot read runner binding {raw_path}: {exc}") from exc
    if not isinstance(payload, Mapping):
        raise OOSRunnerError("runner binding must be a mapping")
    if payload.get("schema_version") != 1:
        raise OOSRunnerError("runner binding schema_version must be 1")
    required = (
        "db",
        "watchlist",
        "backtest_start",
        "benchmark",
        "slippage_perc",
        "allowed_market_regimes",
        "watchlist_groups",
        "min_trade_date",
        "baseline_date",
        "strategies",
    )
    missing = [key for key in required if key not in payload]
    if missing:
        raise OOSRunnerError(f"runner binding missing fields: {missing}")
    strategies = []
    for item in payload["strategies"]:
        if not isinstance(item, Mapping):
            raise OOSRunnerError("each strategy binding must be a mapping")
        strategy_id = str(item.get("strategy_id", "")).strip()
        if not strategy_id:
            raise OOSRunnerError("strategy binding requires strategy_id")
        strategies.append(
            StrategyBinding(
                strategy_id=strategy_id,
                split_date=_parse_date(item.get("split_date"), field="split_date"),
                scope=str(item.get("scope", "")).strip(),
                preregistration_artifact=item.get("preregistration_artifact"),
            )
        )
    if not strategies:
        raise OOSRunnerError("runner binding requires at least one strategy")
    return RunnerBinding(
        schema_version=1,
        db=str(payload["db"]),
        watchlist=str(payload["watchlist"]),
        backtest_start=_parse_date(payload["backtest_start"], field="backtest_start"),
        benchmark=str(payload["benchmark"]),
        benchmark_adjust=str(payload.get("benchmark_adjust", "none")),
        stock_adjust=str(payload.get("stock_adjust", "forward")),
        slippage_perc=float(payload["slippage_perc"]),
        allowed_market_regimes=tuple(
            str(item).strip() for item in payload["allowed_market_regimes"]
        ),
        watchlist_groups=tuple(
            str(item).strip() for item in payload["watchlist_groups"]
        ),
        min_trade_date=_parse_date(payload["min_trade_date"], field="min_trade_date"),
        baseline_date=_parse_date(payload["baseline_date"], field="baseline_date"),
        strategies=tuple(strategies),
    )


def check_eligibility(
    *,
    trade_date: date,
    binding: RunnerBinding,
    close_report: Mapping[str, Any] | None,
    close_report_incomplete_reason: str | None,
    trading_day_check: Callable[[date], bool] = is_trading_day,
) -> SkipDecision | None:
    """Return the skip reason, or None when the day qualifies."""

    if trade_date < binding.min_trade_date:
        if trade_date == binding.baseline_date:
            return SkipDecision(
                reason_code="frozen_baseline_date",
                reason=(
                    f"{trade_date.isoformat()} is the frozen baseline and is never "
                    "counted as forward-validation evidence"
                ),
            )
        return SkipDecision(
            reason_code="before_min_oos_date",
            reason=f"{trade_date.isoformat()} is earlier than {binding.min_trade_date.isoformat()}",
        )
    if not trading_day_check(trade_date):
        return SkipDecision(
            reason_code="not_a_trading_day",
            reason=f"{trade_date.isoformat()} is not an A-share trading day",
        )
    if close_report is None:
        return SkipDecision(
            reason_code="close_report_missing",
            reason="no v2 close report found for the trade date",
        )
    if close_report_incomplete_reason is not None:
        return SkipDecision(
            reason_code="close_report_incomplete",
            reason=close_report_incomplete_reason,
        )
    return None


def backtest_command(
    binding: RunnerBinding,
    strategy: StrategyBinding,
    *,
    end: date,
    output_json: Path,
    output_markdown: Path,
    project_root: Path,
) -> list[str]:
    """One deterministic backtest argv; parameters only from the binding."""

    return [
        sys.executable,
        str((project_root / TOOL_BACKTEST).resolve()),
        "--db",
        str((project_root / binding.db).resolve()),
        "--strategy",
        strategy.strategy_id,
        "--start",
        binding.backtest_start.isoformat(),
        "--end",
        end.isoformat(),
        "--split-date",
        strategy.split_date.isoformat(),
        "--allowed-market-regimes",
        ",".join(binding.allowed_market_regimes),
        "--watchlist-groups",
        ",".join(binding.watchlist_groups),
        "--watchlist",
        str((project_root / binding.watchlist).resolve()),
        "--slippage-perc",
        repr(binding.slippage_perc),
        "--output-json",
        str(output_json),
        "--output-markdown",
        str(output_markdown),
    ]


def run_panfeng_oos(
    *,
    trade_date: date,
    project_root: str | Path,
    binding_path: str | Path | None = None,
    close_report: Mapping[str, Any] | None = None,
    close_report_path: str | Path | None = None,
    close_report_incomplete_reason: str | None = None,
    trading_day_check: Callable[[date], bool] = is_trading_day,
    command_runner: Callable[[list[str], Path], int] | None = None,
    load_close_report: bool = True,
) -> OOSRunOutcome:
    """Run the automated task for one trade date."""

    root = Path(project_root).resolve()
    binding = load_runner_binding(binding_path or root / RUNNER_BINDING_PATH)
    outcome = OOSRunOutcome(trade_date=trade_date.isoformat(), decision="skipped")

    if close_report is None and load_close_report:
        close_report, close_report_path, close_report_incomplete_reason = (
            load_latest_close_report(root, trade_date)
        )

    evidence_root = root / EVIDENCE_ROOT
    batch_dir = evidence_root / f"{FORWARD_APPEND_PREFIX}{trade_date.isoformat()}"
    allowed_new = {
        batch_dir.relative_to(root).as_posix(),
        (evidence_root / INDEX_NAME).relative_to(root).as_posix(),
    }
    manifest_before = _protected_manifest(root, allowed_new)
    outcome.protected_manifest = dict(sorted(manifest_before.items()))

    try:
        skip = check_eligibility(
            trade_date=trade_date,
            binding=binding,
            close_report=close_report,
            close_report_incomplete_reason=close_report_incomplete_reason,
            trading_day_check=trading_day_check,
        )
        if skip is not None:
            skip_path = _write_skip_record(root / SKIP_DIR, trade_date, skip)
            outcome.reason_code = skip.reason_code
            outcome.reason = skip.reason
            outcome.skip_record_path = skip_path.relative_to(root).as_posix()
            outcome.created_paths.append(outcome.skip_record_path)
            return outcome

        run_id = f"panfeng-oos-{trade_date.isoformat()}"
        if command_runner is None:
            command_runner = _default_command_runner
        rendered, digests = _render_batch(
            root=root,
            trade_date=trade_date,
            binding=binding,
            run_id=run_id,
            command_runner=command_runner,
        )
        # Protection checkpoint BEFORE anything is installed: a mutating or
        # failing command phase must leave zero new evidence behind.
        manifest_mid = _protected_manifest(root, allowed_new)
        if manifest_mid != manifest_before:
            raise OOSRunnerError(
                "protected evidence changed during the command phase; "
                "nothing was installed "
                "(TODO:759: protected history must stay verbatim)"
            )
        if batch_dir.is_dir():
            _verify_existing_batch(batch_dir, rendered)
        else:
            _install_batch(batch_dir, rendered)
        outcome.decision = "ran"
        outcome.batch_dir = batch_dir.relative_to(root).as_posix()
        outcome.report_digests = digests
        outcome.created_paths.append(outcome.batch_dir)
        _update_index(root, trade_date, run_id, digests)
        outcome.created_paths.append(
            (evidence_root / INDEX_NAME).relative_to(root).as_posix()
        )
        return outcome
    finally:
        manifest_after = _protected_manifest(root, allowed_new)
        if manifest_after != manifest_before:
            raise OOSRunnerError(
                "protected evidence changed during run; refusing to continue "
                "(TODO:759: protected history must stay verbatim)"
            )


def load_latest_close_report(
    root: Path, trade_date: date
) -> tuple[Mapping[str, Any] | None, Path | None, str | None]:
    """Load the day's v2 close report; return (payload, path, incompleteness)."""

    day_root = root / _CLOSE_REPORT_ROOT / trade_date.isoformat()
    if not day_root.is_dir():
        return None, None, None
    candidates = sorted(
        (
            item
            for item in day_root.iterdir()
            if item.is_dir()
            and item.name.startswith(f"{trade_date.isoformat()}-close-")
        ),
        key=lambda item: item.name,
    )
    if not candidates:
        return None, None, None
    latest = candidates[-1]
    report_path = latest / "report.json"
    if not report_path.is_file():
        return None, report_path, "close report.json missing"
    sidecar = report_path.with_name(report_path.name + ".sha256")
    if sidecar.is_file():
        expected = sidecar.read_text(encoding="utf-8").strip()
        actual = "sha256:" + hashlib.sha256(report_path.read_bytes()).hexdigest()
        if expected != actual:
            return None, report_path, "close report digest does not match sidecar"
    try:
        payload = expand_report_sections(
            json.loads(report_path.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError) as exc:
        return None, report_path, f"close report unreadable: {exc}"
    return payload, report_path, close_report_incompleteness(payload)


def close_report_incompleteness(payload: Mapping[str, Any]) -> str | None:
    """Fail-closed completeness checks for one v2 close report."""

    if payload.get("research_only") is not True:
        return "close report research_only is not true"
    if payload.get("offline") is not True:
        return "close report offline is not true"
    if payload.get("schema_version") != 2:
        return "close report schema_version is not 2"
    if payload.get("status") != "ready":
        return f"close report status is {payload.get('status')!r}, not ready"
    integrity = payload.get("data_integrity")
    if not isinstance(integrity, Mapping) or integrity.get("status") != "ready":
        return "close report data_integrity.status is not ready"
    return None


def _render_batch(
    *,
    root: Path,
    trade_date: date,
    binding: RunnerBinding,
    run_id: str,
    command_runner: Callable[[list[str], Path], int],
) -> tuple[dict[Path, bytes], dict[str, str]]:
    """Run the deterministic backtests into a temp dir; returns (files, digests)."""

    with tempfile.TemporaryDirectory(prefix="panfeng-oos-") as work:
        work_dir = Path(work)
        digests: dict[str, str] = {}
        rendered: dict[Path, bytes] = {}
        for strategy in binding.strategies:
            strategy_dir = work_dir / f"{OOS_DIR_PREFIX}{strategy.strategy_id}"
            strategy_dir.mkdir(parents=True)
            report_json = strategy_dir / "report.json"
            report_md = strategy_dir / "report.md"
            argv = backtest_command(
                binding,
                strategy,
                end=trade_date,
                output_json=report_json,
                output_markdown=report_md,
                project_root=root,
            )
            returncode = command_runner(argv, root)
            if returncode != 0:
                raise OOSRunnerError(
                    f"backtest for {strategy.strategy_id} failed with exit {returncode}"
                )
            if not report_json.is_file() or not report_md.is_file():
                raise OOSRunnerError(
                    f"backtest for {strategy.strategy_id} produced no report"
                )
            rendered[report_json] = report_json.read_bytes()
            rendered[report_md] = report_md.read_bytes()
            digests[strategy.strategy_id] = (
                "sha256:" + hashlib.sha256(report_json.read_bytes()).hexdigest()
            )
        readme = _render_batch_readme(
            trade_date=trade_date, run_id=run_id, binding=binding, digests=digests
        )
        rendered[work_dir / BATCH_README_NAME] = readme.encode("utf-8")
        return rendered, digests


def _verify_existing_batch(batch_dir: Path, rendered: Mapping[Path, bytes]) -> None:
    """Rerun-idempotency: existing batch must match the fresh replay verbatim."""

    for path, content in rendered.items():
        relative = path.name
        existing_path = (
            batch_dir / path.parent.name / relative
            if path.parent.name.startswith(OOS_DIR_PREFIX)
            else batch_dir / relative
        )
        if not existing_path.is_file():
            raise OOSRunnerError(
                f"immutable batch conflict: existing batch misses {relative}"
            )
        if existing_path.read_bytes() != content:
            raise OOSRunnerError(
                f"immutable batch conflict: {existing_path.name} differs on replay"
            )


def _install_batch(batch_dir: Path, rendered: Mapping[Path, bytes]) -> None:
    batch_dir.mkdir(parents=True)
    written: list[Path] = []
    try:
        for path, content in rendered.items():
            destination = (
                batch_dir / path.parent.name / path.name
                if path.parent.name.startswith(OOS_DIR_PREFIX)
                else batch_dir / path.name
            )
            destination.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write_immutable(destination, content)
            written.append(destination)
    except Exception:
        shutil.rmtree(batch_dir, ignore_errors=True)
        raise


def _render_batch_readme(
    *,
    trade_date: date,
    run_id: str,
    binding: RunnerBinding,
    digests: Mapping[str, str],
) -> str:
    lines = [
        f"# {trade_date.isoformat()} Forward 追加证据（panfeng-oos 自动任务）",
        "",
        f"- 运行 ID：`{run_id}`。",
        "- 绑定：`configs/oos_runner.yaml`（预注册，禁止按已观察结果修改）。",
        f"- 市场状态门：`{','.join(binding.allowed_market_regimes)}`；"
        f"股票前复权 `{binding.stock_adjust}`；基准 `{binding.benchmark}`"
        f"（adjust `{binding.benchmark_adjust}`）。",
        f"- 成本：slippage `{binding.slippage_perc}`；起始窗口 "
        f"`{binding.backtest_start.isoformat()}`。",
        "- 本机、离线、research_only；无券商连接、无真实订单、无 git 操作。",
        "",
        "## 报告 SHA-256",
        "",
    ]
    for strategy_id, digest in sorted(digests.items()):
        lines.append(f"- `{strategy_id}`：`{digest}`。")
    lines.append("")
    return "\n".join(lines)


def _update_index(
    root: Path, trade_date: date, run_id: str, digests: Mapping[str, str]
) -> None:
    """Update the agreed acceptance index (the only overwritable artifact).

    Rewriting the same date with identical content is an idempotent no-op;
    appending a new date (or refreshing the entry) is the index's designed
    behaviour per TODO:771.
    """

    index_path = root / EVIDENCE_ROOT / INDEX_NAME
    payload: dict[str, Any]
    if index_path.is_file():
        payload = json.loads(index_path.read_text(encoding="utf-8"))
    else:
        payload = {"schema_version": 1, "batches": []}
    batches = [item for item in payload.get("batches", []) if isinstance(item, Mapping)]
    entry = {
        "trade_date": trade_date.isoformat(),
        "run_id": run_id,
        "batch_dir": f"{EVIDENCE_ROOT}/{FORWARD_APPEND_PREFIX}{trade_date.isoformat()}",
        "reports": dict(sorted(digests.items())),
    }
    kept = [item for item in batches if item.get("trade_date") != entry["trade_date"]]
    kept.append(entry)
    kept.sort(key=lambda item: str(item.get("trade_date", "")))
    payload["batches"] = kept
    content = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    if index_path.is_file() and index_path.read_bytes() == content:
        return
    _atomic_write_replace(index_path, content)


def _write_skip_record(skip_dir: Path, trade_date: date, skip: SkipDecision) -> Path:
    """Deterministic, idempotent skip record (no timestamps by design)."""

    skip_dir.mkdir(parents=True, exist_ok=True)
    path = skip_dir / f"skip-{trade_date.isoformat()}.json"
    payload = {
        "schema_version": 1,
        "trade_date": trade_date.isoformat(),
        "decision": "skipped",
        "reason_code": skip.reason_code,
        "reason": skip.reason,
    }
    content = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    if path.is_file():
        if path.read_bytes() != content:
            raise OOSRunnerError(
                f"immutable skip record conflict: {path} differs from current decision"
            )
        return path
    _atomic_write_immutable(path, content)
    return path


def _protected_manifest(root: Path, allowed_new: set[str]) -> dict[str, str]:
    """Recursive SHA-256 manifest of everything under evidence/ except allowed new paths."""

    evidence_root = root / EVIDENCE_ROOT
    manifest: dict[str, str] = {}
    if not evidence_root.is_dir():
        return manifest
    for path in sorted(evidence_root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if relative in allowed_new or any(
            relative.startswith(allowed + "/") for allowed in allowed_new
        ):
            continue
        if path.is_file():
            manifest[relative] = (
                "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
            )
        elif path.is_dir():
            manifest[relative + "/"] = "dir"
    return manifest


def _default_command_runner(argv: list[str], cwd: Path) -> int:
    env = dict(os.environ)
    completed = subprocess.run(
        argv,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        sys.stderr.write(completed.stderr[-4000:])
    return completed.returncode


def _atomic_write_immutable(path: Path, content: bytes) -> None:
    if path.exists():
        raise OOSRunnerError(f"refusing to overwrite existing artifact {path}")
    _atomic_write_replace(path, content)


def _atomic_write_replace(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _parse_date(value: object, *, field: str) -> date:
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value.strip())
        except ValueError as exc:
            raise OOSRunnerError(f"{field} must be an ISO date") from exc
    raise OOSRunnerError(f"{field} must be an ISO date")
