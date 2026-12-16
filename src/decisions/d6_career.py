"""D6Career."""
import tables
from dice import d6, d20
from data_model import Character
from .base import Decision, DecisionError
from .common import (
    _apply_event_mech,
    _apply_persecution,
    _career_row,
    _career_rows,
    _free_career_names,
    _match_career_key,
    _resolve_mech_random,
    _roll_column,
    _roll_in_table
)




_LIFELONG_EMPLOYMENT_ERROR = (
    "Lifelong employment: on later career phases you may only continue "
    "your current career, take the Unemployment Table, or (as a "
    "Reservist) Military (basic)")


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

    def _apply_career_variant(self, character, resolved: dict):
        """Faction sub-careers: Mishima swaps in caste-dependent career blocks;
        Capitol and Bauhaus roll the 1d6 sub-career table for expanded careers;
        Bauhaus also has an Unemployment Table."""
        handler = self._VARIANT_HANDLERS.get(character.faction)
        if handler:
            handler(self, character, resolved)

    def _apply_mishima_variant(self, character, resolved: dict):
        variants = tables.career_variants_mishima()
        career = resolved.get("career")
        if not career:
            return
        key = _match_career_key(variants, career)
        if key and character.caste in variants[key]:
            v = variants[key][character.caste]
            resolved["data"] = {**v, "career": career}
            resolved["variant"] = v.get("variant")

    def _apply_capitol_variant(self, character, resolved: dict):
        variants = tables.career_variants_capitol()
        career = resolved.get("career")
        if not career:
            return
        key = _match_career_key(variants, career)
        if not key:
            return
        entry = variants[key]
        sub_roll = d6()
        srow = _roll_in_table(entry["table"], sub_roll)
        resolved["sub_variants"] = entry["variants"]
        resolved["sub_roll"] = sub_roll
        resolved["sub_name"] = srow["variant"]
        resolved["variant_fame"] = entry.get("fame", 0)

    def _apply_bauhaus_variant(self, character, resolved: dict):
        career = resolved.get("career")
        if career == "Unemployed" and character.social_status != "Thrall":
            # Bauhaus Unemployment Table replaces the normal Unemployed career
            u = tables.unemployment_bauhaus()
            uroll = d6()
            urow = _roll_in_table(u["table"], uroll)
            resolved["unemployment_roll"] = uroll
            resolved["unemployment"] = urow["career"]
            resolved["unemployment_variants"] = u["variants"]
            resolved["age_years"] = 2  # unemployment adds only 2 years
            return
        variants = tables.career_variants_bauhaus()
        if not career:
            return
        key = _match_career_key(variants, career)
        if key:
            entry = variants[key]
            sub_roll = d6()
            srow = _roll_in_table(entry["table"], sub_roll)
            resolved["sub_variants"] = entry["variants"]
            resolved["sub_roll"] = sub_roll
            resolved["sub_name"] = srow["variant"]
            resolved["officer_rule"] = bool(entry.get("officer_rule"))

    _VARIANT_HANDLERS = {
        "Mishima": _apply_mishima_variant,
        "Capitol": _apply_capitol_variant,
        "Bauhaus": _apply_bauhaus_variant,
    }

    def _with_events(self, resolved: dict, character) -> dict:
        resolved = dict(resolved)
        resolved["age_years"] = d6() + 1
        self._apply_career_variant(character, resolved)
        resolved.update(self._roll_career_event(character, resolved))
        return resolved

    @staticmethod
    def _roll_career_event(character, resolved: dict) -> dict:
        """Roll the 2d20 faction career event, pre-resolving random mech
        parts against `resolved` (age dice). Shared by the roll and the
        event re-roll."""
        ev_roll = d20() + d20()
        ev = tables.career_event_for(ev_roll, character.faction)
        out = {"event_roll": ev_roll, "event": ev["event"],
               "event_effects": ev["effects"]}
        mech = ev.get("mech") or {}
        if mech:
            out["event_mech"] = _resolve_mech_random(mech, resolved)
        if character.faction == "Mishima":
            out["persecution_roll"] = d20()
        return out

    def can_roll(self):
        return True

    def _bauhaus_prev_career(self, character) -> str | None:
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

    def _bauhaus_had_unemployment(self, character) -> bool:
        unemp = set(tables.unemployment_bauhaus()["variants"].keys())
        return any(c == "Unemployed" or c in unemp for c in character.careers)

    def _bauhaus_locked(self, character) -> bool:
        # lifelong employment: from the 2nd phase on a Bauhauser may only
        # continue his current Primary Career (or unemployment / free Military)
        if character.faction != "Bauhaus" or len(character.careers) < 1:
            return False
        prev = self._bauhaus_prev_career(character)
        return prev is not None and prev not in character.fired_careers

    def roll(self, character):
        self._reject_if_locked(character)
        resolved = _roll_column("A", character.faction)
        if character.faction == "Bauhaus" and \
                self._bauhaus_had_unemployment(character) and \
                resolved["career"] == "Unemployed":
            # never more than one career phase unemployed: the roll shifts
            for _ in range(100):  # bounded; practically always resolves
                if resolved["career"] != "Unemployed":
                    break
                resolved = _roll_column("A", character.faction)
        self.result = self._with_events(resolved, character)

    def roll_target(self, character, target: str):
        self._reject_if_locked(character)
        self.result = self._with_events(_roll_column(target, character.faction), character)

    def _reject_if_locked(self, character):
        if self._bauhaus_locked(character):
            raise DecisionError(_LIFELONG_EMPLOYMENT_ERROR)

    def pick(self, character, option_id: str):
        valid = {o["id"] for o in self.options(character)}
        if option_id not in valid:
            raise DecisionError("That choice is not available now")
        if option_id.startswith("continue|"):
            self._pick_named(character, option_id[len("continue|"):],
                             {"continue": True})
            return
        if option_id.startswith("free|"):
            self._pick_named(character, option_id[len("free|"):],
                             {"free": True})
            return
        col, name = option_id.split("|", 1)
        row = next(r for r in _career_rows(col, character.faction)
                   if r["career"] == name)
        self.result = self._with_events(
            {"column": col, "roll": row["roll"], "career": row["career"],
             "data": row}, character)

    def _pick_named(self, character, name: str, flags: dict | None = None):
        col, row = _career_row(name, character.faction)
        self.result = self._with_events(
            {"column": col, "roll": row["roll"], "career": row["career"],
             "data": row, **(flags or {})}, character)

    def options(self, character) -> list[dict]:
        if character.faction == "Bauhaus" and len(character.careers) >= 1:
            return self._bauhaus_options(character)
        return self._standard_options(character)

    @staticmethod
    def _column_roll_options(columns=("C", "D")) -> list[dict]:
        return [{"id": col, "label": f"Roll on Column {col}", "lp": 1,
                 "action": "roll"} for col in columns]

    def _table_options(self, character, *, columns=("A", "B", "C", "D"),
                       excluded=None, dishonour_pricing=True,
                       free_criminal=False) -> list[dict]:
        """All career rows from the given columns as pick options,
        deduplicated by name, skipping the placeholder meta rows and
        anything the `excluded(name)` predicate rejects."""
        out = []
        seen = set()
        for col, cost in (("A", 1), ("B", 1), ("C", 2), ("D", 2)):
            if col not in columns:
                continue
            for row in _career_rows(col, character.faction):
                name = row["career"]
                if name in ("Pick result from Column A", "Roll on Column B"):
                    continue
                if excluded and excluded(name):
                    continue
                if name in seen:
                    continue
                seen.add(name)
                lp = cost
                label = name
                if dishonour_pricing and name in character.dishonoured_careers:
                    lp += 2
                    label += " (Dishonoured: +2 LP, -1 Earnings)"
                if free_criminal and (name == "Criminal"
                                      or name.startswith("Military")):
                    lp = 0
                if free_criminal and lp == 0:
                    label += " (free: Criminal Record)"
                out.append({"id": f"{col}|{name}", "label": label,
                            "lp": lp, "action": "pick"})
        return out

    def _bauhaus_options(self, character) -> list[dict]:
        """Bauhaus lifelong employment: from the 2nd career phase on, only
        continuing the current Primary Career (or unemployment) is allowed,
        unless fired or returning from Pilgrim/Student unemployment."""
        had_unemp = self._bauhaus_had_unemployment(character)
        prev = self._bauhaus_prev_career(character)
        if prev is not None and prev not in character.fired_careers:
            return self._bauhaus_locked_options(character, prev, had_unemp)
        # fired, or unemployed as the first phase (no career to return to):
        # the full career table is available again, minus a second
        # unemployment phase
        out = []
        if not had_unemp:
            out += self._column_roll_options()
        out += self._table_options(
            character, excluded=(lambda name: name == "Unemployed")
            if had_unemp else None,
            dishonour_pricing=False)
        return out

    @staticmethod
    def _bauhaus_locked_options(character, prev: str, had_unemp: bool) -> list[dict]:
        out = [{"id": f"continue|{prev}",
                "label": f"Continue: {prev} (gains one Promotion)",
                "lp": 0, "action": "pick"}]
        if not had_unemp:
            out.append({"id": "A|Unemployed",
                        "label": "Unemployed (Bauhaus Unemployment Table)"
                                 if character.social_status != "Thrall"
                                 else "Unemployed (normal career)",
                        "lp": 0, "action": "pick"})
        if character.reserves:
            out.append({"id": "free|Military (basic)",
                        "label": "Military (basic) (free: Reservist)",
                        "lp": 0, "action": "pick"})
        return out

    def _standard_options(self, character) -> list[dict]:
        """The full career table plus free education careers. With a
        Criminal Record on the first career (Capitol): only Columns A/B,
        never police or corporate executive, Criminal/Military are free."""
        criminal_first = character.criminal_record and len(character.careers) == 0
        out = []
        if not criminal_first:
            out += self._column_roll_options()
        out += self._table_options(
            character,
            columns=("A", "B") if criminal_first else ("A", "B", "C", "D"),
            excluded=(lambda name: name.startswith("Police")
                      or name == "Corporate Executive")
            if criminal_first else None,
            free_criminal=criminal_first)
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
        self.result.update(self._roll_career_event(character, self.result))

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
        mech = self.result.get("event_mech") or {}
        return (self._sub_career_spec()
                + self._trial_outcome_spec(mech)
                + self._unemployment_specs(character)
                + self._choice26_spec(mech)
                + self._elective_specs(character, row)
                + self._talent_spec(character, row)
                + self._signature_specs(character, row))

    def _sub_career_spec(self) -> list[dict]:
        if not self.result.get("sub_variants"):
            return []
        return [{"name": "sub_career",
                 "label": "Sub-career (pick one, or keep the roll)",
                 "kind": "select", "count": 1,
                 "options": list(self.result["sub_variants"].keys())}]

    @staticmethod
    def _trial_outcome_spec(mech: dict) -> list[dict]:
        if not mech.get("trial_choice"):
            return []
        return [{"name": "trial_outcome",
                 "label": "Trial outcome (event 18: Caught)",
                 "kind": "select", "count": 1,
                 "options": ["win", "lose"]}]

    def _unemployment_specs(self, character) -> list[dict]:
        """Bauhaus Unemployment Table: the allowed careers (entry
        restrictions applied) plus the rolled career's elective skill."""
        if not self.result.get("unemployment_variants"):
            return []
        variants = self.result["unemployment_variants"]
        allowed = []
        for name, block in variants.items():
            if not isinstance(block, dict):
                allowed.append(name)
                continue
            if character.education in block.get("barred_education", []):
                continue
            if any(c == b or c.startswith(b)
                   for b in block.get("barred_careers", [])
                   for c in character.careers):
                continue
            if character.social_status == "Thrall" and name.startswith("Student"):
                continue  # Thralls may not take the Student careers
            allowed.append(name)
        if self.result.get("unemployment") in allowed:
            allowed = [self.result["unemployment"]] + \
                      [n for n in allowed if n != self.result["unemployment"]]
        block = variants.get(self.result["unemployment"], {})
        return [{"name": "unemployed_career",
                 "label": "Unemployment (roll or choose)",
                 "kind": "select", "count": 1,
                 "options": allowed or [self.result["unemployment"]]},
                {"name": "elective_skills",
                 "label": "Elective skill: one of",
                 "kind": "select", "count": 1,
                 "options": self._row_skills(block, "elective skills")}]

    @staticmethod
    def _choice26_spec(mech: dict) -> list[dict]:
        if not mech.get("choice26"):
            return []
        return [{"name": "choice26",
                 "label": "Reserve duty: choose one effect",
                 "kind": "select", "count": 1,
                 "options": ["Reduce Serious Wounds by one",
                             "Gain an enemy in a random corporation",
                             "Reduce Mental Wounds by one"]}]

    def _elective_specs(self, character, row: dict) -> list[dict]:
        if self.result.get("unemployment_variants"):
            return []
        if row["career"] == "Unemployed":
            return [{"name": "other_skill",
                     "label": "Unemployed: one other skill of your choice",
                     "kind": "select", "count": 1,
                     "options": sorted(tables.skill_names())},
                    {"name": "elective_skills",
                     "label": "Elective skill: one skill of your choice",
                     "kind": "select", "count": 1,
                     "options": sorted(tables.skill_names())}]
        elective_options = self._row_skills(row, "elective skills")
        if self.result.get("sub_variants") and self.result.get("officer_rule"):
            block = self.result["sub_variants"].get(self.result.get("sub_name"))
            if isinstance(block, dict) and block.get("officer elective skills") \
                    and (character.is_noble()
                         or character.education == "Officer Training"):
                elective_options = self._row_skills(block, "officer elective skills")
        if character.reserves and character.reserves not in elective_options \
                and character.reserves not in self._row_skills(row, "mandatory skills"):
            elective_options = elective_options + [character.reserves]
        return [{"name": "elective_skills",
                 "label": "Elective skills: choose two",
                 "kind": "multi", "count": 2,
                 "options": elective_options}]

    def _talent_spec(self, character, row: dict) -> list[dict]:
        eligible = self._talent_options(character,
                                        self._row_skills(row, "mandatory skills"))
        if not eligible:
            return []
        return [{"name": "talent", "label": "Select one talent",
                 "kind": "select", "count": 1, "options": eligible}]

    def _signature_specs(self, character, row: dict) -> list[dict]:
        if len(character.careers) < 2:  # no signature benefit on 3rd/4th career
            sig_options = [s for s in self._row_skills(row, "signature skill")
                           if character.skill(s).expertise >= 1
                           and not character.skill(s).signature]
            if sig_options and len(character.signature_skills()) < \
                    Character.MAX_SIGNATURE_SKILLS:
                return [{"name": "signature_skill",
                         "label": "Signature Skill (gains an additional rank)",
                         "kind": "select", "count": 1,
                         "options": sig_options}]
            return []
        if not (character.faction == "Bauhaus" and self.phase >= 3
                and character.promotions >= 2):
            return []
        # Bauhaus: on the 3rd/4th career phase, spend two Promotions to
        # replace an existing Signature Skill (< 4 ranks) with one of the
        # current career's Signature Skills.
        replaceable = [s.name for s in character.signature_skills()
                       if s.expertise + s.focus < 4]
        new_options = [s for s in self._row_skills(row, "signature skill")
                       if character.skill(s).expertise >= 1
                       and not character.skill(s).signature]
        if not (replaceable and new_options):
            return []
        return [{"name": "sig_replace_old",
                 "label": "Signature Skill to replace "
                          "(spends 2 Promotions)",
                 "kind": "select", "count": 1,
                 "options": replaceable},
                {"name": "sig_replace_new",
                 "label": "New Signature Skill (from this career)",
                 "kind": "select", "count": 1,
                 "options": new_options}]

    def apply(self, character, data: dict):
        character.spend_lp(data.get("lp_spent", 0), self.title)
        result = data["result"]
        choices = data.get("choices", {})
        # specs as rendered to the player (before the sub-career swap below)
        specs = {s["name"]: s for s in self.choices(character)}
        row, variant = self._resolve_row(character, result, choices)

        self._apply_attribute_bonuses(character, row)
        self._apply_skills(character, row, choices, specs)
        self._apply_talents_and_signatures(character, choices, specs)
        self._apply_career_record(character, result, row, variant)
        self._apply_event_outcomes(character, result, row, choices)

    def _resolve_row(self, character, result: dict, choices: dict) -> tuple[dict, str | None]:
        """Swap the rolled career row for the chosen sub-career or
        unemployment variant block, validating the choice.
        Returns (row, variant name)."""
        row = result["data"]
        variant = None
        if result.get("sub_variants"):
            chosen = choices.get("sub_career") or result.get("sub_name")
            if chosen not in result["sub_variants"]:
                raise DecisionError(f"Invalid sub-career: {chosen}")
            block = result["sub_variants"][chosen]
            if block == "core":
                _, block = _career_row(result["career"], character.faction)
            row = {**block, "career": result["career"]}
            variant = chosen
        if result.get("unemployment_variants"):
            chosen = choices.get("unemployed_career") or result.get("unemployment")
            if chosen not in result["unemployment_variants"]:
                raise DecisionError(f"Invalid unemployment career: {chosen}")
            block = result["unemployment_variants"][chosen]
            barred_edu = block.get("barred_education", []) if isinstance(block, dict) else []
            barred_car = block.get("barred_careers", []) if isinstance(block, dict) else []
            if character.education in barred_edu or any(
                    c == b or c.startswith(b)
                    for b in barred_car for c in character.careers):
                raise DecisionError(f"Entry restriction for {chosen}: "
                                    f"{block.get('restriction', '')}")
            row = {**block, "career": chosen}
            variant = chosen
        return row, variant

    @staticmethod
    def _apply_attribute_bonuses(character, row: dict):
        if len(character.careers) == 0:  # attribute bonuses: first career only
            for attr, bonus in row["attribs"].items():
                if bonus:
                    character.raise_attribute(attr, bonus)

    def _apply_skills(self, character, row: dict, choices: dict, specs: dict):
        mandatory = self._row_skills(row, "mandatory skills")
        if row["career"] == "Unemployed":
            mandatory.append(self._choice(
                choices, "other_skill", self._spec(specs, "other_skill")))
            elective = [self._choice(
                choices, "elective_skills", self._spec(specs, "elective_skills"))]
        else:
            elective = self._multi(choices, self._spec(specs, "elective_skills"))
        for skill in mandatory + elective:
            character.train_skill(skill, 1)

    @staticmethod
    def _spec(specs: dict, name: str) -> dict:
        """A choice spec by name; DecisionError instead of KeyError if the
        character state drifted between rendering and applying."""
        if name not in specs:
            raise DecisionError(f"Choices for {name} are not available; "
                                "re-roll the career")
        return specs[name]

    def _apply_talents_and_signatures(self, character, choices: dict, specs: dict):
        if "talent" in specs and specs["talent"]["options"]:
            character.gain_talent(self._choice(choices, "talent", specs["talent"]))
        if "signature_skill" in specs:
            character.nominate_signature(
                self._choice(choices, "signature_skill", specs["signature_skill"]))
        if "sig_replace_old" in specs:
            old = self._choice(choices, "sig_replace_old", specs["sig_replace_old"])
            new = self._choice(choices, "sig_replace_new", specs["sig_replace_new"])
            character.promotions -= 2
            character.skill(old).signature = False
            character.skill(new).signature = True
            character.train_skill(new, 1)
            character.log(f"Spent 2 Promotions: Signature Skill {old} replaced "
                          f"by {new} (now {character.promotions})")

    def _apply_career_record(self, character, result: dict, row: dict,
                             variant: str | None):
        """Record the career: earnings, equipment, age, unemployment phases,
        career history and its log entries, dishonoured re-entry."""
        character.earnings_floor(row.get("earnings") or 0)

        equipment = row.get("equipment")
        if isinstance(equipment, str):
            character.add_equipment(equipment)
        elif isinstance(equipment, list):
            for item in equipment:
                character.add_equipment(item)

        character.age += result["age_years"]
        if row["career"] == "Unemployed":
            self._regain_lp_if_unemployed(character)
        if result.get("free"):
            character.log(f"Used free career option from education: "
                          f"{row['career']}")
        character.careers.append(row["career"])
        character.log(f"Career: {row['career']} for {result['age_years']} years "
                      f"(Column {result['column']}, roll {result['roll']})")
        if variant:
            character.log(f"Career variant: {variant}")
        if row["career"] in character.dishonoured_careers and not result.get("free"):
            character.adjust_earnings(-1)
            character.log(f"Dishonoured re-entry into {row['career']}: "
                          "-1 Earnings Rating")

    def _apply_event_outcomes(self, character, result: dict, row: dict,
                              choices: dict):
        mech = result.get("event_mech") or {}
        _apply_persecution(character, result, "persecution_roll")
        _apply_event_mech(character, mech, result)
        if result.get("variant_fame"):
            character.add_fame(result["variant_fame"])
        if character.faction == "Capitol" and row["career"].startswith("Military"):
            character.add_military_years(result["age_years"])
        if mech.get("trial_choice"):
            outcome = choices.get("trial_outcome")
            if outcome == "win":
                character.adjust_earnings(-1)
                character.log("Won the trial: -1 Earnings Rating; owe four "
                              "assets in legal fees")
            elif outcome == "lose":
                character.gain_criminal_record()
            else:
                raise DecisionError("Choose the trial outcome (win or lose)")
        if result.get("continue"):
            character.promotions += 1
            character.log(f"Continued {row['career']}: gained one Promotion "
                          f"(now {character.promotions})")
        if result.get("unemployment"):
            self._regain_lp_if_unemployed(character)
            if row.get("promotion"):
                character.promotions += row["promotion"]
                character.log(f"Gained {row['promotion']} Promotion(s) "
                              f"from {row['career']}")
        if mech.get("choice26"):
            c26 = choices.get("choice26")
            if c26 == "Reduce Serious Wounds by one":
                character.wounds_delta["serious"] = \
                    character.wounds_delta.get("serious", 0) - 1
            elif c26 == "Gain an enemy in a random corporation":
                character.log("Gained an enemy in a random corporation")
            elif c26 == "Reduce Mental Wounds by one":
                character.bonus_mental_wounds -= 1
            else:
                raise DecisionError("Choose one effect for the Reserve duty event")
        character.log(f"Career event ({result['event_roll']}): {result['event']}. "
                      f"{result['event_effects']}")

    @staticmethod
    def _regain_lp_if_unemployed(character):
        character.unemployed_phases += 1
        if character.unemployed_phases <= 2:
            character.life_points += 1
            character.log("Unemployed: regained one Life point")
