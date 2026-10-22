"""Probe evidence must be time-gated before it can reach the v2 decision input.

These tests pin a real leak that existed before the v1 ``daily_report`` layer was
retired.  The v1 daily report used ``panfeng/reports/snapshot.load_probe_artifact``
and rejected a probe whose ``quote_time`` fell outside a trading session (the
Tencent post-close 15:15 marker is the known real trigger).  But the v2 pipeline
does not read the v1 report: it reads ``signal-input-final.json``, which
``tools/build_signal_input.py`` builds with ``--probe-json`` **without any
validation at all**.  So even while v1 was still running, an illegal probe was
already flowing into the v2 decision -- the v1 rejection could not protect v2.

Retiring the v1 report therefore required moving that gate to the heartbeat's
probe persistence step, where it actually applies to every consumer.  An
out-of-session probe must be dropped: not written to disk, and not passed to the
final signal-input builder.  Failing open here would silently let a stale or
post-close quote shape a real decision.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from panfeng.automation.heartbeat import CommandResult, run_heartbeat

TRADE_DATE = "2026-08-27"
RUN_ID = "2026-08-27-close-20260827T030000000000Z"


def _probe_payload(
    *, quote_time: str = "132900", date: str = "20260827"
) -> dict[str, Any]:
    """Build a structurally valid single-source probe, mirroring real artifacts.

    Real persisted probes are ``schema_version=1`` with one usable source and
    ``signal_ready=false`` (single source is not cross-validated).  Window end
    times must equal ``quote_time``, so they move together.
    """
    return {
        "ok": True,
        "thscode": "000426.SZ",
        "tencent_code": "sz000426",
        "eastmoney_code": "0.000426",
        "trade_date": date,
        "signal_ready": False,
        "schema_version": 1,
        "artifact_type": "intraday_probe",
        "generated_at": "2026-08-27T05:28:21.760937+00:00",
        "validation": {
            "status": "single_source",
            "allowed_for_signal": False,
            "usable_sources": 1,
            "note": "only one source available",
        },
        "sources": [
            {
                "source": "tencent",
                "date": date,
                "quote_time": quote_time,
                "period": "minute",
                "points": 151,
                "last": 41.27,
                "prev_close": 40.69,
                "high": 42.11,
                "high_time": "quote",
                "low": 40.18,
                "low_time": "quote",
                "vwap": 41.0341,
                "last_above_vwap": True,
                "last_vs_low_pct": 2.713,
                "windows": {
                    "15m": {
                        "available": True,
                        "points": 15,
                        "start_time": "131500",
                        "end_time": quote_time,
                        "low": 41.24,
                        "high": 41.38,
                        "made_new_low": False,
                        "last_vs_window_low_pct": 0.073,
                        "last_vs_day_low_pct": 2.636,
                        "day_low": 40.21,
                        "day_high": 41.95,
                        "vwap": 41.3003,
                        "last_above_window_vwap": False,
                    },
                    "30m": {
                        "available": True,
                        "points": 30,
                        "start_time": "130000",
                        "end_time": quote_time,
                        "low": 41.07,
                        "high": 41.58,
                        "made_new_low": False,
                        "last_vs_window_low_pct": 0.487,
                        "last_vs_day_low_pct": 2.636,
                        "day_low": 40.21,
                        "day_high": 41.95,
                        "vwap": 41.2491,
                        "last_above_window_vwap": True,
                    },
                },
            }
        ],
    }


class _ProbeRunner:
    """Minimal runner that only answers the probe command and nothing else."""

    def __init__(self, run_dir: Path, *, quote_time: str, date: str = "20260827"):
        self.calls: list[list[str]] = []
        self.run_dir = run_dir
        self.quote_time = quote_time
        self.date = date

    def run(self, argv: list[str], *, cwd: Path) -> CommandResult:
        self.calls.append(list(argv))
        joined = " ".join(argv)
        if "build_signal_input.py" in joined:
            # The heartbeat re-reads this to resolve sector probe proxies.
            output_path = Path(argv[argv.index("--output-json") + 1])
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps({"rows": []}), encoding="utf-8")
            return CommandResult(0)
        if "a_share_intraday_probe.py" in joined:
            payload = json.dumps(
                _probe_payload(quote_time=self.quote_time, date=self.date)
            )
            return CommandResult(0, stdout=payload.encode("utf-8"))
        return CommandResult(0)


def _run(
    tmp_path: Path, *, quote_time: str, date: str = "20260827"
) -> tuple[dict[str, Any], _ProbeRunner]:
    run_dir = tmp_path / "automation" / TRADE_DATE / RUN_ID
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "signal-scan-pre.json").write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "code": "000426.SZ",
                        "classification": "tomorrow_confirm",
                        "reason_codes": ["intraday_confirmation_missing"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    runner = _ProbeRunner(run_dir, quote_time=quote_time, date=date)
    result = run_heartbeat(
        trade_date=TRADE_DATE,
        session="close",
        refresh="none",
        root=tmp_path,
        db=tmp_path / "db.duckdb",
        watchlist=tmp_path / "watchlist.yaml",
        automation_config=tmp_path / "automation.yaml",
        run_dir=run_dir,
        generated_at=datetime(2026, 8, 27, 3, tzinfo=timezone.utc),
        max_probe_candidates=1,
        runner=runner,
    )
    return result, runner


def _final_builder_call(runner: _ProbeRunner) -> list[str]:
    return next(
        call
        for call in runner.calls
        if any("signal-input-final.json" in item for item in call)
    )


def test_in_session_probe_is_persisted_and_passed_to_final_builder(tmp_path: Path):
    result, runner = _run(tmp_path, quote_time="132900")

    assert "probe_artifact_rejected" not in result["errors"]
    persisted = runner.run_dir / "probes" / "000426.SZ.json"
    assert persisted.exists()
    assert "--probe-json" in _final_builder_call(runner)


def test_out_of_session_probe_is_rejected_and_never_reaches_v2_input(
    tmp_path: Path,
):
    """The post-close 15:15 marker must be dropped, not forwarded to v2."""
    result, runner = _run(tmp_path, quote_time="151500")

    assert "probe_artifact_rejected" in result["errors"]
    # Persisting it would leave a file that later reads trust blindly.
    assert not (runner.run_dir / "probes" / "000426.SZ.json").exists()
    assert "--probe-json" not in _final_builder_call(runner)
    assert result["failed_layer"] == "probe"


def test_probe_trade_date_mismatch_is_rejected(tmp_path: Path):
    """Yesterday's probe must not be accepted as today's intraday evidence."""
    result, runner = _run(tmp_path, quote_time="132900", date="20260826")

    assert "probe_artifact_rejected" in result["errors"]
    assert not (runner.run_dir / "probes" / "000426.SZ.json").exists()
    assert "--probe-json" not in _final_builder_call(runner)
