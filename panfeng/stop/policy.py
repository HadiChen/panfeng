"""Stop policy record + adjustments (design §5).

A ``StopPolicy`` is the persisted contract between one holding (role/lot) and
its three risk lines plus confirmation parameters.  Two hard rules from the
design live here:

- **Line ordering** (§5): ``warning_price >= structural_stop > disaster_stop``.
  An inverted stack would let the state machine fire disaster logic above the
  structural line, which is a nonsense verdict, so construction refuses it.
- **No downward drift** (§5 hard rule): after entry the structural stop may be
  adjusted for corporate actions or a pre-defined trailing rule, but never
  *lowered because of a floating loss*.  ``adjust_stop_policy`` records the
  reason plus previous/new value for every change and rejects any downward
  move of ``structural_stop`` outright — the reason text cannot unlock it.

All prices are :class:`~decimal.Decimal`.  Accepting floats here would let
binary representation error enter the very prices the state machine compares
against every five minutes.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal


class StopPolicyError(RuntimeError):
    """A stop policy or adjustment violates the design's hard rules."""


_PRICE_FIELDS = ("warning_price", "structural_stop", "disaster_stop")


@dataclass(frozen=True)
class StopPolicy:
    """Persisted per-holding stop contract (design §5 field list)."""

    stop_policy_id: str
    created_at: str
    setup_type: str
    holding_horizon: str
    warning_price: Decimal
    structural_stop: Decimal
    disaster_stop: Decimal
    breach_atr_factor: Decimal
    reclaim_atr_factor: Decimal
    confirmation_window_minutes: int
    affected_roles: tuple[str, ...]
    thesis_invalidation: str

    def __post_init__(self) -> None:
        if not self.stop_policy_id or not self.stop_policy_id.strip():
            raise StopPolicyError("stop_policy_id 不能为空")
        for name in _PRICE_FIELDS:
            value = getattr(self, name)
            if not isinstance(value, Decimal):
                raise StopPolicyError(
                    f"{name} 必须是 Decimal，拒绝 float 二进制误差进入风险线: {value!r}"
                )
            if value <= 0:
                raise StopPolicyError(f"{name} 必须为正数: {value!r}")
        if not (self.warning_price >= self.structural_stop > self.disaster_stop):
            raise StopPolicyError(
                "风险线必须满足 warning_price >= structural_stop > disaster_stop，"
                f"得到 {self.warning_price} / {self.structural_stop} / {self.disaster_stop}"
            )
        for name in ("breach_atr_factor", "reclaim_atr_factor"):
            value = getattr(self, name)
            if not isinstance(value, Decimal) or value < 0:
                raise StopPolicyError(f"{name} 必须为非负 Decimal: {value!r}")
        if self.confirmation_window_minutes <= 0:
            raise StopPolicyError(
                "confirmation_window_minutes 必须为正（确认窗口必须有限，§8.4）"
            )
        if not self.affected_roles:
            raise StopPolicyError(
                "affected_roles 不能为空：止损动作必须指向明确的持仓角色（§9.3）"
            )
        if not self.thesis_invalidation or not self.thesis_invalidation.strip():
            raise StopPolicyError(
                "thesis_invalidation 不能为空：止损保护的是交易逻辑（§3.1）"
            )


@dataclass(frozen=True)
class StopPolicyAdjustment:
    """Audit record for one policy change (design §5: reason + previous/new)."""

    stop_policy_id: str
    field: str
    previous_value: Decimal
    new_value: Decimal
    reason: str
    adjusted_at: str


def derive_disaster_stop(
    *,
    structural_stop: Decimal,
    atr14: Decimal,
    k: Decimal,
    min_buffer: Decimal,
    max_buffer: Decimal,
) -> Decimal:
    """``disaster_stop = structural_stop - clamp(ATR14 * k, min, max)`` (§5.3).

    The buffer is a *price* distance clamped per instrument, never one fixed
    market-wide percentage (§3.3).
    """
    for name, value in (
        ("structural_stop", structural_stop),
        ("atr14", atr14),
        ("k", k),
        ("min_buffer", min_buffer),
        ("max_buffer", max_buffer),
    ):
        if not isinstance(value, Decimal):
            raise StopPolicyError(f"{name} 必须是 Decimal: {value!r}")
    if min_buffer <= 0 or max_buffer < min_buffer:
        raise StopPolicyError("buffer 边界必须满足 0 < min_buffer <= max_buffer")
    if atr14 < 0 or k < 0:
        raise StopPolicyError("atr14 与 k 必须非负")
    buffer = min(max(atr14 * k, min_buffer), max_buffer)
    disaster = structural_stop - buffer
    if disaster <= 0:
        raise StopPolicyError(
            f"disaster_stop 计算结果非正（{disaster}）：结构线与波动缓冲组合不合理，"
            "应降低仓位或放弃交易，而不是放宽止损（§5.3）"
        )
    return disaster


def adjust_stop_policy(
    policy: StopPolicy,
    *,
    structural_stop: Decimal | None = None,
    warning_price: Decimal | None = None,
    disaster_stop: Decimal | None = None,
    reason: str,
    adjusted_at: str,
) -> tuple[StopPolicy, StopPolicyAdjustment]:
    """Apply one recorded adjustment to a policy (design §5).

    Exactly one line may move per call so the audit record names a single
    field.  A downward ``structural_stop`` is rejected without exception:
    lowering the line because the position is losing is precisely the
    "浮亏下移失效线" the design forbids.  Corporate-action rescaling moves all
    three lines proportionally and is therefore *not* a lowering in price
    terms — callers performing an adjustment for 复权/拆分 must scale every
    line in one new policy rather than nudging one line down.
    """
    if not reason or not reason.strip():
        raise StopPolicyError("调整必须记录原因（§5）")
    if not adjusted_at or not adjusted_at.strip():
        raise StopPolicyError("调整必须记录时间（§5）")

    moves = [
        (name, value)
        for name, value in (
            ("structural_stop", structural_stop),
            ("warning_price", warning_price),
            ("disaster_stop", disaster_stop),
        )
        if value is not None
    ]
    if len(moves) != 1:
        raise StopPolicyError(
            "每次调整必须且只能移动一条风险线，保证审计记录指向单一字段"
        )

    field, new_value = moves[0]
    if not isinstance(new_value, Decimal):
        raise StopPolicyError(f"{field} 新值必须是 Decimal: {new_value!r}")
    previous_value: Decimal = getattr(policy, field)

    if field == "structural_stop" and new_value < previous_value:
        raise StopPolicyError(
            f"禁止下移结构失效线（{previous_value} -> {new_value}）："
            "持仓后不得因浮亏临时下移失效线（§5 硬规则）；"
            "复权/拆分请按比例重建整个 policy，而不是下移单条线"
        )

    if field == "structural_stop":
        new_policy = replace(policy, structural_stop=new_value)
    elif field == "warning_price":
        new_policy = replace(policy, warning_price=new_value)
    else:
        new_policy = replace(policy, disaster_stop=new_value)
    # replace() 重新走 __post_init__，三线排序在新值下重新校验
    record = StopPolicyAdjustment(
        stop_policy_id=policy.stop_policy_id,
        field=field,
        previous_value=previous_value,
        new_value=new_value,
        reason=reason.strip(),
        adjusted_at=adjusted_at.strip(),
    )
    return new_policy, record
