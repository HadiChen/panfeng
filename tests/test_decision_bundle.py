import pytest
from panfeng.reports.decision_bundle import build_decision_bundle


def test_decision_bundle_digest_is_deterministic():
    first = build_decision_bundle(
        report_id="r1", input_manifest_hash="m1", status="ready", payload={"a": 1}
    )
    second = build_decision_bundle(
        report_id="r1", input_manifest_hash="m1", status="ready", payload={"a": 1}
    )
    assert first.digest() == second.digest()


def test_decision_bundle_rejects_invalid_status():
    with pytest.raises(ValueError):
        build_decision_bundle(
            report_id="r1", input_manifest_hash="m1", status="unknown", payload={}
        )
