"""P3-2 panfeng-oos runner guards (TODO:755-759, 765, 768-772)."""

import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from panfeng.ops.oos_runner import (
    OOSRunnerError,
    backtest_command,
    check_eligibility,
    close_report_incompleteness,
    load_runner_binding,
    run_panfeng_oos,
)

DAY = date(2026, 10, 16)
SHA = "a" * 64


@pytest.fixture
def binding(tmp_path, monkeypatch):
    """Runner binding written into tmp project; fixed preregistered content."""

    payload = {
        "schema_version": 1,
        "db": "data/panfeng.duckdb",
        "watchlist": "configs/watchlist.yaml",
        "backtest_start": "2025-01-02",
        "benchmark": "000001.SH",
        "slippage_perc": 0.001,
        "allowed_market_regimes": ["trend", "range"],
        "watchlist_groups": ["metals"],
        "min_trade_date": "2026-09-09",
        "baseline_date": "2026-09-08",
        "strategies": [
            {
                "strategy_id": "ma5_pullback_right_side",
                "split_date": "2026-09-08",
                "scope": "preregistered",
                "preregistration_artifact": "docs/prereg.json",
            },
            {
                "strategy_id": "trend_breakout_pullback",
                "split_date": "2026-09-02",
                "scope": "legacy_aggregate_diagnostic",
            },
        ],
    }
    root = tmp_path / "proj"
    (root / "configs").mkdir(parents=True)
    (root / "configs" / "oos_runner.yaml").write_text(
        yaml.safe_dump(payload), encoding="utf-8"
    )
    return root


def _complete_close_report():
    return {
        "schema_version": 2,
        "research_only": True,
        "offline": True,
        "status": "ready",
        "data_integrity": {"status": "ready"},
    }


def _fake_command_runner_factory():
    def runner(argv, cwd):
        out_json = Path(argv[argv.index("--output-json") + 1])
        out_md = Path(argv[argv.index("--output-markdown") + 1])
        out_json.write_text(
            json.dumps({"strategy": argv[argv.index("--strategy") + 1]}) + "\n",
            encoding="utf-8",
        )
        out_md.write_text("# report\n", encoding="utf-8")
        return 0

    return runner


def test_binding_roundtrip(binding):
    loaded = load_runner_binding(binding / "configs" / "oos_runner.yaml")
    assert loaded.min_trade_date == date(2026, 9, 9)
    assert loaded.baseline_date == date(2026, 9, 8)
    assert loaded.strategies[0].split_date == date(2026, 9, 8)
    assert loaded.allowed_market_regimes == ("trend", "range")


def test_binding_rejects_missing_fields(binding):
    path = binding / "configs" / "bad.yaml"
    path.write_text("schema_version: 1\nstrategies: []\n", encoding="utf-8")
    with pytest.raises(OOSRunnerError, match="missing fields"):
        load_runner_binding(path)


def test_baseline_date_is_skipped(binding):
    decision = check_eligibility(
        trade_date=date(2026, 9, 8),
        binding=load_runner_binding(binding / "configs" / "oos_runner.yaml"),
        close_report=_complete_close_report(),
        close_report_incomplete_reason=None,
        trading_day_check=lambda _day: True,
    )
    assert decision is not None
    assert decision.reason_code == "frozen_baseline_date"


def test_non_trading_day_skipped(binding):
    decision = check_eligibility(
        trade_date=DAY,
        binding=load_runner_binding(binding / "configs" / "oos_runner.yaml"),
        close_report=_complete_close_report(),
        close_report_incomplete_reason=None,
        trading_day_check=lambda _day: False,
    )
    assert decision is not None
    assert decision.reason_code == "not_a_trading_day"


def test_missing_close_report_skipped(binding):
    decision = check_eligibility(
        trade_date=DAY,
        binding=load_runner_binding(binding / "configs" / "oos_runner.yaml"),
        close_report=None,
        close_report_incomplete_reason=None,
        trading_day_check=lambda _day: True,
    )
    assert decision is not None
    assert decision.reason_code == "close_report_missing"


def test_incomplete_close_report_skipped(binding):
    decision = check_eligibility(
        trade_date=DAY,
        binding=load_runner_binding(binding / "configs" / "oos_runner.yaml"),
        close_report=_complete_close_report(),
        close_report_incomplete_reason="close report status is 'partial', not ready",
        trading_day_check=lambda _day: True,
    )
    assert decision is not None
    assert decision.reason_code == "close_report_incomplete"


def test_eligible_day_passes_gate(binding):
    decision = check_eligibility(
        trade_date=DAY,
        binding=load_runner_binding(binding / "configs" / "oos_runner.yaml"),
        close_report=_complete_close_report(),
        close_report_incomplete_reason=None,
        trading_day_check=lambda _day: True,
    )
    assert decision is None


def test_close_report_incompleteness_fail_closed():
    payload = _complete_close_report()
    assert close_report_incompleteness(payload) is None
    payload["research_only"] = False
    reason = close_report_incompleteness(payload)
    assert reason is not None and "research_only" in reason
    payload = _complete_close_report()
    payload["status"] = "partial"
    reason = close_report_incompleteness(payload)
    assert reason is not None and "status" in reason
    payload = _complete_close_report()
    payload["schema_version"] = 1
    reason = close_report_incompleteness(payload)
    assert reason is not None and "schema_version" in reason


def test_skip_record_written_and_idempotent(binding):
    root = binding
    outcome = run_panfeng_oos(
        trade_date=DAY,
        project_root=root,
        trading_day_check=lambda _day: False,
        load_close_report=False,
    )
    assert outcome.decision == "skipped"
    assert outcome.reason_code == "not_a_trading_day"
    skip_path = root / outcome.skip_record_path
    first = skip_path.read_bytes()
    assert json.loads(first)["reason_code"] == "not_a_trading_day"

    outcome_again = run_panfeng_oos(
        trade_date=DAY,
        project_root=root,
        trading_day_check=lambda _day: False,
        load_close_report=False,
    )
    assert skip_path.read_bytes() == first
    assert outcome_again.decision == "skipped"
    # no forward-append dir created
    evidence = root / "docs/v2/implementation-plan/evidence"
    assert not evidence.exists() or not any(
        item.name.startswith("forward-append-") for item in evidence.iterdir()
    )


def test_qualified_day_creates_batch_and_index(binding):
    root = binding
    outcome = run_panfeng_oos(
        trade_date=DAY,
        project_root=root,
        close_report=_complete_close_report(),
        close_report_incomplete_reason=None,
        trading_day_check=lambda _day: True,
        command_runner=_fake_command_runner_factory(),
    )
    assert outcome.decision == "ran"
    batch_dir = root / outcome.batch_dir
    assert (batch_dir / "README.md").is_file()
    ma5_json = batch_dir / "forward-oos-ma5_pullback_right_side" / "report.json"
    assert ma5_json.is_file()
    index = json.loads(
        (
            root / "docs/v2/implementation-plan/evidence/forward-append-index.json"
        ).read_text(encoding="utf-8")
    )
    assert index["batches"][0]["trade_date"] == DAY.isoformat()
    assert "ma5_pullback_right_side" in index["batches"][0]["reports"]


def test_fixed_binding_fields_in_command(binding):
    loaded = load_runner_binding(binding / "configs" / "oos_runner.yaml")
    argv = backtest_command(
        loaded,
        loaded.strategies[0],
        end=DAY,
        output_json=Path("/tmp/r.json"),
        output_markdown=Path("/tmp/r.md"),
        project_root=binding,
    )
    joined = " ".join(argv)
    assert "--split-date 2026-09-08" in joined
    assert "--allowed-market-regimes trend,range" in joined
    assert "--end 2026-10-16" in joined
    assert "--slippage-perc 0.001" in joined
    assert "--watchlist-groups metals" in joined


def test_rerun_same_date_is_verbatim_idempotent(binding):
    root = binding
    first = run_panfeng_oos(
        trade_date=DAY,
        project_root=root,
        close_report=_complete_close_report(),
        close_report_incomplete_reason=None,
        trading_day_check=lambda _day: True,
        command_runner=_fake_command_runner_factory(),
    )
    batch_dir = root / first.batch_dir
    snapshot_before = {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(batch_dir.rglob("*"))
        if path.is_file()
    }
    second = run_panfeng_oos(
        trade_date=DAY,
        project_root=root,
        close_report=_complete_close_report(),
        close_report_incomplete_reason=None,
        trading_day_check=lambda _day: True,
        command_runner=_fake_command_runner_factory(),
    )
    snapshot_after = {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(batch_dir.rglob("*"))
        if path.is_file()
    }
    assert snapshot_after == snapshot_before
    assert second.decision == "ran"
    # no second batch created
    assert (
        not (root / "docs/v2/implementation-plan/evidence")
        .joinpath("forward-append-2026-10-16-2")
        .exists()
    )


def test_replay_drift_is_conflict_not_overwrite(binding):
    root = binding

    def drifting_runner(argv, cwd):
        out_json = Path(argv[argv.index("--output-json") + 1])
        out_md = Path(argv[argv.index("--output-markdown") + 1])
        strategy = argv[argv.index("--strategy") + 1]
        out_json.write_text(
            json.dumps({"strategy": strategy, "drift": len(out_json.name)}) + "\n",
            encoding="utf-8",
        )
        out_md.write_text("# report\n", encoding="utf-8")
        return 0

    run_panfeng_oos(
        trade_date=DAY,
        project_root=root,
        close_report=_complete_close_report(),
        close_report_incomplete_reason=None,
        trading_day_check=lambda _day: True,
        command_runner=_fake_command_runner_factory(),
    )
    with pytest.raises(OOSRunnerError, match="immutable batch conflict"):
        run_panfeng_oos(
            trade_date=DAY,
            project_root=root,
            close_report=_complete_close_report(),
            close_report_incomplete_reason=None,
            trading_day_check=lambda _day: True,
            command_runner=drifting_runner,
        )


def test_protected_history_must_stay_verbatim(binding):
    root = binding
    evidence = root / "docs/v2/implementation-plan/evidence"
    protected = evidence / "task7-forward"
    protected.mkdir(parents=True)
    (protected / "frozen.txt").write_text("frozen", encoding="utf-8")

    def mutating_runner(argv, cwd):
        # simulate an accidental write into protected history
        (protected / "frozen.txt").write_text("tampered", encoding="utf-8")
        return _fake_command_runner_factory()(argv, cwd)

    with pytest.raises(OOSRunnerError, match="protected evidence changed"):
        run_panfeng_oos(
            trade_date=DAY,
            project_root=root,
            close_report=_complete_close_report(),
            close_report_incomplete_reason=None,
            trading_day_check=lambda _day: True,
            command_runner=mutating_runner,
        )
    # the half-built batch must not survive a protection failure
    assert not (evidence / "forward-append-2026-10-16").exists()


def test_failed_backtest_aborts_batch(binding):
    root = binding

    def failing_runner(argv, cwd):
        if argv[argv.index("--strategy") + 1] == "trend_breakout_pullback":
            return 3
        return _fake_command_runner_factory()(argv, cwd)

    with pytest.raises(OOSRunnerError, match="exit 3"):
        run_panfeng_oos(
            trade_date=DAY,
            project_root=root,
            close_report=_complete_close_report(),
            close_report_incomplete_reason=None,
            trading_day_check=lambda _day: True,
            command_runner=failing_runner,
        )
    assert (
        not (root / "docs/v2/implementation-plan/evidence")
        .joinpath("forward-append-2026-10-16")
        .exists()
    )


def test_sidecar_digest_tamper_detected(binding, tmp_path):
    root = binding
    day_root = root / "data/reports/v2" / DAY.isoformat()
    report_dir = day_root / f"{DAY.isoformat()}-close-20261016T093240000000Z"
    report_dir.mkdir(parents=True)
    report_path = report_dir / "report.json"
    report_path.write_text(json.dumps(_complete_close_report()), encoding="utf-8")
    sidecar = report_path.with_name("report.json.sha256")
    sidecar.write_text("sha256:" + "b" * 64, encoding="utf-8")
    from panfeng.ops.oos_runner import load_latest_close_report

    payload, path, reason = load_latest_close_report(root, DAY)
    assert payload is None
    assert reason == "close report digest does not match sidecar"
