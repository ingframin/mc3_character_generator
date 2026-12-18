"""Career history and the Bauhaus lifelong-employment rules."""

import tables
from errors import DecisionError


LIFELONG_EMPLOYMENT_ERROR = (
    "Lifelong employment: on later career phases you may only continue "
    "your current career, take the Unemployment Table, or (as a "
    "Reservist) Military (basic)")


def last_primary(character, skipped=("Unemployed",)) -> str | None:
    """The character's most recent career that still counts.

    Skips the iconic career and any name in `skipped`, so a career phase that
    only recorded unemployment or a Pilgrim year reads as the career before it.
    Each faction passes the names its own source book records as non-careers.
    """
    skip = set(skipped) | {character.iconic_career}
    for name in reversed(character.careers):
        if name not in skip:
            return name
    return None


class BauhausEmployment:
    """State rules for a Bauhauser's later career phases: from the 2nd
    phase on, only continuing the current Primary Career (or unemployment /
    free Military) is allowed, unless fired or returning from
    Pilgrim/Student unemployment."""

    @staticmethod
    def prev_career(character) -> str | None:
        """The Primary Career a Bauhauser must continue on later phases:
        the last primary career, skipping unemployment/Pilgrim phases."""
        unemp = set(tables.unemployment_bauhaus()["variants"].keys())
        return last_primary(character, {"Pilgrim", "Unemployed"} | unemp)

    @staticmethod
    def had_unemployment(character) -> bool:
        unemp = set(tables.unemployment_bauhaus()["variants"].keys())
        return any(c == "Unemployed" or c in unemp for c in character.careers)

    @classmethod
    def locked(cls, character) -> bool:
        if character.faction != "Bauhaus" or len(character.careers) < 1:
            return False
        prev = cls.prev_career(character)
        return prev is not None and prev not in character.bauhaus.fired_careers

    @classmethod
    def reject_if_locked(cls, character):
        if cls.locked(character):
            raise DecisionError(LIFELONG_EMPLOYMENT_ERROR)
