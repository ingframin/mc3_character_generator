"""Derived statistics computed from the finished character sheet (Decision 8)."""
import tables

#: the wound tracks, in sheet order
WOUND_ROWS = ("head", "torso", "arms", "legs", "serious", "critical")


def derive(character) -> dict:
    """Damage bonuses, wounds, influence and asset total of a character."""
    physique_strength = character.attr("Physique") + character.attr("Strength")
    wounds = tables.wounds_for(
        physique_strength + character.mishima.wounds_row_shift)
    capitol = character.capitol
    return {
        "ranged_bonus": tables.damage_bonus_for(character.attr("Awareness")),
        "close_combat_bonus": tables.damage_bonus_for(character.attr("Strength")),
        "influence": tables.damage_bonus_for(character.attr("Personality")),
        "mental_wounds": character.attr("Mental Strength")
        + character.mishima.bonus_mental_wounds,
        "wounds": {row: max(0, wounds[row] + capitol.wounds_delta.get(row, 0))
                   for row in WOUND_ROWS},
        "assets": character.attr("Personality") + len(character.asset_notes),
        "fame": capitol.fame,
        "criminal_record": capitol.criminal_record,
        "corruption_soak_delta": capitol.corruption_soak_delta,
    }
