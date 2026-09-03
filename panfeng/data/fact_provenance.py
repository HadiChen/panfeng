"""Helpers for freezing fetch manifests and building immutable fact provenance."""

from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from typing import Any

from panfeng.data.facts import DailyBarFact, FrozenRunInputManifest
from panfeng.symbols import Symbol


UTC = timezone.utc


def symbol_manifest_entries(symbols: list[Symbol]) -> tuple[dict[str, str], ...]:
    return tuple(
        {"thscode": symbol.thscode, "asset_type": symbol.asset_type}
        for symbol in sorted(symbols, key=lambda item: (item.asset_type, item.thscode))
    )


def freeze_fetch_manifest(
    *,
    tool_name: str,
    started_at: datetime,
    payload: dict[str, Any],
) -> FrozenRunInputManifest:
    if started_at.tzinfo is None or started_at.utcoffset() is None:
        raise ValueError("started_at must be timezone-aware")
    canonical_payload = {
        "tool": tool_name,
        "invoked_at": started_at.astimezone(UTC).isoformat(),
        **payload,
    }
    seed = FrozenRunInputManifest.freeze(run_id=tool_name, payload=canonical_payload)
    run_stamp = started_at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{tool_name}:{run_stamp}:{seed.digest[7:19]}"
    return FrozenRunInputManifest.freeze(run_id=run_id, payload=canonical_payload)


def daily_bar_facts_from_frame(
    frame: Any,
    *,
    symbol: Symbol,
    data_kind: str,
    raw_path: str | Path,
    checked_at: datetime | None = None,
    as_of: datetime | None = None,
) -> tuple[DailyBarFact, ...]:
    raw_artifact = _raw_artifact(raw_path)
    observed_at = checked_at or datetime.now(UTC)
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("checked_at must be timezone-aware")
    if observed_at < raw_artifact["requested_at"]:
        observed_at = raw_artifact["requested_at"]
    effective_as_of = as_of or observed_at
    if effective_as_of.tzinfo is None or effective_as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    if effective_as_of < observed_at:
        effective_as_of = observed_at
    rows = frame.to_dict(orient="records")
    facts: list[DailyBarFact] = []
    for row in rows:
        trade_date_value = row.get("trade_date")
        trade_date = _iso_date(trade_date_value)
        adjust = _text_or_none(row.get("adjust"))
        adjust_key = adjust if adjust is not None else "na"
        source = _text_or_none(row.get("source")) or "unknown"
        facts.append(
            DailyBarFact(
                fact_key=(
                    f"{symbol.thscode}:{source}:{data_kind}:{trade_date}:{adjust_key}"
                ),
                thscode=symbol.thscode,
                asset_type=symbol.asset_type,
                data_kind=data_kind,
                source=source,
                requested_at=raw_artifact["requested_at"],
                checked_at=observed_at,
                as_of=effective_as_of,
                data_date=trade_date,
                timezone="Asia/Shanghai",
                requested_adjust=adjust,
                effective_adjust=adjust,
                raw_path=str(Path(raw_path)),
                raw_content_hash=raw_artifact["content_hash"],
                reason_codes=(),
                open=_float_or_none(row.get("open")),
                high=_float_or_none(row.get("high")),
                low=_float_or_none(row.get("low")),
                close=_float_or_none(row.get("close")),
                volume=_int_or_none(row.get("volume")),
                turnover=_float_or_none(row.get("turnover")),
                timestamp_ms=_int_or_none(row.get("timestamp")),
            )
        )
    return tuple(facts)


def _raw_artifact(raw_path: str | Path) -> dict[str, Any]:
    path = Path(raw_path)
    content = path.read_bytes()
    envelope = json.loads(content)
    requested_at = datetime.fromisoformat(
        str(envelope["requested_at"]).replace("Z", "+00:00")
    )
    if requested_at.tzinfo is None or requested_at.utcoffset() is None:
        raise ValueError("raw envelope requested_at must be timezone-aware")
    return {
        "requested_at": requested_at.astimezone(UTC),
        "content_hash": "sha256:" + hashlib.sha256(content).hexdigest(),
    }


def _text_or_none(value: Any) -> str | None:
    if value is None or _is_nan(value):
        return None
    text = str(value).strip()
    return text or None


def _iso_date(value: Any) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = _text_or_none(value)
    if text is None:
        raise ValueError("trade_date is required for fact provenance")
    return date.fromisoformat(text).isoformat()


def _float_or_none(value: Any) -> float | None:
    if value is None or _is_nan(value):
        return None
    return float(value)


def _int_or_none(value: Any) -> int | None:
    if value is None or _is_nan(value):
        return None
    return int(value)


def _is_nan(value: Any) -> bool:
    return isinstance(value, float) and math.isnan(value)
