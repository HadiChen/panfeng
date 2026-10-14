"""Intraday support layering.

TODO P0-5:191 — 日内支撑按 VWAP、窗口 VWAP、MA5/MA20、平台/前高、成交密集区
分层；状态分为 confirmed、testing、broken，必须由价格停止失速及成交量/VWAP
等不同证据确认。

设计文档（docs/v2/slope-regime-classifier.md 第六节）的语义来源：

- 日内支撑不是单点，而是一层层支撑带；判断先看大方向，再看盘中是否真的
  止跌。窗口 VWAP / 当日 VWAP 是最重要的盘中分界线，MA5 是趋势票主操作
  线，MA20 是第二道防线。
- 确认型支撑至少需要两类证据，其中价格停止失速是核心；没有止跌确认的
  "支撑"只是看起来像支撑。
- 本模块只输出分层状态与证据引用，**不改动作**：决策语义由 setup 必需
  条件与风险覆盖层承担（批次 4 边界：盘中走弱进风险覆盖/持仓动作层）。

五层（缺参考位的层缺席——不伪造）：

- ``vwap``                 当日双源一致 VWAP（上游投影的 ``intraday_vwap``）
- ``window_vwap``          30m 窗口双源一致 VWAP（probe 窗口摘要）
- ``ma5_ma20``             MA5/MA20 合成一层，取离现价更近的一条
                           （``reference_line`` 记录实际取的是哪条）
- ``platform_prior_high``  平台/前高（突破后回踩的支撑，``prior_high_20``）
- ``dense_zone``           成交密集区下沿（``chip_dense_zone_low``）

三态（每层独立，容差 ``SUPPORT_BAND_PCT``）：

- ``broken``    价格跌破参考位超过容差——支撑失效
- ``confirmed`` 未破，且价格停止失速（15m 与 30m 均不再创新低）且
                VWAP/成交量至少一族佐证（站回 VWAP 或缩量回踩）
- ``testing``   其余：回踩进容差带未确认，或价在上方但止跌/佐证缺失

fail-closed：缺 ``price`` 或无任何可评估层 → ``status="unknown"``；
缺创新低证据无法证明停止失速，缺 VWAP/成交量两族无法佐证——都只能
``testing``，不得升 ``confirmed``。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from numbers import Real

from panfeng.regime.acceleration import UNKNOWN

#: 层容差：现价进入参考位上下该百分比内视为"正在测试该层"。
SUPPORT_BAND_PCT = 0.5

CONFIRMED = "confirmed"
TESTING = "testing"
BROKEN = "broken"


@dataclass(frozen=True)
class IntradaySupportLevel:
    """One support layer with its state and the evidence behind that state."""

    name: str
    state: str
    reference: float
    distance_pct: float
    reference_line: str | None = None
    reason_codes: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "name": self.name,
            "state": self.state,
            "reference": self.reference,
            "distance_pct": self.distance_pct,
            "reason_codes": list(self.reason_codes),
        }
        if self.reference_line is not None:
            payload["reference_line"] = self.reference_line
        return payload


@dataclass(frozen=True)
class IntradaySupportAssessment:
    """Layered intraday support plus the evidence families that were usable."""

    price: float | None
    levels: tuple[IntradaySupportLevel, ...]
    evidence_families: tuple[str, ...]

    @property
    def status(self) -> str:
        return "assessed" if self.levels else UNKNOWN

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "status": self.status,
            "evidence_families": list(self.evidence_families),
            "levels": [level.to_dict() for level in self.levels],
        }
        if self.price is not None:
            payload["price"] = self.price
        return payload


def assess_intraday_support(
    *,
    price: object,
    vwap: object = None,
    window_vwap: object = None,
    ma5: object = None,
    ma20: object = None,
    platform_prior_high: object = None,
    dense_zone_low: object = None,
    new_low_15m: object = None,
    new_low_30m: object = None,
    last_above_vwap: object = None,
    volume_ratio_5: object = None,
) -> IntradaySupportAssessment:
    """Layer intraday support from daily and dual-source-agreed intraday facts.

    Every input is keyword-only and optional: a layer whose reference is
    missing is absent from the result rather than defaulted, and missing
    evidence never reads as "no risk" (fail-closed).
    """

    current = _finite(price)
    if current is None:
        return IntradaySupportAssessment(price=None, levels=(), evidence_families=())

    # 证据族（TODO/设计文档：至少两类，价格停止失速是核心）。
    low_15 = _strict_bool(new_low_15m)
    low_30 = _strict_bool(new_low_30m)
    decelerated = low_15 is False and low_30 is False
    above_vwap = _strict_bool(last_above_vwap)
    ratio = _finite(volume_ratio_5)
    volume_shrinking = ratio is not None and ratio < 1.0
    corroborated = decelerated and (above_vwap is True or volume_shrinking)

    families: list[str] = []
    if decelerated:
        families.append("deceleration")
    if above_vwap is True:
        families.append("vwap")
    if volume_shrinking:
        families.append("volume")

    levels = [
        level
        for level in (
            _layer(
                "vwap",
                _finite(vwap),
                None,
                current,
                corroborated,
                low_15,
                low_30,
                above_vwap,
                ratio,
            ),
            _layer(
                "window_vwap",
                _finite(window_vwap),
                None,
                current,
                corroborated,
                low_15,
                low_30,
                above_vwap,
                ratio,
            ),
            _ma_layer(
                _finite(ma5),
                _finite(ma20),
                current,
                corroborated,
                low_15,
                low_30,
                above_vwap,
                ratio,
            ),
            _layer(
                "platform_prior_high",
                _finite(platform_prior_high),
                None,
                current,
                corroborated,
                low_15,
                low_30,
                above_vwap,
                ratio,
            ),
            _layer(
                "dense_zone",
                _finite(dense_zone_low),
                None,
                current,
                corroborated,
                low_15,
                low_30,
                above_vwap,
                ratio,
            ),
        )
        if level is not None
    ]
    return IntradaySupportAssessment(
        price=current,
        levels=tuple(levels),
        evidence_families=tuple(families),
    )


def _layer(
    name: str,
    reference: float | None,
    reference_line: str | None,
    price: float,
    corroborated: bool,
    low_15: bool | None,
    low_30: bool | None,
    above_vwap: bool | None,
    volume_ratio: float | None,
) -> IntradaySupportLevel | None:
    if reference is None or reference <= 0:
        return None
    distance_pct = (price - reference) / reference * 100.0
    reasons: list[str] = []
    if distance_pct < -SUPPORT_BAND_PCT:
        state = BROKEN
        reasons.append("price_below_reference")
    elif corroborated:
        state = CONFIRMED
        if -SUPPORT_BAND_PCT <= distance_pct <= SUPPORT_BAND_PCT:
            reasons.append("price_testing_reference_held")
        else:
            reasons.append("price_above_reference")
    else:
        state = TESTING
        if -SUPPORT_BAND_PCT <= distance_pct <= SUPPORT_BAND_PCT:
            reasons.append("price_within_band")
        else:
            reasons.append("price_above_reference")
    reasons.extend(_evidence_reasons(low_15, low_30, above_vwap, volume_ratio))
    return IntradaySupportLevel(
        name=name,
        state=state,
        reference=reference,
        distance_pct=distance_pct,
        reference_line=reference_line,
        reason_codes=tuple(reasons),
    )


def _ma_layer(
    ma5: float | None,
    ma20: float | None,
    price: float,
    corroborated: bool,
    low_15: bool | None,
    low_30: bool | None,
    above_vwap: bool | None,
    volume_ratio: float | None,
) -> IntradaySupportLevel | None:
    """MA5/MA20 as one layer: the line nearest price is the live support."""

    candidates = [
        (value, line)
        for value, line in ((ma5, "ma5"), (ma20, "ma20"))
        if value is not None
    ]
    if not candidates:
        return None
    reference, line = min(candidates, key=lambda item: abs(price - item[0]))
    return _layer(
        "ma5_ma20",
        reference,
        line,
        price,
        corroborated,
        low_15,
        low_30,
        above_vwap,
        volume_ratio,
    )


def _evidence_reasons(
    low_15: bool | None,
    low_30: bool | None,
    above_vwap: bool | None,
    volume_ratio: float | None,
) -> list[str]:
    reasons: list[str] = []
    if low_15 is False and low_30 is False:
        reasons.append("deceleration_confirmed")
    elif low_15 is None or low_30 is None:
        reasons.append("deceleration_evidence_missing")
    else:
        reasons.append("deceleration_unconfirmed")
    if above_vwap is True:
        reasons.append("vwap_reclaimed")
    elif above_vwap is None:
        reasons.append("vwap_evidence_missing")
    if volume_ratio is not None and volume_ratio < 1.0:
        reasons.append("volume_shrinking")
    elif volume_ratio is None:
        reasons.append("volume_evidence_missing")
    return reasons


def _finite(value: object) -> float | None:
    if (
        value is None
        or value == UNKNOWN
        or isinstance(value, bool)
        or not isinstance(value, Real)
    ):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def _strict_bool(value: object) -> bool | None:
    return value if isinstance(value, bool) else None
