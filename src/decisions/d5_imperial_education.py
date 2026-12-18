"""D5ImperialEducation."""
import tables
from dice import d6, d20, pick
from errors import DecisionError
from .d5_education import D5Education
from .event_mech import resolve_mech_random


class D5ImperialEducation(D5Education):
    """Imperial variant (faction source book): the clan's own 1d6 Education
    Table leads to one of the twelve Imperial schools (a Standard and an
    Elite school in each of six categories), or to a clan college, which the
    book plays with the rules of the school of its type and quality
    (Bartholomew University, Serenity's Military College, Luna Memorial).
    One Life point buys a Standard school, two an Elite one; Brotherhood
    Academy and Apprenticeship count as Standard and Elite. A 2d20 roll of
    13-20 on the Imperial Adolescent Event Table sends the character to the
    clan's own Adolescence Events Table.
    """

    prompt = ("Roll 1d6 on your clan's Education Table to attend one of the "
              "Imperial schools (roll on the Standard or the Elite school "
              "column when the table says so). One Life point selects a "
              "Standard school, two an Elite one; Brotherhood Academy counts "
              "as Standard and Brotherhood Apprenticeship as Elite. "
              "Afterwards roll 2d20 on the Imperial Adolescent Event Table: "
              "13-20 sends you to your clan's own event table (one Life point "
              "re-rolls).")

    #: the Brotherhood's own two options, open to every clan on a Choose One
    BROTHERHOOD = {"Brotherhood Academy": "Brotherhood Educated",
                   "Brotherhood Apprenticeship": "Brotherhood Apprenticeship"}

    # -- the school tables ----------------------------------------------

    def _schools(self) -> list[dict]:
        return tables.imperial_education_blocks()

    def _raw_block(self, name: str) -> dict | None:
        return next((b for b in self._schools()
                     if b["description"] == name), None)

    def _block_for(self, name: str, quality: str = "Standard") -> dict:
        """A school's stat block; a clan college reuses its parent school's."""
        block = self._raw_block(name)
        if block is not None:
            same_as = block.get("same_as")
            if not same_as:
                return block
            base = self._raw_block(same_as.get(quality) or same_as["Standard"])
            if base is None:
                raise DecisionError(f"Unknown education: {name}")
            return {**base, "description": name,
                    "speciality": block["speciality"]}
        core = tables.education_by_name(self.BROTHERHOOD.get(name, name))
        if core is None:
            raise DecisionError(f"Unknown education: {name}")
        return core

    def _block_for_speciality(self, speciality: str, quality: str) -> dict:
        block = next((b for b in self._schools()
                      if b.get("speciality") == speciality
                      and b.get("quality") == quality), None)
        if block is None:
            raise DecisionError(f"No {quality} {speciality} school")
        return block

    def _pickable_schools(self) -> list[str]:
        return [b["description"] for b in self._schools()
                if b.get("quality") in ("Standard", "Elite")
                and not b.get("same_as")]

    def _clan_entry(self, character) -> dict:
        entry = tables.imperial_clan(character.imperial.clan)
        if entry is None:
            raise DecisionError("Resolve the Clan Table (Decision 3) first")
        return entry

    # -- resolving the clan's education table ---------------------------

    def _resolve_education(self, character) -> dict:
        education = self._clan_entry(character)["education"]
        roll = d6()
        row = self._row_for(education["table"], roll)
        cell = row["education"]
        if cell.lower().startswith("roll on standard"):
            return self._column(character, "Standard", roll)
        if cell.lower().startswith("roll on elite"):
            return self._column(character, "Elite", roll)
        if cell == "Choose One":
            return self._choose_one(roll)
        return {"column": f"Clan {self._clan_entry(character)['clan']}",
                "roll": roll, "name": cell, "data": self._block_for(cell)}

    def _column(self, character, quality: str, table_roll: int) -> dict:
        key = "standard" if quality == "Standard" else "elite"
        rows = self._clan_entry(character)["education"].get(key)
        if rows is None:
            raise DecisionError(f"Clan {self._clan_entry(character)['clan']} "
                                f"has no {quality} School Column")
        sub = d6()
        row = self._row_for(rows, sub)
        if row.get("school") == "Choose One":
            return self._choose_one(table_roll)
        if not row.get("school"):
            block = self._block_for_speciality(row["speciality"], quality)
            return {"column": quality, "roll": table_roll,
                    "name": block["description"], "data": block}
        return {"column": quality, "roll": table_roll,
                "name": row["school"],
                "data": self._block_for(row["school"], quality)}

    def _choose_one(self, table_roll: int) -> dict:
        options = self._pickable_schools() + list(self.BROTHERHOOD)
        default = pick(options)
        return {"column": "Choose One", "roll": table_roll, "name": default,
                "data": self._block_for(default), "choose_one": True,
                "options": options}

    @staticmethod
    def _row_for(rows: list[dict], roll: int) -> dict:
        row = tables.find_row(rows, roll)
        if row is None:
            raise DecisionError(f"No education table row for roll {roll}")
        return row

    # -- rolling, picking and the event tables --------------------------

    def _roll_events(self, character) -> dict:
        roll = d20() + d20()
        entry = tables.imperial_clan(character.imperial.clan)
        out = {"adolescent_roll": roll}
        if entry and 13 <= roll <= 20:
            clan_roll = d6()
            event = self._row_for(entry["adolescent_events"], clan_roll)
            out.update({"clan_event_roll": clan_roll,
                        "clan_event": event["event"]})
        else:
            event = tables.adolescent_event_for(character.event_faction, roll)
        out.update({"adolescent_event": event["event"],
                    "adolescent_traits": event.get("traits", ""),
                    "adolescent_effects": event.get("effects", "")})
        mech = event.get("mech") or {}
        if mech:
            out["adolescent_mech"] = resolve_mech_random(mech, out)
        return out

    def _with_events(self, resolved: dict, character) -> dict:
        if character.free:
            # the free method: the adolescent event is picked from the
            # tables as a pending pick
            return {**resolved, "stage": "event"}
        return {**resolved, **self._roll_events(character)}

    def roll(self, character):
        self.result = self._with_events(self._resolve_education(character),
                                        character)

    def _pick(self, character, option_id: str):
        name = option_id.split("|", 1)[-1]
        block = self._block_for(name)
        resolved = {"column": block.get("quality", "Standard"), "roll": None,
                    "name": name, "data": block, "picked": True}
        self.result = self._with_events(resolved, character)

    def _options(self, character) -> list[dict]:
        out = []
        for name in self._pickable_schools():
            block = self._raw_block(name)
            out.append({"id": f"school|{name}",
                        "label": f"{name} ({block['speciality']}, "
                                 f"{block['quality']})",
                        "lp": 1 if block["quality"] == "Standard" else 2,
                        "action": "pick"})
        out.append({"id": "school|Brotherhood Academy",
                    "label": "Brotherhood Academy (Standard, core book)",
                    "lp": 1, "action": "pick"})
        out.append({"id": "school|Brotherhood Apprenticeship",
                    "label": "Brotherhood Apprenticeship (Elite, core book)",
                    "lp": 2, "action": "pick"})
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
        for key in ("adolescent_mech", "clan_event_roll", "clan_event"):
            self.result.pop(key, None)
        self.result.update(self._roll_events(character))

    # -- the free method: the adolescent event is picked from the tables ---
    # The Imperial table's 13-20 band sends the character to the clan's own
    # table, so both tables are offered: the direct rows as "event|<roll>"
    # and the clan rows as "clan|<roll>".

    def pending_options(self, character) -> list[dict]:
        out = []
        for row in tables.adolescent_event_table(character.event_faction):
            if isinstance(row.get("roll"), int):
                out.append({"id": f"event|{row['roll']}",
                            "label": row["event"], "lp": 0, "action": "pick"})
        entry = tables.imperial_clan(character.imperial.clan)
        for row in (entry or {}).get("adolescent_events") or []:
            roll = row.get("roll")
            if roll is None:
                continue
            for value in (roll if isinstance(roll, list) else [roll]):
                out.append({"id": f"clan|{value}",
                            "label": f"Clan event: {row['event']}",
                            "lp": 0, "action": "pick"})
        return out

    def pick_pending(self, character, option_id: str):
        kind, _, raw = option_id.partition("|")
        if kind not in ("event", "clan") or not raw.isdigit():
            raise DecisionError(f"Unknown adolescent event: {option_id}")
        roll = int(raw)
        for key in ("adolescent_roll", "adolescent_event", "adolescent_traits",
                    "adolescent_effects", "adolescent_mech", "clan_event_roll",
                    "clan_event"):
            self.result.pop(key, None)
        if kind == "clan":
            entry = tables.imperial_clan(character.imperial.clan)
            row = self._row_for((entry or {}).get("adolescent_events") or [],
                                roll)
            # no 2d20 is rolled in the free method; the first value of the
            # 13-20 band records that the clan table was used
            self.result["adolescent_roll"] = 13
            self.result["clan_event_roll"] = roll
            self.result["clan_event"] = row["event"]
        else:
            row = tables.find_row(
                tables.adolescent_event_table(character.event_faction), roll)
            if row is None:
                raise DecisionError(f"No adolescent event for roll {roll}")
            self.result["adolescent_roll"] = roll
        self.result.update({"adolescent_event": row["event"],
                            "adolescent_traits": row.get("traits", ""),
                            "adolescent_effects": row.get("effects", "")})
        mech = row.get("mech") or {}
        if mech:
            self.result["adolescent_mech"] = resolve_mech_random(
                mech, self.result)
        self.result.pop("stage", None)

    # -- choices and applying -------------------------------------------

    def _eligible_talent_skills(self, character, data: dict) -> list[str]:
        skills = super()._eligible_talent_skills(character, data)
        if "Elective" in self._talent_text(data):
            skills += [s for s in data["elective skills"] if s not in skills]
        return skills

    def choices(self, character) -> list[dict]:
        specs = super().choices(character)
        if self.result and self.result.get("choose_one"):
            specs.insert(0, {"name": "education_choice",
                             "label": "Rolled Choose One: pick your school",
                             "kind": "select", "count": 1,
                             "options": list(self.result["options"])})
        return specs

    def apply(self, character, data: dict):
        result = data["result"]
        if result.get("choose_one"):
            choices = data.get("choices", {}) or {}
            chosen = choices.get("education_choice") or result["name"]
            if chosen not in result["options"]:
                raise DecisionError(f"Invalid education: {chosen}")
            result = {**result, "name": chosen,
                      "data": self._block_for(chosen)}
            data = {**data, "result": result}
        super().apply(character, data)
        if result.get("clan_event_roll") is not None:
            clan = character.imperial.clan
            character.log(f"Adolescent event roll {result['adolescent_roll']} "
                          f"sent you to Clan {clan}'s table (roll "
                          f"{result['clan_event_roll']})")
