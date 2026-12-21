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
    stays deterministic. The event roll rerolls events the character
    already had: a career event never happens twice in one lifepath.

    Under the optional per-year rule (character.event_per_year) a career
    rolls one full event per year spent in it: the first event keeps the
    flat result keys, the further events go to result["additional_events"]."""

    @classmethod
    def with_events(cls, resolved: dict, character) -> dict:
        resolved = dict(resolved)
        resolved["age_years"] = d6() + 1
        CareerVariants.resolve(character, resolved)
        if character.free:
            # the free method: the career event is picked from its table as
            # a pending pick; age and sub-career dice roll here as usual.
            # Under the per-year rule one event is picked per year spent.
            resolved["stage"] = "event"
            if character.event_per_year:
                resolved["event_count"] = resolved["age_years"]
            return resolved
        if character.event_per_year:
            # one full event per year spent in the career; the count is
            # snapshotted before the events' own age effects mutate it
            count = resolved["age_years"]
            resolved.update(cls.roll_events(character, resolved, count))
        else:
            resolved.update(cls.roll_event(character, resolved))
        return resolved

    @staticmethod
    def roll_event(character, resolved: dict, roll=None, used=None,
                   with_heretic: bool = True) -> dict:
        """Roll the 2d20 faction career event for a career phase.

        A career event never happens twice in one lifepath: a roll whose
        event the character already had is rerolled until a fresh event
        comes up. Events are compared by their text, so the same number on
        a different faction's table (a different event) stays allowed, while
        two numbers of one table row (one event) count as the same event.
        `roll` supplies the 2d20 sum; the iconic career passes its own dice.
        `used` overrides the character's own event history (the per-year
        rule shares one set across a career's events); `with_heretic` is
        false for a career's later events (the Heretic parity check belongs
        to the career phase). The loop is bounded — loaded dice that keep
        repeating old events get their last roll accepted."""
        if roll is None:
            def roll():
                return d20() + d20()
        if used is None:
            used = set(character.used_career_events)
        for _ in range(100):  # bounded; practically always resolves at once
            ev_roll = roll()
            event = tables.career_event_for(ev_roll, character.event_faction)
            if event["event"] not in used:
                return CareerRoller.event_for(character, resolved, ev_roll,
                                              with_heretic)
        return CareerRoller.event_for(character, resolved, ev_roll,
                                      with_heretic)

    @classmethod
    def roll_events(cls, character, resolved: dict, count: int = 1,
                    roll=None) -> dict:
        """Roll `count` career events (the per-year rule: one full event per
        year spent in the career). The first event takes the flat result
        keys, as before; the rest go to ["additional_events"]. The events of
        one career never repeat each other (one shared used set), and the
        Heretic parity check rolls once per career, with the first event."""
        used = set(character.used_career_events)
        out: dict = {}
        additional = []
        for index in range(max(1, count)):
            event = cls.roll_event(character, resolved, roll, used,
                                   with_heretic=index == 0)
            used.add(event["event"])
            if index == 0:
                out.update(event)
            else:
                additional.append(event)
        if additional:
            out["additional_events"] = additional
        return out

    @staticmethod
    def event_for(character, resolved: dict, ev_roll: int,
                  with_heretic: bool = True) -> dict:
        """The career event for an already-rolled 2d20, pre-resolving random
        mech parts against `resolved` (age dice). Shared by the primary-career
        roll, its event re-roll and the iconic career's post-test event.
        `with_heretic` is false for a career's later events: the Heretic
        parity check belongs to the career phase, not to each year."""
        ev = tables.career_event_for(ev_roll, character.event_faction)
        out = {"event_roll": ev_roll, "event": ev["event"],
               "event_effects": ev["effects"]}
        mech = ev.get("mech") or {}
        if mech:
            out["event_mech"] = resolve_mech_random(mech, resolved)
        if character.faction == "Mishima":
            out["persecution_roll"] = d20()
        if with_heretic:
            out.update(heretic.career_events(character))
        return out


# ---------------------------------------------------------------------------
# The free method: a career event picked from its full table
# ---------------------------------------------------------------------------

def career_event_options(character) -> list[dict]:
    """The career event table of the character's event faction as options."""
    return event_table_options(tables.career_event_table(character.event_faction))


def event_views(result: dict) -> list[dict]:
    """The result's career events as dicts with the flat event keys: the
    result itself for the first event, then each entry of
    result["additional_events"] (the per-year rule's later events; empty
    for results recorded without it)."""
    views = [result] if result.get("event_roll") is not None else []
    return views + list(result.get("additional_events") or [])


def event_choice_name(base: str, index: int) -> str:
    """The choices key of an event's player choice: the plain name for the
    first event, suffixed with the event number for the per-year rule's
    later events (trial_outcome, trial_outcome_2, ...)."""
    return base if index == 0 else f"{base}_{index + 1}"


def clear_picked_events(result: dict) -> None:
    """Clear a result's career events (flat keys, additional events and the
    Heretic phase event). The free method's re-choose re-opens the full set
    of picks, so nothing of the old picks may survive."""
    for key in ("event_roll", "event", "event_effects", "event_mech",
                "persecution_roll", "additional_events"):
        result.pop(key, None)
    heretic.clear_event(result)


def pick_career_event(result: dict, character, option_id: str) -> None:
    """Resolve a picked career event option into a decision result.

    The random parts (mech dice, persecution) roll here and are stored in
    the result, so replay stays exact. Under the per-year rule the career
    has result["event_count"] events, picked one at a time: the first takes
    the flat keys, the rest append to result["additional_events"], and the
    stage marker clears once all are chosen. The Heretic parity check rolls
    once per career, with the first pick."""
    kind, _, raw = option_id.partition("|")
    if kind != "event" or not raw.isdigit():
        raise DecisionError(f"Unknown career event: {option_id}")
    roll = int(raw)
    count = result.get("event_count") or 1
    picked = len(event_views(result))
    event = CareerRoller.event_for(character, result, roll,
                                   with_heretic=picked == 0)
    if picked == 0:
        clear_picked_events(result)
        result.update(event)
    else:
        result.setdefault("additional_events", []).append(event)
    if picked + 1 >= count:
        result.pop("stage", None)
