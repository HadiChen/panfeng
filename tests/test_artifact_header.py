"""P3-2 artifact header guards (TODO:761)."""

from datetime import datetime, timezone
from typing import Any

import pytest

from panfeng.reports.artifact_header import (
    ALGORITHM_VERSION,
    build_artifact_header,
    validate_artifact_header,
)

NOW = datetime(2026, 10, 18, 8, 0, 0, tzinfo=timezone.utc)
SHA = "sha256:" + "a" * 64


def _build(**overrides: Any):
    kwargs: dict[str, Any] = {
        "schema_version": 1,
        "run_id": "run-1",
        "upstream": [{"path": "inputs/signal.json", "sha256": SHA}],
        "created_at": NOW,
        "status": "ready",
        "errors": (),
    }
    kwargs.update(overrides)
    return build_artifact_header(**kwargs)  # type: ignore[arg-type]


def test_header_roundtrip_has_all_required_fields():
    header = _build()
    assert header["schema_version"] == 1
    assert header["run_id"] == "run-1"
    assert header["upstream"] == [{"path": "inputs/signal.json", "sha256": SHA}]
    assert header["algorithm_version"] == ALGORITHM_VERSION
    assert header["created_at"] == NOW.astimezone(timezone.utc).isoformat()
    assert header["status"] == "ready"
    assert header["errors"] == []
    assert validate_artifact_header(header) == header


def test_missing_field_is_rejected():
    header = _build()
    del header["run_id"]
    with pytest.raises(ValueError, match="missing fields"):
        validate_artifact_header(header)


def test_unknown_field_is_rejected():
    header = _build()
    header["extra"] = "nope"
    with pytest.raises(ValueError, match="unknown fields"):
        validate_artifact_header(header)


def test_bad_upstream_digest_is_rejected():
    with pytest.raises(ValueError, match="sha256"):
        _build(upstream=[{"path": "x", "sha256": "md5:abc"}])


def test_naive_created_at_is_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        _build(created_at=datetime(2026, 10, 18, 8, 0, 0))


def test_whitespace_run_id_is_rejected():
    with pytest.raises(ValueError, match="run_id"):
        _build(run_id="run 1")


def test_validate_rejects_non_mapping():
    with pytest.raises(ValueError, match="object"):
        validate_artifact_header(["nope"])


def test_schema_version_accepts_int_or_string_only():
    assert _build(schema_version=2)["schema_version"] == 2
    assert _build(schema_version="2")["schema_version"] == "2"
    with pytest.raises(ValueError):
        _build(schema_version=True)
    with pytest.raises(ValueError):
        _build(schema_version="")
