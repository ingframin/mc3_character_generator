"""The Heretic rules of the Dark Soul book (Cults and Heretics, chapter 05)
and of the core rulebook's Heretic Iconic Career (chapter 05, p. 58).

A character of any birth faction may become a Heretic at the start of his
Education or of any Career phase, with the GM's permission: he keeps his
faction, his Citizen talent and his careers, records the cult in
`Character.affiliation` and gains Secret Kohort, an Ally, one Dark Gift and an
extra Elective skill option from his cult. Every such phase then also checks
the two event dice -- both odd rolls on the Negative Heretic Events Table,
both even on the Positive one.

Heretic Ranks above the first, Gifts, Endowments, Stigmata, Degeneration and
Discovery are campaign play: creation only enters Rank 1, moves the Rank for
the Chosen and Failure events and for the Heretic iconic careers, and records
what the tables grant.
"""
import re

import talents
import tables
from dice import d20, pick
from errors import DecisionError, not_enough_life_points

from .career_tables import career_row
from .event_mech import apply_event_mech
from .prerequisites import prereq_met

#: the affiliation, and the event-table key, the Dark Soul book uses
AFFILIATION = "Heretic"

#: a Rank requirement naming a skill rank: "Command Focus 1"
_SKILL_RANK = re.compile(r"^(?P<skill>.+?) (?P<kind>Expertise|Focus) "
                         r"(?P<rank>[0-9]+)$")

#: a career-table option id: "A|Corporate Worker"
_COLUMN_PICK = re.compile(r"^[AB]\|")

#: the keys a phase's Heretic event leaves in the decision result
_EVENT_KEYS = ("heretic_table", "heretic_roll", "heretic_event",
               "heretic_effects", "heretic_mech", "heretic_avoided")


# ---------------------------------------------------------------------------
# Cults
# ---------------------------------------------------------------------------

def is_heretic(character) -> bool:
    """A Heretic keeps his birth faction; the cult is an affiliation."""
    return character.affiliation == AFFILIATION


def cults() -> list[dict]:
    return tables.heretic_cults()


def cult_of(apostle: str | None) -> dict | None:
    """The cult row of a Dark Apostle, if it is one."""
    if not apostle:
        return None
    return next((c for c in cults() if c["apostle"] == apostle), None)


def cult_of_character(character) -> dict | None:
    return cult_of(character.heretic.cult)


# ---------------------------------------------------------------------------
# Ranks
# ---------------------------------------------------------------------------

def rank_entry(rank: int) -> dict | None:
    """The Rank table row for a Rank; above 10 they all share the last row."""
    rows = tables.heretic_ranks()
    if rank > 10:
        return rows[-1]
    return next((r for r in rows if r["rank"] == rank), None)


def rank_prereq_met(character, prereq: str) -> bool:
    """A Rank requirement: "Skill Expertise N", "Skill Focus N", or any other
    written prerequisite the shared matcher knows."""
    match = _SKILL_RANK.match(prereq.strip())
    if match is None:
        return prereq_met(character, prereq)
    skill = character.skill(match.group("skill"))
    value = (skill.expertise if match.group("kind") == "Expertise"
             else skill.focus)
    return value >= int(match.group("rank"))


def requirements_met(character, entry: dict) -> bool:
    """Rank requirements: every listed group is an "any one of these" list."""
    groups = [list(group) for group in entry.get("requirements") or []]
    cult = cult_of_character(character)
    if entry.get("cult_rank") and cult:
        row = cult["ranks"].get(entry["cult_rank"]) or {}
        groups.append(list(row.get("requirements") or []))
    groups = [group for group in groups if group]
    return all(any(rank_prereq_met(character, p) for p in group)
               for group in groups)


def cult_benefits(character, entry: dict) -> list[str]:
    """The Patron Apostle's benefit options for a Rank of the cult."""
    cult = cult_of_character(character)
    if not (cult and entry.get("cult_rank")):
        return []
    row = cult["ranks"].get(entry["cult_rank"]) or {}
    return list(row.get("benefits") or [])


def promote(character, steps: int) -> None:
    """Move the Heretic's Rank by `steps`.

    The book enters a Rank only once its requirements are met: a promotion
    during creation that misses them waits for them. A failure at Rank 1
    instead sends the Heretic to the Sacristan for his next career phase.
    """
    if not is_heretic(character):
        return
    state = character.heretic
    if steps < 0:
        if state.rank > 1:
            state.rank -= 1
            entry = rank_entry(state.rank) or {}
            state.personal_dark_symmetry = (entry.get("personal_dark_symmetry")
                                            or state.personal_dark_symmetry)
            character.log(f"Heretic Rank reduced to {state.rank} "
                          f"({entry.get('title', '')})")
        else:
            state.must_serve_as_sacristan = True
            character.log("Heretic Rank 1: the next career phase must be "
                          "spent as a Sacristan")
        return
    for _ in range(steps):
        entry = rank_entry(state.rank + 1)
        if entry is None:
            return
        if not requirements_met(character, entry):
            character.log(f"Heretic Rank {entry['rank']} "
                          f"({entry['title']}) deferred: requirements not met")
            continue
        state.rank = entry["rank"]
        state.personal_dark_symmetry = (entry.get("personal_dark_symmetry")
                                        or state.personal_dark_symmetry)
        for _ in range(entry.get("gifts") or 0):
            state.gain_gift(None)
        for _ in range(entry.get("endowments") or 0):
            state.gain_endowment(None)
        character.log(f"Heretic Rank {entry['rank']} ({entry['title']}): "
                      f"{entry['benefits']}")
        benefits = cult_benefits(character, entry)
        if benefits:
            character.log("Heretic: cult benefit to choose — "
                          + " / ".join(benefits))
        character.log("Safe limit for Gifts and Endowments: "
                      f"{state.safe_limit(character)}")


# ---------------------------------------------------------------------------
# Becoming a Heretic (Decision 5 and Decision 6)
# ---------------------------------------------------------------------------

def extra_actions(character, phase: str, result: dict | None) -> list[dict]:
    """The Heretic actions of a resolved step: join a cult, roll on the
    Recruitment Table, buy the tables' Life-point tricks, and (on a career)
    exchange the career's Talent for a Dark Gift."""
    if not result:
        return []
    if not is_heretic(character) and not result.get("heretic_cult"):
        return [{"id": f"join|{cult['apostle']}",
                 "label": f"Become a Heretic (cult of {cult['apostle']})",
                 "lp": 0} for cult in cults()]
    out = []
    if not result.get("heretic_recruitment"):
        out.append({"id": "recruit",
                    "label": "Roll on the Heretic Recruitment Table", "lp": 0})
    if phase == "career" and not result.get("talent_traded"):
        out.append({"id": "trade",
                    "label": "Exchange this career's Talent for a Dark Gift",
                    "lp": 0})
    if character.free:
        # the free method has no Life points to spend on the tables' tricks
        return out
    if result.get("heretic_table") == "negative":
        out.append({"id": "avoid",
                    "label": "Spend 1 Life point to avoid the Negative "
                             "Heretic Events Table", "lp": 1})
    if result.get("heretic_table") != "positive":
        out.append({"id": "positive",
                    "label": "Spend 1 Life point to roll on the Positive "
                             "Heretic Events Table", "lp": 1})
    return out


def run_extra(decision, character, extra_id: str) -> None:
    """Run one Heretic action; its dice are rolled here and stored in the
    decision's result, so apply() replays them without rolling."""
    result = decision.result
    if not result:
        raise DecisionError("Roll or pick a result first.")
    kind, _, argument = extra_id.partition("|")
    if kind == "join":
        join(character, result, argument)
    elif kind in ("positive", "avoid"):
        pay(decision, character, 1)
        if kind == "positive":
            roll_table(result, character, "positive")
        else:
            clear_event(result)
            result["heretic_avoided"] = True
    elif kind == "recruit":
        recruitment(result)
    elif kind == "trade":
        result["talent_traded"] = True
    else:
        raise DecisionError(f"Unknown action: {extra_id}")


def pay(decision, character, cost: int) -> None:
    """Charge a Life point to the step (apply() charges the total once)."""
    available = character.life_points - decision.pending_lp
    if cost > available:
        raise not_enough_life_points(available, decision.title)
    decision.pending_lp += cost


def join(character, result: dict, apostle: str) -> None:
    """Declare the cult this phase joins, then roll the phase's Heretic event;
    the character itself is changed by apply() only."""
    if cult_of(apostle) is None:
        raise DecisionError(f"Unknown Dark Apostle: {apostle}")
    clear_event(result)
    result["heretic_cult"] = apostle
    roll_phase_event(result, character)


def _convert(character, apostle: str, gifts: list) -> None:
    """The conversion itself: affiliation, cult membership, an Ally, the
    Secret Kohort talent and the Dark Gifts granted (a cult join names one
    Gift; the core book's Heretic Iconic Career earns several instead of
    talents). Shared by every path that makes a character a Heretic."""
    cult = cult_of(apostle)
    if cult is None:
        raise DecisionError(f"Unknown Dark Apostle: {apostle}")
    character.affiliation = AFFILIATION
    character.heretic.join(apostle, f"A higher-ranking {apostle} cultist "
                                   "(handler, tutor and contact)")
    talents.gain(character, "Secret Kohort")
    for gift in gifts:
        character.heretic.gain_gift(gift)
    character.log("Secret Kohort: immune to Corruption, and Willpower tests "
                  "against Fear caused by Dark Legion creatures are one step "
                  "easier")
    character.log(f"Heretic: keeps {character.faction} as faction, its "
                  f"Citizen talent and its careers; "
                  f"Ally: {character.heretic.ally}")
    character.log("Heretic: extra Elective skill option from the cult: "
                  + " or ".join(cult["elective skills"]))


def enter(character, apostle: str, gift: str | None) -> None:
    """Become a Heretic through a cult join (Decision 5 or 6): affiliation,
    Secret Kohort, an Ally, Rank 1 and one Dark Gift of the Dark Symmetry
    patterns."""
    _convert(character, apostle, [gift])


def enter_iconic(character, apostle: str, gifts: list[str]) -> None:
    """Become a Heretic through the core book's Heretic Iconic Career
    (p. 58): the same conversion, but the entry earns Dark Gifts instead of
    talents, as many as the chosen difficulty."""
    _convert(character, apostle, gifts)
    character.log(f"Heretic Iconic Career: {len(gifts)} Dark Gift(s) gained "
                  "instead of talents")


def apply_overlay(character, result: dict, choices: dict) -> None:
    """Replay a phase's Heretic effects: the join, the Gifts the player named,
    the recruitment story and the phase's Heretic event."""
    choices = choices or {}
    if result.get("heretic_cult") and not is_heretic(character):
        enter(character, result["heretic_cult"], choices.get("heretic_gift"))
    if result.get("talent_traded"):
        character.heretic.gain_gift(choices.get("talent_gift") or None)
        character.log("Exchanged this career's Talent for a Dark Gift")
    if result.get("heretic_recruitment"):
        character.log(f"Recruited to the cult "
                      f"({result['heretic_recruitment']}): "
                      f"{result['heretic_recruitment_story']}")
    if result.get("career") == "Sacristan":
        character.heretic.must_serve_as_sacristan = False
    if result.get("career") == "Unemployed" and is_heretic(character):
        character.log("Heretic: unemployment is only worth it as part of a "
                      "larger scheme")
    apply_phase_event(character, result)


def career_events(character) -> dict:
    """The Heretic parity check of a career phase ({} for other characters)."""
    if not is_heretic(character):
        return {}
    result: dict = {}
    roll_phase_event(result, character)
    return result


def iconic_overlay(character, career: dict, result: dict) -> None:
    """A Heretic iconic career raises the Rank by one and may grant a Gift."""
    if not is_heretic(character):
        return
    granted = career.get("granted_dark_gifts")
    if granted is None and career.get("granted_dark_gift"):
        granted = [career["granted_dark_gift"]]
    for gift in granted or []:
        if gift not in character.heretic.gifts:
            character.heretic.gain_gift(gift)
    apply_phase_event(character, result)
    heretic_careers = {c["career"] for c in tables.iconic_careers_heretic()}
    if career["career"] in heretic_careers:
        character.log(f"Heretic Iconic Career {career['career']}: Rank up")
        promote(character, 1)


# ---------------------------------------------------------------------------
# The Heretic Event Tables
# ---------------------------------------------------------------------------

def clear_event(result: dict) -> None:
    for key in _EVENT_KEYS:
        result.pop(key, None)


def roll_phase_event(result: dict, character) -> None:
    """The parity check of a phase: two d20s, both odd rolls on the Negative
    table, both even on the Positive one, mixed dice on neither.

    The engine records a phase's event roll as one 2d20 total, so the pair is
    rolled here; it splits the book's 9/36 Negative, 9/36 Positive and 18/36
    neither.
    """
    first, second = d20(), d20()
    result["heretic_dice"] = [first, second]
    if first % 2 and second % 2:
        roll_table(result, character, "negative")
    elif first % 2 == 0 and second % 2 == 0:
        roll_table(result, character, "positive")


def roll_table(result: dict, character, which: str) -> None:
    """Roll 1d20 on the Positive or the Negative Heretic Events Table."""
    roll = d20()
    rows = tables.heretic_events()[which]
    row = next((r for r in rows if r["roll"] == roll), None)
    if row is None:
        raise DecisionError(f"No {which} Heretic event for roll {roll}")
    for key in _EVENT_KEYS:
        result.pop(key, None)
    result["heretic_table"] = which
    result["heretic_roll"] = roll
    result["heretic_event"] = row["event"]
    result["heretic_effects"] = row["effects"]
    mech = row.get("mech") or {}
    if mech:
        result["heretic_mech"] = resolve_random(mech, character)


def recruitment(result: dict) -> None:
    """Roll 1d20 on the optional Recruitment Table (story, no effect)."""
    roll = d20()
    rows = tables.heretic_events()["recruitment"]
    row = tables.find_row(rows, roll)
    if row is None:
        raise DecisionError(f"No recruitment story for roll {roll}")
    result["heretic_recruitment"] = roll
    result["heretic_recruitment_story"] = row["effects"]


def resolve_random(mech: dict, character) -> dict:
    """Resolve the mech parts that need dice at roll time, so apply() can
    replay the recorded outcome."""
    mech = dict(mech)
    options = mech.pop("heretic_contact_random", None)
    if options is not None:
        contact = pick(options)
        mech["heretic_contact"] = ("the Cartel" if contact == character.faction
                                   else contact)
    return mech


def apply_phase_event(character, result: dict) -> None:
    """Apply and log the recorded Heretic event of a phase (never rolls)."""
    if result.get("heretic_avoided"):
        character.log("Heretic event avoided with a Life point")
    if not result.get("heretic_table"):
        return
    apply_event_mech(character, result.get("heretic_mech") or {})
    character.log(f"Heretic event ({result['heretic_table']} "
                  f"{result['heretic_roll']}): {result['heretic_event']}. "
                  f"{result['heretic_effects']}")


# ---------------------------------------------------------------------------
# Choice specs and career options
# ---------------------------------------------------------------------------

def choice_specs(character, result: dict | None, specs: list[dict]) -> list[dict]:
    """Adjust a step's choice specs for a Heretic phase: the cult's extra
    Elective skills, the Gift that replaces an exchanged Talent, and the Gift
    the new Heretic names."""
    if not result:
        return specs
    cult = cult_of(result.get("heretic_cult"))
    out = []
    for spec in specs:
        if spec["name"] == "elective_skills" and cult:
            spec = widen(spec, cult)
        if spec["name"] == "talent" and result.get("talent_traded"):
            continue
        out.append(spec)
    return out + gift_specs(character, result)


def widen(spec: dict, cult: dict) -> dict:
    """Add the cult's skills to the Elective menu: the book widens the choice
    of Elective skills, it does not add a second pick."""
    options = list(spec["options"])
    for skill in cult["elective skills"]:
        if skill not in options:
            options.append(skill)
    return {**spec, "options": options}


def gift_specs(character, result: dict) -> list[dict]:
    """The specs that name the Dark Gifts a phase grants."""
    out = []
    if result.get("heretic_cult"):
        out.append({"name": "heretic_gift",
                    "label": "Dark Gift from the Dark Symmetry patterns",
                    "kind": "select", "count": 1,
                    "options": tables.dark_gifts()})
    if result.get("talent_traded"):
        # the exchange allows the general list or the Patron Apostle's
        # Pattern (Dark Soul: "either from the Dark Symmetry or from his
        # Patron Apostle's Pattern")
        options = (tables.dark_gifts()
                   + tables.dark_gift_pattern(character.heretic.cult))
        out.append({"name": "talent_gift",
                    "label": "Dark Gift from the exchanged Talent (Dark "
                             "Symmetry or the Patron Apostle's Pattern)",
                    "kind": "select", "count": 1,
                    "options": options})
    return out


def career_options(character, options: list[dict]) -> list[dict]:
    """The Heretic's career options: any Heretic may enter the Sacristan, and
    the Employment Program and Arrogant events change what the rest cost."""
    if not is_heretic(character):
        return options
    state = character.heretic
    out = []
    for option in options:
        lp = option["lp"]
        if state.arrogant and lp and not option["id"].startswith("free|"):
            lp += 1
        if (state.free_career_columns and lp
                and _COLUMN_PICK.match(option["id"])):
            lp = 0
        out.append({**option, "lp": lp} if lp != option["lp"] else option)
    if state.must_serve_as_sacristan:
        return [_sacristan_option(state)]
    return out + [_sacristan_option(state)]


def _sacristan_option(state) -> dict:
    lp = 0 if state.must_serve_as_sacristan else 1
    if state.arrogant and not state.must_serve_as_sacristan:
        lp += 1
    label = "Sacristan (Heretic Primary Career"
    if state.must_serve_as_sacristan:
        label += "; required after your failure)"
    elif state.arrogant:
        label += "; Arrogant: one Life point more)"
    else:
        label += ")"
    return {"id": "heretic|Sacristan", "label": label, "lp": lp,
            "action": "pick"}


def career_result(name: str) -> dict:
    """A Heretic profession off the career tables, shaped like a rolled row."""
    column, row = career_row(name)
    return {"column": column, "roll": 0, "career": name, "data": dict(row)}
