"""A-share execution reality: limit moves and T+1 break the stop-loss assumption.

Every sizing calculation upstream assumes the stop can actually be filled at
the invalidation price.  On A-shares that assumption fails in two specific
ways, and both are silent:

- **Limit moves.**  A limit-down day trades at one price.  If the stop sits
  closer than one limit move, the market can gap straight through it: the
  realised loss is the limit move, not the stop distance.  Sizing that divides
  by the stop distance then understates the risk it thinks it is taking.
- **T+1.**  Shares bought today cannot be sold today, so a position opened this
  morning has *no* same-day stop at all.  Its whole first-day move is
  unhedgeable, which on a limit-down day is a full limit move.

The TODO recorded a concrete instance of why this matters: for a main-board
name a single limit-down was 3.9% of equity, so at a 20% risk budget about
5.2 limit-down days exhaust the budget.  That number is computable, and this
module computes it rather than leaving it as an anecdote.

What this module does **not** do is resize anything.  It reports.  Whether a
limit-move-wide worst case should shrink a position is a policy question that
belongs to the caller, and silently shrinking every main-board position by the
full 10% limit would be a far bigger change than the problem being fixed.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


ZERO = Decimal("0")

# Daily price limits by board.  These are the percentages a single day may
# move, so they double as "the loss a stop cannot avoid" when the move is
# against the position.
MAIN_BOARD_LIMIT = Decimal("0.10")
GROWTH_BOARD_LIMIT = Decimal("0.20")
BSE_LIMIT = Decimal("0.30")
ST_LIMIT = Decimal("0.05")

_BOARD_LIMITS = (
    (("688", "689"), GROWTH_BOARD_LIMIT, "star"),
    (("300", "301"), GROWTH_BOARD_LIMIT, "gem"),
    (
        ("43", "83", "87", "88", "92"),
        BSE_LIMIT,
        "bse",
    ),
)

# Two limit moves against a position exhaust a fifth of equity at a main-board
# limit.  Below this many, a run of limit days is an account-level event rather
# than a single-trade one, so it is worth naming separately.
BUDGET_LIMIT_MOVES_WARNING = Decimal("3")


def board_of(ticker: str, *, is_st: bool = False) -> tuple[str, Decimal]:
    """Return ``(board, daily_limit_pct)`` for a bare six-digit ticker.

    ``is_st`` has to be supplied by the caller: the ST flag lives in the
    security's *name*, not in its code, and guessing it from a code would be
    inventing a fact.  Callers that do not know it get the non-ST limit, which
    is the *wider* of the two - erring toward the bigger risk rather than the
    smaller one.
    """
    if not isinstance(ticker, str) or not ticker.strip():
        raise ValueError("ticker must be a non-empty string")
    value = ticker.strip().upper()
    if is_st:
        return "st", ST_LIMIT
    for prefixes, limit, board in _BOARD_LIMITS:
        if value.startswith(prefixes):
            return board, limit
    return "main", MAIN_BOARD_LIMIT


@dataclass(frozen=True)
class ExecutionRisk:
    """Planned risk next to the risk that cannot be avoided.

    Kept as two numbers on purpose.  Collapsing them would hide exactly the gap
    this module exists to expose.
    """

    board: str
    limit_pct: Decimal
    planned_risk_per_share: Decimal
    limit_move_loss_per_share: Decimal
    worst_case_risk_per_share: Decimal
    stop_inside_a_limit_move: bool
    t1_locked: bool
    quantity: int | None = None
    worst_case_total_loss: Decimal | None = None
    limit_moves_to_consume_budget: Decimal | None = None

    @property
    def reason_codes(self) -> tuple[str, ...]:
        codes: list[str] = []
        if self.stop_inside_a_limit_move:
            codes.append("stop_inside_a_limit_move")
        if self.t1_locked:
            codes.append("t1_locked_blocks_same_day_stop")
        if (
            self.limit_moves_to_consume_budget is not None
            and self.limit_moves_to_consume_budget <= BUDGET_LIMIT_MOVES_WARNING
        ):
            codes.append("limit_run_consumes_budget")
        return tuple(codes)

    @property
    def worst_case_exceeds_plan(self) -> bool:
        return self.worst_case_risk_per_share > self.planned_risk_per_share

    @property
    def plan_covers_worst_case(self) -> bool | None:
        """Whether the planned risk budget would have absorbed one limit move.

        ``None`` when no budget or no quantity was supplied - "not checked" is
        not the same answer as "checked and fine".
        """
        if self.limit_moves_to_consume_budget is None:
            return None
        return self.limit_moves_to_consume_budget >= 1

    def to_dict(self) -> dict[str, object]:
        return {
            "board": self.board,
            "limit_pct": str(self.limit_pct),
            "planned_risk_per_share": str(self.planned_risk_per_share),
            "limit_move_loss_per_share": str(self.limit_move_loss_per_share),
            "worst_case_risk_per_share": str(self.worst_case_risk_per_share),
            "stop_inside_a_limit_move": self.stop_inside_a_limit_move,
            "t1_locked": self.t1_locked,
            "quantity": self.quantity,
            "worst_case_total_loss": (
                None
                if self.worst_case_total_loss is None
                else str(self.worst_case_total_loss)
            ),
            "limit_moves_to_consume_budget": (
                None
                if self.limit_moves_to_consume_budget is None
                else str(self.limit_moves_to_consume_budget)
            ),
            "worst_case_exceeds_plan": self.worst_case_exceeds_plan,
            "plan_covers_worst_case": self.plan_covers_worst_case,
            "reason_codes": list(self.reason_codes),
        }


def assess_execution_risk(
    *,
    ticker: str,
    entry: Decimal,
    invalidation: Decimal,
    risk_budget: Decimal | None = None,
    quantity: int | None = None,
    is_st: bool = False,
    t1_locked: bool = False,
) -> ExecutionRisk:
    """Compare the planned stop distance with what a limit move can do.

    Requires ``invalidation < entry`` because the question only makes sense for
    a long: the "loss a stop cannot avoid" is measured downward from entry.

    ``quantity`` matters more than it looks.  Budget consumption is a property
    of the *position*, not of one share: without a quantity the only honest
    answer to "how many limit moves exhaust the budget" is ``None``, because
    dividing a budget by a per-share loss describes a one-share position that
    nobody is trading.  Passing the sized quantity is what turns this into the
    account-level question the TODO was actually asking.
    """
    if not isinstance(entry, Decimal) or entry <= 0:
        raise ValueError("entry must be a positive Decimal")
    if not isinstance(invalidation, Decimal) or invalidation <= 0:
        raise ValueError("invalidation must be a positive Decimal")
    if invalidation >= entry:
        raise ValueError("invalidation must be below entry")
    if risk_budget is not None and risk_budget <= 0:
        raise ValueError("risk_budget must be positive when supplied")
    if quantity is not None and (
        isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0
    ):
        raise ValueError("quantity must be a positive integer when supplied")

    board, limit_pct = board_of(ticker, is_st=is_st)

    planned = entry - invalidation
    # What one adverse limit day costs per share.  A limit-down day trades at
    # the limit, so a stop inside this distance cannot be honoured.
    limit_move_loss = entry * limit_pct
    worst_case = max(planned, limit_move_loss)

    total_loss: Decimal | None = None
    moves_to_consume: Decimal | None = None
    if quantity is not None:
        total_loss = quantity * worst_case
        if risk_budget is not None and total_loss > 0:
            moves_to_consume = risk_budget / total_loss

    return ExecutionRisk(
        board=board,
        limit_pct=limit_pct,
        planned_risk_per_share=planned,
        limit_move_loss_per_share=limit_move_loss,
        worst_case_risk_per_share=worst_case,
        stop_inside_a_limit_move=planned < limit_move_loss,
        t1_locked=t1_locked,
        quantity=quantity,
        worst_case_total_loss=total_loss,
        limit_moves_to_consume_budget=moves_to_consume,
    )


def ticker_of(thscode: str) -> str:
    """The bare six-digit ticker of a ``000001.SH``-style code."""
    if not isinstance(thscode, str) or not thscode.strip():
        raise ValueError("thscode must be a non-empty string")
    return thscode.strip().split(".", 1)[0]


__all__ = [
    "BSE_LIMIT",
    "BUDGET_LIMIT_MOVES_WARNING",
    "GROWTH_BOARD_LIMIT",
    "MAIN_BOARD_LIMIT",
    "ST_LIMIT",
    "ExecutionRisk",
    "assess_execution_risk",
    "board_of",
    "ticker_of",
]
