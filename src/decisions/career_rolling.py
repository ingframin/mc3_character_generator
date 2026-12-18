"""Rolling a primary-career column result: age, faction variant, event."""

import tables

from dice import d6, d20
from errors import DecisionError

from . import heretic
from .base import event_table_options
from .event_mech import resolve_mech_random
from .career_variants import CareerVariants


class CareerRoller:
    """Builds the decision result dict for a rolled/picked career row.
    All random parts (age dice, sub-career rolls, 2d20 event, Mishima
    persecution) are rolled here and stored in the result so replay
    stays deterministic."""

    @classmethod
    def with_events(cls, resolved: dict, character) -> dict:
        resolved = dict(resolved)
        resolved["age_years"] = d6() + 1
        CareerVariants.resolve(character, resolved)
        if character.free:
            # the free method: the career event is picked from its table as
            # a pending pick; age and sub-career dice roll here as usual
            resolved["stage"] = "event"
            return resolved
        resolved.update(cls.roll_event(character, resolved))
        return resolved

    @staticmethod
    def roll_event(character, resolved: dict) -> dict:
        """Roll the 2d20 faction career event for a career phase."""
        return CareerRoller.event_for(character, resolved, d20() + d20())

    @staticmethod
    def event_for(character, resolved: dict, ev_roll: int) -> dict:
        """The career event for an already-rolled 2d20, pre-resolving random
        mech parts against `resolved` (age dice). Shared by the primary-career
        roll, its event re-roll and the iconic career's post-test event."""
        ev = tables.career_event_for(ev_roll, character.event_faction)
        out = {"event_roll": ev_roll, "event": ev["event"],
               "event_effects": ev["effects"]}
        mech = ev.get("mech") or {}
        if mech:
            out["event_mech"] = resolve_mech_random(mech, resolved)
        if character.faction == "Mishima":
            out["persecution_roll"] = d20()
        out.update(heretic.career_events(character))
        return out


# ---------------------------------------------------------------------------
# The free method: a career event picked from its full table
# ---------------------------------------------------------------------------

def career_event_options(character) -> list[dict]:
    """The career event table of the character's event faction as options."""
    return event_table_options(tables.career_event_table(character.event_faction))


def pick_career_event(result: dict, character, option_id: str) -> None:
    """Resolve a picked career event option into a decision result.

    The random parts (mech dice, persecution, the Heretic parity check) roll
    here and are stored in the result, so replay stays exact; the stage
    marker is cleared once the event is chosen."""
    kind, _, raw = option_id.partition("|")
    if kind != "event" or not raw.isdigit():
        raise DecisionError(f"Unknown career event: {option_id}")
    roll = int(raw)
    for key in ("event_roll", "event", "event_effects", "event_mech",
                "persecution_roll"):
        result.pop(key, None)
    result.update(CareerRoller.event_for(character, result, roll))
    result.pop("stage", None)
