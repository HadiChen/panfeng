"""Production loader for immutable intraday probe artifacts.

This is a shared component of the current system: the heartbeat persists probes
through ``load_probe_artifact`` and ``signal_input`` / heartbeat both read them
through the same strict contract.  It selects no trading signals and makes no
decisions; it only validates probe evidence before it reaches decision inputs.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
import hashlib
import json
import math
from pathlib import Path
from typing import Any


from panfeng.contracts import (
    EvidenceStatus,
)
from panfeng.strategies.rules import (
    SYMBOL_PATTERN,
)
from tools.a_share_intraday_probe import cross_validate


PROBE_ARTIFACT_TYPE = "intraday_probe"
LEGACY_COMPATIBILITY = "legacy_unversioned"
VERSIONED_COMPATIBILITY = "versioned"
AUDIT_COMPLETE = "complete"
AUDIT_DIAGNOSTIC_ONLY = "diagnostic_only"
PROBE_ROOT_KEYS = frozenset(
    {
        "ok",
        "thscode",
        "tencent_code",
        "eastmoney_code",
        "trade_date",
        "validation",
        "sources",
        "signal_ready",
    }
)
PROBE_V1_KEYS = PROBE_ROOT_KEYS | frozenset(
    {"schema_version", "artifact_type", "generated_at"}
)
PROBE_V2_KEYS = PROBE_V1_KEYS | frozenset({"raw_provenance"})
PROBE_VALIDATION_BASE_KEYS = frozenset(
    {"status", "allowed_for_signal", "usable_sources"}
)
PROBE_VALIDATION_FIELD_STATUS_KEYS = frozenset(
    {"last", "high", "low", "vwap", "last_above_vwap", "new_low_15m", "new_low_30m"}
)
PROBE_VALIDATION_FIELD_STATUSES = frozenset({"available", "conflict"})
PROBE_WINDOW_KEYS = frozenset(
    {
        "available",
        "points",
        "start_time",
        "end_time",
        "low",
        "high",
        "made_new_low",
        "last_vs_window_low_pct",
        "last_vs_day_low_pct",
        "day_low",
        "day_high",
        "vwap",
        "last_above_window_vwap",
        # 窗口量能摘要（2026-10-12，TODO 189 尾盘抢筹证据）：**可选键**——
        # 旧工件不带它们仍然合法（闭合子集校验），新工件由 probe 生产。
        "window_volume",
        "day_volume",
        "window_volume_share",
        "last_vs_day_high_pct",
    }
)
PROBE_WINDOW_UNAVAILABLE_KEYS = frozenset({"available", "reason"})
PROBE_SOURCE_KEYS = frozenset(
    {
        "source",
        "date",
        "quote_time",
        "period",
        "points",
        "last",
        "prev_close",
        "high",
        "high_time",
        "low",
        "low_time",
        "vwap",
        "last_above_vwap",
        "last_vs_low_pct",
        "windows",
    }
)
PROBE_ERROR_SOURCE_KEYS = frozenset({"source", "error"})
PROBE_VALIDATION_STATUSES = frozenset(
    {
        EvidenceStatus.AVAILABLE,
        EvidenceStatus.STALE,
        EvidenceStatus.UNAVAILABLE,
        EvidenceStatus.CONFLICT,
        EvidenceStatus.SINGLE_SOURCE,
    }
)
PROBE_SOURCES = frozenset({"tencent", "akshare"})
LEGACY_PROBE_SOURCES = frozenset({"tencent", "eastmoney"})
PROBE_V2_SOURCES = frozenset({"tencent", "eastmoney", "akshare"})
PROBE_V2_ALLOWED_PAIRS = {frozenset({"tencent", "akshare"})}
MORNING_OPEN = time(9, 25, 0)
MORNING_CLOSE = time(11, 30, 0)
AFTERNOON_OPEN = time(13, 0, 0)
AFTERNOON_CLOSE = time(15, 0, 0)


@dataclass(frozen=True)
class LocalArtifact:
    artifact_type: str
    schema_version: int
    compatibility: str
    audit_capability: str
    sha256: str
    content: dict[str, Any]


def load_probe_artifact(path: Path, *, trade_date: date) -> LocalArtifact:
    raw_path = Path(path)
    digest, content = _read_json_artifact(raw_path, label="probe artifact")
    schema_version, compatibility = _detect_probe_version(content)
    requested_trade_date = trade_date.strftime("%Y%m%d")
    actual_trade_date = _compact_trade_date(
        content.get("trade_date"), field="probe artifact trade_date"
    )
    if actual_trade_date != requested_trade_date:
        raise ValueError("probe artifact trade_date does not match requested date")
    all_sources_complete = _validate_probe_root(
        content,
        expected_trade_date=requested_trade_date,
        artifact_path=raw_path,
        schema_version=schema_version,
    )
    if schema_version in {1, 2}:
        _aware_timestamp(
            content.get("generated_at"), field="probe artifact generated_at"
        )
        audit_capability = (
            AUDIT_COMPLETE if all_sources_complete else AUDIT_DIAGNOSTIC_ONLY
        )
    else:
        audit_capability = AUDIT_DIAGNOSTIC_ONLY
    return LocalArtifact(
        artifact_type=PROBE_ARTIFACT_TYPE,
        schema_version=schema_version,
        compatibility=compatibility,
        audit_capability=audit_capability,
        sha256=digest,
        content=content,
    )


def _read_json_artifact(path: Path, *, label: str) -> tuple[str, dict[str, Any]]:
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    try:
        content = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} must be valid UTF-8 JSON") from exc
    _validate_json_safe(content, path=label)
    if not isinstance(content, dict):
        raise ValueError(f"{label} root must be an object")
    return digest, content


def _validate_json_safe(value: Any, *, path: str) -> None:
    if value is None or isinstance(value, (bool, str, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} contains non-finite JSON values")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_json_safe(item, path=f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{path} contains a non-string object key")
            _validate_json_safe(item, path=f"{path}.{key}")
        return
    raise ValueError(f"{path} contains a non-JSON-safe value")


def _detect_probe_version(content: Mapping[str, Any]) -> tuple[int, str]:
    if "schema_version" not in content:
        _require_exact_keys(content, PROBE_ROOT_KEYS, label="legacy probe artifact")
        return 0, LEGACY_COMPATIBILITY
    schema_version = _non_negative_int(
        content.get("schema_version"), field="probe artifact schema_version"
    )
    if schema_version not in {1, 2}:
        raise ValueError("unsupported probe artifact schema_version")
    _require_exact_keys(
        content,
        PROBE_V2_KEYS if schema_version == 2 else PROBE_V1_KEYS,
        label="probe artifact",
    )
    if content.get("artifact_type") != PROBE_ARTIFACT_TYPE:
        raise ValueError("probe artifact artifact_type must be intraday_probe")
    return schema_version, VERSIONED_COMPATIBILITY


def _validate_probe_root(
    content: Mapping[str, Any],
    *,
    expected_trade_date: str,
    artifact_path: Path | None = None,
    schema_version: int = 1,
) -> bool:
    _strict_bool(content.get("ok"), field="probe artifact ok")
    code = _string(content.get("thscode"), field="probe artifact thscode")
    if SYMBOL_PATTERN.fullmatch(code) is None:
        raise ValueError("probe artifact thscode must be a canonical symbol")
    _string(content.get("tencent_code"), field="probe artifact tencent_code")
    _string(content.get("eastmoney_code"), field="probe artifact eastmoney_code")
    payload_validation = _validate_probe_validation(content.get("validation"))
    sources = _mapping_list(content.get("sources"), field="probe artifact sources")
    seen_sources: set[str] = set()
    usable_sources: dict[str, dict[str, Any]] = {}
    all_sources_time_verifiable = True
    for index, source in enumerate(sources):
        canonical, summary, time_verifiable = _validate_probe_source(
            source,
            index=index,
            expected_trade_date=expected_trade_date,
            allowed_sources=(
                PROBE_V2_SOURCES
                if schema_version == 2
                else PROBE_SOURCES | LEGACY_PROBE_SOURCES
            ),
        )
        if canonical in seen_sources:
            raise ValueError(
                "probe artifact sources contain a duplicate normalized source"
            )
        seen_sources.add(canonical)
        if summary is not None:
            usable_sources[canonical] = summary
            all_sources_time_verifiable = (
                all_sources_time_verifiable and time_verifiable
            )
    signal_ready = _strict_bool(
        content.get("signal_ready"), field="probe artifact signal_ready"
    )
    actual_validation = cross_validate(
        list(usable_sources.values()), expected_date=expected_trade_date
    )
    if payload_validation["usable_sources"] != len(usable_sources):
        raise ValueError(
            "probe artifact validation usable_sources does not match normalized usable sources"
        )
    if payload_validation["status"] != actual_validation["status"]:
        raise ValueError(
            "probe artifact validation status does not match recomputed source status"
        )
    if (
        payload_validation["allowed_for_signal"]
        != actual_validation["allowed_for_signal"]
    ):
        raise ValueError(
            "probe artifact validation allowed_for_signal does not match recomputed source status"
        )
    payload_field_status = payload_validation["field_status"]
    if payload_field_status is not None and (
        payload_field_status != actual_validation.get("field_status")
    ):
        raise ValueError(
            "probe artifact validation field_status does not match recomputed source status"
        )
    if signal_ready != actual_validation["allowed_for_signal"]:
        raise ValueError(
            "probe artifact signal_ready must match recomputed allowed_for_signal"
        )
    raw_complete = True
    if schema_version == 2:
        if artifact_path is None:
            raise ValueError("v2 probe artifact path is required")
        raw_complete = _validate_probe_raw_provenance(
            content.get("raw_provenance"),
            artifact_path=artifact_path,
            required_sources=frozenset(usable_sources),
        )
    time_complete = all_sources_time_verifiable or schema_version == 2
    source_pair = frozenset(usable_sources)
    allowed_sources = (
        source_pair in {PROBE_SOURCES, LEGACY_PROBE_SOURCES}
        if schema_version == 1
        else source_pair in PROBE_V2_ALLOWED_PAIRS
    )
    return raw_complete and allowed_sources and time_complete


def _validate_probe_raw_provenance(
    value: Any,
    *,
    artifact_path: Path,
    required_sources: frozenset[str],
) -> bool:
    provenance = _mapping(value, field="probe artifact raw_provenance")
    source_names = set(provenance)
    if not source_names.issubset(PROBE_V2_SOURCES) or not source_names:
        raise ValueError("probe artifact raw_provenance sources are invalid")
    complete = True
    for source_name in sorted(source_names):
        item = _mapping(
            provenance.get(source_name),
            field=f"probe artifact raw_provenance[{source_name}]",
        )
        base_keys = frozenset({"source", "endpoint", "request", "collected_at"})
        allowed_item_keys = base_keys | frozenset({"path", "sha256", "error"})
        actual_item_keys = set(item)
        if not base_keys.issubset(actual_item_keys) or not actual_item_keys.issubset(
            allowed_item_keys
        ):
            raise ValueError(
                f"probe artifact raw_provenance[{source_name}] has an invalid shape"
            )
        canonical = _canonical_named_source(
            item.get("source"),
            allowed_sources=PROBE_V2_SOURCES,
            field=f"probe artifact raw_provenance[{source_name}] source",
        )
        if canonical != source_name:
            raise ValueError("probe raw provenance source identity mismatch")
        _string(
            item.get("endpoint"),
            field=f"probe artifact raw_provenance[{source_name}] endpoint",
        )
        _mapping(
            item.get("request"),
            field=f"probe artifact raw_provenance[{source_name}] request",
        )
        _aware_timestamp(
            item.get("collected_at"),
            field=f"probe artifact raw_provenance[{source_name}] collected_at",
        )
        if "error" in item:
            _string(
                item.get("error"),
                field=f"probe artifact raw_provenance[{source_name}] error",
            )
            if source_name in required_sources:
                complete = False
            continue
        path_value = _string(
            item.get("path"),
            field=f"probe artifact raw_provenance[{source_name}] path",
        )
        digest = _string(
            item.get("sha256"),
            field=f"probe artifact raw_provenance[{source_name}] sha256",
        )
        if not digest.startswith("sha256:") or len(digest) != 71:
            raise ValueError("probe raw provenance sha256 is invalid")
        raw_path = Path(path_value)
        resolved = (
            raw_path if raw_path.is_absolute() else artifact_path.parent / raw_path
        )
        try:
            resolved = resolved.resolve()
            resolved.relative_to(artifact_path.parent.resolve())
        except ValueError as exc:
            raise ValueError(
                "probe raw provenance path escapes artifact directory"
            ) from exc
        if not resolved.is_file():
            raise ValueError("probe raw provenance path does not exist")
        actual = "sha256:" + hashlib.sha256(resolved.read_bytes()).hexdigest()
        if actual != digest:
            raise ValueError("probe raw provenance content hash mismatch")
    return complete


def _validate_probe_validation(value: Any) -> dict[str, Any]:
    validation = _mapping(value, field="probe artifact validation")
    allowed_keys = PROBE_VALIDATION_BASE_KEYS | frozenset(
        {
            "note",
            "last_diff_pct",
            "high_diff_pct",
            "low_diff_pct",
            "field_status",
            # 批次 46：新低翻转经容忍合并的窗口清单（可选键，cross_validate 恒产）。
            "new_low_merged_windows",
        }
    )
    _require_exact_keys(
        validation, allowed_keys, label="probe artifact validation", allow_subset=True
    )
    status = _enum(
        validation.get("status"),
        PROBE_VALIDATION_STATUSES,
        field="probe artifact validation status",
    )
    allowed_for_signal = _strict_bool(
        validation.get("allowed_for_signal"),
        field="probe artifact validation allowed_for_signal",
    )
    usable_sources = _non_negative_int(
        validation.get("usable_sources"),
        field="probe artifact validation usable_sources",
    )
    if validation.get("note") is not None:
        _string(validation.get("note"), field="probe artifact validation note")
    for key in ("last_diff_pct", "high_diff_pct", "low_diff_pct"):
        if key in validation:
            _optional_number(
                validation.get(key), field=f"probe artifact validation {key}"
            )
    if status == "available":
        for key in ("last_diff_pct", "high_diff_pct", "low_diff_pct"):
            if key not in validation:
                raise ValueError(
                    "probe artifact validation is missing divergence metrics"
                )
    merged_windows = _validate_probe_merged_windows(
        validation.get("new_low_merged_windows")
    )
    return {
        "status": status,
        "allowed_for_signal": allowed_for_signal,
        "usable_sources": usable_sources,
        "field_status": _validate_probe_field_status(validation.get("field_status")),
        "new_low_merged_windows": merged_windows,
    }


def _validate_probe_merged_windows(value: Any) -> list[str]:
    """批次 46 可选键：缺省 = 老工件（无合并语义），存在时必须是字符串列表。"""

    if value is None:
        return []
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise ValueError(
            "probe artifact validation new_low_merged_windows must be a list"
        )
    names: list[str] = []
    for item in value:
        names.append(
            _string(
                item, field="probe artifact validation new_low_merged_windows entry"
            )
        )
    return names


def _validate_probe_field_status(value: Any) -> dict[str, str] | None:
    """字段级白名单是可选键：缺失代表老工件，调用方必须回退到整体 status。

    存在时必须**恰好**含全部字段 —— 少一个键就等于某个字段没人判定，
    这正是 fail-closed 要挡的形状。
    """
    if value is None:
        return None
    field_status = _mapping(value, field="probe artifact validation field_status")
    _require_exact_keys(
        field_status,
        PROBE_VALIDATION_FIELD_STATUS_KEYS,
        label="probe artifact validation field_status",
    )
    return {
        key: _enum(
            field_status.get(key),
            PROBE_VALIDATION_FIELD_STATUSES,
            field=f"probe artifact validation field_status {key}",
        )
        for key in sorted(PROBE_VALIDATION_FIELD_STATUS_KEYS)
    }


def _validate_probe_source(
    source: Mapping[str, Any],
    *,
    index: int,
    expected_trade_date: str,
    allowed_sources: frozenset[str] = PROBE_SOURCES,
) -> tuple[str, dict[str, Any] | None, bool]:
    if "error" in source:
        _require_exact_keys(
            source, PROBE_ERROR_SOURCE_KEYS, label=f"probe artifact source[{index}]"
        )
        canonical = _canonical_named_source(
            source.get("source"),
            allowed_sources=allowed_sources,
            field=f"probe artifact source[{index}] source",
        )
        _string(source.get("error"), field=f"probe artifact source[{index}] error")
        return canonical, None, False
    _require_exact_keys(
        source, PROBE_SOURCE_KEYS, label=f"probe artifact source[{index}]"
    )
    canonical = _canonical_named_source(
        source.get("source"),
        allowed_sources=allowed_sources,
        field=f"probe artifact source[{index}] source",
    )
    source_trade_date = _compact_trade_date(
        source.get("date"), field=f"probe artifact source[{index}] date"
    )
    if source_trade_date != expected_trade_date:
        raise ValueError(
            "probe artifact source date does not match requested trade_date"
        )
    quote_time = source.get("quote_time")
    parsed_quote_time = (
        _probe_time(quote_time, field=f"probe artifact source[{index}] quote_time")
        if quote_time is not None
        else None
    )
    _string(source.get("period"), field=f"probe artifact source[{index}] period")
    _non_negative_int(
        source.get("points"), field=f"probe artifact source[{index}] points"
    )
    _finite_number(source.get("last"), field=f"probe artifact source[{index}] last")
    _optional_number(
        source.get("prev_close"), field=f"probe artifact source[{index}] prev_close"
    )
    _finite_number(source.get("high"), field=f"probe artifact source[{index}] high")
    high_time, high_time_verifiable = _probe_extrema_time(
        source.get("high_time"),
        field=f"probe artifact source[{index}] high_time",
    )
    _finite_number(source.get("low"), field=f"probe artifact source[{index}] low")
    low_time, low_time_verifiable = _probe_extrema_time(
        source.get("low_time"),
        field=f"probe artifact source[{index}] low_time",
    )
    _optional_number(source.get("vwap"), field=f"probe artifact source[{index}] vwap")
    _strict_bool(
        source.get("last_above_vwap"),
        field=f"probe artifact source[{index}] last_above_vwap",
    )
    _optional_number(
        source.get("last_vs_low_pct"),
        field=f"probe artifact source[{index}] last_vs_low_pct",
    )
    windows = _mapping(
        source.get("windows"), field=f"probe artifact source[{index}] windows"
    )
    _require_exact_keys(
        windows,
        frozenset({"15m", "30m"}),
        label=f"probe artifact source[{index}] windows",
    )
    parsed_window_end_times: list[time] = []
    for window_name in ("15m", "30m"):
        end_time = _validate_probe_window(
            windows.get(window_name),
            field=f"probe artifact source[{index}] windows[{window_name}]",
        )
        if end_time is not None:
            parsed_window_end_times.append(end_time)
    if parsed_quote_time is not None:
        if any(end_time != parsed_quote_time for end_time in parsed_window_end_times):
            raise ValueError(
                "probe artifact source window end time must match quote_time"
            )
        if high_time is not None and high_time > parsed_quote_time:
            raise ValueError(
                "probe artifact source event time cannot be after quote_time"
            )
        if low_time is not None and low_time > parsed_quote_time:
            raise ValueError(
                "probe artifact source event time cannot be after quote_time"
            )
    if (
        len(parsed_window_end_times) == 2
        and parsed_window_end_times[0] != parsed_window_end_times[1]
    ):
        raise ValueError("probe artifact source windows must share the same end time")
    return (
        canonical,
        {
            "source": canonical,
            "date": source_trade_date,
            "last": source["last"],
            "high": source["high"],
            "low": source["low"],
            # cross_validate 的字段级判定（field_status）要读这三个。生产路径的
            # summarize_source 会带上它们，校验路径缺了，重算结果就必然与 payload
            # 对不上 —— cross_validate 的入参契约必须在两条路径上完全一致，
            # 否则「工件自洽」校验本身就是假的。
            "vwap": source.get("vwap"),
            "last_above_vwap": source.get("last_above_vwap"),
            "windows": source["windows"],
        },
        high_time_verifiable and low_time_verifiable,
    )


def _validate_probe_window(value: Any, *, field: str) -> time | None:
    window = _mapping(value, field=field)
    available = _strict_bool(window.get("available"), field=f"{field} available")
    if not available:
        _require_exact_keys(window, PROBE_WINDOW_UNAVAILABLE_KEYS, label=field)
        _string(window.get("reason"), field=f"{field} reason")
        return None
    # 闭合子集校验：未知键仍然拒绝；量能摘要是可选键（旧工件兼容，
    # 基础键的缺失由下方逐键 coercer 把关）。
    unknown_window_keys = set(window.keys()) - PROBE_WINDOW_KEYS
    if unknown_window_keys:
        raise ValueError(f"{field} has an invalid shape")
    _non_negative_int(window.get("points"), field=f"{field} points")
    start_time = _probe_time(window.get("start_time"), field=f"{field} start_time")
    end_time = _probe_time(window.get("end_time"), field=f"{field} end_time")
    if start_time > end_time:
        raise ValueError(f"{field} start_time must not be after end_time")
    _finite_number(window.get("low"), field=f"{field} low")
    _finite_number(window.get("high"), field=f"{field} high")
    _strict_bool(window.get("made_new_low"), field=f"{field} made_new_low")
    _optional_number(
        window.get("last_vs_window_low_pct"), field=f"{field} last_vs_window_low_pct"
    )
    _optional_number(
        window.get("last_vs_day_low_pct"), field=f"{field} last_vs_day_low_pct"
    )
    _finite_number(window.get("day_low"), field=f"{field} day_low")
    _finite_number(window.get("day_high"), field=f"{field} day_high")
    _optional_number(window.get("vwap"), field=f"{field} vwap")
    _strict_bool(
        window.get("last_above_window_vwap"), field=f"{field} last_above_window_vwap"
    )
    # 可选量能摘要：出现即校验类型，缺失即"证据不存在"。
    _optional_number(window.get("window_volume"), field=f"{field} window_volume")
    _optional_number(window.get("day_volume"), field=f"{field} day_volume")
    _optional_number(
        window.get("window_volume_share"), field=f"{field} window_volume_share"
    )
    _optional_number(
        window.get("last_vs_day_high_pct"), field=f"{field} last_vs_day_high_pct"
    )
    return end_time


def _compact_trade_date(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or len(value) != 8 or not value.isdigit():
        raise ValueError(f"{field} must be YYYYMMDD")
    try:
        parsed = date(int(value[:4]), int(value[4:6]), int(value[6:8]))
    except ValueError as exc:
        raise ValueError(f"{field} must be YYYYMMDD") from exc
    return parsed.strftime("%Y%m%d")


def _aware_timestamp(value: Any, *, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return parsed


def _probe_time(value: Any, *, field: str) -> time:
    token = _string(value, field=field)
    if len(token) != 6 or not token.isdigit():
        raise ValueError(f"{field} must be a HHMMSS time")
    try:
        parsed = time(int(token[:2]), int(token[2:4]), int(token[4:6]))
    except ValueError as exc:
        raise ValueError(f"{field} must be a HHMMSS time") from exc
    if not _is_trading_session_time(parsed):
        raise ValueError(f"{field} must be within a trading session time")
    return parsed


def _probe_extrema_time(value: Any, *, field: str) -> tuple[time | None, bool]:
    token = _string(value, field=field)
    if token == "quote":
        return None, False
    return _probe_time(token, field=field), True


def _is_trading_session_time(value: time) -> bool:
    return (
        MORNING_OPEN <= value <= MORNING_CLOSE
        or AFTERNOON_OPEN <= value <= AFTERNOON_CLOSE
    )


def _mapping(value: Any, *, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be an object")
    return value


def _mapping_list(value: Any, *, field: str) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError(f"{field} must be a list of objects")
    return value


def _canonical_named_source(
    value: Any, *, allowed_sources: frozenset[str], field: str
) -> str:
    token = _string(value, field=field).strip().lower()
    if token not in allowed_sources:
        raise ValueError(f"{field} has an unsupported source")
    return token


def _string(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _strict_bool(value: Any, *, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field} must be boolean")
    return value


def _non_negative_int(value: Any, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _finite_number(value: Any, *, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{field} must be a finite number")
    return number


def _optional_number(value: Any, *, field: str) -> float | None:
    if value is None:
        return None
    return _finite_number(value, field=field)


def _enum(value: Any, choices: frozenset[str] | set[str], *, field: str) -> str:
    token = _string(value, field=field)
    if token not in choices:
        raise ValueError(f"{field} has an unsupported value")
    return token


def _require_exact_keys(
    value: Mapping[str, Any],
    keys: frozenset[str],
    *,
    label: str,
    allow_subset: bool = False,
) -> None:
    actual = set(value.keys())
    if allow_subset:
        if not actual.issubset(keys) or not PROBE_VALIDATION_BASE_KEYS.issubset(actual):
            raise ValueError(f"{label} has an invalid shape")
        return
    if actual != set(keys):
        raise ValueError(f"{label} has an invalid shape")
