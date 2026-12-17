"""Lifepath decisions D1-D8, one module per decision.

Each decision is one step: it can be rolled, picked (for Life points), or
otherwise resolved, and is then applied to the shared Character. Decisions
never keep character state of their own; they only hold the pending result of
the current roll/pick while the player confirms, re-rolls sub-events, or makes
choices.

Life point accounting: the controller accumulates `pending_lp` on the decision
as the player pays for picks / column rolls / re-rolls, and passes the total in
data['lp_spent']; apply() charges it exactly once. Because apply(character,
data) is a pure function of the recorded data, the Lifepath controller can
replay history deterministically (undo/serialize).

What a decision supports is declared through the capability mixins in `base`
(Rollable, Pickable, Rerollable, ExtraActions, PresentsChoices, TakesEntryTest),
so a step only implements the behaviour it really has.
"""
from .errors import DecisionError
