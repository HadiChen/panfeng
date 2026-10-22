"""Helpers for freezing fetch manifests and building immutable fact provenance."""

from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any

from panfeng.data.facts import DailyBarFact, FrozenRunInputManifest
from panfeng.symbols import Symbol


UTC = timezone.utc
ISO_DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")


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
        source = _text_or_none(row.get("source"))
        if source is None:
            raise ValueError("normalized row source is required for fact provenance")
        _validate_raw_artifact(
            raw_artifact,
            symbol=symbol,
            source=source,
            data_kind=data_kind,
            data_date=trade_date,
        )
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


def validate_daily_bar_fact_raw(
    fact: DailyBarFact,
    *,
    raw_path: str | Path | None = None,
) -> dict[str, Any]:
    """Revalidate a persisted fact against the immutable raw envelope."""

    if not isinstance(fact, DailyBarFact):
        raise ValueError("fact must be a DailyBarFact")
    if fact.raw_path is None or fact.raw_content_hash is None:
        raise ValueError("fact raw provenance is missing")
    raw_artifact = _raw_artifact(raw_path or fact.raw_path)
    if raw_artifact["content_hash"] != fact.raw_content_hash:
        raise ValueError("fact raw content hash does not match raw file")
    if fact.data_date is None:
        raise ValueError("fact data_date is required")
    _validate_raw_artifact(
        raw_artifact,
        symbol=Symbol(
            thscode=fact.thscode,
            ticker=fact.thscode.split(".", 1)[0],
            market=fact.thscode.split(".", 1)[1],
            asset_type=fact.asset_type,
        ),
        source=fact.source,
        data_kind=fact.data_kind,
        data_date=fact.data_date,
    )
    if fact.requested_at is not None and raw_artifact[
        "requested_at"
    ] != fact.requested_at.astimezone(UTC):
        raise ValueError("raw envelope requested_at does not match fact")
    return {
        "source": raw_artifact["source"],
        "endpoint": raw_artifact["command"],
        "request_key": raw_artifact["request_key"],
        "requested_at": raw_artifact["requested_at"].isoformat(),
        "content_hash": raw_artifact["content_hash"],
    }


def _raw_artifact(raw_path: str | Path) -> dict[str, Any]:
    path = Path(raw_path)
    content = path.read_bytes()
    envelope = json.loads(content)
    if not isinstance(envelope, dict):
        raise ValueError("raw envelope must be an object")
    if envelope.get("ok") is not True:
        raise ValueError("raw envelope must be successful")
    source = _text_or_none(envelope.get("source"))
    if source is None:
        raise ValueError("raw envelope source must be a non-empty string")
    command = _text_or_none(envelope.get("command"))
    if command is None:
        raise ValueError("raw envelope command must be a non-empty string")
    request_key = _text_or_none(envelope.get("request_key"))
    if request_key is None:
        raise ValueError("raw envelope request_key must be a non-empty string")
    requested_at = datetime.fromisoformat(
        str(envelope["requested_at"]).replace("Z", "+00:00")
    )
    if requested_at.tzinfo is None or requested_at.utcoffset() is None:
        raise ValueError("raw envelope requested_at must be timezone-aware")
    return {
        "source": source.lower(),
        "command": command.lower(),
        "request_key": request_key,
        "request_dates": tuple(
            date.fromisoformat(value) for value in ISO_DATE_PATTERN.findall(request_key)
        ),
        "requested_at": requested_at.astimezone(UTC),
        "content_hash": "sha256:" + hashlib.sha256(content).hexdigest(),
    }


def _validate_raw_artifact(
    raw_artifact: dict[str, Any],
    *,
    symbol: Symbol,
    source: str,
    data_kind: str,
    data_date: str,
) -> None:
    if raw_artifact["source"] != source.lower():
        raise ValueError("raw envelope source does not match fact source")
    if symbol.thscode not in raw_artifact["request_key"]:
        raise ValueError("raw envelope request_key must include the fact symbol")
    if not _command_matches_data_kind(raw_artifact["command"], data_kind):
        raise ValueError("raw envelope command does not match fact data_kind")
    request_dates = raw_artifact["request_dates"]
    target_date = date.fromisoformat(data_date)
    if (
        not request_dates
        or target_date < min(request_dates)
        or target_date > max(request_dates)
    ):
        raise ValueError("raw envelope request_key must cover the fact data_date")


def _command_matches_data_kind(command: str, data_kind: str) -> bool:
    if data_kind == "daily_history":
        return "history" in command
    if data_kind == "daily_snapshot":
        return "snapshot" in command
    return False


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
