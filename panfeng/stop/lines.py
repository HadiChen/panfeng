"""Three-tier risk line resolution (design §5).

Every position plan keeps three lines with distinct duties:

- ``warning_price``    — short-term rhythm damaged; stop adding risk (§5.1).
- ``structural_stop``  — the trade logic itself is broken (§5.2).
- ``disaster_stop``    — gap / fast-crash / liquidity risk beyond structure (§5.3).

Resolution of the structural stop follows the design priority (§5.2):

    1. ``planned_invalidation`` recorded before entry
    2. the setup's platform low / breakout level / pattern invalidation
    3. the horizon-matched MA20/MA60 or recent structural low

If none of the three exists the caller must not invent one: resolving fails
closed with :class:`RiskLineError`.  A position without a structural stop is a
position without a defined risk, and pretending otherwise would let the state
machine emit pseudo-precise exit prices.
"""

from __future__ import annotations

from decimal import Decimal


class RiskLineError(RuntimeError):
    """A required risk line cannot be derived from trusted inputs."""


def _check_price(value: Decimal | None, name: str) -> Decimal | None:
    if value is None:
        return None
    if not isinstance(value, Decimal):
        raise RiskLineError(
            f"{name} 必须是 Decimal，拒绝 float 二进制误差进入风险线: {value!r}"
        )
    if value <= 0:
        raise RiskLineError(f"{name} 必须为正数: {value!r}")
    return value


def resolve_structural_stop(
    *,
    planned_invalidation: Decimal | None,
    setup_invalidation: Decimal | None,
    horizon_reference: Decimal | None,
) -> Decimal:
    """Pick the structural stop by design priority (§5.2).

    The first trusted source wins; lower-priority sources never override it.
    All three missing is fail-closed — there is no sensible default for the
    price at which a trade idea is proven wrong.
    """
    planned = _check_price(planned_invalidation, "planned_invalidation")
    setup = _check_price(setup_invalidation, "setup_invalidation")
    horizon = _check_price(horizon_reference, "horizon_reference")
    if planned is not None:
        return planned
    if setup is not None:
        return setup
    if horizon is not None:
        return horizon
    raise RiskLineError(
        "结构失效线三来源（planned_invalidation / setup 失效位 / 周期参考位）全部缺失，"
        "fail-closed：不得伪造止损价"
    )
