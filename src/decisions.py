"""Lifepath decisions D1-D8.

Each decision is one step: it can be rolled, picked (for Life points), or
otherwise resolved, and is then applied to the shared Character. Decisions
never keep character state of their own; they only hold the pending result of
the current roll/pick while the player confirms, re-rolls sub-events, or makes
choices.

Life point accounting: the controller accumulates `pending_lp` on the
decision as the player pays for picks/hired rolls/re-rolls, and passes the
total in input['lp_spent']; apply() charges it exactly once. Because
apply(character, input) is a pure function of the recorded input, the
Lifepath controller can replay history deterministically (undo/serialize).
"""
from abc import ABC
import re

import tables
from dice import d6, d20
from data_model import STATUS_RANK, Character

COLUMNS = "ABCD"


class DecisionError(Exception):
    """Rule violation; the message is shown to the player."""


def _as_text(value) -> str:
    if isinstance(value, list):
        return " ".join(str(v) for v in value)
    return str(value)


def _career_row(career_name: str) -> tuple[str, dict]:
    """Find a career's table row by (fuzzy) name across all columns."""
    for col in COLUMNS:
        for row in tables.primary_careers(col):
            if career_name in row["career"] or row["career"] == career_name:
                return col, row
    raise DecisionError(f"Unknown career: {career_name}")


def _free_career_names(entry) -> list[str]:
    """Expand an education's free-career grant into concrete career names."""
    names = entry if isinstance(entry, list) else [entry]
    out = []
    for n in names:
        n = str(n).strip()
        if n.lower().startswith("any from primary career table"):
            for col in ("A", "B"):
                for row in tables.primary_careers(col):
                    if row["career"] not in ("Pick result from Column A",
                                             "Roll on Column B") \
                            and row["career"] not in out:
                        out.append(row["career"])
        elif n not in out:
            out.append(n)
    return out


def _roll_column(column: str) -> dict:
    """Roll 1d6 on a career column, resolving column A's meta rows."""
    roll = d6()
    if column == "A":
        if roll == 5:  # "Pick result from Column A" -> random of rows 1-4
            return _roll_column_restricted("A", (1, 2, 3, 4))
        if roll == 6:  # "Roll on Column B"
            return _roll_column("B")
    row = tables.career_for(column, roll)
    return {"column": column, "roll": roll, "career": row["career"], "data": row}


def _roll_column_restricted(column: str, allowed: tuple) -> dict:
    roll = allowed[d6() % len(allowed)]
    row = tables.career_for(column, roll)
    return {"column": column, "roll": roll, "career": row["career"], "data": row}


class Decision(ABC):
    key = ""
    title = ""
    prompt = ""

    def __init__(self):
        self.result: dict | None = None
        self.applied = False
        self.pending_lp = 0

    # -- interface -----------------------------------------------------

    def can_roll(self) -> bool:
        return False

    def roll(self, character):
        raise NotImplementedError

    def roll_target(self, character, target: str):
        raise NotImplementedError

    def pick(self, character, option_id: str):
        raise NotImplementedError

    def options(self, character) -> list[dict]:
        """{id, label, lp, action: 'pick'|'roll', note}"""
        return []

    def rerolls(self, character) -> list[dict]:
        """{id, label, lp} - available once a result exists"""
        return []

    def reroll(self, character, reroll_id: str):
        raise NotImplementedError

    def extra_actions(self, character) -> list[dict]:
        """{id, label, lp} - decision-specific pre-apply actions"""
        return []

    def run_extra(self, character, extra_id: str):
        raise NotImplementedError

    def choices(self, character) -> list[dict]:
        """{name, label, kind: select|multi|number|text, count, options}"""
        return []

    def apply(self, character, input: dict):
        raise NotImplementedError

    # -- helpers -------------------------------------------------------

    def result_lines(self) -> list[tuple[str, str]]:
        if not self.result:
            return []
        return [(k, str(v)) for k, v in self.result.items()
                if not isinstance(v, (dict, list))]

    def _choice(self, choices: dict, name: str, spec: dict | None = None):
        if name not in choices or choices[name] in (None, ""):
            raise DecisionError(f"Missing choice: {name}")
        value = choices[name]
        if spec and spec.get("options") and value not in spec["options"]:
            raise DecisionError(f"Invalid choice for {name}: {value}")
        return value

    def _multi(self, choices: dict, spec: dict, exact: bool = True) -> list:
        name = spec["name"]
        count = spec.get("count")
        values = choices.get(name, [])
        if isinstance(values, str):
            values = [values]
        if exact and count is not None and len(values) != count:
            raise DecisionError(f"Choose exactly {count} for {spec['label']}")
        if len(set(values)) != len(values):
            raise DecisionError(f"Duplicate choice for {name}")
        for v in values:
            if v not in spec["options"]:
                raise DecisionError(f"Invalid choice for {name}: {v}")
        return values

    def _talent_options(self, character, skills: list[str]) -> list[str]:
        eligible = []
        for skill in skills:
            for t in character.eligible_talents(skill):
                if t not in eligible:
                    eligible.append(t)
        return eligible


# =====================================================================
# Decision 1: Starting attributes
# =====================================================================

class D1Attributes(Decision):
    key = "d1"
    title = "Decision 1: Starting Attributes"
    prompt = ("All attributes start at 5. Lower attributes (to 4) to raise others, "
              "and/or spend Life points to raise attributes (no attribute above 6).")

    def __init__(self, initial_lp: int = 5):
        super().__init__()
        self.initial_lp = initial_lp

    def apply(self, character, input: dict):
        values = input["result"].get("values", {})
        if set(values) != set(character.attributes):
            raise DecisionError("A value for every attribute is required")
        for name, v in values.items():
            if not isinstance(v, int) or not 4 <= v <= 6:
                raise DecisionError(f"{name} must be between 4 and 6")
        total = sum(values.values())
        max_total = 40 + self.initial_lp
        if not 40 <= total <= max_total:
            raise DecisionError(f"The attribute total must be between 40 and "
                                f"{max_total} (one Life point per point above 40)")
        character.attributes.update(values)
        character.life_points = self.initial_lp - (total - 40)


# =====================================================================
# Decision 2: Birth faction
# =====================================================================

class D2FactionHeritage(Decision):
    key = "d2"
    title = "Decision 2: Birth Faction"
    prompt = ("Roll 1d6 on the Faction Table: on 1-3 you are a Freelancer, Criminal "
              "or Microcorp employee and roll on the Heritage Table for your parents' "
              "corporation; on 4-6 you are born into one of the major corporations. "
              "One Life point picks both results.")

    def can_roll(self):
        return True

    def _roll_event(self, heritage: str) -> tuple[int, str]:
        roll = d6()
        return roll, tables.faction_event_for(heritage, roll)

    def _make_result(self, faction: str, heritage: str, picked: bool = False) -> dict:
        event_roll, event_text = self._roll_event(heritage)
        return {"faction": faction, "heritage": heritage,
                "event_roll": event_roll, "event_text": event_text,
                "picked": picked}

    def roll(self, character):
        roll = d6()
        heritage = tables.heritage_factions()[d6() - 1]["name"]
        faction = tables.factions()[roll - 1]["name"] if roll <= 3 else heritage
        self.result = self._make_result(faction, heritage)

    def pick(self, character, option_id: str):
        faction, heritage = option_id.split("|")
        self.result = self._make_result(faction, heritage, picked=True)

    def options(self, character) -> list[dict]:
        out = []
        for corp in tables.heritage_factions():
            out.append({"id": f"{corp['name']}|{corp['name']}",
                        "label": f"{corp['name']} (born into the corporation)",
                        "lp": 1, "action": "pick"})
        for f in tables.factions():
            if f["id"] > 3:
                continue
            for corp in tables.heritage_factions():
                out.append({"id": f"{f['name']}|{corp['name']}",
                            "label": f"{f['name']} with {corp['name']} heritage",
                            "lp": 1, "action": "pick"})
        return out

    def rerolls(self, character) -> list[dict]:
        if self.result:
            return [{"id": "event", "label": "Re-roll faction event", "lp": 1}]
        return []

    def reroll(self, character, reroll_id: str):
        if reroll_id != "event" or not self.result:
            raise DecisionError("Nothing to re-roll")
        roll, text = self._roll_event(self.result["heritage"])
        self.result["event_roll"] = roll
        self.result["event_text"] = text

    def _fixed_skills(self, faction: dict) -> list[str]:
        return [s for s in faction["skills"] if s != "Heritage"]

    def choices(self, character) -> list[dict]:
        if not self.result:
            return []
        faction = tables.faction_by_name(self.result["faction"])
        heritage = tables.faction_by_name(self.result["heritage"])
        specs = []
        if faction["id"] <= 3:
            if faction["name"] == "Freelancer":
                specs.append({"name": "freelancer_skill",
                              "label": "Freelancer: select Thievery or Education",
                              "kind": "select", "count": 1,
                              "options": self._fixed_skills(faction)})
            specs.append({"name": "heritage_skill",
                          "label": f"Skill from {heritage['name']} heritage",
                          "kind": "select", "count": 1,
                          "options": heritage["skills"]})
            signature_options = self._fixed_skills(faction) + heritage["skills"]
        else:
            signature_options = self._fixed_skills(faction)
        specs.append({"name": "signature_skill",
                      "label": "Nominate your first Signature Skill "
                               "(gains an additional rank)",
                      "kind": "select", "count": 1,
                      "options": signature_options})
        return specs

    def apply(self, character, input: dict):
        character.spend_lp(input.get("lp_spent", 0), self.title)
        result = input["result"]
        choices = input.get("choices", {})
        faction = tables.faction_by_name(result["faction"])
        heritage = tables.faction_by_name(result["heritage"])
        specs = {s["name"]: s for s in self.choices(character)}

        gained = []
        if faction["id"] <= 3:
            if faction["name"] == "Freelancer":
                gained.append(self._choice(choices, "freelancer_skill",
                                           specs["freelancer_skill"]))
            else:
                gained.extend(self._fixed_skills(faction))
            gained.append(self._choice(choices, "heritage_skill",
                                       specs["heritage_skill"]))
        else:
            gained.extend(self._fixed_skills(faction))

        for skill in gained:
            character.train_skill(skill, 1)
        character.nominate_signature(
            self._choice(choices, "signature_skill", specs["signature_skill"]))

        for lang in faction["languages"] + ["Luna Patois"]:
            if lang == "Heritage":
                for hl in heritage["languages"]:
                    character.add_language(hl)
            else:
                character.add_language(lang)

        character.gain_talent(faction["talent"])
        character.faction = faction["name"]
        character.heritage = heritage["name"]
        character.log(f"Faction event ({result['event_roll']}, {heritage['name']}): "
                      f"{result['event_text']}")


# =====================================================================
# Decision 3: Social status
# =====================================================================

class D3SocialStatus(Decision):
    key = "d3"
    title = "Decision 3: Social Status"
    prompt = ("Roll 2d6 on the Social Status Table. One Life point selects any "
              "result up to Upper Status; two Life points select Elite Status.")

    def can_roll(self):
        return True

    def roll(self, character):
        roll = d6() + d6()
        row = tables.social_status_for(roll)
        self.result = {"roll": roll, "status": row["status"], "data": row}

    def pick(self, character, option_id: str):
        for row in tables.social_status():
            if row["status"] == option_id:
                self.result = {"roll": None, "status": row["status"],
                               "data": row, "picked": True}
                return
        raise DecisionError(f"Unknown social status: {option_id}")

    def options(self, character) -> list[dict]:
        return [{"id": row["status"],
                 "label": f"{row['status']} (Earnings {row['earnings']})",
                 "lp": 2 if row["status"] == "Elite" else 1,
                 "action": "pick"} for row in tables.social_status()]

    def choices(self, character) -> list[dict]:
        if not self.result:
            return []
        equip = self._equipment_row(self.result["status"])
        return [{"name": "item", "label": "Pick one item of interest",
                 "kind": "select", "count": 1,
                 "options": equip["Items of Interest"]}]

    @staticmethod
    def _equipment_row(status: str) -> dict:
        return next(e for e in tables.social_status_equipment()
                    if e["status"] == status)

    def apply(self, character, input: dict):
        character.spend_lp(input.get("lp_spent", 0), self.title)
        result = input["result"]
        choices = input.get("choices", {})
        row = result["data"]
        specs = {s["name"]: s for s in self.choices(character)}

        for attr in row["Attribute Bonus"]:
            character.raise_attribute(attr, 1)
        for skill in row["skills"]:
            character.train_skill(skill, 1)
        character.earnings_floor(row["earnings"])
        character.social_status = row["status"]
        equip = self._equipment_row(row["status"])
        character.add_equipment(self._choice(choices, "item", specs["item"]))
        character.add_equipment(equip["Apparel"])
        character.add_equipment(f"Lodgings: {equip['Rented Lodgins']}")
        character.log(f"Social status: {row['status']} (rolled {result['roll']})")


# =====================================================================
# Decision 4: Environment
# =====================================================================

class D4Environment(Decision):
    key = "d4"
    title = "Decision 4: Environment"
    prompt = ("Roll 1d6 on the Environment Table. One Life point chooses the "
              "result. Gain +1 to one of the two listed attributes, one rank in "
              "the listed skill, and a piece of regional equipment.")

    def can_roll(self):
        return True

    def roll(self, character):
        roll = d6()
        row = tables.environment_for(roll)
        self.result = {"roll": roll, "environment": row["Environment"], "data": row}

    def pick(self, character, option_id: str):
        for row in tables.environment():
            if row["Environment"] == option_id:
                self.result = {"roll": None, "environment": row["Environment"],
                               "data": row, "picked": True}
                return
        raise DecisionError(f"Unknown environment: {option_id}")

    def options(self, character) -> list[dict]:
        return [{"id": row["Environment"], "label": row["Environment"],
                 "lp": 1, "action": "pick"} for row in tables.environment()]

    def choices(self, character) -> list[dict]:
        if not self.result:
            return []
        return [{"name": "attribute", "label": "Attribute bonus (+1): choose one",
                 "kind": "select", "count": 1,
                 "options": self.result["data"]["attribute bonus"]}]

    def apply(self, character, input: dict):
        character.spend_lp(input.get("lp_spent", 0), self.title)
        result = input["result"]
        choices = input.get("choices", {})
        specs = {s["name"]: s for s in self.choices(character)}
        row = result["data"]

        character.raise_attribute(self._choice(choices, "attribute", specs["attribute"]), 1)
        character.train_skill(row["skill"], 1)
        character.environment = row["Environment"]

        column = character.heritage or character.faction
        region_row = next((r for r in tables.region()
                           if r["Environment"] == row["Environment"]), None)
        if region_row and column in region_row:
            character.log(f"Grew up in {region_row[column]} ({row['Environment']})")
        equip = next((e for e in tables.regional_equipment()
                      if e["Environment"] == row["Environment"]), None)
        if equip:
            character.add_equipment(equip["Equipment"])


# =====================================================================
# Decision 5: Education
# =====================================================================

class D5Education(Decision):
    key = "d5"
    title = "Decision 5: Education"
    prompt = ("Roll 1d6 on Column A of the Education Table. One Life point picks "
              "(or rolls) from Column A or B; two Life points pick (or roll) from "
              "Column C. Afterwards, roll 2d20 on the Adolescent Event Table "
              "(one Life point re-rolls).")

    def __init__(self):
        super().__init__()
        self._character_faction: str | None = None

    def can_roll(self):
        return True

    def _resolve(self, column: str, roll: int) -> dict:
        names_row = next(r for r in tables.education_names() if r["roll"] == roll)
        name = names_row[column]
        data = tables.education_for(column, roll)
        if "mandatory skills" not in data:
            # meta row ("Pick result from Column A"): resolve to another row
            others = [r["roll"] for r in tables.education(column)
                      if "mandatory skills" in r]
            return self._resolve(column, others[d6() % len(others)])
        # Cybertronic cannot attend Brotherhood schools (book rule)
        if self._character_faction == "Cybertronic" and "Brotherhood" in name:
            name = ("Post Graduate Technical/Scientific" if "Apprenticeship" in name
                    else "Technical Pre-Career Training")
            data = next((tables.education_for(c, r["roll"])
                         for c in COLUMNS for r in tables.education(c)
                         if r["description"] == name), data)
        return {"column": column, "roll": roll, "name": name, "data": data}

    def _roll_adolescent(self) -> tuple[int, dict]:
        roll = d20() + d20()
        return roll, tables.adolescent_event_for(roll)

    def _with_events(self, resolved: dict) -> dict:
        ado_roll, ado = self._roll_adolescent()
        return {**resolved, "adolescent_roll": ado_roll,
                "adolescent_event": ado["event"],
                "adolescent_traits": ado.get("traits", ""),
                "adolescent_effects": ado.get("effects", "")}

    def roll(self, character):
        self._character_faction = character.faction
        self.result = self._with_events(self._resolve("A", d6()))

    def roll_target(self, character, target: str):
        self._character_faction = character.faction
        self.result = self._with_events(self._resolve(target, d6()))

    def pick(self, character, option_id: str):
        self._character_faction = character.faction
        column, name = option_id.split("|", 1)
        roll = next(r["roll"] for r in tables.education(column)
                    if r["description"] == name)
        self.result = self._with_events(self._resolve(column, roll))

    def options(self, character) -> list[dict]:
        self._character_faction = character.faction
        out = [{"id": "B", "label": "Roll on Column B", "lp": 1, "action": "roll"},
               {"id": "C", "label": "Roll on Column C", "lp": 2, "action": "roll"}]
        for col, cost in (("A", 1), ("B", 1), ("C", 2)):
            for row in tables.education(col):
                if character.faction == "Cybertronic" and \
                        "Brotherhood" in row["description"]:
                    continue
                out.append({"id": f"{col}|{row['description']}",
                            "label": f"{row['description']} (Column {col})",
                            "lp": cost, "action": "pick"})
        return out

    def rerolls(self, character) -> list[dict]:
        if self.result:
            return [{"id": "adolescent", "label": "Re-roll adolescent event",
                     "lp": 1}]
        return []

    def reroll(self, character, reroll_id: str):
        if reroll_id != "adolescent" or not self.result:
            raise DecisionError("Nothing to re-roll")
        ado_roll, ado = self._roll_adolescent()
        self.result.update({"adolescent_roll": ado_roll,
                            "adolescent_event": ado["event"],
                            "adolescent_traits": ado.get("traits", ""),
                            "adolescent_effects": ado.get("effects", "")})

    def _talent_text(self, data: dict) -> str:
        return _as_text(data["talents"])

    def _eligible_talent_skills(self, character, data: dict) -> list[str]:
        skills = list(data["mandatory skills"])
        for s in tables.skill_names():
            if s in self._talent_text(data):
                skills.append(s)
        return skills

    def choices(self, character) -> list[dict]:
        if not self.result:
            return []
        data = self.result["data"]
        specs = [{"name": "elective_skills", "label": "Elective skills: choose two",
                  "kind": "multi", "count": 2,
                  "options": data["elective skills"]}]
        if "Mystic" in self._talent_text(data):
            return specs  # Brotherhood Apprenticeship: Mystic talent is automatic
        eligible = self._talent_options(character, self._eligible_talent_skills(character, data))
        if eligible:
            specs.append({"name": "talent", "label": "Select one talent",
                          "kind": "select", "count": 1, "options": eligible})
        return specs

    def apply(self, character, input: dict):
        character.spend_lp(input.get("lp_spent", 0), self.title)
        result = input["result"]
        choices = input.get("choices", {})
        data = result["data"]
        specs = {s["name"]: s for s in self.choices(character)}

        for attr, bonus in data["attribs"].items():
            if bonus:
                character.raise_attribute(attr, bonus)
        for skill in data["mandatory skills"]:
            character.train_skill(skill, 1)
        for skill in self._multi(choices, specs["elective_skills"]):
            character.train_skill(skill, 1)

        if "Mystic" in self._talent_text(data):
            character.gain_talent("Mystic")
        elif "talent" in specs and specs["talent"]["options"]:
            character.gain_talent(self._choice(choices, "talent", specs["talent"]))

        character.education = result["name"]
        if data.get("Free career"):
            character.free_careers.append(data["Free career"])
        for item in (data.get("equipment") or []):
            character.add_equipment(item)
        character.log(f"Education: {result['name']} (Column {result['column']})")
        character.log(f"Adolescent event ({result['adolescent_roll']}): "
                      f"{result['adolescent_event']}. "
                      f"Traits: {result['adolescent_traits']}. "
                      f"Effects: {result['adolescent_effects']}")


# =====================================================================
# Career hub: routing between career phases, iconic career and the finish
# =====================================================================

class CareerHub(Decision):
    key = "hub"
    title = "Careers"
    prompt = ("At least two career phases are required (a Primary Career may be "
              "repeated, or one phase may be an Iconic Career). No more than four "
              "careers in total, at most one Iconic Career.")

    def options(self, character) -> list[dict]:
        out = []
        total = len(character.careers)
        if total < 4:
            out.append({"id": "career", "label": "Take a Primary Career phase",
                        "lp": 0, "action": "pick"})
        if character.iconic_career is None and 1 <= total < 4:
            out.append({"id": "iconic", "label": "Attempt an Iconic Career",
                        "lp": 0, "action": "pick"})
        if total >= 2:
            out.append({"id": "d8", "label": "Finish character (Final Customisation)",
                        "lp": 0, "action": "pick"})
        return out

    def pick(self, character, option_id: str):
        self.result = {"target": option_id}

    def apply(self, character, input: dict):
        pass  # routing only


# =====================================================================
# Decision 6: Primary career (one instance per phase)
# =====================================================================

class D6Career(Decision):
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

    def _with_events(self, resolved: dict) -> dict:
        resolved = dict(resolved)
        resolved["age_years"] = d6() + 1
        ev_roll = d20() + d20()
        ev = tables.career_event_for(ev_roll)
        resolved["event_roll"] = ev_roll
        resolved["event"] = ev["event"]
        resolved["event_effects"] = ev["effects"]
        return resolved

    def can_roll(self):
        return True

    def roll(self, character):
        self.result = self._with_events(_roll_column("A"))

    def roll_target(self, character, target: str):
        self.result = self._with_events(_roll_column(target))

    def pick(self, character, option_id: str):
        if option_id.startswith("free|"):
            name = option_id[5:]
            col, row = _career_row(name)
            self.result = self._with_events(
                {"column": col, "roll": row["roll"], "career": row["career"],
                 "data": row, "free": True})
            return
        col, name = option_id.split("|", 1)
        row = next(r for r in tables.primary_careers(col) if r["career"] == name)
        self.result = self._with_events(
            {"column": col, "roll": row["roll"], "career": row["career"],
             "data": row})

    def options(self, character) -> list[dict]:
        out = [{"id": "C", "label": "Roll on Column C", "lp": 1, "action": "roll"},
               {"id": "D", "label": "Roll on Column D", "lp": 1, "action": "roll"}]
        seen = set()
        for col, cost in (("A", 1), ("B", 1), ("C", 2), ("D", 2)):
            for row in tables.primary_careers(col):
                name = row["career"]
                if name in ("Pick result from Column A", "Roll on Column B"):
                    continue
                if name not in seen:
                    seen.add(name)
                    out.append({"id": f"{col}|{name}", "label": name,
                                "lp": cost, "action": "pick"})
        if self.phase <= 2:
            for entry in character.free_careers:
                for name in _free_career_names(entry):
                    out.append({"id": f"free|{name}",
                                 "label": f"{name} (free career from education)",
                                 "lp": 0, "action": "pick"})
        return out

    def rerolls(self, character) -> list[dict]:
        if self.result:
            return [{"id": "event", "label": "Re-roll career event", "lp": 1}]
        return []

    def reroll(self, character, reroll_id: str):
        if reroll_id != "event" or not self.result:
            raise DecisionError("Nothing to re-roll")
        ev_roll = d20() + d20()
        ev = tables.career_event_for(ev_roll)
        self.result.update({"event_roll": ev_roll, "event": ev["event"],
                            "event_effects": ev["effects"]})

    def _row_skills(self, row: dict, key: str) -> list[str]:
        """Career table skill lists, without free-text placeholders like
        'Any other' / 'Any skill' (the player picks those separately)."""
        raw = row.get(key) or []
        if isinstance(raw, str):
            raw = [raw]
        return [s for s in raw if s in tables.skill_names()]

    def choices(self, character) -> list[dict]:
        if not self.result:
            return []
        row = self.result["data"]
        specs = []
        if row["career"] == "Unemployed":
            specs.append({"name": "other_skill",
                          "label": "Unemployed: one other skill of your choice",
                          "kind": "select", "count": 1,
                          "options": sorted(tables.skill_names())})
            specs.append({"name": "elective_skills",
                          "label": "Elective skill: one skill of your choice",
                          "kind": "select", "count": 1,
                          "options": sorted(tables.skill_names())})
        else:
            specs.append({"name": "elective_skills",
                          "label": "Elective skills: choose two",
                          "kind": "multi", "count": 2,
                          "options": self._row_skills(row, "elective skills")})

        eligible = self._talent_options(character,
                                        self._row_skills(row, "mandatory skills"))
        if eligible:
            specs.append({"name": "talent", "label": "Select one talent",
                          "kind": "select", "count": 1, "options": eligible})

        if len(character.careers) < 2:  # no signature benefit on 3rd/4th career
            sig_options = [s for s in self._row_skills(row, "signature skill")
                           if character.skill(s).expertise >= 1
                           and not character.skill(s).signature]
            if sig_options and len(character.signature_skills()) < \
                    Character.MAX_SIGNATURE_SKILLS:
                specs.append({"name": "signature_skill",
                              "label": "Signature Skill (gains an additional rank)",
                              "kind": "select", "count": 1,
                              "options": sig_options})
        return specs

    def apply(self, character, input: dict):
        character.spend_lp(input.get("lp_spent", 0), self.title)
        result = input["result"]
        choices = input.get("choices", {})
        row = result["data"]
        specs = {s["name"]: s for s in self.choices(character)}

        if len(character.careers) == 0:  # attribute bonuses: first career only
            for attr, bonus in row["attribs"].items():
                if bonus:
                    character.raise_attribute(attr, bonus)

        mandatory = self._row_skills(row, "mandatory skills")
        if row["career"] == "Unemployed":
            mandatory.append(self._choice(choices, "other_skill", specs["other_skill"]))
            elective = [self._choice(choices, "elective_skills",
                                     specs["elective_skills"])]
        else:
            elective = self._multi(choices, specs["elective_skills"])

        for skill in mandatory + elective:
            character.train_skill(skill, 1)

        if "talent" in specs and specs["talent"]["options"]:
            character.gain_talent(self._choice(choices, "talent", specs["talent"]))
        if "signature_skill" in specs:
            character.nominate_signature(
                self._choice(choices, "signature_skill", specs["signature_skill"]))

        character.earnings_floor(row.get("earnings") or 0)

        equipment = row.get("equipment")
        if isinstance(equipment, str):
            character.add_equipment(equipment)
        elif isinstance(equipment, list):
            for item in equipment:
                character.add_equipment(item)

        character.age += result["age_years"]
        if row["career"] == "Unemployed":
            character.unemployed_phases += 1
            if character.unemployed_phases <= 2:
                character.life_points += 1
                character.log("Unemployed: regained one Life point")
        if result.get("free"):
            character.log(f"Used free career option from education: "
                          f"{row['career']}")
        character.careers.append(row["career"])
        character.log(f"Career: {row['career']} for {result['age_years']} years "
                      f"(Column {result['column']}, roll {result['roll']})")
        character.log(f"Career event ({result['event_roll']}): {result['event']}. "
                      f"{result['event_effects']}")


# =====================================================================
# Decision 7: Iconic career
# =====================================================================

def _prereq_met(character, prereq: str) -> bool:
    p = prereq.strip()
    if p.startswith("GM's Permission"):
        return True
    if p in ("Brotherhood only", "Brotherhood"):
        return character.faction == "Brotherhood"
    if p in ("Mishima", "Capitol", "Bauhaus", "Imperial", "Cybertronic", "Whitestar"):
        return character.faction == p
    if p == "Mystic talent":
        return "Mystic" in character.talents
    if "Status" in p:
        needed = [r for s, r in STATUS_RANK.items() if s in p]
        return bool(needed) and character.status_rank() >= min(needed)
    if "military education" in p.lower():
        return (character.education in ("Military Academy", "Teenage Draft")
                or any(c.startswith("Military") for c in character.careers))
    found = [s for s in tables.skill_names() if s in p]
    if found:
        m = re.search(r"Expertise\s*([0-9]+)", p)
        rank = int(m.group(1)) if m else 1
        return any(character.skill(s).expertise >= rank for s in found)
    return True


def _talent_awards(talents_text: str) -> int:
    """How many talents an iconic career awards, parsed from its text."""
    text = _as_text(talents_text)
    if "Instead of talents" in text:
        return 0
    total = 0
    for m in re.finditer(r"([0-9]+|one|two|three)\s+(?:\w+\s+)?talents?\b",
                         text, re.IGNORECASE):
        word = m.group(1).lower()
        total += int(word) if word.isdigit() else \
            {"one": 1, "two": 2, "three": 3}[word]
    for m in re.finditer(r"\b(one|two|three)\s+from\b", text, re.IGNORECASE):
        total += {"one": 1, "two": 2, "three": 3}[m.group(1).lower()]
    if total == 0 and "talent" in text.lower():
        return 1
    return total


class D7IconicCareer(Decision):
    key = "iconic"
    title = "Iconic Career"
    prompt = ("Iconic Careers have prerequisites and an entry skill test: the "
              "difficulty is the number of successes needed on 2d20 against the "
              "chosen skill (attribute + expertise; dice within focus generate an "
              "extra success). One to three Life points reduce the difficulty by "
              "one each, spent before rolling. If you fail the test, you enter a "
              "Primary Career instead.")

    def options(self, character) -> list[dict]:
        out = []
        for c in tables.iconic_careers():
            if all(_prereq_met(character, p) for p in c["prerequisites"]):
                out.append({"id": c["career"], "label": c["career"],
                            "lp": 0, "action": "pick",
                            "note": f"Difficulty {c['difficulty']}"})
        return out

    def pick(self, character, option_id: str):
        c = next((x for x in tables.iconic_careers()
                  if x["career"] == option_id), None)
        if c is None:
            raise DecisionError(f"Unknown iconic career: {option_id}")
        self.result = {"career": c["career"], "data": c, "stage": "test"}

    def choices(self, character) -> list[dict]:
        if not self.result:
            return []
        if self.result.get("stage") == "test":
            data = self.result["data"]
            return [{"name": "test_skill", "label": "Skill for the entry test",
                     "kind": "select", "count": 1,
                     "options": data["mandatory skills"]},
                    {"name": "lp_reduce",
                     "label": "Life points to reduce the difficulty "
                              f"(you have {character.life_points - self.pending_lp})",
                     "kind": "number", "count": 1, "min": 0,
                     "max": min(3, character.life_points - self.pending_lp,
                                data["difficulty"] - 1)}]
        return self.choices_after_test(character)

    def run_test(self, character, choices: dict) -> dict:
        if not self.result or self.result.get("stage") != "test":
            raise DecisionError("Nothing to test")
        data = self.result["data"]
        skill = self._choice(choices, "test_skill",
                             {"options": data["mandatory skills"]})
        try:
            lp_reduce = int(choices.get("lp_reduce", 0) or 0)
        except (TypeError, ValueError):
            lp_reduce = 0
        lp_reduce = max(0, min(lp_reduce, 3, data["difficulty"] - 1,
                               character.life_points - self.pending_lp))
        self.pending_lp += lp_reduce

        skill_obj = character.skill(skill)
        attribute = next(s["attribute"] for s in tables.skills()
                         if s["skill"] == skill)
        tn = character.attr(attribute) + skill_obj.expertise
        difficulty = max(0, data["difficulty"] - lp_reduce)
        dice = [d20(), d20()]
        successes = (sum(1 for d in dice if d <= tn)
                    + sum(1 for d in dice if skill_obj.focus and d <= skill_obj.focus))
        test = {"skill": skill, "attribute": attribute, "lp_reduce": lp_reduce,
                "tn": tn, "difficulty": difficulty, "dice": dice,
                "successes": successes, "passed": successes >= difficulty}
        self.result["stage"] = "tested"
        self.result["test"] = test
        if test["passed"]:
            ev_roll = d20() + d20()
            ev = tables.career_event_for(ev_roll)
            self.result["age_years"] = d6() + 1
            self.result["event_roll"] = ev_roll
            self.result["event"] = ev["event"]
            self.result["event_effects"] = ev["effects"]
        return test

    def choices_after_test(self, character) -> list[dict]:
        if not self.result or not self.result.get("test", {}).get("passed"):
            return []
        data = self.result["data"]
        specs = [{"name": "elective_skills",
                  "label": "Elective skills (2 ranks each): choose two",
                  "kind": "multi", "count": 2,
                  "options": data["elective skills"]}]

        award_skills = [s for s in tables.skill_names()
                        if s in _as_text(data["talents"])]
        if not award_skills:
            award_skills = data["mandatory skills"] + data["elective skills"]
        eligible = self._talent_options(character, award_skills)
        n_awards = _talent_awards(data["talents"])
        if n_awards > 0 and eligible:
            specs.append({"name": "talents", "label": "Select talents",
                          "kind": "multi", "count": min(n_awards, len(eligible)),
                          "options": eligible})

        if len(character.signature_skills()) < Character.MAX_SIGNATURE_SKILLS:
            sig_options = [s for s in data.get("signature skill", [])
                           if character.skill(s).expertise >= 1
                           and not character.skill(s).signature]
            if sig_options:
                specs.append({"name": "signature_skill",
                              "label": "Signature Skill (gains two further ranks)",
                              "kind": "select", "count": 1, "options": sig_options})
        return specs

    def apply(self, character, input: dict):
        character.spend_lp(input.get("lp_spent", 0), self.title)
        result = input["result"]
        choices = input.get("choices", {})
        if not result.get("test", {}).get("passed"):
            raise DecisionError("Entry test not passed")
        data = result["data"]
        specs = {s["name"]: s for s in self.choices_after_test(character)}

        for skill in data["mandatory skills"]:
            character.train_skill(skill, 2)
        for skill in self._multi(choices, specs["elective_skills"]):
            character.train_skill(skill, 2)
        if "talents" in specs:
            for t in self._multi(choices, specs["talents"]):
                character.gain_talent(t)
        elif _talent_awards(data["talents"]) == 0:
            character.log(f"{data['career']}: {data['talents']} (GM adjudicated)")
        if "signature_skill" in specs:
            skill = self._choice(choices, "signature_skill",
                                 specs["signature_skill"])
            character.skill(skill).signature = True
            character.train_skill(skill, 2)

        equipment = data.get("equipment") or []
        if isinstance(equipment, str):
            equipment = [equipment]
        for item in equipment:
            character.add_equipment(item)
        if data.get("earnings") is not None:
            character.earnings_floor(data["earnings"])
        character.iconic_career = data["career"]
        character.careers.append(data["career"])
        character.age += result["age_years"]
        if data.get("special"):
            character.log(f"{data['career']}: {data['special']}")
        test = result["test"]
        character.log(f"Iconic career: {data['career']} (entry test: "
                      f"{test['skill']} TN {test['tn']} vs D{test['difficulty']}, "
                      f"rolled {test['dice']}, {test['successes']} successes)")
        character.log(f"Career event ({result['event_roll']}): {result['event']}. "
                      f"{result['event_effects']}")


class D7IconicFail(Decision):
    """Records Life points lost on a failed iconic entry test."""

    key = "iconic_fail"
    title = "Iconic Career: failed entry test"

    def apply(self, character, input: dict):
        character.spend_lp(input["result"]["lp_spent"], "failed iconic entry test")
        character.log("Failed an Iconic Career entry test; "
                      "you enter a Primary Career instead.")


# =====================================================================
# Decision 8: Final customisation
# =====================================================================

class D8FinalCustomisation(Decision):
    key = "d8"
    title = "Decision 8: Final Customisation"
    prompt = ("Gain two Chronicle points; up to two Life points may be converted "
              "to two Chronicle points each; each remaining Life point converts to "
              "an asset or a skill increase (no skill more than once this way). "
              "Increase one attribute by two or two attributes by one; increase "
              "two skills from 0 to 1; choose one talent. Finally, derived stats "
              "are computed from the character sheet.")

    def extra_actions(self, character) -> list[dict]:
        return [{"id": "relationship", "label": "Roll a relationship "
                                                 "(optional group rule)", "lp": 0}]

    def run_extra(self, character, extra_id: str):
        if extra_id != "relationship":
            raise DecisionError("Unknown action")
        if not self.result:
            self.result = {}
        roll = d20()
        row = next(r for r in tables.relationships() if r["roll"] == roll)
        self.result["relationship_roll"] = roll
        self.result["relationship"] = row["relationship"]

    def choices(self, character) -> list[dict]:
        lp = character.life_points - self.pending_lp
        attribute_names = list(character.attributes)
        trained = sorted(character.skills)
        # only completely untrained skills may take the 0 -> 1 increase
        untrained = sorted(
            s for s in tables.skill_names()
            if s not in character.skills
            or (character.skills[s].expertise == 0
                and character.skills[s].focus == 0))
        specs = [
            {"name": "attr_mode", "label": "Attribute increases",
             "kind": "select", "count": 1,
             "options": ["one attribute +2", "two attributes +1 each"]},
            {"name": "attr_one", "label": "Attribute to increase by 2",
             "kind": "select", "count": 1, "options": attribute_names},
            {"name": "attr_two_a", "label": "First attribute to increase by 1",
             "kind": "select", "count": 1, "options": attribute_names},
            {"name": "attr_two_b", "label": "Second attribute to increase by 1",
             "kind": "select", "count": 1, "options": attribute_names},
            {"name": "skill_1", "label": "First skill increase (from 0 to 1)",
             "kind": "select", "count": 1, "options": untrained},
            {"name": "skill_1_target", "label": "First increase goes to",
             "kind": "select", "count": 1, "options": ["Expertise", "Focus"]},
            {"name": "skill_2", "label": "Second skill increase (from 0 to 1)",
             "kind": "select", "count": 1, "options": untrained},
            {"name": "skill_2_target", "label": "Second increase goes to",
             "kind": "select", "count": 1, "options": ["Expertise", "Focus"]},
            {"name": "talent", "label": "One talent for any of your skills",
             "kind": "select", "count": 1,
             "options": self._talent_options(character, trained)},
        ]
        if character.point_buy:
            specs.append({"name": "lp_note", "label":
                          "Point Buy: leftover Life points are lost and may not "
                          "be traded for assets, skills, or Chronicle points",
                          "kind": "text", "count": 1, "options": []})
        else:
            specs.append({"name": "lp_cp",
                          "label": f"Life points to Chronicle points (max 2, "
                                   f"you have {lp})",
                          "kind": "number", "count": 1, "min": 0, "max": min(2, lp)})
            specs.append({"name": "lp_assets",
                          "label": f"Life points to assets (you have {lp})",
                          "kind": "number", "count": 1, "min": 0, "max": lp})
            specs.append({"name": "lp_skills",
                          "label": "Life points to skill increases "
                                   "(one distinct skill each)",
                          "kind": "multi", "count": None,
                          "options": sorted(character.skills)})
        specs.append({"name": "character_name",
                      "label": "Character name (printed on the sheet)",
                      "kind": "text", "count": 1, "options": []})
        specs.append({"name": "traits",
                      "label": "Character traits (comma separated, optional)",
                      "kind": "text", "count": 1, "options": []})
        return specs

    def _int(self, choices, name, maximum):
        raw = choices.get(name, 0)
        try:
            value = int(raw)
        except (TypeError, ValueError):
            raise DecisionError(f"{name} must be a number")
        return max(0, min(value, maximum))

    def apply(self, character, input: dict):
        choices = input.get("choices", {})
        result = input.get("result") or {}
        specs = {s["name"]: s for s in self.choices(character)}

        # attributes
        mode = self._choice(choices, "attr_mode", specs["attr_mode"])
        if mode.startswith("one"):
            character.raise_attribute(self._choice(choices, "attr_one",
                                                    specs["attr_one"]), 2)
        else:
            a = self._choice(choices, "attr_two_a", specs["attr_two_a"])
            b = self._choice(choices, "attr_two_b", specs["attr_two_b"])
            if a == b:
                raise DecisionError("Choose two different attributes")
            character.raise_attribute(a, 1)
            character.raise_attribute(b, 1)

        # two skills from 0 to 1
        for i in (1, 2):
            skill = self._choice(choices, f"skill_{i}", specs[f"skill_{i}"])
            target = self._choice(choices, f"skill_{i}_target",
                                  specs[f"skill_{i}_target"])
            character.bump_skill_from_zero(skill, "F" if target == "Focus" else "E")

        # one talent
        if specs["talent"]["options"]:
            character.gain_talent(self._choice(choices, "talent", specs["talent"]))

        # life point conversions (standard method only)
        spent_here = 0
        if not character.point_buy:
            lp = character.life_points
            lp_cp = self._int(choices, "lp_cp", min(2, lp))
            lp_assets = self._int(choices, "lp_assets", lp - lp_cp)
            lp_skills = self._multi(choices, specs["lp_skills"], exact=False)
            if lp_cp + lp_assets + len(lp_skills) > lp:
                raise DecisionError("Not enough Life points left for conversions")
            spent_here = lp_cp + lp_assets + len(lp_skills)
            character.chronicle_points += 2 * lp_cp
            for _ in range(lp_assets):
                character.add_assets("Converted a Life point")
            for skill in lp_skills:
                character.train_skill(skill, 1)
        character.spend_lp(spent_here, "final customisation")
        character.chronicle_points += 2

        # traits
        character.name = (choices.get("character_name") or "").strip()
        raw = (choices.get("traits") or "").strip()
        if raw:
            for trait in raw.split(","):
                character.add_trait(trait.strip())

        # relationship
        if result.get("relationship"):
            character.relationship = result["relationship"]
            character.log(f"Relationship ({result['relationship_roll']}): "
                          f"{result['relationship']}")

        derived = character.derived()
        character.log(f"Derived stats: ranged damage +{derived['ranged_bonus']}, "
                      f"close combat damage +{derived['close_combat_bonus']}, "
                      f"influence +{derived['influence']}, "
                      f"mental wounds {derived['mental_wounds']}, "
                      f"assets {derived['assets']}")
