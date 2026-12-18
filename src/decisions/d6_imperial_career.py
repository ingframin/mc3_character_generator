"""D6ImperialCareer."""
import status as status_rules
import tables
from .d6_career import D6Career


class D6ImperialCareer(D6Career):
    """Imperial variant (faction source book): the clan's Family Business may
    be taken instead of the rolled career in any phase, and entering the
    Unemployed career costs an Imperial one Social Standing (living on the
    Dole). The Military and Academic careers are expanded by the Imperial
    sub-tables, which career_variants applies to whatever was rolled.
    """

    def _options(self, character) -> list[dict]:
        out = super()._options(character)
        entry = tables.imperial_clan(character.imperial.clan)
        seen = {option["id"] for option in out}
        for name in (entry or {}).get("family_business") or []:
            option_id = f"family|{name}"
            if option_id in seen:
                continue
            out.append({"id": option_id,
                        "label": f"{name} (family business of Clan "
                                 f"{entry['clan']})",
                        "lp": 0, "action": "pick"})
        return out

    def _pick(self, character, option_id: str):
        if option_id.startswith("family|"):
            self._pick_named(character, option_id.split("|", 1)[1],
                             {"family_business": True})
            return
        super()._pick(character, option_id)

    def apply(self, character, data: dict):
        super().apply(character, data)
        result = data["result"]
        if result.get("family_business"):
            character.log(f"Entered your clan's family business: "
                          f"{result['career']}")
        if result.get("career") != "Unemployed":
            return
        before = character.social_status
        ladder = status_rules.IMPERIAL_LADDER
        demoted = status_rules.shifted(before, ladder, -1)
        if demoted is not None:
            character.set_status(demoted)
        character.log(f"Unemployed: the Dole costs one Social Standing "
                      f"({before} -> {character.social_status})")
