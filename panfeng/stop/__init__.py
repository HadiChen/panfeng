"""Position-level stop-loss decision module (v2.1, design: docs/v2.1/position-stop-decision-module.md).

The v2 chain decides at symbol level (structure_stage / risk_overlay /
action_state).  This package adds the fourth, position-level dimension:

    position_stop_state  ->  position_action

scoped to an explicit role/lot and its ``StopPolicy``.  Nothing here may
overwrite v2's symbol-level ``action_state`` (design §2.1), emit buy points,
or move a structural stop down because of a floating loss (§5 hard rule).
"""
