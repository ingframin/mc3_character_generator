"""The Brotherhood organisation rules: joining, the Book of Law and the Art.

The Brotherhood is not a birth faction. A character joins it as an Apprentice
(replacing his education result) or at the start of any career phase; from then
on the Book of Law replaces the Citizen talent and the Brotherhood event
tables are rolled. Everything here is a decision-level hook, so no shared
step needs to know which faction a source book adds.
"""
import tables
import talents
from dice import d20
from errors import DecisionError

from .event_mech import resolve_mech_random

#: the affiliation a character takes on joining (see Character.event_faction)
JOIN = "Brotherhood"
#: the education result that makes a character an Apprentice
APPRENTICESHIP = "Brotherhood Apprenticeship"
#: a Cybertronic heritage may never join (book rule)
REFUSED_HERITAGE = "Cybertronic"
#: the talents the Book of Law replaces
REPLACED_TALENTS = ("Under the radar",)

JOIN_APPRENTICE = "join_brotherhood"
JOIN_CAREER = "join_brotherhood_career"


def may_join(character) -> bool:
    """Whether the chapter lets this heritage join at all."""
    return REFUSED_HERITAGE not in (character.heritage, character.faction)


def can_join(character) -> bool:
    """Whether a joining may still be offered: no membership yet, and a
    heritage the chapter accepts."""
    return not character.affiliation and may_join(character)


# ---------------------------------------------------------------------------
# Decision 5: joining as an Apprentice
# ---------------------------------------------------------------------------

def apprentice_actions(decision, character) -> list[dict]:
    """The extra action that makes the education result an Apprenticeship."""
    result = decision.result
    if not result or not can_join(character):
        return []
    if result.get("name") == APPRENTICESHIP:
        return []
    return [{"id": JOIN_APPRENTICE,
             "label": "Join the Brotherhood as an Apprentice (replaces your "
                      "education result and its adolescent event)",
             "lp": 0}]


def run_apprentice(decision, character, extra_id: str) -> None:
    """Join as an Apprentice: the Brotherhood Apprenticeship education and a
    Brotherhood adolescent event replace the step's whole result."""
    if extra_id != JOIN_APPRENTICE:
        raise DecisionError("Unknown action")
    block = tables.education_by_name(APPRENTICESHIP)
    if block is None:
        raise DecisionError(f"No education: {APPRENTICESHIP}")
    result = {"column": "C", "roll": block.get("roll"), "name": APPRENTICESHIP,
              "data": block, "join_brotherhood": True}
    if character.free:
        # the free method: the Brotherhood adolescent event is picked from
        # its table as a pending pick; the affiliation set below routes the
        # event table to the Brotherhood's own
        result["stage"] = "event"
        decision.result = result
        character.affiliation = JOIN
        return
    roll = d20() + d20()
    row = tables.adolescent_event_for(JOIN, roll)
    result.update({"adolescent_roll": roll, "adolescent_event": row["event"],
                   "adolescent_traits": row.get("traits", ""),
                   "adolescent_effects": row.get("effects", "")})
    mech = row.get("mech") or {}
    if mech:
        result["adolescent_mech"] = resolve_mech_random(mech, result)
    decision.result = result
    # the rest of this step (a re-rolled adolescent event) is a Brotherhood
    # one; apply() makes the same change when the record is replayed
    character.affiliation = JOIN


def apply_apprentice(character, result: dict) -> None:
    """Apply the joining once the education result is known (replayable)."""
    if not result or character.brotherhood.rank:
        return
    if not result.get("join_brotherhood") \
            and result.get("name") != APPRENTICESHIP:
        return
    join(character, "Apprentice")


# ---------------------------------------------------------------------------
# Joining at the start of a career phase, and the joining rules themselves
# ---------------------------------------------------------------------------

def career_join_option(character) -> list[dict]:
    """The CareerHub option that joins the Brotherhood before a career roll."""
    if not can_join(character):
        return []
    return [{"id": JOIN_CAREER,
             "label": "Join the Brotherhood (Book of Law and Brother talents, "
                      "vow of poverty; replaces the Citizen talent)",
             "lp": 0, "action": "pick"}]


def career_join_result(option_id: str) -> dict | None:
    """The CareerHub result of the joining option; None for the other ones."""
    if option_id != JOIN_CAREER:
        return None
    return {"target": "career", "join": JOIN}


def apply_career_join(character, result: dict) -> None:
    """Apply a joining made at the start of a career phase (CareerHub)."""
    if result and result.get("join") == JOIN:
        join(character, "Lay-Brother")


def after_career_phase(character) -> None:
    """The Book of Law's vow of poverty outlives the career that pays."""
    if character.affiliation == JOIN and character.earnings_rating:
        character.earnings_rating = 0
        character.log("Vow of poverty: the Earnings Rating stays at zero")


def join(character, rank: str) -> None:
    """The chapter's joining rules: Book of Law, the Brother talent, the vow of
    poverty and the Corruption Soak of three."""
    if character.brotherhood.rank:
        return
    if not may_join(character):
        character.log(f"{JOIN}: a Cybertronic heritage cannot join")
        return
    replaced = [t for t in character.talents
                if t.startswith("Citizen") or t in REPLACED_TALENTS]
    for talent in replaced:
        character.talents.remove(talent)
    talents.gain(character, "Book of Law")
    talents.gain(character, "Brother")
    character.affiliation = JOIN
    character.brotherhood.rank = rank
    character.brotherhood.take_vow("Vow of Poverty")
    character.brotherhood.art_trained = "Mystic" in character.talents
    character.capitol.corruption_soak_delta += 1
    donated = len(character.asset_notes)
    character.asset_notes.clear()
    character.earnings_rating = 0
    character.log(f"Joined the Brotherhood as {rank}: the Book of Law and the "
                  f"Brother talents replace "
                  f"{', '.join(replaced) or 'no talent'}; Corruption Soak 3")
    character.log(f"Vow of poverty: the Earnings Rating and {donated} "
                  "asset(s) are donated to the Brotherhood; equipment "
                  "may be petitioned for free")


# ---------------------------------------------------------------------------
# Decision 7 and Decision 8: the Art
# ---------------------------------------------------------------------------

def note_iconic_career(character, career: dict) -> None:
    """A Brother studies a single Aspect of the Art unless his Iconic Career
    says otherwise (the Mystic career allows every Aspect)."""
    if character.affiliation != JOIN or character.brotherhood.art_forbidden:
        return
    if "single Aspect" not in str(career.get("special") or ""):
        return
    character.brotherhood.aspect_locked = True
    character.log(f"{career['career']}: one Aspect of the Art only, for the "
                  "rest of the character's life")


def career_locks_aspect(career: dict) -> bool:
    """Whether an iconic career forces a single Aspect of the Art."""
    return "single Aspect" in str(career.get("special") or "")


def aspect_choice_spec(character) -> dict | None:
    """The choice spec for picking an Aspect of the Art, when one is owed.

    Shown when the character is locked to a single Aspect (a Mortificator or
    Inquisitor iconic career, or the "A Natural Gift" event) but has not
    chosen which one yet."""
    state = character.brotherhood
    if not state.aspect_locked or state.aspect or state.art_forbidden:
        return None
    return {"name": "art_aspect",
            "label": "Aspect of the Art (locked to this one from now on)",
            "kind": "select", "count": 1,
            "options": tables.aspect_names()}


def apply_aspect_choice(character, choices: dict, spec: dict | None) -> None:
    """Record the chosen Aspect of the Art (replayable via the choices)."""
    if spec is None:
        return
    if spec["name"] not in choices:
        # archived before the Aspect choice existed; nothing to replay
        return
    from .choices import choice_value
    aspect = choice_value(choices, spec["name"], spec)
    character.brotherhood.choose_aspect(aspect)
    character.log(f"Aspect of the Art: {aspect} — talents and powers from "
                  "any other Aspect are out of reach from now on")


def art_talent_option(character, options: list[str]) -> list[str]:
    """Decision 8: an Art event lets the character take the Mystic talent."""
    state = character.brotherhood
    if "Mystic" in options or "Mystic" in character.talents:
        return options
    if state.may_buy_mystic and not state.art_forbidden:
        return options + ["Mystic"]
    return options


def refuse_assets(character, assets: int) -> None:
    """The vow of poverty: a Brother may not hold assets."""
    if assets and character.affiliation == JOIN:
        raise DecisionError("A Brother may not possess assets (Book of Law): "
                            "spend the Life point on skills instead")
