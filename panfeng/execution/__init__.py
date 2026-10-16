"""Research-only execution layer: paper orders and matching.

Nothing here talks to a broker.  The package exists so the decision chain has
something to hand its intentions to that is *not* the ledger: an order can be
refused with a reason, a fill cannot.  PT-2 (orders) and PT-3 (matching) live
here; the account write-back that consumes them is PT-4.
"""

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
    "LOT_SIZE",
    "SCHEMA_VERSION",
    "OrderRejection",
    "PaperAccountState",
    "PaperOrder",
    "PaperOrderBatch",
    "PositionState",
    "build_paper_orders",
]
