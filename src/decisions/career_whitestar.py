"""D6WhitestarCareer: the Whitestar primary-career phase."""
from dice import d20
from errors import DecisionError
from .career_rolling import CareerRoller
from .career_tables import career_row, career_rows, is_meta_row, row_skills
from .d6_career import D6Career

#: the Dark Symmetry Icon face of a d20
DARK_SYMMETRY_ICON = 20

MILITIA = "Preservation (Military)"
ACCEPT_FIRING = "Accept being fired"
BUY_OFF = "Spend a Federation Commendation to avoid being fired"


class D6WhitestarCareer(D6Career):
    """Whitestar variant (faction source book): the Whitestar Primary Career
    Table (columns A-D) with the Organisation, Renewal (Technical), Gathering
    and Preservation (Military) sub-tables.

    Careers cross boundaries in the Federation, so from the second Career
    Phase on a character may roll or pick freely; continuing a career for a
    second subsequent phase, and entering an Iconic Career, each earn one
    Federation Commendation. Unemployment adds two years instead of 1d6+1, may
    be replaced by any Column A result or by the Militia, and two d20 decide
    whether the system catches up with the character. A Criminal Record
    restricts the table to Columns A and B."""

    def roll(self, character):
        super().roll(character)
        self._note_unemployment(character)

    def roll_target(self, character, target: str):
        super().roll_target(character, target)
        self._note_unemployment(character)

    def pick(self, character, option_id: str):
        if option_id.startswith("free|"):
            self._pick_free(character, option_id)
            return
        if option_id.startswith("sdvc|"):
            self._pick_checked(character, option_id, option_id[len("sdvc|"):],
                               {"sdvc": True})
            return
        super().pick(character, option_id)
        self._note_unemployment(character)

    # ---------- options ----------

    def options(self, character) -> list[dict]:
        out = super().options(character)
        record = character.whitestar.criminal_record
        if record:
            out = [o for o in out if o["id"].split("|")[0] in ("A", "B")]
            for option in out:
                if option["id"].split("|")[-1] in ("Criminal", MILITIA):
                    option["lp"] = 0
                    option["label"] += " (free: Criminal Record)"
        if self.phase >= 2:
            for option in out:
                option["lp"] = 0
        if character.whitestar.sdvc_skill:
            out.append({"id": f"sdvc|{MILITIA}",
                        "label": f"{MILITIA} (free: Stronghold Defence "
                                 "Volunteer Cadre)",
                        "lp": 0, "action": "pick"})
        return out

    def extra_actions(self, character) -> list[dict]:
        """The Whitestar unemployment rule: the result may be ignored."""
        if not self.result or self.result.get("career") != "Unemployed":
            return []
        return [{"id": f"unemployed|{name}",
                 "label": f"Ignore the Unemployed result and enter: {name}",
                 "lp": 0}
                for name in self._unemployment_alternatives(character)]

    def run_extra(self, character, extra_id: str):
        if not extra_id.startswith("unemployed|") or not self.result:
            raise DecisionError("Unknown action")
        name = extra_id.split("|", 1)[1]
        if name not in self._unemployment_alternatives(character):
            raise DecisionError("That career is not available now")
        self._pick_named(character, name, {"unemployment_override": True})

    # ---------- choices ----------

    def choices(self, character) -> list[dict]:
        specs = super().choices(character)
        if not self.result:
            return specs
        self._merge_sub_electives(specs)
        self._add_officer_electives(character, specs)
        self._add_sdvc_elective(character, specs)
        self._add_commendation_spec(character, specs)
        return specs

    def _merge_sub_electives(self, specs: list[dict]) -> None:
        """The sub-tables differ in their Elective Skills, so the electives of
        every sub-career of the rolled family are offered."""
        variants = self.result.get("sub_variants") or {}
        rolled = self.result.get("sub_name")
        blocks = [variants[rolled]] if rolled in variants else []
        blocks += [b for n, b in variants.items() if n != rolled]
        merged: list[str] = []
        for block in blocks:
            if not isinstance(block, dict):
                continue
            for skill in row_skills(block, "elective skills"):
                if skill not in merged:
                    merged.append(skill)
        if not merged:
            return
        for spec in specs:
            if spec["name"] == "elective_skills":
                spec["options"] = merged

    def _add_officer_electives(self, character, specs: list[dict]) -> None:
        """A Streltsy may serve as an officer, with the Officer Elective Skills
        listed in the career entry."""
        if not self.result.get("officer_rule"):
            return
        block = (self.result.get("sub_variants") or {}).get(
            self.result.get("sub_name"))
        officer = block.get("officer elective skills") \
            if isinstance(block, dict) else None
        if not officer:
            return
        command = character.skill("Command").expertise >= 1
        if not (character.careers or command):
            return
        for spec in specs:
            if spec["name"] == "elective_skills":
                spec["options"] = list(spec["options"]) + [
                    skill for skill in officer
                    if skill not in spec["options"]]
                spec["label"] = (f"{spec['label']} (the Streltsy's Officer "
                                 "Elective Skills are available)")

    def _add_sdvc_elective(self, character, specs: list[dict]) -> None:
        """The Cadre skill counts as an Elective Skill in every career that
        does not already provide it."""
        skill = character.whitestar.sdvc_skill
        if not skill:
            return
        row = self.result["data"]
        taken = row_skills(row, "mandatory skills") + \
            row_skills(row, "elective skills")
        for spec in specs:
            if spec["name"] == "elective_skills" and skill not in taken \
                    and skill not in spec["options"]:
                spec["options"] = list(spec["options"]) + [skill]

    def _add_commendation_spec(self, character, specs: list[dict]) -> None:
        mech = self.result.get("event_mech") or {}
        if not mech.get("commendation_avoidable"):
            return
        if character.whitestar.commendations < 1:
            return
        specs.append({"name": "commendation_spend",
                      "label": "Accused of a serious crime: you are Fired, "
                               "unless you spend a Federation Commendation",
                      "kind": "select", "count": 1,
                      "options": [ACCEPT_FIRING, BUY_OFF]})

    # ---------- applying ----------

    def apply(self, character, data: dict):
        state = character.whitestar
        before = len(character.careers)
        previous = self._previous_primary(character)
        super().apply(character, data)
        result = data["result"]
        choices = data.get("choices") or {}
        career = (character.careers[-1]
                  if len(character.careers) > before else None)
        if career and previous and career == previous:
            state.add_commendations(
                1, f"continued {career} for a second subsequent Career Phase")
            character.log(f"Continued {career}: gained one Federation "
                          f"Commendation (now {state.commendations})")
        if result.get("sdvc"):
            character.log(f"Entered the Military Primary Career through the "
                          f"Stronghold Defence Volunteer Cadre: {career}")
        if result.get("unemployment_override"):
            character.log(f"Ignored the Unemployed result: you enter {career}")
        self._apply_unemployment(character, result)
        self._apply_commendation_choice(character, result, choices)

    def _apply_unemployment(self, character, result: dict) -> None:
        if result.get("career") != "Unemployed":
            return
        character.log("Unemployed: two years added instead of 1d6+1; the two "
                      f"d20 rolled {result.get('unemployment_dice')}")
        if result.get("unemployment_icons"):
            character.whitestar.forced_iconic = "Nameless or Waste Walker"
            character.log("Dark Symmetry Icons: the system has caught up with "
                          "you. Your next career choice must be the Nameless "
                          "or the Waste Walker Iconic Career")
        elif self.phase >= 2:
            character.log("You may begin play immediately, though you are "
                          "tarnished as a freeloader and ostracised by "
                          "Whitestar society until you redeem yourself")

    def _apply_commendation_choice(self, character, result: dict,
                                   choices: dict) -> None:
        mech = result.get("event_mech") or {}
        if not mech.get("commendation_avoidable"):
            return
        if choices.get("commendation_spend") == BUY_OFF and \
                character.whitestar.commendations > 0:
            character.whitestar.add_commendations(
                -1, "bought off a criminal accusation")
            character.log("Spent a Federation Commendation: you are not fired")
            return
        character.whitestar.record_firing(
            character.careers[-1] if character.careers else None)

    # ---------- rolling helpers ----------

    def _note_unemployment(self, character) -> None:
        """Two years, and two d20 decide whether the system catches up. Rolled
        here so that apply() only replays recorded data."""
        if not self.result or self.result.get("career") != "Unemployed":
            return
        dice = [d20(), d20()]
        self.result["age_years"] = 2
        self.result["unemployment_dice"] = dice
        self.result["unemployment_icons"] = sum(
            1 for die in dice if die == DARK_SYMMETRY_ICON)

    def _unemployment_alternatives(self, character) -> list[str]:
        """Column A results or the Militia on the first career phase; the
        current career or the Militia afterwards."""
        names: list[str] = []
        if self.phase <= 1:
            for row in career_rows("A", character.faction):
                if not is_meta_row(row) and row["career"] != "Unemployed" \
                        and row["career"] not in names:
                    names.append(row["career"])
        else:
            previous = self._previous_primary(character)
            if previous:
                names.append(previous)
        if MILITIA not in names:
            names.append(MILITIA)
        return names

    @staticmethod
    def _previous_primary(character) -> str | None:
        for name in reversed(character.careers):
            if name != character.iconic_career and name != "Unemployed":
                return name
        return None

    def _pick_free(self, character, option_id: str) -> None:
        """A free career from education: the Whitestar table renames a few core
        careers, so a name it does not carry is taken from the core table."""
        name = option_id[len("free|"):]
        if self._in_table(name):
            self._pick_checked(character, option_id, name, {"free": True})
            return
        if option_id not in {o["id"] for o in self.options(character)}:
            raise DecisionError("That choice is not available now")
        column, row = career_row(name)
        self.result = CareerRoller.with_events(
            {"column": column, "roll": row["roll"], "career": row["career"],
             "data": row, "free": True}, character)
        self._note_unemployment(character)

    def _pick_checked(self, character, option_id: str, name: str,
                      flags: dict) -> None:
        if option_id not in {o["id"] for o in self.options(character)}:
            raise DecisionError("That choice is not available now")
        self._pick_named(character, name, flags)
        self._note_unemployment(character)

    @staticmethod
    def _in_table(name: str) -> bool:
        try:
            career_row(name, "Whitestar")
        except DecisionError:
            return False
        return True
