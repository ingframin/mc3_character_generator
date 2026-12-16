"""D5CapitolEducation."""
import re
import tables
from dice import d6
from .d5_education import D5Education
from .base import DecisionError




class D5CapitolEducation(D5Education):
    """Capitol variant (faction source book): the Capitol Education Table
    (same LP costs as core) with two new options — Streetwise (1d6 sub-table)
    and Athletic Scholarship — and the Capitol Adolescent Event Table."""

    prompt = ("Roll 1d6 on Column A of the Capitol Education Table. One Life "
              "point picks (or rolls) from Column A or B; two Life points pick "
              "(or roll) from Column C. Afterwards roll 2d20 on the Capitol "
              "Adolescent Event Table (one Life point re-rolls).")

    def _names(self) -> dict:
        return tables.education_names_capitol()

    def _block_for(self, name: str) -> dict:
        block = next((b for b in tables.education_capitol_blocks()
                      if b["description"] == name), None)
        if block is None:
            block = tables.education_by_name(name)
        if block is None:
            raise DecisionError(f"Unknown education: {name}")
        return block

    def _resolve_capitol(self, character, column: str, roll: int) -> dict:
        cols = self._names()["columns"]
        row = next(r for r in cols if r["roll"] == roll)
        name = row[column]
        if name.lower().startswith("pick result from"):
            others = [r for r in cols if r["roll"] <= 5]
            row = others[(d6() - 1) % len(others)]
            name = row["A"]
            roll = row["roll"]
        resolved = {"column": column, "roll": roll, "name": name}
        if name == "Streetwise":
            sub_table = self._names()["streetwise_table"]
            sub_roll = d6()
            srow = next(r for r in sub_table
                        if sub_roll in (r["roll"] if isinstance(r["roll"], list)
                                        else [r["roll"]]))
            seen, options = set(), []
            for r in sub_table:
                if r["education"] not in seen:
                    seen.add(r["education"])
                    options.append(r["education"])
            resolved.update({"sub_roll": sub_roll, "sub_name": srow["education"],
                             "sub_options": options,
                             "name": f"Streetwise ({srow['education']})",
                             "data": self._block_for(srow["education"])})
        else:
            resolved["data"] = self._block_for(name)
        return resolved

    def roll(self, character):
        self._character_faction = character.faction
        self.result = self._with_events(
            self._resolve_capitol(character, "A", d6()), character)

    def roll_target(self, character, target: str):
        self._character_faction = character.faction
        self.result = self._with_events(
            self._resolve_capitol(character, target, d6()), character)

    def pick(self, character, option_id: str):
        self._character_faction = character.faction
        column, name = option_id.split("|", 1)
        roll = next(r["roll"] for r in self._names()["columns"]
                    if r.get(column) == name)
        self.result = self._with_events(
            self._resolve_capitol(character, column, roll), character)

    def options(self, character) -> list[dict]:
        out = [{"id": "B", "label": "Roll on Column B", "lp": 1, "action": "roll"},
               {"id": "C", "label": "Roll on Column C", "lp": 2, "action": "roll"}]
        for col, cost in (("A", 1), ("B", 1), ("C", 2)):
            for row in self._names()["columns"]:
                name = row[col]
                if name.lower().startswith("pick result from"):
                    continue
                out.append({"id": f"{col}|{name}",
                            "label": f"{name} (Column {col})",
                            "lp": cost, "action": "pick"})
        return out

    def choices(self, character) -> list[dict]:
        specs = super().choices(character)
        if self.result and self.result.get("sub_options"):
            specs.insert(0, {"name": "streetwise_sub",
                             "label": "Streetwise education (pick or keep the roll)",
                             "kind": "select", "count": 1,
                             "options": self.result["sub_options"]})
        return specs

    def apply(self, character, input: dict):
        result = input["result"]
        if result.get("sub_options"):
            chosen = (input.get("choices", {}) or {}).get("streetwise_sub") \
                or result.get("sub_name")
            if chosen not in result["sub_options"]:
                raise DecisionError(f"Invalid streetwise option: {chosen}")
            result = {**result, "name": f"Streetwise ({chosen})",
                      "data": self._block_for(chosen)}
            input = {**input, "result": result}
        super().apply(character, input)
