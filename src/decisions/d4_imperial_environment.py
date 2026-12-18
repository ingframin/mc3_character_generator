"""D4ImperialEnvironment."""
import tables
from errors import DecisionError
from .base import Decision, Pickable


class D4ImperialEnvironment(Pickable, Decision):
    """Imperial variant (faction source book): the clan already fixed the
    Social Standing, so the only environment rule left is the player's
    choice of Urban, Rural or Asteroid lodgings, read off the Imperial
    Social Standing Table. The choice is free, so the step can be applied
    without one (it then takes the first setting, Urban, and says so).
    """

    key = "d4"
    title = "Decision 4: Lodgings"
    faction = "Imperial"

    HOMES = ("Urban", "Rural", "Asteroid")

    needs_result = False

    prompt = ("The Clan Table replaces Decision 4 as well. Choose whether you "
              "are lodged in an Urban, a Rural or an Asteroid setting: the "
              "Imperial Social Standing Table gives your lodgings for your "
              "Social Standing in the setting you pick.")

    def _options(self, character) -> list[dict]:
        return [{"id": home, "label": f"{home} lodgings", "lp": 0,
                 "action": "pick"} for home in self.HOMES]

    def roll(self, character):
        raise DecisionError("Imperial lodgings are chosen, not rolled: pick "
                            "Urban, Rural or Asteroid.")

    def _pick(self, character, option_id: str):
        if option_id not in self.HOMES:
            raise DecisionError(f"Unknown lodgings setting: {option_id}")
        self.result = {"setting": option_id}

    def apply(self, character, data: dict):
        character.spend_lp(data.get("lp_spent", 0), self.title)
        chosen = (data.get("result") or {}).get("setting")
        setting = chosen or self.HOMES[0]
        character.environment = setting
        row = next((r for r in tables.status_equipment_table(self.faction)
                    if r["status"] == character.social_status), None)
        if row is None:
            character.log(f"{setting} lodgings (no Social Standing row)")
            return
        lodgings = row["Rented Lodgins"][setting]
        character.add_equipment(f"Lodgings: {lodgings}")
        source = "" if chosen else " (default setting: lodgings are chosen)"
        character.log(f"{setting} lodgings at {character.social_status}: "
                      f"{lodgings}{source}")
