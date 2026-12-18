"""D5Education."""
import talents
import tables
from dice import d6, d20, pick
from errors import DecisionError
from . import heretic
from .career_tables import COLUMNS
from .event_mech import apply_event_mech, apply_persecution, resolve_mech_random
from .base import (Decision, Pickable, PresentsChoices, Rerollable, Rollable,
                   event_table_options)
from .brotherhood import (JOIN_APPRENTICE, apply_apprentice,
                          apprentice_actions, run_apprentice)


# =====================================================================
# Decision 5: Education
# =====================================================================

class D5Education(Rollable, Pickable, Rerollable, PresentsChoices, Decision):
    key = "d5"
    title = "Decision 5: Education"
    prompt = ("Roll 1d6 on Column A of the Education Table. One Life point picks "
              "(or rolls) from Column A or B; two Life points pick (or roll) from "
              "Column C. Afterwards, roll 2d20 on the Adolescent Event Table "
              "(one Life point re-rolls).")

    def _resolve(self, column: str, roll: int) -> dict:
        names_row = next(r for r in tables.education_names() if r["roll"] == roll)
        name = names_row[column]
        data = tables.education_for(column, roll)
        if "mandatory skills" not in data:
            # meta row ("Pick result from Column A"): resolve to another row
            others = [r["roll"] for r in tables.education(column)
                      if "mandatory skills" in r]
            return self._resolve(column, pick(others))
        return {"column": column, "roll": roll, "name": name, "data": data}

    def _roll_adolescent(self, character) -> tuple[int, dict]:
        roll = d20() + d20()
        return roll, tables.adolescent_event_for(character.event_faction, roll)

    def _event_rows(self, character) -> list[dict]:
        """The adolescent event table this character rolls on."""
        return tables.adolescent_event_table(character.event_faction)

    def _with_events(self, resolved: dict, character) -> dict:
        if character.free:
            # the free method: the adolescent event is picked from its table
            # as a pending pick (the persecution die rolls with it)
            return {**resolved, "stage": "event"}
        ado_roll, ado = self._roll_adolescent(character)
        out = {**resolved, "adolescent_roll": ado_roll,
               "adolescent_event": ado["event"],
               "adolescent_traits": ado.get("traits", ""),
               "adolescent_effects": ado.get("effects", "")}
        mech = ado.get("mech") or {}
        if mech:
            out["adolescent_mech"] = resolve_mech_random(mech, out)
        if character.faction == "Mishima":
            out["persecution_roll"] = d20()
        return out

    def roll(self, character):
        self.result = self._with_events(self._resolve("A", d6()), character)

    def roll_target(self, character, target: str):
        self.result = self._with_events(self._resolve(target, d6()), character)

    def _pick(self, character, option_id: str):
        column, name = option_id.split("|", 1)
        roll = next(r["roll"] for r in tables.education(column)
                    if r["description"] == name)
        self.result = self._with_events(self._resolve(column, roll), character)

    def _options(self, character) -> list[dict]:
        out = [{"id": "B", "label": "Roll on Column B", "lp": 1, "action": "roll"},
               {"id": "C", "label": "Roll on Column C", "lp": 2, "action": "roll"}]
        for col, cost in (("A", 1), ("B", 1), ("C", 2)):
            for row in tables.education(col):
                if character.free and "mandatory skills" not in row:
                    # a meta row ("pick another one") resolves to a random
                    # row; the free method never rolls, so it is not offered
                    continue
                out.append({"id": f"{col}|{row['description']}",
                            "label": f"{row['description']} (Column {col})",
                            "lp": cost, "action": "pick"})
        return out

    def rerolls(self, character) -> list[dict]:
        if self.result:
            if character.free:
                return [{"id": "adolescent",
                         "label": "Choose a different adolescent event",
                         "lp": 0}]
            return [{"id": "adolescent", "label": "Re-roll adolescent event",
                     "lp": 1}]
        return []

    def reroll(self, character, reroll_id: str):
        if reroll_id != "adolescent" or not self.result:
            raise DecisionError("Nothing to re-roll")
        if character.free:
            # re-open the event pick instead of rolling a new event
            self.result["stage"] = "event"
            return
        ado_roll, ado = self._roll_adolescent(character)
        self.result.update({"adolescent_roll": ado_roll,
                            "adolescent_event": ado["event"],
                            "adolescent_traits": ado.get("traits", ""),
                            "adolescent_effects": ado.get("effects", "")})
        if character.faction == "Mishima":
            self.result["persecution_roll"] = d20()
        mech = ado.get("mech") or {}
        if mech:
            self.result["adolescent_mech"] = resolve_mech_random(mech, self.result)

    # -- the free method: the adolescent event is picked from its table ---

    pending_prompt = "Choose an adolescent event"

    def pending_pick(self, character) -> bool:
        return bool(character.free and self.result
                    and self.result.get("stage") == "event")

    def pending_options(self, character) -> list[dict]:
        return event_table_options(self._event_rows(character))

    def pick_pending(self, character, option_id: str):
        kind, _, raw = option_id.partition("|")
        if kind != "event" or not raw.isdigit():
            raise DecisionError(f"Unknown adolescent event: {option_id}")
        roll = int(raw)
        row = tables.find_row(self._event_rows(character), roll)
        if row is None:
            raise DecisionError(f"No adolescent event for roll {roll}")
        for key in ("adolescent_roll", "adolescent_event", "adolescent_traits",
                    "adolescent_effects", "adolescent_mech", "persecution_roll"):
            self.result.pop(key, None)
        self.result.update({"adolescent_roll": roll,
                            "adolescent_event": row["event"],
                            "adolescent_traits": row.get("traits", ""),
                            "adolescent_effects": row.get("effects", "")})
        mech = row.get("mech") or {}
        if mech:
            self.result["adolescent_mech"] = resolve_mech_random(
                mech, self.result)
        if character.faction == "Mishima":
            self.result["persecution_roll"] = d20()
        self.result.pop("stage", None)

    def extra_actions(self, character) -> list[dict]:
        """Brotherhood chapter 07: an Apprentice joins the Brotherhood; the
        Dark Soul chapter's Heresy 101 path starts here as well."""
        return (apprentice_actions(self, character)
                + heretic.extra_actions(character, "education", self.result))

    def run_extra(self, character, extra_id: str):
        if extra_id == JOIN_APPRENTICE:
            run_apprentice(self, character, extra_id)
            return
        heretic.run_extra(self, character, extra_id)

    def _talent_text(self, data: dict) -> str:
        return talents.as_text(data["talents"])

    def _eligible_talent_skills(self, character, data: dict) -> list[str]:
        talent_text = self._talent_text(data)
        skills = list(data["mandatory skills"])
        for skill in sorted(tables.skill_names()):
            if skill in talent_text:
                skills.append(skill)
        return skills

    def choices(self, character) -> list[dict]:
        if not self.result:
            return []
        data = self.result["data"]
        specs = [{"name": "elective_skills", "label": "Elective skills: choose two",
                  "kind": "multi", "count": 2,
                  "options": data["elective skills"]}]
        if "Mystic" in self._talent_text(data):
            # Brotherhood Apprenticeship: the Mystic talent is automatic
            return heretic.choice_specs(character, self.result, specs)
        eligible = self._talent_options(character, self._eligible_talent_skills(character, data))
        if eligible:
            specs.append({"name": "talent", "label": "Select one talent",
                          "kind": "select", "count": 1, "options": eligible})
        mech = (self.result or {}).get("adolescent_mech") or {}
        if mech.get("mutant_talent"):
            tops = []
            for tree in tables.talents():
                name = tree["talents"][-1]["name"]
                if name not in tops:
                    tops.append(name)
            specs.append({"name": "mutant_talent",
                          "label": "Mutant talent (top of a talent tree)",
                          "kind": "select", "count": 1, "options": tops})
        return heretic.choice_specs(character, self.result, specs)

    def apply(self, character, data: dict):
        character.spend_lp(data.get("lp_spent", 0), self.title)
        result = data["result"]
        choices = data.get("choices", {})
        block = result["data"]
        specs = {s["name"]: s for s in self.choices(character)}

        for attr, bonus in block["attribs"].items():
            if bonus:
                character.raise_attribute(attr, bonus)
        for skill in block["mandatory skills"]:
            character.train_skill(skill, 1)
        for skill in self._multi(choices, specs["elective_skills"]):
            character.train_skill(skill, 1)

        if "Mystic" in self._talent_text(block):
            talents.gain(character, "Mystic")
        elif "talent" in specs and specs["talent"]["options"]:
            talents.gain(character, self._choice(choices, "talent", specs["talent"]))

        character.education = result["name"]
        if block.get("Free career"):
            character.free_careers.append(block["Free career"])
        for item in (block.get("equipment") or []):
            character.add_equipment(item)
        character.log(f"Education: {result['name']} (Column {result['column']})")
        character.log(f"Adolescent event ({result['adolescent_roll']}): "
                      f"{result['adolescent_event']}. "
                      f"Traits: {result['adolescent_traits']}. "
                      f"Effects: {result['adolescent_effects']}")
        self._apply_adolescent_side_effects(character, result, choices, specs)
        apply_apprentice(character, result)
        heretic.apply_overlay(character, result, choices)

    def _apply_adolescent_side_effects(self, character, result, choices, specs):
        """Faction event mech (Mishima persecution, Capitol fame/records...)."""
        apply_persecution(character, result, "persecution_roll")
        mech = result.get("adolescent_mech") or {}
        apply_event_mech(character, mech)
        if result.get("age_years"):
            character.age += result["age_years"]
            character.log(f"Event adds {result['age_years']} years to your age")
        if mech.get("mutant_talent"):
            spec = next(s for s in specs.values() if s["name"] == "mutant_talent")
            talents.gain(character, self._choice(choices, "mutant_talent", spec))
