"""D7IconicFail."""
from .base import Decision


class D7IconicFail(Decision):
    """Records Life points lost on a failed iconic entry test."""

    key = "iconic_fail"
    title = "Iconic Career: failed entry test"

    def apply(self, character, data: dict):
        character.spend_lp(data["result"]["lp_spent"], "failed iconic entry test")
        character.log("Failed an Iconic Career entry test; "
                      "you enter a Primary Career instead.")
