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
from decimal import Decimal, ROUND_HALF_UP


class StopPolicyError(RuntimeError):
    """A stop policy or adjustment violates the design's hard rules."""


_PRICE_FIELDS = ("warning_price", "structural_stop", "disaster_stop")
_TRAILING_REFERENCES = frozenset({"ma20", "ma60", "structure"})
_TRAILING_ACTIVATIONS = frozenset({"floating_profit", "above_pressure"})
_PRICE_QUANT = Decimal("0.0001")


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
    trailing_reference: str | None = None
    trailing_activation: str | None = None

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
        if (
            self.trailing_reference is not None
            and self.trailing_reference not in _TRAILING_REFERENCES
        ):
            raise StopPolicyError(
                f"trailing_reference 不合法: {self.trailing_reference!r}"
            )
        if (
            self.trailing_activation is not None
            and self.trailing_activation not in _TRAILING_ACTIVATIONS
        ):
            raise StopPolicyError(
                f"trailing_activation 不合法: {self.trailing_activation!r}"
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


def _quantize_price(value: Decimal) -> Decimal:
    return value.quantize(_PRICE_QUANT, rounding=ROUND_HALF_UP)


def default_trailing_rule(
    holding_horizon: str, *, primary_role: str = "trading_position"
) -> tuple[str, str]:
    """Derive the default trailing stop rule from holding horizon and role."""
    if primary_role == "core_position" or holding_horizon in (
        "core_position",
        "cycle_position",
    ):
        return ("ma60", "floating_profit")
    return ("ma20", "floating_profit")


def evaluate_trailing_stop_raise(
    policy: StopPolicy,
    *,
    current_price: Decimal | None,
    average_cost: Decimal | None,
    trailing_price: Decimal | None,
    atr14: Decimal,
    adjusted_at: str,
    pressure_price: Decimal | None = None,
    reason_detail: str | None = None,
) -> tuple[StopPolicy, tuple[StopPolicyAdjustment, ...]]:
    """Evaluate a monotonic upward trailing stop adjustment.

    Adjustments are strictly ordered: ``warning_price`` first, then
    ``structural_stop``, then ``disaster_stop`` (when raised and still below
    the new structural line) so ``warning_price >= structural_stop > disaster_stop``
    holds at every intermediate step.  Returns ``(policy, ())`` whenever
    inputs are missing or activation criteria are not met (fail-closed).
    """
    if policy.trailing_reference is None:
        return policy, ()
    if (
        current_price is None
        or average_cost is None
        or trailing_price is None
        or current_price <= 0
        or average_cost <= 0
        or trailing_price <= 0
    ):
        return policy, ()
    if current_price <= average_cost:
        return policy, ()
    if policy.trailing_activation == "above_pressure":
        if pressure_price is None or pressure_price <= 0:
            return policy, ()
        if current_price <= pressure_price:
            return policy, ()

    new_structural = _quantize_price(trailing_price)
    if new_structural <= policy.structural_stop:
        return policy, ()
    if new_structural >= current_price:
        return policy, ()

    safe_atr = atr14 if isinstance(atr14, Decimal) and atr14 > 0 else Decimal("0")
    raw_warning = (
        new_structural + safe_atr * Decimal("0.5")
        if safe_atr > 0
        else new_structural * Decimal("1.01")
    )
    target_warning = _quantize_price(max(policy.warning_price, raw_warning))
    if target_warning < new_structural:
        target_warning = new_structural

    try:
        candidate_disaster = derive_disaster_stop(
            structural_stop=new_structural,
            atr14=safe_atr if safe_atr > 0 else new_structural * Decimal("0.02"),
            k=Decimal("1.5"),
            min_buffer=new_structural * Decimal("0.01"),
            max_buffer=new_structural * Decimal("0.05"),
        )
    except StopPolicyError:
        candidate_disaster = new_structural * Decimal("0.97")
    target_disaster = _quantize_price(max(policy.disaster_stop, candidate_disaster))

    reason = f"trailing_stop_raise:{policy.trailing_reference}"
    if reason_detail and reason_detail.strip():
        reason = f"{reason} ({reason_detail.strip()})"

    updated = policy
    adjustments: list[StopPolicyAdjustment] = []

    if target_warning > updated.warning_price:
        updated, adj = adjust_stop_policy(
            updated,
            warning_price=target_warning,
            reason=reason,
            adjusted_at=adjusted_at,
        )
        adjustments.append(adj)

    updated, adj = adjust_stop_policy(
        updated,
        structural_stop=new_structural,
        reason=reason,
        adjusted_at=adjusted_at,
    )
    adjustments.append(adj)

    if (
        target_disaster > updated.disaster_stop
        and target_disaster < updated.structural_stop
    ):
        updated, adj = adjust_stop_policy(
            updated,
            disaster_stop=target_disaster,
            reason=reason,
            adjusted_at=adjusted_at,
        )
        adjustments.append(adj)

    return updated, tuple(adjustments)
