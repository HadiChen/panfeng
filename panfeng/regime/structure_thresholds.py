"""Structure-stage thresholds, registered per key.

Same pattern as ``SLOPE_THRESHOLDS`` (``indicators/structure_features.py``):
every numeric caliber the structure classifier uses lives in one registry
instead of being hard-coded inside rules, so a caliber change is a one-line
diff and callers can pass per-strategy overrides without touching the rules
(P2-1 统一参数化 will wire strategy-level configs through this parameter).

Defaults here are the production calibers.  ``classify_structure`` merges an
explicit ``thresholds`` mapping over these defaults; it never mutates the
registry itself.
"""

from __future__ import annotations

STRUCTURE_THRESHOLDS: dict[str, float] = {
    # base_building: how far below MA20 the "围绕 MA20 震荡" band reaches
    # (close >= ma20 * (1 - band)).  A股日线噪声下 1% 过紧——围绕 MA20 的正常
    # 震荡经常落在 1–2% 之间，过窄会让 base 频繁掉出为 unknown；放宽到 1.5%
    # 并叠加"不再持续新低"（见 _is_base_building）防假底。
    "base_building_ma20_band_pct": 0.015,
    # compression_turn strict tier: convergence cap (percent) and per-gap caps
    # (fractions of close).
    "compression_convergence_max": 3.0,
    "compression_ma5_ma20_gap_pct": 0.01,
    "compression_ma20_ma60_gap_pct": 0.03,
    # compression_turn widened tier: admits convergence above the strict cap
    # only when volume is shrinking (近5日均量 < 前5日均量).
    "compression_convergence_widened": 4.5,
    "compression_volume_shrink_max_ratio": 1.0,
    # MA60 deceleration fallback when the previous day's slope is missing:
    # aligned with the setup evaluator's static bound (slope60 > -0.25).
    "ma60_slope_fallback_floor": -0.25,
}

__all__ = ["STRUCTURE_THRESHOLDS"]
