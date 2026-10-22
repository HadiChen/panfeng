"""Holdings-first reporting and monitoring (P1-6).

The report answers about what is already owned before it answers about what
could be bought.  That ordering is not cosmetic: a run that leads with new
opportunities teaches the operator to read the bottom half first, and a
position's risk gets handled after the interesting part.

Two rules are enforced here rather than left to the renderer:

- **Holdings come first and are never crowded out.**  New opportunities are
  capped, and the cap is applied to opportunities only - a busy day of
  candidates cannot push a position out of the report.
- **A missing input is reported as missing.**  Price, moving averages and
  sellable quantities are the fields most likely to be absent, and the danger
  is not the absence itself but a stale value being reused in its place.  Every
  field that could not be sourced is named in ``unknowns``, and a holding with
  unknowns is not executable.

Monitoring is layered by what the position actually is - a long-term lot is
watched on the thesis and the daily structure, a core lot on the MA20/MA60 and
sector, a trading lot on the intraday tape, and a lot bought today on the T+1
unlock, the gap and the invalidation.  Watching everything on every lot would
produce a wall of numbers in which nothing stands out.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from panfeng.portfolio.ledger import PortfolioSnapshot


ZERO = Decimal("0")

# New opportunities are a minority of the report by construction.  Two is the
# documented ceiling: enough to have a choice, not enough to displace the
# holdings section.
DEFAULT_MAX_OPPORTUNITIES = 2


def _monitoring_dimensions(
    *,
    role: str,
    holding_horizon: str,
    locked_quantity: int,
) -> tuple[str, ...]:
    """Which checks apply to this lot, by what the lot is.

    Returned in a fixed order so two runs describe the same position the same
    way; the order is the reading order, longest horizon first.
    """
    dimensions: list[str] = []
    if holding_horizon == "cycle_position":
        dimensions.extend(("research_thesis", "daily_structure"))
    if role == "core_position":
        dimensions.extend(("ma20_ma60", "sector_relative_strength", "top_risk"))
    if role == "trading_position":
        dimensions.extend(("vwap", "ma5", "volume", "intraday_low"))
    if locked_quantity > 0:
        dimensions.extend(("t1_unlock", "gap_risk", "invalidation"))
    return tuple(dimensions)


@dataclass(frozen=True)
class HoldingView:
    """One held lot as the report should describe it.

    Every market-derived field is optional because the honest answer is often
    "we do not have it".  ``unknowns`` says which ones, and ``executable``
    refuses to be true while anything is missing.
    """

    symbol: str
    role: str
    holding_horizon: str
    structure_stage: str | None
    action_type: str
    position_state: str | None
    price: Decimal | None
    cost_per_share: Decimal
    unrealized_pnl: Decimal | None
    total_quantity: int
    sellable_quantity: int
    locked_quantity: int
    ma5: Decimal | None = None
    ma20: Decimal | None = None
    ma60: Decimal | None = None
    key_levels: Mapping[str, str] | None = None
    next_day_scenarios: Mapping[str, object] | None = None
    monitoring: tuple[str, ...] = ()
    unknowns: tuple[str, ...] = ()
    research_only: bool = True
    # 持仓档案（P1-1 TODO:303）：论点/失效位/最后动作。None 即缺席——
    # 没绑论点就不能假装有，缺字段与过期值必须可区分。
    thesis_id: str | None = None
    planned_invalidation: str | None = None
    last_action: str | None = None
    last_action_date: str | None = None
    # v2.1 持仓止损第四维度（设计 §2.1）：只读透传，绝不覆盖 action_state。
    # None 表示止损模块未接线或该轮未产出裁决；data_insufficient 是
    # fail-closed 后的显式状态，两者语义不同（§14）。
    position_stop_state: str | None = None
    position_action: str | None = None
    stop_policy_id: str | None = None
    add_allowed: bool | None = None
    t_allowed: bool | None = None

    @property
    def executable(self) -> bool:
        """Whether this holding may be acted on as presented.

        False when anything needed to act is missing.  A holding the report
        cannot describe is a holding the operator cannot safely act on, and
        claiming otherwise is how a stale price becomes a real order.
        """
        return not self.unknowns

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "role": self.role,
            "holding_horizon": self.holding_horizon,
            "structure_stage": self.structure_stage,
            "action_type": self.action_type,
            "position_state": self.position_state,
            "price": None if self.price is None else str(self.price),
            "cost_per_share": str(self.cost_per_share),
            "unrealized_pnl": (
                None if self.unrealized_pnl is None else str(self.unrealized_pnl)
            ),
            "total_quantity": self.total_quantity,
            "sellable_quantity": self.sellable_quantity,
            "locked_quantity": self.locked_quantity,
            "ma5": None if self.ma5 is None else str(self.ma5),
            "ma20": None if self.ma20 is None else str(self.ma20),
            "ma60": None if self.ma60 is None else str(self.ma60),
            "key_levels": dict(self.key_levels or {}),
            "next_day_scenarios": dict(self.next_day_scenarios or {}),
            "monitoring": list(self.monitoring),
            "unknowns": list(self.unknowns),
            "executable": self.executable,
            "research_only": self.research_only,
            "thesis_id": self.thesis_id,
            "planned_invalidation": self.planned_invalidation,
            "last_action": self.last_action,
            "last_action_date": self.last_action_date,
            "position_stop_state": self.position_stop_state,
            "position_action": self.position_action,
            "stop_policy_id": self.stop_policy_id,
            "add_allowed": self.add_allowed,
            "t_allowed": self.t_allowed,
        }


def _decimal_or_none(value: object) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    return None


def build_holding_view(
    snapshot: PortfolioSnapshot,
    *,
    symbol: str,
    action: Mapping[str, Any] | None = None,
    evidence: Mapping[str, Any] | None = None,
    profile: Mapping[str, Any] | None = None,
    stop_ruling: Mapping[str, Any] | None = None,
) -> HoldingView:
    """Describe one held symbol for the report.

    ``action`` is the decision the pipeline already published for this symbol
    (it is not re-derived here - the report serialises a decision, it does not
    make one).  ``evidence`` carries market fields the caller sourced from the
    frozen inputs: ``price``, ``ma5``, ``ma20``, ``ma60``.  ``profile`` carries
    the persisted position file (P1-1 TODO:303): ``thesis_id``,
    ``planned_invalidation``, ``last_action``, ``last_action_date`` - absent
    keys stay ``None`` rather than being defaulted.
    """
    position = snapshot.position(symbol)
    if position is None:
        raise ValueError(f"no held position for {symbol}")

    action = action or {}
    evidence = evidence or {}

    # The lots carry their own role and horizon; taking the most protected one
    # matches what the position gate does, so the report and the decision
    # cannot disagree about what kind of lot this is.
    lots = position.lots
    roles = {lot.role for lot in lots}
    core = "core_position"
    role = core if core in roles else sorted(roles)[0] if roles else "trading_position"
    horizons = {lot.holding_horizon for lot in lots}
    for candidate in ("cycle_position", "swing_position", "tactical_position"):
        if candidate in horizons:
            horizon = candidate
            break
    else:
        horizon = "swing_position"

    sellable = position.sellable_quantity
    locked = position.locked_quantity
    monitoring = _monitoring_dimensions(
        role=role,
        holding_horizon=horizon,
        locked_quantity=locked,
    )

    # Which fields matter depends on what the lot is, so "unknown" does too.
    # A missing MA20 is a gap for a core lot and irrelevant for a tactical one;
    # flagging it either way would train the operator to ignore the list.
    unknowns: list[str] = []

    price = _decimal_or_none(evidence.get("price"))
    if price is None:
        unknowns.append("price_missing")

    ma5 = _decimal_or_none(evidence.get("ma5"))
    if "ma5" in monitoring and ma5 is None:
        unknowns.append("ma5_missing")

    ma20 = _decimal_or_none(evidence.get("ma20"))
    ma60 = _decimal_or_none(evidence.get("ma60"))
    if "ma20_ma60" in monitoring:
        if ma20 is None:
            unknowns.append("ma20_missing")
        if ma60 is None:
            unknowns.append("ma60_missing")

    if "vwap" in monitoring and _decimal_or_none(evidence.get("vwap")) is None:
        unknowns.append("vwap_missing")

    structure_stage = evidence.get("structure_stage")
    if not isinstance(structure_stage, str) or not structure_stage:
        structure_stage = None
        unknowns.append("structure_stage_missing")

    total_cost = sum((lot.cost for lot in lots), ZERO)
    quantity = position.total_quantity
    cost_per_share = (total_cost / quantity) if quantity else ZERO
    unrealized = None
    if price is not None:
        unrealized = price * quantity - total_cost

    return HoldingView(
        symbol=symbol,
        role=role,
        holding_horizon=horizon,
        structure_stage=structure_stage,
        action_type=str(action.get("action_type") or "no_action"),
        position_state=(
            action.get("position_state")
            if isinstance(action.get("position_state"), str)
            else None
        ),
        price=price,
        cost_per_share=cost_per_share,
        unrealized_pnl=unrealized,
        total_quantity=quantity,
        sellable_quantity=sellable,
        locked_quantity=locked,
        ma5=ma5,
        ma20=ma20,
        ma60=ma60,
        key_levels={
            str(key): str(value)
            for key, value in (action.get("key_levels") or {}).items()
        }
        if isinstance(action.get("key_levels"), Mapping)
        else {},
        next_day_scenarios=(
            dict(action["next_day_scenarios"])
            if isinstance(action.get("next_day_scenarios"), Mapping)
            else None
        ),
        monitoring=monitoring,
        unknowns=tuple(unknowns),
        thesis_id=_profile_text(profile, "thesis_id"),
        planned_invalidation=_profile_text(profile, "planned_invalidation"),
        last_action=_profile_text(profile, "last_action"),
        last_action_date=_profile_text(profile, "last_action_date"),
        position_stop_state=(
            stop_ruling.get("position_stop_state")
            if isinstance(stop_ruling, Mapping)
            else None
        ),
        position_action=(
            stop_ruling.get("position_action")
            if isinstance(stop_ruling, Mapping)
            else None
        ),
        stop_policy_id=(
            stop_ruling.get("stop_policy_id")
            if isinstance(stop_ruling, Mapping)
            else None
        ),
        add_allowed=(
            stop_ruling.get("add_allowed") if isinstance(stop_ruling, Mapping) else None
        ),
        t_allowed=(
            stop_ruling.get("t_allowed") if isinstance(stop_ruling, Mapping) else None
        ),
    )


def _profile_text(profile: Mapping[str, Any] | None, field: str) -> str | None:
    if not isinstance(profile, Mapping):
        return None
    value = profile.get(field)
    return value if isinstance(value, str) and value else None


def order_report(
    *,
    holdings: Sequence[HoldingView],
    opportunities: Sequence[Mapping[str, Any]],
    max_opportunities: int = DEFAULT_MAX_OPPORTUNITIES,
) -> dict[str, Any]:
    """Assemble the report with holdings first and opportunities capped.

    The cap applies to opportunities only.  A day with twenty candidates does
    not get to shorten the holdings section, because that section is about risk
    already taken rather than risk being considered.
    """
    if isinstance(max_opportunities, bool) or not isinstance(max_opportunities, int):
        raise ValueError("max_opportunities must be an integer")
    if max_opportunities < 0:
        raise ValueError("max_opportunities must not be negative")

    kept = list(opportunities)[:max_opportunities]
    suppressed = max(0, len(opportunities) - len(kept))
    return {
        "holdings": [view.to_dict() for view in holdings],
        "holdings_with_unknowns": [
            view.symbol for view in holdings if not view.executable
        ],
        "opportunities": kept,
        "suppressed_opportunities": suppressed,
        "research_only": True,
    }


__all__ = [
    "DEFAULT_MAX_OPPORTUNITIES",
    "HoldingView",
    "build_holding_view",
    "order_report",
]
