"""D6CybertronicCareer."""
import tables
from dice import d6
from errors import DecisionError
from .career_rolling import CareerRoller
from .d6_career import D6Career


class D6CybertronicCareer(D6Career):
    """Cybertronic variant (faction source book): the Primary Career Table is
    organised by Pillar and Division, so 1d6 is rolled on the column of the
    character's own Pillar and the employee type then picks which of the two
    careers of the division rolled he enters (VAC or TIFF). One Life point
    chooses any career of the Pillar; the Intelligence Gathering and Collating
    division is never on the table (the book keeps it off player characters).
    """

    faction = "Cybertronic"

    def _state(self, character):
        state = character.cybertronic
        if not state.pillar or state.employee_type not in ("VAC", "TIFF"):
            raise DecisionError("Your Pillar and employee type are not "
                                "established: resolve Decision 3 first")
        return state

    def _pillar(self, character) -> str:
        return self._state(character).pillar

    def _rows(self, character) -> list[dict]:
        return tables.career_variants_cybertronic()[self._pillar(character)]

    @staticmethod
    def _resolved(pillar: str, row: dict, employee_type: str) -> dict:
        block = row[employee_type]
        return {"column": pillar, "roll": row["roll"],
                "career": block["career"], "data": block,
                "division": row["division"], "employee_type": employee_type}

    def roll(self, character):
        state = self._state(character)
        roll = d6()
        row = next((r for r in self._rows(character)
                    if roll in (r["roll"] if isinstance(r["roll"], list)
                                else [r["roll"]])), None)
        if row is None:
            raise DecisionError(f"No career for roll {roll} on the "
                                f"{state.pillar} column")
        self.result = CareerRoller.with_events(
            self._resolved(state.pillar, row, state.employee_type), character)

    def roll_target(self, character, target: str):
        self.roll(character)

    def pick(self, character, option_id: str):
        state = self._state(character)
        if option_id not in {o["id"] for o in self.options(character)}:
            raise DecisionError(f"Unknown career on your Pillar's table: "
                                f"{option_id}")
        row = next(r for r in self._rows(character)
                   if r[state.employee_type]["career"] == option_id)
        resolved = self._resolved(state.pillar, row, state.employee_type)
        self.result = CareerRoller.with_events({**resolved, "picked": True},
                                              character)

    def options(self, character) -> list[dict]:
        state = self._state(character)
        out = []
        for row in self._rows(character):
            block = row[state.employee_type]
            out.append({"id": block["career"],
                        "label": (f"{block['career']} ({row['division']}, "
                                  f"{state.pillar})"),
                        "lp": 1, "action": "pick"})
        return out
