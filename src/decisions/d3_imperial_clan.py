"""D3ImperialClan."""
import talents
import tables
from dice import d20
from errors import DecisionError
from .base import Decision, ExtraActions, Pickable, PresentsChoices, Rollable


class D3ImperialClan(ExtraActions, Rollable, Pickable, PresentsChoices, Decision):
    """Imperial variant (faction source book): the Clan Table replaces
    Decisions 3 and 4. The 1d20 clan roll and the clan's own 1d20 Family
    Table give the family, its Social Standing (1-6, recorded as a status
    name so ranks and prerequisites keep working) and its Earnings Rating,
    then the clan's attribute bonuses, two of its three skills and one
    trapping. One Life point picks a clan; one Life point buys the core
    family, and an affiliated family is free. Decision 4 then chooses the
    lodgings setting the Social Standing Table is read in.
    """

    key = "d3"
    title = "Decision 3: Social Status"

    faction = "Imperial"

    prompt = ("Roll 1d20 on the Clan Table, then 1d20 on your clan's Family "
              "Table: your family sets your Social Standing and Earnings "
              "Rating, and the clan gives three attribute bonuses, training "
              "in two of its three skills and one trapping. One Life point "
              "picks a clan (including the Choose One result); one Life "
              "point makes you core family, an affiliated family is free.")

    # -- the tables -----------------------------------------------------

    def _rows(self) -> list[dict]:
        return tables.imperial_clans()

    def _entry(self, clan: str) -> dict:
        entry = tables.imperial_clan(clan)
        if entry is None:
            raise DecisionError(f"Unknown Imperial clan: {clan}")
        return entry

    def _clan_names(self) -> list[str]:
        return [r["clan"] for r in self._rows() if r["clan"] != "Choose One"]

    @staticmethod
    def _row_for(rows: list[dict], roll: int) -> dict:
        row = tables.find_row(rows, roll)
        if row is None:
            raise DecisionError(f"No clan table row for roll {roll}")
        return row

    def _family(self, clan: str) -> dict:
        """Roll 1d20 on the clan's Family Table."""
        roll = d20()
        row = self._row_for(self._entry(clan)["family_table"], roll)
        return self._family_data(row, roll)

    @staticmethod
    def _family_data(row: dict, roll: int | None) -> dict:
        return {"family_roll": roll, "family": row["family"],
                "core_family": bool(row["core"]), "standing": row["standing"],
                "earnings": row["earnings"]}

    def _clan_result(self, clan: str, roll: int | None, **extra) -> dict:
        return {"roll": roll, "clan": clan, **self._family(clan), **extra}

    # -- rolling and picking --------------------------------------------

    def roll(self, character):
        roll = d20()
        row = self._row_for(self._rows(), roll)
        if row["clan"] == "Choose One":
            names = self._clan_names()
            families = {name: self._family(name) for name in names}
            self.result = {"roll": roll, "clan": None, "choose_one": True,
                           "families": families}
            return
        self.result = self._clan_result(row["clan"], roll)

    def _pick(self, character, option_id: str):
        clan = option_id.split("|", 1)[-1]
        if clan not in self._clan_names():
            raise DecisionError(f"Unknown Imperial clan: {clan}")
        if character.free:
            # the free method: the family is picked from the clan's Family
            # Table as a pending pick, not rolled here
            self.result = {"roll": None, "clan": clan, "picked": True,
                           "stage": "family"}
            return
        self.result = self._clan_result(clan, None, picked=True)

    def _options(self, character) -> list[dict]:
        return [{"id": f"clan|{row['clan']}",
                 "label": f"Clan {row['clan']} (Clan Table {row['roll']})",
                 "lp": 1, "action": "pick"}
                for row in self._rows() if row["clan"] != "Choose One"]

    # -- core or affiliated family, bought after the roll ----------------

    def _family_row_for(self, clan: str, core: bool) -> dict | None:
        """The clan's core family, or its unnamed affiliated family."""
        rows = self._entry(clan)["family_table"]
        if core:
            return next((r for r in rows if r["core"]), None)
        return (next((r for r in rows if "Affiliated" in r["family"]), None)
                or next((r for r in rows if not r["core"]), None))

    def extra_actions(self, character) -> list[dict]:
        if not self.result or self.result.get("choose_one"):
            return []
        if self.pending_pick(character):
            return []
        clan, core = self.result["clan"], self.result.get("core_family")
        if core and self._family_row_for(clan, False):
            return [{"id": "affiliated_family",
                     "label": "Belong to an affiliated family (free)",
                     "lp": 0}]
        if not core and self._family_row_for(clan, True):
            return [{"id": "core_family",
                     "label": "Belong to the core family (1 Life point)",
                     "lp": 1}]
        return []

    def run_extra(self, character, extra_id: str):
        if not self.result or self.result.get("choose_one"):
            raise DecisionError("Roll or pick a clan first")
        if extra_id not in ("core_family", "affiliated_family"):
            raise DecisionError(f"Unknown action: {extra_id}")
        row = self._family_row_for(self.result["clan"],
                                   extra_id == "core_family")
        if row is None:
            raise DecisionError(f"Clan {self.result['clan']} has no "
                                "such family")
        self.result.update(self._family_data(row, None))
        self.result["family_picked"] = True

    # -- the free method: the family is picked from the clan's table -------

    pending_prompt = "Choose your family"

    def pending_pick(self, character) -> bool:
        return bool(character.free and self.result
                    and self.result.get("stage") == "family")

    def pending_options(self, character) -> list[dict]:
        rows = self._entry(self.result["clan"])["family_table"]
        out = []
        for row in rows:
            kind = "core family" if row.get("core") else "affiliated family"
            out.append({"id": f"family|{row['family']}",
                        "label": f"{row['family']} ({kind}, Social Standing "
                                 f"{row['standing']}, Earnings "
                                 f"{row['earnings']})",
                        "lp": 0, "action": "pick"})
        return out

    def pick_pending(self, character, option_id: str):
        kind, _, name = option_id.partition("|")
        if kind != "family" or not name:
            raise DecisionError(f"Unknown family: {option_id}")
        rows = self._entry(self.result["clan"])["family_table"]
        row = next((r for r in rows if r["family"] == name), None)
        if row is None:
            raise DecisionError(f"Unknown family: {name}")
        self.result.update(self._family_data(row, None))
        self.result.pop("stage", None)

    # -- choices --------------------------------------------------------

    def choices(self, character) -> list[dict]:
        if not self.result:
            return []
        if self.result.get("choose_one"):
            return [{"name": "clan",
                     "label": "Rolled Choose One on the Clan Table: pick clan",
                     "kind": "select", "count": 1,
                     "options": self._clan_names()}]
        entry = self._entry(self.result["clan"])
        return [{"name": "clan_skills",
                 "label": "Clan training: one rank in two of the three skills",
                 "kind": "multi", "count": 2,
                 "options": list(entry["skills"])},
                {"name": "trapping",
                 "label": "Clan trappings: pick one",
                 "kind": "select", "count": 1,
                 "options": list(entry["trappings"])}]

    # -- applying -------------------------------------------------------

    def apply(self, character, data: dict):
        character.spend_lp(data.get("lp_spent", 0), self.title)
        result = data["result"]
        choices = data.get("choices", {})
        clan, family = self._chosen(result, choices)
        entry = self._entry(clan)
        skills, trapping = self._clan_choices(entry, choices)

        for attribute in entry["attributes"]:
            character.raise_attribute(attribute, 1)
        for attribute, delta in (entry.get("attribute_adjust") or {}).items():
            character.raise_attribute(attribute, delta)
            character.log(f"Clan {clan}: {attribute} {delta:+d}")
        for skill in skills:
            character.train_skill(skill, 1)
        character.add_equipment(trapping)
        character.earnings_floor(family["earnings"])
        character.set_status(f"Social Standing {family['standing']}")
        character.add_equipment(self._apparel(character.social_status))

        imperial = character.imperial
        imperial.set_clan(clan, family["family"], family["core_family"])
        imperial.clan_regiment = entry.get("regiment")
        imperial.rune_magic = bool(entry.get("rune_magic"))
        assets = entry.get("assets_core") if family["core_family"] \
            else entry.get("assets")
        for _ in range(assets or 0):
            character.add_assets(f"Assets from Clan {clan}")
        if entry.get("granted_talent"):
            talents.gain(character, entry["granted_talent"])
        if entry.get("enemy"):
            character.log(f"Clan {clan}: {entry['enemy']} is an Enemy")
        if imperial.rune_magic:
            character.log(f"Clan {clan}: you may learn Rune Magic")
        if entry.get("regiment"):
            character.log(f"Clan {clan} may join the {entry['regiment']}")

        source = ("picked" if family["family_roll"] is None
                  else f"roll {family['family_roll']}")
        character.log(f"Clan: {clan} (Clan Table {result['roll']}), family: "
                      f"{family['family']} ({source})")
        character.log(f"Social standing {family['standing']}, Earnings Rating "
                      f"{family['earnings']}")
        character.log(f"Clan {clan}: {entry['special']}")

    def _chosen(self, result: dict, choices: dict) -> tuple[str, dict]:
        clan = result.get("clan")
        if result.get("choose_one"):
            names = self._clan_names()
            clan = self._choice(choices, "clan", {"options": names})
            return clan, result["families"][clan]
        family = {k: result[k] for k in ("family", "core_family", "standing",
                                         "earnings", "family_roll")}
        return clan, family

    @staticmethod
    def _clan_choices(entry: dict, choices: dict) -> tuple[list, str]:
        """The two skills and the trapping. A clan the player chose on a
        Choose One result falls back to the clan's own first entries."""
        skills = [s for s in (choices.get("clan_skills") or [])
                  if s in entry["skills"]]
        for skill in entry["skills"]:
            if len(skills) >= 2:
                break
            if skill not in skills:
                skills.append(skill)
        trapping = choices.get("trapping")
        if trapping not in entry["trappings"]:
            trapping = entry["trappings"][0]
        return skills[:2], trapping

    def _apparel(self, status: str) -> str:
        rows = tables.status_equipment_table(self.faction)
        row = next((r for r in rows if r["status"] == status), None)
        return row["Apparel"] if row else ""
