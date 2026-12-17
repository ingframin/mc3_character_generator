"""The player's posted actions, dispatched onto the lifepath controller.

Every handler returns True when the step was committed and the lifepath moved
on (the caller then redirects), and False when the page should be re-rendered
with the new roll, pick or test result.

Adding an action means adding one handler here and one entry in HANDLERS; the
route does not grow.
"""
from decisions import DecisionError

from .forms import choices_for, read_answers


def roll(lifepath, form) -> bool:
    lifepath.roll_current()
    return False


def option(lifepath, form) -> bool:
    lifepath.claim_option(form.get("option_id"))
    return False


def reroll(lifepath, form) -> bool:
    lifepath.reroll_result(form.get("reroll_id"))
    return False


def extra(lifepath, form) -> bool:
    lifepath.run_extra_action(form.get("extra_id"))
    return False


def test(lifepath, form) -> bool:
    """The iconic career entry test: failing it ends the step."""
    decision = lifepath.current
    outcome = lifepath.run_entry_test(
        choices_for(decision, lifepath.character, form))
    return not outcome["passed"]


def apply(lifepath, form) -> bool:
    decision = lifepath.current
    choices, values = read_answers(decision, lifepath.character, form)
    lifepath.apply_current(choices, values)
    return True


#: action name (in the posted form) -> handler
HANDLERS = {
    "roll": roll,
    "option": option,
    "reroll": reroll,
    "extra": extra,
    "test": test,
    "apply": apply,
}


def dispatch(lifepath, action: str | None, form) -> bool:
    """Run one posted action against the lifepath."""
    handler = HANDLERS.get(action)
    if handler is None:
        raise DecisionError("Unknown action.")
    return handler(lifepath, form)
