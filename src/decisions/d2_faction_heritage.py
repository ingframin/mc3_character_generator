"""D2FactionHeritage."""
import talents
import tables
from dice import d6
from errors import DecisionError
from .base import Decision, Pickable, PresentsChoices, Rerollable, Rollable


# =====================================================================
# Decision 2: Birth faction
# =====================================================================

class D2FactionHeritage(Rollable, Pickable, Rerollable, PresentsChoices, Decision):
    key = "d2"
    title = "Decision 2: Birth Faction"
    prompt = ("Roll 1d6 on the Faction Table: on 1-3 you are a Freelancer, Criminal "
              "or Microcorp employee and roll on the Heritage Table for your parents' "
              "corporation; on 4-6 you are born into one of the major corporations. "
              "One Life point picks both results.")

    def _roll_event(self, heritage: str) -> tuple[int, str]:
        roll = d6()
        return roll, tables.faction_event_for(heritage, roll)

    def _make_result(self, faction: str, heritage: str, picked: bool = False,
                     character=None) -> dict:
        if character is not None and character.free:
            # the free method: the faction event is picked from its table
            # as a pending pick, not rolled here
            return {"faction": faction, "heritage": heritage,
                    "picked": picked, "stage": "event"}
        event_roll, event_text = self._roll_event(heritage)
        return {"faction": faction, "heritage": heritage,
                "event_roll": event_roll, "event_text": event_text,
                "picked": picked}

    def roll(self, character):
        roll = d6()
        heritage = tables.heritage_factions()[d6() - 1]["name"]
        faction = tables.factions()[roll - 1]["name"] if roll <= 3 else heritage
        self.result = self._make_result(faction, heritage, character=character)

    def _pick(self, character, option_id: str):
        faction, heritage = option_id.split("|")
        self.result = self._make_result(faction, heritage, picked=True,
                                        character=character)

    def _options(self, character) -> list[dict]:
        out = []
        for corp in tables.heritage_factions():
            out.append({"id": f"{corp['name']}|{corp['name']}",
                        "label": f"{corp['name']} (born into the corporation)",
                        "lp": 1, "action": "pick",
                        "logo": corp["name"].lower()})
        for f in tables.factions():
            if f["id"] > 3:
                continue
            for corp in tables.heritage_factions():
                out.append({"id": f"{f['name']}|{corp['name']}",
                            "label": f"{f['name']} with {corp['name']} heritage",
                            "lp": 1, "action": "pick",
                            "logo": corp["name"].lower()})
        return out

    def rerolls(self, character) -> list[dict]:
        if self.result:
            if character.free:
                return [{"id": "event",
                         "label": "Choose a different faction event", "lp": 0}]
            return [{"id": "event", "label": "Re-roll faction event", "lp": 1}]
        return []

    def reroll(self, character, reroll_id: str):
        if reroll_id != "event" or not self.result:
            raise DecisionError("Nothing to re-roll")
        if character.free:
            # re-open the event pick instead of rolling a new event
            self.result["stage"] = "event"
            return
        roll, text = self._roll_event(self.result["heritage"])
        self.result["event_roll"] = roll
        self.result["event_text"] = text

    # -- the free method: the faction event is picked from its table ------

    pending_prompt = "Choose a faction event"

    def pending_pick(self, character) -> bool:
        return bool(character.free and self.result
                    and self.result.get("stage") == "event")

    def pending_options(self, character) -> list[dict]:
        heritage = self.result["heritage"]
        return [{"id": f"event|{row['roll']}", "label": row[heritage],
                 "lp": 0, "action": "pick"}
                for row in tables.faction_events() if row.get(heritage)]

    def pick_pending(self, character, option_id: str):
        kind, _, raw = option_id.partition("|")
        if kind != "event" or not raw.isdigit():
            raise DecisionError(f"Unknown faction event: {option_id}")
        roll = int(raw)
        heritage = self.result["heritage"]
        self.result["event_roll"] = roll
        self.result["event_text"] = tables.faction_event_for(heritage, roll)
        self.result.pop("stage", None)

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

    def apply(self, character, data: dict):
        character.spend_lp(data.get("lp_spent", 0), self.title)
        result = data["result"]
        choices = data.get("choices", {})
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

        talents.gain(character, faction["talent"])
        character.faction = faction["name"]
        character.heritage = heritage["name"]
        character.log(f"Faction event ({result['event_roll']}, {heritage['name']}): "
                      f"{result['event_text']}")
