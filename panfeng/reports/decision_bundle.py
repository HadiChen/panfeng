from __future__ import annotations
from dataclasses import dataclass, asdict
import hashlib
import json


@dataclass(frozen=True)
class DecisionBundle:
    report_id: str
    schema_version: str
    input_manifest_hash: str
    status: str
    payload: dict[str, object]
    research_only: bool = True
    offline: bool = True

    def digest(self) -> str:
        body = json.dumps(
            asdict(self), sort_keys=True, separators=(",", ":"), default=str
        )
        return hashlib.sha256(body.encode()).hexdigest()


def build_decision_bundle(
    *, report_id: str, input_manifest_hash: str, status: str, payload: dict[str, object]
) -> DecisionBundle:
    if not report_id.strip() or not input_manifest_hash.strip():
        raise ValueError("report identity and manifest hash are required")
    if status not in {"ready", "partial", "blocked"}:
        raise ValueError("invalid decision status")
    return DecisionBundle(report_id, "v2", input_manifest_hash, status, dict(payload))
