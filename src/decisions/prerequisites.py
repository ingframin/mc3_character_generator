"""Iconic career prerequisites, evaluated against the character.

Prerequisites are written as text in the career tables ("Samurai (Low
Shareholder)", "Fame 3+", "Resolve Expertise 2", "Any of Pilgrim, Criminal
Record"). They are matched in order: the first rule whose pattern matches
decides the answer, and the last-resort rules are deliberately at the bottom.

Adding a prerequisite form means adding one rule; the order in RULES is the
matching order.
"""
import re
from typing import Callable, NamedTuple

import tables
from status import ALL_STATUS_RANK, MISHIMA_STATUS_RANK

#: a faction book prerequisite that names a faction directly
FACTIONS = ("Mishima", "Capitol", "Bauhaus", "Imperial", "Cybertronic", "Whitestar",
            "Brotherhood", "Cartel", "Dark Soul")

_SAMURAI_TIER = re.compile(r"Samurai \((Low|High) Shareholder\)")
_FAME = re.compile(r"Fame (\d+)\+")
_EXPERTISE = re.compile(r"Expertise\s*([0-9]+)")
_CYBERTRONIC_COLUMN = re.compile(
    r"^(?:(LAJ|ETP|ABC|FEF|ARD|EPD|CRI|EDA|MCR|IES|APH) )?"
    r"(AEM|RDM|SWI)(?: (VAC|TIFF))?(?: only)?$")
_CLAN = re.compile(r"^Clan (.+)$")
_HERETIC_OF = re.compile(r"^Heretic of (.+)$")
_EDUCATION_FIELD = re.compile(r"^(Law|Medical|Business|Military|Science|"
                              r"Liberal Arts) education$")
_CAREER_NAME = re.compile(r"^(.+?) (?:Primary )?[Cc]areer$")


class Rule(NamedTuple):
    """A prerequisite form: when it matches, and what it requires."""

    matches: Callable[[str], bool]
    resolves: Callable[[object, str], bool]


def _equals(*patterns: str) -> Callable[[str], bool]:
    return lambda prereq: prereq in patterns


def _contains(text: str) -> Callable[[str], bool]:
    return lambda prereq: text in prereq


def _matches(pattern) -> Callable[[str], bool]:
    return lambda prereq: bool(pattern.match(prereq))


# ---------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------

def _faction_is(character, prereq: str) -> bool:
    """Born into the faction, or (for the organisation books) joined it.
    A trailing ' only' ('Brotherhood only') is the book's wording for the
    same membership check, not a different prerequisite."""
    name = prereq.removesuffix(" only")
    return name in (character.faction, character.affiliation)


def _is_mystic(character, prereq: str) -> bool:
    return "Mystic" in character.talents


def _samurai_tier(character, prereq: str) -> bool:
    match = _SAMURAI_TIER.match(prereq)
    status = f"Samurai ({match.group(1)} Shareholder)"
    return (character.caste == "samurai"
            and character.status_rank() >= MISHIMA_STATUS_RANK[status])


def _military_or_police_career(character, prereq: str) -> bool:
    return any(c.startswith("Military") or c.startswith("Police")
               for c in character.careers)


def _military_career(character, prereq: str) -> bool:
    return any(c.startswith("Military") for c in character.careers)


def _rural_career(character, prereq: str) -> bool:
    return any(c.startswith("Farmer") or c.startswith("Rural")
               for c in character.careers)


def _military_or_rural_career(character, prereq: str) -> bool:
    """'Military or Rural career': the Dark Eden Stosszahn Rider."""
    return _military_career(character, prereq) or _rural_career(character, prereq)


def _from_mercury(character, prereq: str) -> bool:
    # Mercury is a Heritage Hotspot location in the Capitol book
    return character.environment == "Heritage Hotspot"


def _fame(character, prereq: str) -> bool:
    return character.capitol.fame >= int(_FAME.match(prereq).group(1))


def _any_of(character, prereq: str) -> bool:
    return any(prereq_met(character, part.strip())
               for part in prereq[len("Any of "):].split(","))


def _status_at_least(character, prereq: str) -> bool:
    needed = [rank for name, rank in ALL_STATUS_RANK.items() if name in prereq]
    return bool(needed) and character.status_rank() >= min(needed)


def _military_education(character, prereq: str) -> bool:
    return (character.education in ("Military Academy", "Teenage Draft")
            or _military_career(character, prereq))


def _skill_rank(character, prereq: str) -> bool:
    found = [s for s in tables.skill_names() if s in prereq]
    if not found:
        return False
    match = _EXPERTISE.search(prereq)
    rank = int(match.group(1)) if match else 1
    return any(character.skill(s).expertise >= rank for s in found)


def _cybertronic_column(character, prereq: str) -> bool:
    """Cybertronic prerequisites name a Pillar and employee type ("AEM TIFF"),
    a Pillar alone ("SWI only") or a Division's career ("MCR TIFF only").
    Only Cybertronic characters have a Pillar, so for anyone else this rule
    decides nothing and the prerequisite is left to the permissive default."""
    if character.faction != "Cybertronic" or not character.cybertronic.pillar:
        return True
    match = _CYBERTRONIC_COLUMN.match(prereq)
    division, pillar, employee_type = match.groups()
    state = character.cybertronic
    if division:
        return f"{division} {employee_type or state.employee_type}" \
            in character.careers
    if state.pillar != pillar:
        return False
    return employee_type is None or state.employee_type == employee_type


def _persuade_rank(character, prereq: str) -> bool:
    """The Cartel book's "Persuasion" is the Persuade skill."""
    match = _EXPERTISE.search(prereq)
    rank = int(match.group(1)) if match else 1
    return character.skill("Persuade").expertise >= rank


def _clan_member(character, prereq: str) -> bool:
    """'Clan Sterlings' (or 'Clan Axelthorpe or Smythe'): the Imperial clan
    recorded by Decision 3."""
    names = [n.strip() for n in _CLAN.match(prereq).group(1).split(" or ")]
    return character.clan in names


def _heretic_of(character, prereq: str) -> bool:
    """'Heretic of <Apostle>': the Dark Soul cult Iconic Careers. A Heretic
    keeps his birth faction, so this checks the affiliation and the cult
    recorded when he joined (the Patron Dark Apostle)."""
    apostle = _HERETIC_OF.match(prereq).group(1)
    return (character.affiliation == "Heretic"
            and character.heretic.cult == apostle)


def _education_field(character, prereq: str) -> bool:
    """'<field> education': the school of Decision 5 teaches that field."""
    field = _EDUCATION_FIELD.match(prereq).group(1)
    return tables.imperial_education_field(character.education) == field


def _named_career(character, prereq: str) -> bool:
    """'<career> career' and '<career> Primary Career' forms.

    A sub-career variant never enters the careers list (the rolled core
    career's name is recorded there), so the journal's 'Career variant: X'
    entries count as held careers too."""
    names = [n.strip() for n in
             _CAREER_NAME.match(prereq).group(1).split(" or ")]
    held = list(character.careers)
    held += [entry[len("Career variant: "):]
             for entry in character.background
             if entry.startswith("Career variant: ")]
    return any(_career_is(career, name) for career in held
               for name in names)


def _career_is(career: str, name: str) -> bool:
    return (career.lower().startswith(name.lower())
            or name.lower() in career.lower())


RULES: tuple[Rule, ...] = (
    Rule(lambda prereq: prereq.startswith("GM's Permission"),
         lambda character, prereq: True),
    Rule(_equals("Brotherhood only", "Brotherhood"), _faction_is),
    Rule(_equals(*FACTIONS), _faction_is),
    # the Dark Soul book: a Heretic is an affiliation, not a birth faction
    Rule(_equals("Heretic"), _faction_is),
    Rule(_matches(_HERETIC_OF), _heretic_of),
    Rule(_equals("Mystic talent"), _is_mystic),
    # Mishima faction prerequisites (caste / Mishima status ladder)
    Rule(_equals("Any Samurai", "Samurai"),
         lambda character, prereq: character.caste == "samurai"),
    Rule(_equals("Any Commoner", "Commoner"),
         lambda character, prereq: character.caste == "commoner"),
    Rule(lambda prereq: bool(_SAMURAI_TIER.match(prereq)), _samurai_tier),
    Rule(_equals("Student of a martial arts school"),
         lambda character, prereq: bool(character.mishima.martial_arts_school)),
    Rule(_equals("Not a student of a martial arts school"),
         lambda character, prereq: not character.mishima.martial_arts_school),
    Rule(_equals("Military or Police Primary Career"), _military_or_police_career),
    Rule(_equals("Military Primary Career"), _military_career),
    Rule(_equals("10+ years in Military careers"),
         lambda character, prereq: character.capitol.military_years >= 10),
    Rule(_equals("Criminal Record"),
         lambda character, prereq: character.capitol.criminal_record),
    Rule(_equals("From Mercury"), _from_mercury),
    Rule(lambda prereq: bool(_FAME.match(prereq)), _fame),
    Rule(_equals("Military career"), _military_career),
    Rule(_equals("Rural career"), _rural_career),
    Rule(_equals("Military or Rural career"), _military_or_rural_career),
    Rule(_equals("Pilgrim career"),
         lambda character, prereq: "Pilgrim" in character.careers),
    Rule(lambda prereq: prereq.startswith("Any of "), _any_of),
    Rule(_contains("Status"), _status_at_least),
    Rule(lambda prereq: "military education" in prereq.lower(), _military_education),
    # faction book forms: Imperial clan, school and career names
    Rule(_matches(_CLAN), _clan_member),
    Rule(_matches(_EDUCATION_FIELD), _education_field),
    Rule(_matches(_CAREER_NAME), _named_career),
    Rule(lambda prereq: any(s in prereq for s in tables.skill_names()), _skill_rank),
    Rule(lambda prereq: bool(_CYBERTRONIC_COLUMN.match(prereq)),
         _cybertronic_column),
    # the Cartel: Siege Perilous is a Cartel body, and it spells the skill
    # Persuade "Persuasion"
    Rule(_equals("Member of Siege Perilous"),
         lambda character, prereq: character.affiliation == "Cartel"),
    Rule(_contains("Persuasion"), _persuade_rank),
)


def prereq_met(character, prereq: str) -> bool:
    """Whether the character meets one written prerequisite."""
    text = prereq.strip()
    for rule in RULES:
        if rule.matches(text):
            return rule.resolves(character, text)
    return True
