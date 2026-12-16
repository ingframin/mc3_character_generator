"""D5MishimaEducation."""
import re
import tables
from dice import d6
from .d5_education import D5Education
from .base import DecisionError




class D5MishimaEducation(D5Education):
    """Mishima variant (faction source book): education rolls 2d6 on the
    caste's own table (commoner/samurai); Faceless characters always get
    'Grew Up On The Streets'; 1 LP picks from the own caste's table only.
    The Mishiman Adolescent Event Table replaces the core one."""

    prompt = ("Roll 2d6 on your caste's Mishiman Education Table (Faceless: "
              "always 'Grew Up On The Streets'). One Life point picks a result "
              "from your own caste's table. Afterwards roll 2d20 on the Mishiman "
              "Adolescent Event Table (one Life point re-rolls).")

    def _table(self, character) -> list[dict]:
        return tables.education_mishima_table(character.caste or "commoner")

    def _block_for(self, name: str) -> dict:
        block = next((b for b in tables.education_mishima_blocks()
                      if b["description"] == name), None)
        if block is None:
            block = tables.education_by_name(name)
        if block is None:
            raise DecisionError(f"Unknown education: {name}")
        return block

    def _faceless_override(self, character, resolved: dict) -> dict:
        if character.social_status == "Commoner: Faceless":
            return {**resolved, "name": "Grew Up On The Streets",
                    "data": self._block_for("Grew Up On The Streets")}
        return resolved

    def _resolve_mishima(self, character, roll: int) -> dict:
        rows = self._table(character)
        row = next(r for r in rows
                   if roll in (r["roll"] if isinstance(r["roll"], list) else [r["roll"]]))
        name = row["education"]
        if name.lower().startswith("pick result from"):
            others = [r for r in rows
                      if not r["education"].lower().startswith("pick result from")]
            row = others[(d6() - 1) % len(others)]
            name = row["education"]
        resolved = {"column": character.caste, "roll": row["roll"],
                    "name": name, "data": self._block_for(name)}
        return self._faceless_override(character, resolved)

    def roll(self, character):
        self._character_faction = character.faction
        self.result = self._with_events(
            self._resolve_mishima(character, d6() + d6()), character)

    def roll_target(self, character, target: str):
        self.roll(character)

    def pick(self, character, option_id: str):
        self._character_faction = character.faction
        name = option_id
        row = next((r for r in self._table(character)
                    if r["education"] == name), None)
        resolved = {"column": character.caste,
                    "roll": row["roll"] if row else None,
                    "name": name, "data": self._block_for(name), "picked": True}
        resolved = self._faceless_override(character, resolved)
        self.result = self._with_events(resolved, character)

    def options(self, character) -> list[dict]:
        out = [{"id": "roll", "label": "Roll on your caste's education table",
                "lp": 1, "action": "roll"}]
        seen = set()
        for row in self._table(character):
            name = row["education"]
            if name.lower().startswith("pick result from") or name in seen:
                continue
            seen.add(name)
            out.append({"id": name, "label": f"{name} ({character.caste})",
                        "lp": 1, "action": "pick"})
        out.append({"id": "Brotherhood Apprenticeship",
                    "label": "Brotherhood Apprenticeship (GM discretion; replaces "
                             "Taught By A Sage / Temple Upbringing)",
                    "lp": 1, "action": "pick"})
        return out
