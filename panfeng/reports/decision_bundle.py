"""Frozen v2 decision bundle DTO and renderer."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import json
from typing import Any

from panfeng.contracts import _freeze_value, _jsonable


_ALLOWED_STATUSES = frozenset({"ready", "partial", "blocked"})
_REQUIRED_PAYLOAD_KEYS = frozenset(
    {
        "data_integrity",
        "market_state",
        "sector_state",
        "strategy_candidates",
        "position_actions",
        "execution_plan",
        "t1_plan",
        "review_hooks",
        "canonical_objects",
        "source_dates",
        "evidence_refs",
        "transition_history",
        "account_constraints",
    }
)


@dataclass(frozen=True)
class DecisionBundle:
    report_id: str
    schema_version: int
    input_manifest_hash: str
    status: str
    payload: Mapping[str, Any]
    research_only: bool = True
    offline: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "report_id", _text(self.report_id, "report_id"))
        object.__setattr__(
            self,
            "input_manifest_hash",
            _text(self.input_manifest_hash, "input_manifest_hash"),
        )
        if isinstance(self.schema_version, bool) or not isinstance(
            self.schema_version, int
        ):
            raise ValueError("schema_version must be a positive integer")
        if self.schema_version != 2:
            raise ValueError("schema_version must be 2")
        if self.status not in _ALLOWED_STATUSES:
            raise ValueError("invalid decision status")
        if not isinstance(self.payload, Mapping):
            raise ValueError("payload must be a mapping")
        frozen_payload = _freeze_value(dict(self.payload))
        object.__setattr__(self, "payload", frozen_payload)
        missing = sorted(
            key for key in _REQUIRED_PAYLOAD_KEYS if key not in frozen_payload
        )
        if missing:
            raise ValueError(f"payload missing required sections: {', '.join(missing)}")
        if self.status in {"partial", "blocked"} and _execution_plan_executable(
            frozen_payload
        ):
            raise ValueError(
                "blocked/partial report cannot contain an executable action"
            )
        if self.research_only is not True:
            raise ValueError("research_only must remain true")
        if self.offline is not True:
            raise ValueError("offline must remain true")

    def to_dict(self) -> dict[str, Any]:
        payload = _jsonable(self.payload)
        return {
            "report_id": self.report_id,
            "schema_version": self.schema_version,
            "input_manifest_hash": self.input_manifest_hash,
            "status": self.status,
            "research_only": True,
            "offline": True,
            "payload": payload,
            **payload,
        }

    def digest(self) -> str:
        body = json.dumps(
            self.to_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        return hashlib.sha256(body.encode("utf-8")).hexdigest()


def build_decision_bundle(
    *,
    report_id: str,
    input_manifest_hash: str,
    status: str,
    payload: Mapping[str, Any],
    schema_version: int = 2,
    research_only: bool = True,
    offline: bool = True,
) -> DecisionBundle:
    return DecisionBundle(
        report_id=report_id,
        schema_version=schema_version,
        input_manifest_hash=input_manifest_hash,
        status=_text(status, "status"),
        payload=payload,
        research_only=research_only,
        offline=offline,
    )


def render_decision_markdown(bundle: DecisionBundle | Mapping[str, Any]) -> str:
    payload = bundle.to_dict() if isinstance(bundle, DecisionBundle) else dict(bundle)
    sections = [
        "# Decision Bundle",
        "",
        "## Overview",
        "",
        _json_block(
            {
                "report_id": payload.get("report_id"),
                "schema_version": payload.get("schema_version"),
                "input_manifest_hash": payload.get("input_manifest_hash"),
                "status": payload.get("status"),
                "research_only": payload.get("research_only"),
                "offline": payload.get("offline"),
            }
        ),
        "",
        "## Data Integrity",
        "",
        _json_block(payload.get("data_integrity")),
        "",
        "## Market State",
        "",
        _json_block(payload.get("market_state")),
        "",
        "## Sector State",
        "",
        _json_block(payload.get("sector_state")),
        "",
        "## Strategy Candidates",
        "",
        _json_block(payload.get("strategy_candidates")),
        "",
        "## Position Actions",
        "",
        _json_block(payload.get("position_actions")),
        "",
        "## Execution Plan",
        "",
        _json_block(payload.get("execution_plan")),
        "",
        "## T1 Plan",
        "",
        _json_block(payload.get("t1_plan")),
        "",
        "## Review Hooks",
        "",
        _json_block(payload.get("review_hooks")),
        "",
        "## Canonical Objects",
        "",
        _json_block(payload.get("canonical_objects")),
        "",
        "## Source Dates",
        "",
        _json_block(payload.get("source_dates")),
        "",
        "## Evidence Refs",
        "",
        _json_block(payload.get("evidence_refs")),
        "",
        "## Transition History",
        "",
        _json_block(payload.get("transition_history")),
        "",
        "## Account Constraints",
        "",
        _json_block(payload.get("account_constraints")),
    ]
    return "\n".join(sections)


def _execution_plan_executable(payload: Mapping[str, Any]) -> bool:
    execution_plan = payload.get("execution_plan")
    if isinstance(execution_plan, Mapping):
        return bool(execution_plan.get("executable"))
    return False


def _json_block(value: object) -> str:
    return (
        "```json\n"
        + json.dumps(
            _jsonable(value),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        + "\n```"
    )


def _text(value: object, field_name: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise ValueError(f"{field_name} must be a non-empty string")


__all__ = ["DecisionBundle", "build_decision_bundle", "render_decision_markdown"]
