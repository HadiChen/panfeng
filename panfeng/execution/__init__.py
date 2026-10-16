"""Research-only execution layer: paper orders and matching.

Nothing here talks to a broker.  The package exists so the decision chain has
something to hand its intentions to that is *not* the ledger: an order can be
refused with a reason, a fill cannot.  PT-2 (orders) and PT-3 (matching) live
here; the account write-back that consumes them is PT-4.
"""

from .broker import (
    FILL_BASIS_CLOSE,
    FILL_BASIS_NEXT_OPEN,
    SESSIONS_DECIDED_BEFORE_CLOSE,
    Fill,
    FillBatch,
    FillRejection,
    SessionBar,
    match_orders,
)
from .orders import (
    LOT_SIZE,
    SCHEMA_VERSION,
    OrderRejection,
    PaperAccountState,
    PaperOrder,
    PaperOrderBatch,
    PositionState,
    build_paper_orders,
)

__all__ = [
    "FILL_BASIS_CLOSE",
    "FILL_BASIS_NEXT_OPEN",
    "LOT_SIZE",
    "SCHEMA_VERSION",
    "SESSIONS_DECIDED_BEFORE_CLOSE",
    "Fill",
    "FillBatch",
    "FillRejection",
    "OrderRejection",
    "PaperAccountState",
    "PaperOrder",
    "PaperOrderBatch",
    "PositionState",
    "SessionBar",
    "build_paper_orders",
    "match_orders",
]
