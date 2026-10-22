"""Independent, preregistration-referenceable strategy assumption artifact.

TODO 626 / 666: each strategy records its hypothesis, applicable market / sector
/ structure, train/test split, and execution assumptions (fees, slippage, price
limits, round lot, T+1, fill / 成交限制) as **one persistent, immutable JSON
artifact** that lifecycle and preregistration consumers can reference by
``(path, sha256)`` and re-verify.

It mirrors the ``ma5-preregistration.json`` discipline: exact field-set
validation, identity + applicability cross-check against the strategy registry,
single-read hashing, and fail-closed rejection on any drift. It is deliberately a
*separate* artifact so the preregistration JSON's exact top-level field set stays
untouched; downstream artifacts carry its ``reference()`` descriptor and re-read
the bytes to re-verify, exactly like the freeze manifest carries the
preregistration reference.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from types import MappingProxyType

from panfeng.strategies.definitions import default_registry


_TOP_LEVEL_FIELDS = {
    "schema_version",
    "purpose",
    "research_only",
    "offline",
    "strategy_id",
    "strategy_version",
    "hypothesis",
    "applicable_market_regimes",
    "applicable_sectors",
    "applicable_structures",
    "train_test_split",
    "execution",
}
_EXECUTION_FIELDS = {
    "commission_rate",
    "minimum_commission",
    "stamp_tax_rate",
    "slippage_perc",
    "limit_pct",
    "round_lot_shares",
    "t_plus_one",
    "fill_model",
    "zero_volume_rejection",
    "sealed_limit_rejection",
}


@dataclass(frozen=True)
class StrategyAssumptions:
    """One strategy's recorded assumptions, bound to its on-disk artifact."""

    strategy_id: str
    strategy_version: str
    hypothesis: str
    applicable_market_regimes: tuple[str, ...]
    applicable_sectors: tuple[str, ...]
    applicable_structures: tuple[str, ...]
    train_test_split: Mapping[str, object]
    execution: Mapping[str, object]
    path: str
    sha256: str

    def reference(self) -> dict[str, object]:
        """The descriptor downstream artifacts carry and re-verify."""

        return {
            "path": self.path,
            "sha256": self.sha256,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
        }


def assumptions_from_payload(
    payload: object, *, path: str, sha256: str
) -> StrategyAssumptions:
    if not isinstance(payload, Mapping):
        raise ValueError("strategy assumptions must be a JSON object")
    if set(payload) != _TOP_LEVEL_FIELDS:
        raise ValueError("strategy assumptions fields do not match the contract")
    if payload["schema_version"] != 1:
        raise ValueError("strategy assumptions schema_version must be 1")
    if payload["purpose"] != "strategy_assumptions":
        raise ValueError("strategy assumptions purpose is invalid")
    if payload["research_only"] is not True or payload["offline"] is not True:
        raise ValueError("strategy assumptions must be research_only and offline")

    strategy_id = _text(payload["strategy_id"], "strategy_id")
    strategy_version = _text(payload["strategy_version"], "strategy_version")
    hypothesis = _text(payload["hypothesis"], "hypothesis")

    try:
        definition = default_registry().get(strategy_id, strategy_version)
    except KeyError as exc:
        raise ValueError(
            "strategy assumptions reference an unknown strategy identity"
        ) from exc

    regimes = _string_tuple(
        payload["applicable_market_regimes"], "applicable_market_regimes"
    )
    sectors = _string_tuple(payload["applicable_sectors"], "applicable_sectors")
    structures = _string_tuple(
        payload["applicable_structures"], "applicable_structures"
    )
    # Cross-check against the registry: the artifact may not claim applicability
    # the strategy definition does not declare. Any drift fails closed.
    _require_subset(
        regimes, definition.applicable_market_regimes, "applicable_market_regimes"
    )
    _require_subset(sectors, definition.applicable_sectors, "applicable_sectors")
    _require_subset(
        structures, definition.applicable_structures, "applicable_structures"
    )

    train_test_split = payload["train_test_split"]
    if not isinstance(train_test_split, Mapping) or not train_test_split:
        raise ValueError("train_test_split must be a non-empty object")
    execution = payload["execution"]
    if not isinstance(execution, Mapping) or set(execution) != _EXECUTION_FIELDS:
        raise ValueError("execution assumptions do not match the contract")

    return StrategyAssumptions(
        strategy_id=strategy_id,
        strategy_version=strategy_version,
        hypothesis=hypothesis,
        applicable_market_regimes=regimes,
        applicable_sectors=sectors,
        applicable_structures=structures,
        train_test_split=MappingProxyType(dict(train_test_split)),
        execution=MappingProxyType(dict(execution)),
        path=path,
        sha256=sha256,
    )


def load_strategy_assumptions(
    path: str | Path,
    *,
    project_root: str | Path,
    expected_sha256: str | None = None,
) -> StrategyAssumptions:
    """Load and validate one assumptions artifact.

    Single read: the same bytes are hashed and parsed, so there is no window for
    the file to change between the digest check and the parse. A path outside the
    project root (including via ``..`` or a symlink) is rejected.
    """

    root = Path(project_root).resolve()
    resolved = _inside_root(path, root)
    if not resolved.is_file():
        raise ValueError("strategy assumptions artifact is missing")
    raw = resolved.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and digest != _sha256(expected_sha256):
        raise ValueError("strategy assumptions hash mismatch")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("strategy assumptions must be valid JSON") from exc
    try:
        relative = resolved.relative_to(root).as_posix()
    except ValueError as exc:  # pragma: no cover - guaranteed by _inside_root
        raise ValueError("strategy assumptions path escapes project root") from exc
    return assumptions_from_payload(payload, path=relative, sha256=digest)


def verify_assumption_reference(
    reference: object, *, project_root: str | Path
) -> StrategyAssumptions:
    """Re-load and re-verify an assumption reference carried by a consumer.

    This is the "referenced by preregistration / lifecycle" seam: a downstream
    artifact stores ``StrategyAssumptions.reference()`` and calls this to prove
    the bytes on disk still match the recorded ``sha256`` and identity. Any
    drift (path escape, hash mismatch, identity mismatch) fails closed.
    """

    if not isinstance(reference, Mapping):
        raise ValueError("assumption reference must be an object")
    required = {"path", "sha256", "strategy_id", "strategy_version"}
    if set(reference) != required:
        raise ValueError("assumption reference fields do not match the contract")
    loaded = load_strategy_assumptions(
        reference["path"],  # type: ignore[arg-type]
        project_root=project_root,
        expected_sha256=reference["sha256"],  # type: ignore[arg-type]
    )
    if (
        loaded.strategy_id != reference["strategy_id"]
        or loaded.strategy_version != reference["strategy_version"]
    ):
        raise ValueError("assumption reference identity mismatch")
    return loaded


def _text(value: object, field: str) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise ValueError(f"{field} must be a non-empty string")


def _string_tuple(value: object, field: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise ValueError(f"{field} must be a list of non-empty strings")
    return tuple(item.strip() for item in value)


def _require_subset(
    values: tuple[str, ...], allowed: tuple[str, ...], field: str
) -> None:
    extra = sorted(set(values) - set(allowed))
    if extra:
        raise ValueError(f"{field} not declared by the strategy: {extra}")


def _inside_root(path: str | Path, root: Path) -> Path:
    candidate = Path(path)
    resolved = (candidate if candidate.is_absolute() else root / candidate).resolve(
        strict=False
    )
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("path escapes project root") from exc
    return resolved


def _sha256(value: str) -> str:
    text = value.strip()
    if text.startswith("sha256:"):
        text = text[len("sha256:") :]
    if len(text) != 64 or any(char not in "0123456789abcdef" for char in text):
        raise ValueError("invalid sha256")
    return text


__all__ = [
    "StrategyAssumptions",
    "assumptions_from_payload",
    "load_strategy_assumptions",
    "verify_assumption_reference",
]
