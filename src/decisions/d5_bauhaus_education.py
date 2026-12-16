"""D5BauhausEducation."""
import re
from dice import d6
from .d5_education import D5Education




class D5BauhausEducation(D5Education):
    """Bauhaus variant (faction source book): the core education table, but
    'Grew Up On The Streets' is banned (re-rolled) unless the character is a
    Thrall. Commoners/Retainers may take Ranged Weapons as an elective to join
    the Reserves (with kit); nobles may take Command or Ranged Weapons.
    Uses the Bauhaus Adolescent Event Table."""

    prompt = ("Roll 1d6 on Column A of the Education Table ('Grew Up On The "
              "Streets' is banned for Bauhausers; Thralls are exempt). One "
              "Life point picks (or rolls) from Column A or B; two Life points "
              "pick (or roll) from Column C. Commoners/Retainers may take Ranged "
              "Weapons as an elective to join the Reserves; nobles may take "
              "Command or Ranged Weapons. Afterwards roll 2d20 on the Bauhaus "
              "Adolescent Event Table (one Life point re-rolls).")

    def roll(self, character):
        self._char = character
        super().roll(character)

    def roll_target(self, character, target: str):
        self._char = character
        super().roll_target(character, target)

    def pick(self, character, option_id: str):
        self._char = character
        super().pick(character, option_id)

    def _resolve(self, column: str, roll: int) -> dict:
        resolved = super()._resolve(column, roll)
        c = getattr(self, "_char", None)
        if resolved["name"] == "Grew Up On The Streets" and \
                (c is None or c.social_status != "Thrall"):
            return self._resolve(column, d6())
        return resolved

    def options(self, character) -> list[dict]:
        out = super().options(character)
        if character.social_status == "Thrall":
            return out
        return [o for o in out
                if not o["id"].endswith("|Grew Up On The Streets")]

    def choices(self, character) -> list[dict]:
        specs = super().choices(character)
        if self.result and character.social_status != "Thrall":
            data = self.result["data"]
            already = set(data.get("mandatory skills", [])) | \
                set(data.get("elective skills", []))
            if character.is_noble():
                opts = [s for s in ("Command", "Ranged Weapons") if s not in already]
            else:
                opts = [s for s in ("Ranged Weapons",) if s not in already]
            if opts:
                specs.append({"name": "reserves_skill",
                              "label": "Reserves: take this skill as an elective "
                                       "(joins the Reserves)",
                              "kind": "select", "count": 1,
                              "options": opts + ["(no Reserves)"]})
        return specs

    def apply(self, character, input: dict):
        super().apply(character, input)
        skill = (input.get("choices") or {}).get("reserves_skill")
        if skill and skill != "(no Reserves)":
            character.train_skill(skill, 1)
            character.reserves = skill
            if not character.is_noble():
                for item in ("AG-11 assault rifle (locked in a cabinet at home)",
                             "combat helmet", "bullet-proof vest",
                             "light military shoulder pads"):
                    character.add_equipment(item)
            character.log(f"Joined the Reserves ({skill})")
