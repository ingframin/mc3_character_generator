"""Bauhaus lifelong-employment rules for the primary career phases."""

import tables

from .errors import DecisionError


LIFELONG_EMPLOYMENT_ERROR = (
    "Lifelong employment: on later career phases you may only continue "
    "your current career, take the Unemployment Table, or (as a "
    "Reservist) Military (basic)")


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
        prev = None
        for cname in reversed(character.careers):
            if cname != character.iconic_career:
                prev = cname
                break
        while prev is not None and (prev == "Pilgrim" or prev in unemp
                                    or prev == "Unemployed"):
            before = [cn for cn in character.careers[:character.careers.index(prev)]
                      if cn != character.iconic_career]
            prev = before[-1] if before else None
        return prev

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
