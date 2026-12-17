"""D7IconicFail."""

from .base import Decision


def fail_notice(result: dict) -> str:
    """The player-facing message for a failed iconic entry test.

    Built from the recorded result so replay and undo reproduce the same
    wording: the career, the test roll and what happens next.
    """
    career = result.get("career") or "the Iconic Career"
    test = result.get("test") or {}
    lp_spent = result.get("lp_spent", 0)
    if test:
        detail = (f"{test['skill']} TN {test['tn']} against D{test['difficulty']}: "
                  f"rolled {test['dice']}, {test['successes']} successes")
    else:
        detail = "the entry test"
    message = (f"Failed the entry test for {career} ({detail}). "
               "You enter a Primary Career instead")
    if lp_spent:
        message += f"; the {lp_spent} Life point(s) spent on the test are lost."
    else:
        message += "."
    return message


class D7IconicFail(Decision):
    """Records Life points lost on a failed iconic entry test."""

    key = "iconic_fail"
    title = "Iconic Career: failed entry test"

    def apply(self, character, data: dict):
        character.spend_lp(data["result"]["lp_spent"], "failed iconic entry test")
        character.log(fail_notice(data["result"]))
