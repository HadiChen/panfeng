"""Auditable sector/index and core-symbol synchronization evidence."""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping, Sequence


@dataclass(frozen=True)
class SectorSyncDecision:
    status: str
    sector_code: str
    core_symbols: tuple[str, ...]
    reason_codes: tuple[str, ...]
    evidence_refs: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "sector_code": self.sector_code,
            "core_symbols": list(self.core_symbols),
            "reason_codes": list(self.reason_codes),
            "evidence_refs": list(self.evidence_refs),
        }


def evaluate_sector_sync(
    *,
    sector_code: str,
    sector_stage: str,
    sector_probe: Mapping[str, object] | None,
    core_probes: Sequence[Mapping[str, object]],
    expected_date: str,
) -> SectorSyncDecision:
    """Evaluate same-window sector/core confirmation without inference.

    A daily sector stage can reject a setup, but cannot establish intraday
    synchronization. Synchronization requires a validated sector probe and at
    least one validated core-symbol probe from the same trade date/window.
    """

    refs: list[str] = []
    core_symbols = tuple(
        str(item.get("thscode"))
        for item in core_probes
        if isinstance(item.get("thscode"), str)
    )
    for probe in (sector_probe, *core_probes):
        if (
            probe is not None
            and probe.get("trade_date") == expected_date
            and probe.get("validation") == "available"
        ):
            probe_ref = probe.get("probe_ref")
            if isinstance(probe_ref, str) and probe_ref:
                refs.append(probe_ref)
    if sector_stage == "retreat":
        return SectorSyncDecision(
            "not_synchronized",
            sector_code,
            core_symbols,
            ("sector_retreat",),
            tuple(dict.fromkeys(refs)),
        )
    if sector_probe is None:
        return SectorSyncDecision(
            "unknown",
            sector_code,
            core_symbols,
            ("sector_intraday_probe_missing",),
            tuple(refs),
        )
    if not core_probes:
        return SectorSyncDecision(
            "unknown",
            sector_code,
            core_symbols,
            ("core_intraday_probe_missing",),
            tuple(refs),
        )
    probes = (sector_probe, *core_probes)
    window_identities: list[tuple[object, object]] = []
    for probe in probes:
        if probe.get("trade_date") != expected_date:
            return SectorSyncDecision(
                "unknown",
                sector_code,
                core_symbols,
                ("probe_date_mismatch",),
                tuple(refs),
            )
        if probe.get("validation") != "available":
            return SectorSyncDecision(
                "unknown",
                sector_code,
                core_symbols,
                ("probe_not_dual_source",),
                tuple(refs),
            )
        windows = probe.get("windows")
        if not isinstance(windows, Mapping):
            window_identities.append((None, None))
        else:
            window_identities.append(
                (
                    _window_end(windows.get("15m")),
                    _window_end(windows.get("30m")),
                )
            )
    if len(set(window_identities)) != 1 or window_identities[0] == (None, None):
        return SectorSyncDecision(
            "unknown",
            sector_code,
            core_symbols,
            ("probe_window_mismatch",),
            tuple(dict.fromkeys(refs)),
        )
    statuses = [_probe_status(probe) for probe in probes]
    if any(status is None for status in statuses):
        return SectorSyncDecision(
            "unknown",
            sector_code,
            core_symbols,
            ("probe_path_fields_missing",),
            tuple(dict.fromkeys(refs)),
        )
    sector_status = statuses[0]
    core_statuses = statuses[1:]
    if sector_status and all(core_statuses):
        return SectorSyncDecision(
            "synchronized",
            sector_code,
            core_symbols,
            ("sector_and_core_vwap_path_confirmed",),
            tuple(dict.fromkeys(refs)),
        )
    return SectorSyncDecision(
        "not_synchronized",
        sector_code,
        core_symbols,
        ("sector_or_core_intraday_weakness",),
        tuple(dict.fromkeys(refs)),
    )


def _probe_status(probe: Mapping[str, object]) -> bool | None:
    if probe.get("last_above_vwap") is not True:
        return False if probe.get("last_above_vwap") is False else None
    windows = probe.get("windows")
    if not isinstance(windows, Mapping):
        return None
    for name in ("15m", "30m"):
        window = windows.get(name)
        if not isinstance(window, Mapping) or window.get("made_new_low") is not False:
            return (
                False
                if isinstance(window, Mapping) and window.get("made_new_low") is True
                else None
            )
    return True


def _window_end(value: object) -> object:
    return value.get("end_time") if isinstance(value, Mapping) else None


__all__ = ["SectorSyncDecision", "evaluate_sector_sync"]
