"""D6Career: the primary-career decision (orchestration only).

The responsibilities live in sibling modules:
career_rules (Bauhaus employment), career_variants (faction sub-careers),
career_rolling (column/event rolls), career_options, career_choices and
career_apply.
"""

from errors import DecisionError

from . import heretic
from .base import Decision, Pickable, PresentsChoices, Rerollable, Rollable
from .brotherhood import after_career_phase, apply_aspect_choice
from .career_apply import CareerApplier
from .career_cartel import CartelCareers
from .career_luna import LunaCareers
from .career_rolling import (CareerRoller, career_event_options,
                             clear_picked_events, event_views,
                             pick_career_event)
from .career_tables import career_row, career_rows, roll_column
from .career_choices import CareerChoiceSpecs
from .career_options import CareerOptions
from .career_rolling import CareerRoller
from .career_rules import BauhausEmployment


# =====================================================================
# Decision 6: Primary career (one instance per phase)
# =====================================================================

class D6Career(Rollable, Pickable, Rerollable, PresentsChoices, Decision):
    key = "career"
    title = "Primary Career"
    prompt = ("Roll 1d6 on Column A. One Life point picks from Column A or B or "
              "rolls on Column C or D; two Life points pick from Column C or D. "
              "You may be Unemployed (the first two times regain one Life point). "
              "Attribute bonuses apply to your first career only.")

    def __init__(self, phase: int):
        super().__init__()
        self.phase = phase
        self.title = f"Primary Career (phase {self.phase})"

    def roll(self, character):
        BauhausEmployment.reject_if_locked(character)
        resolved = roll_column("A", character.faction)
        if character.faction == "Bauhaus" and \
                BauhausEmployment.had_unemployment(character) and \
                resolved["career"] == "Unemployed":
            # never more than one career phase unemployed: the roll shifts
            for _ in range(100):  # bounded; practically always resolves
                if resolved["career"] != "Unemployed":
                    break
                resolved = roll_column("A", character.faction)
        self.result = CareerRoller.with_events(resolved, character)

    def roll_target(self, character, target: str):
        BauhausEmployment.reject_if_locked(character)
        self.result = CareerRoller.with_events(
            roll_column(target, character.faction), character)

    def _pick(self, character, option_id: str):
        valid = {o["id"] for o in self.options(character)}
        if option_id not in valid:
            raise DecisionError("That choice is not available now")
        cartel = CartelCareers.continuation(character, option_id)
        if cartel is not None:
            self.result = CareerRoller.with_events(cartel, character)
            return
        luna = LunaCareers.continuation(character, option_id)
        if luna is not None:
            self.result = CareerRoller.with_events(luna, character)
            return
        if option_id.startswith("continue|"):
            self._pick_named(character, option_id[len("continue|"):],
                             {"continue": True})
            return
        if option_id.startswith("free|"):
            self._pick_named(character, option_id[len("free|"):],
                             {"free": True})
            return
        if option_id.startswith("heretic|"):
            self.result = CareerRoller.with_events(
                heretic.career_result(option_id[len("heretic|"):]), character)
            return
        col, name = option_id.split("|", 1)
        row = next(r for r in career_rows(col, character.faction)
                   if r["career"] == name)
        self.result = CareerRoller.with_events(
            {"column": col, "roll": row["roll"], "career": row["career"],
             "data": row}, character)

    def _pick_named(self, character, name: str, flags: dict | None = None):
        col, row = career_row(name, character.faction)
        self.result = CareerRoller.with_events(
            {"column": col, "roll": row["roll"], "career": row["career"],
             "data": row, **(flags or {})}, character)

    def _options(self, character) -> list[dict]:
        return CareerOptions(self.phase).for_character(character)

    def rerolls(self, character) -> list[dict]:
        if self.result:
            if character.free:
                return [{"id": "event",
                         "label": "Choose a different career event", "lp": 0}]
            return [{"id": "event", "label": "Re-roll career event", "lp": 1}]
        return []

    def extra_actions(self, character) -> list[dict]:
        return heretic.extra_actions(character, "career", self.result)

    def run_extra(self, character, extra_id: str):
        heretic.run_extra(self, character, extra_id)

    def reroll(self, character, reroll_id: str):
        if reroll_id != "event" or not self.result:
            raise DecisionError("Nothing to re-roll")
        if character.free:
            # re-open the event pick instead of rolling a new event; the
            # picked events are cleared so the full set is chosen again
            # (one per year under the per-year rule)
            clear_picked_events(self.result)
            self.result["stage"] = "event"
            return
        # one Life point re-rolls the FIRST career event only; the per-year
        # rule's later events stay. The re-roll must not repeat them (they
        # will be applied), so they join the used set.
        used = set(character.used_career_events)
        used.update(view["event"]
                    for view in self.result.get("additional_events") or [])
        heretic.clear_event(self.result)
        self.result.update(CareerRoller.roll_event(character, self.result,
                                                   used=used))

    # -- the free method: the career event is picked from its table -------

    @property
    def pending_prompt(self) -> str:
        """The pending pick's heading; under the per-year rule it shows the
        pick progress (one event per year spent in the career)."""
        result = self.result or {}
        count = result.get("event_count") or 1
        if count > 1:
            picked = len(event_views(result))
            return (f"Choose a career event "
                    f"({min(picked + 1, count)} of {count})")
        return "Choose a career event"

    def pending_pick(self, character) -> bool:
        return bool(character.free and self.result
                    and self.result.get("stage") == "event")

    def pending_options(self, character) -> list[dict]:
        return career_event_options(character)

    def pick_pending(self, character, option_id: str):
        pick_career_event(self.result, character, option_id)

    def choices(self, character) -> list[dict]:
        return CareerChoiceSpecs(self.result, self.phase).for_character(character)

    def apply(self, character, data: dict):
        character.spend_lp(data.get("lp_spent", 0), self.title)
        # specs as rendered to the player (before the sub-career swap below)
        specs = {s["name"]: s for s in self.choices(character)}
        CareerApplier().apply(character, data["result"],
                              data.get("choices", {}), specs)
        apply_aspect_choice(character, data.get("choices", {}),
                            specs.get("art_aspect"))
        after_career_phase(character)
        heretic.apply_overlay(character, data["result"],
                              data.get("choices", {}))
