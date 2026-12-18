"""D5CybertronicEducation."""
import tables
from dice import d6, d20
from errors import DecisionError
from .d5_education import D5Education


class D5CybertronicEducation(D5Education):
    """Cybertronic variant (faction source book): education depends on the
    Pillar, so 1d6 is rolled on the Cybertronic Education Table row of the
    character's AEM, RDM or SWI column; the results themselves are the core
    book's. Cybertronic characters ignore the Career entry of an Education
    (the Primary Career comes from the Pillar instead), and never attend a
    Brotherhood school: no such result is on the table.

    One Life point picks a result from the Pillar's column; Managerial
    Education, Post-Graduate Technical, Creative Education and Officer Trained
    cost two. VACs roll the core book's Adolescent Event Table, TIFFs the TIFF
    Adolescent Event Table.
    """

    prompt = ("Roll 1d6 on your Pillar's column of the Cybertronic Education "
              "Table. One Life point picks a result from that column (two "
              "points for Managerial Education, Post-Graduate Technical, "
              "Creative Education or Officer Trained). The Career entry of an "
              "Education is ignored. Afterwards VACs roll 2d20 on the core "
              "Adolescent Event Table and TIFFs on the TIFF Adolescent Event "
              "Table (one Life point re-rolls).")

    #: the results that cost two Life points to pick
    TWO_LIFE_POINTS = ("Managerial Education", "Post-Graduate Technical",
                       "Creative Education", "Officer Trained")

    #: the book's names that differ from the core table's own spelling
    ALIASES = {"Post-Graduate Technical": "Post Graduate Technical"}

    def _pillar(self, character) -> str:
        pillar = character.cybertronic.pillar
        if not pillar:
            raise DecisionError("Your Pillar is not established: resolve "
                                "Decision 3 first")
        return pillar

    def _rows(self, character) -> list[dict]:
        return tables.education_cybertronic_table(self._pillar(character))

    def _block_for(self, name: str) -> dict:
        block = tables.education_by_name(self.ALIASES.get(name, name))
        if block is None:
            raise DecisionError(f"Unknown education: {name}")
        return block

    def _resolved(self, character, roll: int, name: str | None = None) -> dict:
        row = next((r for r in self._rows(character) if self._covers(r, roll)),
                   None)
        if row is None:
            raise DecisionError(f"No education for roll {roll} on the "
                                f"{self._pillar(character)} table")
        name = name or row["education"]
        return {"column": self._pillar(character), "roll": row["roll"],
                "name": name, "data": self._block_for(name)}

    @staticmethod
    def _covers(row: dict, roll: int) -> bool:
        rolls = row["roll"]
        return roll in (rolls if isinstance(rolls, list) else [rolls])

    def roll(self, character):
        self.result = self._with_events(self._resolved(character, d6()),
                                        character)

    def roll_target(self, character, target: str):
        self.roll(character)

    def _pick(self, character, option_id: str):
        if option_id not in {o["id"] for o in self.options(character)}:
            raise DecisionError(f"Unknown education for your Pillar: "
                                f"{option_id}")
        roll = next(r["roll"] for r in self._rows(character)
                    if r["education"] == option_id)
        resolved = self._resolved(character, roll, option_id)
        self.result = self._with_events({**resolved, "picked": True},
                                        character)

    def _options(self, character) -> list[dict]:
        out = []
        seen: set[str] = set()
        for row in self._rows(character):
            name = row["education"]
            if name in seen:
                continue
            seen.add(name)
            out.append({"id": name,
                        "label": f"{name} ({self._pillar(character)} column)",
                        "lp": 2 if name in self.TWO_LIFE_POINTS else 1,
                        "action": "pick"})
        return out

    def _roll_adolescent(self, character) -> tuple[int, dict]:
        """VACs roll the core book's table, TIFFs the TIFF table."""
        roll = d20() + d20()
        if character.cybertronic.employee_type == "TIFF":
            return roll, tables.adolescent_event_tiff(roll)
        return roll, tables.adolescent_event_for(None, roll)

    def _event_rows(self, character) -> list[dict]:
        """The same tables the rolls use, for the free method's event pick."""
        if character.cybertronic.employee_type == "TIFF":
            return tables.adolescent_event_tiff_table()
        return tables.adolescent_event_table(None)

    def apply(self, character, data: dict):
        result = data.get("result") or {}
        block = dict(result.get("data") or {})
        # Cybertronic characters ignore the Career entry of an Education
        block.pop("Free career", None)
        super().apply(character, {**data, "result": {**result, "data": block}})
        character.log("Cybertronic characters ignore the Career entry of an "
                      "Education: the Primary Career comes from the Pillar")
