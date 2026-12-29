"""PT-5: prove that what the signals said, the orders did, and no more.

The acceptance bar names two failure shapes: "说了没做" (a signal marked
actionable that never became an order) and "做了没说" (a fill that traces to
no signal).  Both are process breaks, not losses, and both must be *named*,
not averaged away.  This module walks every execution plan of a decision
report through the order batch and the fill batch and assigns it exactly one
outcome:

- ``executed``  -- plan → order → fill;
- ``refused``   -- plan → order rejected at sizing, or order refused at the
  broker (T+1, price band, untradable, no bar).  A refusal with a stated
  reason is the system working, not a violation;
- ``violation`` -- everything else: an actionable plan with neither order nor
  rejection, an order that never heard back from the broker, a fill whose
  order id the batch never issued, or an order citing a report that offered
  no such plan.

A T plan (``positive_t``/``inverse_t``) reconciles against both of its leg
orders (``t_buy``/``t_sell``): each leg reports its own outcome under the
plan's action_type, so a half-filled T (say the sell leg filled, the buyback
leg refused for cash) is one executed plus one refused -- stated honestly,
never a violation.

Refusals are expected to be the common case in a quiet market.  Violations
must be zero; the report exists so a human can check that they are.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import json
from typing import Any, Mapping, Sequence

from panfeng.contracts import T_LEG_ACTIONS
from panfeng.execution.broker import FillBatch
from panfeng.execution.orders import PaperOrderBatch, plan_is_fillable

#: A T plan is one signal expressed as two legs; the order layer (with
#: ``expand_t_legs``) projects it into ``t_buy``/``t_sell`` orders.  The
#: reconciler must pair the plan with BOTH legs -- matching them by the plan's
#: own action_type would flag every expanded T round as a process break.
_T_LEG_ORDER_INTENTS = frozenset({"t_buy", "t_sell"})

_ACTION_PLAN_KEYS = frozenset(
    {
        "open",
        "add",
        "hold",
        "reduce",
        "temporary_exit_watch",
        "exit",
        "positive_t",
        "inverse_t",
        "no_action",
    }
)
#: Every action_type the decision layer may legitimately put in an execution
#: plan (``contracts.ActionType``).  ``hold``/``temporary_exit_watch``/``no_action``
#: claim no trade -- the order layer skips them silently, so a reconciliation
#: that raised on them would crash every quiet day.  An *executable* plan of
#: those kinds is still named as a violation: the decision layer never has
#: business marking "hold" as something to execute.


class ReconciliationError(ValueError):
    """The inputs themselves are malformed."""


def _plans_of(report: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The execution plans a report offered, flattened to identity tuples."""

    plans = report.get("execution_plans")
    if plans is None:
        return []
    if not isinstance(plans, Sequence) or isinstance(plans, (str, bytes)):
        raise ReconciliationError("report execution_plans must be a list")
    report_id = report.get("report_id")
    if not isinstance(report_id, str) or not report_id:
        raise ReconciliationError("report_id must be a non-empty string")
    result: list[dict[str, Any]] = []
    for item in plans:
        if not isinstance(item, Mapping):
            raise ReconciliationError("execution plan must be a mapping")
        plan = item.get("plan")
        if not isinstance(plan, Mapping):
            raise ReconciliationError("execution plan must carry a plan mapping")
        action = plan.get("action_type")
        if action not in _ACTION_PLAN_KEYS:
            raise ReconciliationError(f"unknown plan action_type {action!r}")
        result.append(
            {
                "report_id": report_id,
                # The order layer strips symbols on intake; a plan symbol with
                # stray whitespace would otherwise pair with nothing and read
                # as two violations instead of one normalization gap.
                "symbol": (
                    symbol.strip()
                    if isinstance(symbol := item.get("symbol"), str)
                    else symbol
                ),
                "action_type": action,
                "executable": plan.get("executable"),
                # Carried so ``plan_is_fillable`` can recognise the
                # "approved but pending execution" state the order layer fills.
                "reason_codes": plan.get("reason_codes", ()),
            }
        )
    return result


@dataclass(frozen=True)
class ReconciliationReport:
    consistent: bool
    executed: tuple[dict[str, Any], ...]
    refused: tuple[dict[str, Any], ...]
    violations: tuple[dict[str, Any], ...]
    counts: dict[str, int]
    replayed: tuple[dict[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "consistent": self.consistent,
            "executed": list(self.executed),
            "refused": list(self.refused),
            "violations": list(self.violations),
            "counts": dict(self.counts),
            "replayed": list(self.replayed),
        }


def reconcile_round(
    reports: Sequence[Mapping[str, Any]],
    order_batches: Sequence[PaperOrderBatch],
    fill_batches: Sequence[FillBatch],
    *,
    known_transaction_ids: frozenset[str] = frozenset(),
) -> ReconciliationReport:
    """Assign every actionable plan exactly one outcome across the day.

    An order batch that cites a report not being reconciled is rejected
    outright: an order with unknown provenance cannot be reconciled, only
    forgiven, and forgiving is how both failure shapes sneak in.

    ``known_transaction_ids`` are fill ids the ledger has already absorbed
    (an earlier run of this same round).  A replay produces the same
    content-addressed fill again; counting it as newly executed would
    double-count a trade the account booked once, so it is reported under
    ``replayed`` instead -- visible, but not a second outcome.
    """

    report_ids = {report["report_id"] for report in map(_validated_report, reports)}
    orders_by_id: dict[str, Any] = {}
    rejections_by_plan: dict[tuple[str, str, str], Any] = {}
    for batch in order_batches:
        if batch.report_id not in report_ids:
            raise ReconciliationError(
                f"order batch cites report {batch.report_id!r} which is not "
                f"one of the reports being reconciled"
            )
        for order in batch.orders:
            if order.order_id in orders_by_id:
                raise ReconciliationError(
                    f"order id {order.order_id!r} appears in two batches"
                )
            orders_by_id[order.order_id] = order
        for rejection in batch.rejections:
            key = (rejection.report_id, rejection.symbol, rejection.intent)
            if key in rejections_by_plan:
                raise ReconciliationError(
                    f"two order rejections for plan {key!r}; the batch is not "
                    f"one-outcome-per-plan"
                )
            rejections_by_plan[key] = rejection

    fills_by_order: dict[str, list[Any]] = {}
    rejections_by_order: dict[str, Any] = {}
    for fill_batch in fill_batches:
        for fill in fill_batch.fills:
            fills_by_order.setdefault(fill.order_id, []).append(fill)
        for match_rejection in fill_batch.rejections:
            if match_rejection.order_id in rejections_by_order:
                raise ReconciliationError(
                    f"two fill rejections for order {match_rejection.order_id!r}"
                )
            rejections_by_order[match_rejection.order_id] = match_rejection

    executed: list[dict[str, Any]] = []
    refused: list[dict[str, Any]] = []
    violations: list[dict[str, Any]] = []
    replayed: list[dict[str, Any]] = []
    claimed_orders: set[str] = set()
    for report in reports:
        report_id = report["report_id"]
        for plan in _plans_of(report):
            if not plan_is_fillable(plan):
                # A plan the decision layer did not offer for execution owes
                # nothing to the order layer; it is not "说了没做".
                continue
            symbol = plan["symbol"]
            action = plan["action_type"]
            order_rejection = rejections_by_plan.get((report_id, symbol, action))
            if action in T_LEG_ACTIONS:
                orders = [
                    order
                    for order in orders_by_id.values()
                    if order.report_id == report_id
                    and order.symbol == symbol
                    and order.intent in _T_LEG_ORDER_INTENTS
                ]
            else:
                orders = [
                    order
                    for order in orders_by_id.values()
                    if order.report_id == report_id
                    and order.symbol == symbol
                    and order.intent == action
                ]
            if not orders and order_rejection is None:
                violations.append(
                    {
                        "kind": "signal_without_order",
                        "report_id": report_id,
                        "symbol": symbol,
                        "action_type": action,
                    }
                )
                continue
            if not orders:
                # The violation branch above caught "no orders and no
                # rejection", so a rejection must exist here.
                if order_rejection is None:
                    raise AssertionError("order_rejection is None in rejection branch")
                refused.append(
                    {
                        "stage": "order",
                        "report_id": report_id,
                        "symbol": symbol,
                        "action_type": action,
                        "reason_code": order_rejection.reason_code,
                        "propagated_reason_codes": list(
                            order_rejection.propagated_reason_codes
                        ),
                    }
                )
                continue
            for order in orders:
                claimed_orders.add(order.order_id)
                fills = fills_by_order.get(order.order_id, ())
                order_match_rejection = rejections_by_order.get(order.order_id)
                if fills:
                    for fill in fills:
                        entry = {
                            "report_id": report_id,
                            "symbol": symbol,
                            "action_type": action,
                            "order_id": order.order_id,
                            "fill_id": fill.fill_id,
                            "side": fill.side,
                            "quantity": fill.quantity,
                            "cash_impact": str(fill.cash_impact),
                        }
                        if fill.fill_id in known_transaction_ids:
                            replayed.append(entry)
                        else:
                            executed.append(entry)
                elif order_match_rejection is not None:
                    refused.append(
                        {
                            "stage": "match",
                            "report_id": report_id,
                            "symbol": symbol,
                            "action_type": action,
                            "order_id": order.order_id,
                            "reason_code": order_match_rejection.reason_code,
                            "propagated_reason_codes": list(
                                order_match_rejection.propagated_reason_codes
                            ),
                        }
                    )
                else:
                    violations.append(
                        {
                            "kind": "order_without_fill_outcome",
                            "report_id": report_id,
                            "symbol": symbol,
                            "order_id": order.order_id,
                        }
                    )

    for order_id, order in sorted(orders_by_id.items()):
        if order_id not in claimed_orders:
            violations.append(
                {
                    "kind": "order_without_signal",
                    "order_id": order_id,
                    "report_id": order.report_id,
                    "symbol": order.symbol,
                }
            )
    all_fills = [fill for batch in fill_batches for fill in batch.fills]
    for fill in sorted(all_fills, key=lambda fill: fill.fill_id):
        if fill.order_id not in orders_by_id:
            violations.append(
                {
                    "kind": "fill_without_signal",
                    "fill_id": fill.fill_id,
                    "order_id": fill.order_id,
                    "symbol": fill.symbol,
                }
            )

    executed_tuple = tuple(
        sorted(executed, key=lambda item: json.dumps(item, sort_keys=True))
    )
    refused_tuple = tuple(
        sorted(refused, key=lambda item: json.dumps(item, sort_keys=True))
    )
    violations_tuple = tuple(
        sorted(violations, key=lambda item: json.dumps(item, sort_keys=True))
    )
    replayed_tuple = tuple(
        sorted(replayed, key=lambda item: json.dumps(item, sort_keys=True))
    )
    counts = {
        "plans_actionable": sum(
            1
            for report in reports
            for plan in _plans_of(report)
            if plan_is_fillable(plan)
        ),
        "orders": len(orders_by_id),
        "fills": len(all_fills),
        "executed": len(executed_tuple),
        "refused": len(refused_tuple),
        "violations": len(violations_tuple),
        "replayed": len(replayed_tuple),
    }
    return ReconciliationReport(
        consistent=not violations_tuple,
        executed=executed_tuple,
        refused=refused_tuple,
        violations=violations_tuple,
        counts=counts,
        replayed=replayed_tuple,
    )


def _validated_report(report: Mapping[str, Any]) -> Mapping[str, Any]:
    report_id = report.get("report_id")
    if not isinstance(report_id, str) or not report_id:
        raise ReconciliationError("every report must carry a non-empty report_id")
    return report


def reconcile_account_state(
    report: Mapping[str, Any], *, cash_available: Decimal, cash_reserved: Decimal
) -> dict[str, Any] | None:
    """Compare the report's account constraints with the ledger's truth.

    The decision was sized against the report's view of the account; the
    execution settles against the ledger's.  If the two disagree by more than
    a cent, every order built from that report is sized on a fiction, and the
    round must say so instead of executing on it.
    """

    constraints = report.get("account_constraints")
    if not isinstance(constraints, Mapping):
        raise ReconciliationError("report has no account_constraints mapping")
    report_cash = constraints.get("cash_available")
    report_reserved = constraints.get("cash_reserved")
    problems: list[str] = []
    if isinstance(report_cash, str):
        try:
            reported = Decimal(report_cash)
        except ArithmeticError as error:
            raise ReconciliationError(
                f"cash_available is not a decimal: {report_cash!r}"
            ) from error
        if abs(reported - cash_available) > Decimal("0.01"):
            problems.append(
                f"cash_available: report {report_cash} vs ledger {cash_available}"
            )
    else:
        problems.append(
            f"cash_available not stated as a decimal string: {report_cash!r}"
        )
    if isinstance(report_reserved, (str, int, Decimal)) and not isinstance(
        report_reserved, bool
    ):
        if abs(Decimal(str(report_reserved)) - cash_reserved) > Decimal("0.01"):
            problems.append(
                f"cash_reserved: report {report_reserved} vs ledger {cash_reserved}"
            )
    else:
        problems.append(
            f"cash_reserved not stated as a decimal string: {report_reserved!r}"
        )
    if not problems:
        return None
    return {
        "kind": "account_state_mismatch",
        "report_id": report.get("report_id"),
        "problems": problems,
    }
