"""The rule error shared by the model, the rules engine and the frontend.

This is a leaf module on purpose: `data_model` may raise a rule error without
depending on the decisions package, and the user interface may catch one
without knowing which decision raised it.
"""


class DecisionError(Exception):
    """Rule violation; the message is shown to the player."""


def not_enough_life_points(available: int, reason: str) -> DecisionError:
    """The one wording for "you cannot afford this"."""
    return DecisionError(f"Not enough Life points ({available} left) for {reason}")
