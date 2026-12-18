"""Rolling a primary-career column result: age, faction variant, event."""

import tables

from dice import d6, d20

from . import heretic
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
