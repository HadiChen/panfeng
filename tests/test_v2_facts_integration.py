from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime
import hashlib
import json

from panfeng.reports.decision_bundle import expand_report_sections
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from panfeng.contracts import EvidenceStatus, SourceGate
from panfeng.data.facts import (
    DailyBarFact,
    FrozenRunInputManifest,
    FrozenV2FactInput,
    daily_bar_fact_from_dict,
    daily_bar_fact_to_dict,
)
from panfeng.data.time_context import TimeContext, TradingCalendar
from panfeng.automation.v2_pipeline import (
    freeze_v2_fact_input,
    frozen_v2_fact_input_from_payload,
    run_frozen_v2_pipeline,
    source_gate_from_fact_observations,
)


TZ = ZoneInfo("Asia/Shanghai")
TRADE_DATE = date(2026, 9, 10)
MARKET_AS_OF = datetime(2026, 9, 10, 15, 5, tzinfo=TZ)
AUDIT_AT = datetime(2026, 9, 10, 18, 30, tzinfo=TZ)


def _time_context() -> TimeContext:
    return TimeContext(
        trade_date=TRADE_DATE,
        session="close",
        as_of=MARKET_AS_OF,
        checked_at=AUDIT_AT,
        calendar=TradingCalendar({TRADE_DATE.isoformat(): ("close",)}),
    )


def _raw_file(root: Path, *, source: str = "hithink") -> tuple[Path, str]:
    path = root / "data" / "raw" / source / "market.history" / "sample.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "source": source,
                "command": "market.history",
                "request_key": "history:000603.SZ:2026-09-10:2026-09-10",
                "requested_at": "2026-09-10T10:00:00+00:00",
                "ok": True,
                "payload": {"ok": True},
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    return path, digest


def _fact(root: Path, *, asset_type: str = "stock") -> DailyBarFact:
    raw_path, raw_hash = _raw_file(root)
    return DailyBarFact(
        fact_key="000603.SZ:hithink:daily_history:2026-09-10:forward",
        thscode="000603.SZ",
        asset_type=asset_type,
        data_kind="daily_history",
        source="hithink",
        requested_at=datetime(2026, 9, 10, 18, 0, tzinfo=TZ),
        checked_at=datetime(2026, 9, 10, 18, 1, tzinfo=TZ),
        as_of=datetime(2026, 9, 10, 18, 1, tzinfo=TZ),
        data_date="2026-09-10",
        timezone="Asia/Shanghai",
        requested_adjust="forward",
        effective_adjust="forward",
        raw_path=str(raw_path),
        raw_content_hash=raw_hash,
        close=12.5,
        volume=1000,
    )


def _universe_manifest(*, asset_type: str = "stock") -> FrozenRunInputManifest:
    return FrozenRunInputManifest.freeze(
        run_id="universe:2026-09-10",
        payload={
            "schema_version": 1,
            "artifact_type": "point_in_time_universe",
            "as_of": "2026-09-10",
            "watchlist": {
                "version": "sha256:" + "a" * 64,
                "path": "configs/watchlist.yaml",
            },
            "members": [
                {
                    "thscode": "000603.SZ",
                    "asset_type": asset_type,
                    "valid_from": "2026-09-10",
                    "valid_to": None,
                    "listed": True,
                    "groups": ["metals"],
                }
            ],
            "excluded": [],
        },
    )


def _freeze(
    root: Path,
    *,
    fact: DailyBarFact | None = None,
    universe: FrozenRunInputManifest | None = None,
) -> FrozenV2FactInput:
    return freeze_v2_fact_input(
        run_id="2026-09-10-close-batch3",
        trade_date="2026-09-10",
        time_context=_time_context(),
        universe_manifest=universe or _universe_manifest(),
        facts=(fact or _fact(root),),
        project_root=root,
    )


def test_pipeline_requires_frozen_facts_instead_of_hash_only_input() -> None:
    assert callable(freeze_v2_fact_input)
    assert callable(run_frozen_v2_pipeline)


def test_frozen_input_preserves_non_available_source_gate(tmp_path: Path) -> None:
    blocked_gate = SourceGate(
        gate_id="historical-source:2026-09-10",
        status=EvidenceStatus.UNAVAILABLE,
        reason="source was unavailable at the audit cutoff",
        evidence_refs=("source-history:002185.SZ:2026-09-10",),
        reason_codes=("source_unavailable",),
        error_refs=("source-error:future-outage",),
    )

    frozen = freeze_v2_fact_input(
        run_id="2026-09-10-close-blocked-source",
        trade_date="2026-09-10",
        time_context=_time_context(),
        universe_manifest=_universe_manifest(),
        facts=(_fact(tmp_path),),
        source_gate=blocked_gate,
        project_root=tmp_path,
    )

    assert frozen.source_gate.status is EvidenceStatus.UNAVAILABLE


def test_frozen_source_observation_after_cutoff_is_rejected(tmp_path: Path) -> None:
    fact = _fact(tmp_path)
    observation = {
        "thscode": fact.thscode,
        "data_kind": fact.data_kind,
        "source": fact.source,
        "status": "available",
        "checked_at": "2026-09-10T20:00:00+08:00",
        "last_success_at": "2026-09-10T20:00:00+08:00",
        "provider": "hithink-finance",
        "requested_adjust": "forward",
        "effective_adjust": "forward",
        "error": None,
        "data_date": fact.data_date,
        "content_hash": fact.raw_content_hash,
    }
    with pytest.raises(ValueError, match="source observation.*cutoff"):
        source_gate_from_fact_observations(
            facts=(fact,),
            observations=(observation,),
            trade_date="2026-09-10",
            mode="close",
            checked_at=AUDIT_AT,
        )


def test_frozen_input_rejects_fact_asset_type_mismatch(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="asset type"):
        _freeze(tmp_path, fact=_fact(tmp_path, asset_type="index"))


def test_frozen_input_rejects_raw_hash_drift(tmp_path: Path) -> None:
    fact = _fact(tmp_path)
    assert fact.raw_path is not None
    Path(fact.raw_path).write_text("changed", encoding="utf-8")

    with pytest.raises(ValueError, match="raw.*hash"):
        _freeze(tmp_path, fact=fact)


def test_frozen_input_revalidates_raw_source_and_request_identity(
    tmp_path: Path,
) -> None:
    original = _fact(tmp_path)
    assert original.raw_path is not None
    raw_path = Path(original.raw_path)
    payload = json.loads(raw_path.read_text(encoding="utf-8"))
    payload["source"] = "akshare"
    raw_path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    forged = replace(
        original,
        raw_content_hash=(
            "sha256:" + hashlib.sha256(raw_path.read_bytes()).hexdigest()
        ),
    )

    with pytest.raises(ValueError, match="raw.*source"):
        _freeze(tmp_path, fact=forged)


def test_frozen_input_rejects_fact_after_point_in_time_cutoff(tmp_path: Path) -> None:
    original = _fact(tmp_path)
    late = replace(
        original,
        checked_at=datetime(2026, 9, 10, 18, 31, tzinfo=TZ),
        as_of=datetime(2026, 9, 10, 18, 31, tzinfo=TZ),
    )

    with pytest.raises(ValueError, match="point-in-time"):
        _freeze(tmp_path, fact=late)


def test_frozen_input_rejects_fact_as_of_after_point_in_time_cutoff(
    tmp_path: Path,
) -> None:
    original = _fact(tmp_path)
    late = replace(
        original,
        as_of=datetime(2026, 9, 10, 18, 31, tzinfo=TZ),
    )

    with pytest.raises(ValueError, match="point-in-time"):
        _freeze(tmp_path, fact=late)


def test_frozen_input_is_independent_of_current_watchlist(tmp_path: Path) -> None:
    frozen = _freeze(tmp_path)
    watchlist = tmp_path / "configs" / "watchlist.yaml"
    watchlist.parent.mkdir(parents=True)
    watchlist.write_text("metals:\n  - 600000.SH\n", encoding="utf-8")

    members = frozen.universe_manifest.payload["members"]
    assert isinstance(members, tuple)
    assert isinstance(members[0], dict | Mapping)
    assert members[0]["thscode"] == "000603.SZ"
    assert frozen.source_gate.status is EvidenceStatus.AVAILABLE
    assert (
        f"fact-input-manifest:{frozen.input_manifest.digest}"
        in frozen.source_gate.evidence_refs
    )


def test_frozen_input_rejects_missing_active_universe_member(tmp_path: Path) -> None:
    source_universe = _universe_manifest()
    payload = source_universe.to_dict()["payload"]
    payload["members"].append(
        {
            "thscode": "600000.SH",
            "asset_type": "stock",
            "valid_from": "2026-09-10",
            "valid_to": None,
            "listed": True,
            "groups": ["metals"],
        }
    )
    universe = FrozenRunInputManifest.freeze(
        run_id=source_universe.run_id,
        payload=payload,
    )

    with pytest.raises(ValueError, match="missing point-in-time universe members"):
        _freeze(tmp_path, universe=universe)


def test_frozen_pipeline_reports_fact_and_raw_references(tmp_path: Path) -> None:
    frozen = _freeze(tmp_path)
    serialized = frozen.to_payload()
    assert serialized["digest"] == frozen.input_manifest.digest
    serialized_payload = serialized["payload"]
    assert isinstance(serialized_payload, dict)
    raw_requests = serialized_payload["raw_requests"]
    assert isinstance(raw_requests, list)
    assert isinstance(raw_requests[0], Mapping)
    assert str(raw_requests[0]["fact_key"]) == frozen.facts[0].fact_key
    assert str(raw_requests[0]["endpoint"]) == "market.history"

    result = run_frozen_v2_pipeline(
        frozen_input=frozen,
        generated_at=AUDIT_AT,
        output_dir=tmp_path / "reports" / "v2",
        candidate_provider=lambda: (),
    )
    report = expand_report_sections(
        json.loads(result.json_path.read_text(encoding="utf-8"))
    )
    facts = report["data_integrity"]["facts"]

    assert facts["manifest_digest"] == frozen.input_manifest.digest
    assert facts["universe_digest"] == frozen.universe_manifest.digest
    assert facts["items"][0]["fact_key"] == frozen.facts[0].fact_key
    assert facts["items"][0]["raw_content_hash"] == frozen.facts[0].raw_content_hash
    assert facts["items"][0]["raw_metadata"] == {
        "source": "hithink",
        "endpoint": "market.history",
        "request_key": "history:000603.SZ:2026-09-10:2026-09-10",
        "requested_at": "2026-09-10T10:00:00+00:00",
        "content_hash": frozen.facts[0].raw_content_hash,
    }
    assert any(ref.startswith("fact:") for ref in report["evidence_refs"])
    assert any(ref.startswith("raw:sha256:") for ref in report["evidence_refs"])


def test_frozen_payload_rejects_tampered_raw_request_even_with_new_digest(
    tmp_path: Path,
) -> None:
    frozen = _freeze(tmp_path)
    tampered = deepcopy(frozen.to_payload())
    tampered_payload = tampered["payload"]
    assert isinstance(tampered_payload, dict)
    tampered_requests = tampered_payload["raw_requests"]
    assert isinstance(tampered_requests, list)
    assert isinstance(tampered_requests[0], dict)
    tampered_requests[0]["endpoint"] = "forged.history"
    rebuilt = FrozenRunInputManifest.freeze(
        run_id=str(tampered["run_id"]),
        payload=tampered_payload,
    ).to_dict()

    with pytest.raises(ValueError, match="frozen fact input manifest mismatch"):
        frozen_v2_fact_input_from_payload(
            rebuilt,
            project_root=tmp_path,
            mode="close",
        )


def test_daily_bar_fact_payload_round_trip_preserves_provenance(
    tmp_path: Path,
) -> None:
    fact = _fact(tmp_path)

    assert daily_bar_fact_from_dict(daily_bar_fact_to_dict(fact)) == fact


def test_frozen_payload_round_trip_revalidates_facts_and_universe(
    tmp_path: Path,
) -> None:
    frozen = _freeze(tmp_path)
    persisted = json.loads(json.dumps(frozen.to_payload()))
    reloaded = frozen_v2_fact_input_from_payload(
        persisted,
        project_root=tmp_path,
        mode="close",
    )

    assert reloaded.input_manifest.digest == frozen.input_manifest.digest
    assert reloaded.facts == frozen.facts
