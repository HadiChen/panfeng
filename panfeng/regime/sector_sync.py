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


# 下游真正读取的 probe 字段。日内极值（high/low）不在此列：两个供应商能对
# **同一分钟的同一种极值**给出不同数值（2026-09-23 002185.SZ 的 day high 双方
# 都定位在 14:03:00，tencent 报 18.59、akshare 报 18.62），而收盘价与 VWAP 分毫
# 不差 —— 这是报价精度差异，不是对当日行情的分歧。
#
# 顶层 `cross_validate` 的 status 是 last/high/low 的最严合取，且被
# tests/test_a_share_intraday_probe.py 明确钉住不得放松。所以粒度修正只能落在
# 消费端：这里按被消费字段判定，极值分歧不再连坐，而 vwap / last_above_vwap /
# made_new_low / last 任一分歧照旧阻断（made_new_low 由 low 推导，low 因此在
# 真正影响决策时仍被把关）。
CONSUMED_PROBE_FIELDS: tuple[str, ...] = (
    "last",
    "vwap",
    "last_above_vwap",
    "new_low_15m",
    "new_low_30m",
)


def _probe_consumable(probe: Mapping[str, object]) -> bool:
    """Whether this probe is usable, judged by the fields downstream reads."""

    if probe.get("validation") == "available":
        return True
    field_status = probe.get("field_status")
    if not isinstance(field_status, Mapping):
        return False
    return all(
        field_status.get(field) == "available" for field in CONSUMED_PROBE_FIELDS
    )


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
            and _probe_consumable(probe)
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
    # 2026-12-03：11-05 板块换血时 ``sector_proxy_by_index`` 被整段清退，
    # 配置注释写明「sector_sync 的板块佐证退化为仅 core probe」，但此处仍坚持
    # 必须有 sector_probe，于是 BREAKOUT_FOLLOW 的 required sector_sync 永远是
    # unknown——该形态连同 trend_extension 结构一起在数学上不可达。
    # core-only 模式不是放宽阈值：core 必须同样是同日、同窗口、双源可消费且
    # VWAP 路径确认，并以独立 reason code 标明缺板块代理。
    if sector_probe is None:
        if not core_probes:
            return SectorSyncDecision(
                "unknown",
                sector_code,
                core_symbols,
                ("sector_intraday_probe_missing",),
                tuple(refs),
            )
        probes = core_probes
        core_only = True
    else:
        if not core_probes:
            return SectorSyncDecision(
                "unknown",
                sector_code,
                core_symbols,
                ("core_intraday_probe_missing",),
                tuple(refs),
            )
        probes = (sector_probe, *core_probes)
        core_only = False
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
        if not _probe_consumable(probe):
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
    confirmed = all(statuses)
    if confirmed:
        reason = (
            "sector_core_only_vwap_path_confirmed"
            if core_only
            else "sector_and_core_vwap_path_confirmed"
        )
        return SectorSyncDecision(
            "synchronized",
            sector_code,
            core_symbols,
            (reason,),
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
