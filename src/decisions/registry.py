"""The decision graph: which step comes after which, and how to build it.

The lifepath is a small state machine, and this module is its single
description: adding a step, or changing its order, is one edit here rather
than one in the controller and another in the replay path.
"""
from typing import Callable

from data_model import Character
from errors import DecisionError

from .base import Decision
from .career_hub import CareerHub
from .d1_attributes import D1Attributes
from .d2_faction_heritage import D2FactionHeritage
from .d7_iconic_career import D7IconicCareer
from .d7_iconic_fail import D7IconicFail
from .d8_final_customisation import D8FinalCustomisation
from .factories import (career_for_faction, d3_for_faction, d4_for_faction,
                        d5_for_faction)

Builder = Callable[[Character, int], Decision]

#: step key -> how to build that step for the character as it stands
BUILDERS: dict[str, Builder] = {
    "d1": lambda character, initial_lp: D1Attributes(initial_lp),
    "d2": lambda character, initial_lp: D2FactionHeritage(),
    "d3": lambda character, initial_lp: d3_for_faction(character.faction),
    "d4": lambda character, initial_lp: d4_for_faction(character.faction),
    "d5": lambda character, initial_lp: d5_for_faction(character.faction),
    "hub": lambda character, initial_lp: CareerHub(),
    "career": lambda character, initial_lp: career_for_faction(
        character.faction, len(character.careers) + 1),
    "iconic": lambda character, initial_lp: D7IconicCareer(),
    "iconic_fail": lambda character, initial_lp: D7IconicFail(),
    "d8": lambda character, initial_lp: D8FinalCustomisation(),
}

#: step key -> the step that always follows it
SUCCESSORS: dict[str, str] = {
    "d1": "d2",
    "d2": "d3",
    "d3": "d4",
    "d4": "d5",
    "d5": "hub",
    "career": "hub",
    "iconic": "hub",
    "iconic_fail": "hub",
}

#: the career hub routes to a career phase, an iconic career or the finish
HUB_TARGETS = ("career", "iconic", "d8")

FIRST_STEP = "d1"
LAST_STEP = "d8"


def build(key: str, character: Character, initial_lp: int) -> Decision:
    """Build one step for the character as it stands now."""
    builder = BUILDERS.get(key)
    if builder is None:
        raise DecisionError(f"Unknown decision key: {key}")
    return builder(character, initial_lp)


def next_key(record: dict, character: Character) -> str | None:
    """The key of the step that follows an applied record (None = finished)."""
    key = record["key"]
    if key == LAST_STEP:
        return None
    if key == "hub":
        target = record["input"]["result"]["target"]
        return target if target in HUB_TARGETS else LAST_STEP
    if key not in SUCCESSORS:
        raise DecisionError(f"Unknown decision key: {key}")
    return SUCCESSORS[key]
