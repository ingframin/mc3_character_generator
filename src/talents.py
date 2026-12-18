"""Talent trees: eligibility, prerequisites and the duplicate-award rule.

Talent rules are a separate concern from the character sheet: they read the
talent trees from the tables and answer "which talents may this character
take now?" and "what does a second award of the same talent become?".
"""
import re

import tables


# ---------------------------------------------------------------------------
# Aspects of the Art (Brotherhood): per-Aspect talent trees
# ---------------------------------------------------------------------------

def aspect_tree(aspect_name: str) -> list[dict]:
    """The talent entries of one Aspect of the Art."""
    aspect = tables.aspect_by_name(aspect_name)
    return aspect["talents"] if aspect else []


def aspect_of_talent(name: str) -> str | None:
    """The Aspect a talent belongs to, if it is an Aspect talent."""
    for aspect in tables.aspects()["aspects"]:
        for talent in aspect["talents"]:
            if talent["name"] == name:
                return aspect["name"]
    return None


def all_aspect_talent_names() -> list[str]:
    return [t["name"] for a in tables.aspects()["aspects"]
            for t in a["talents"]]


def _mystic_iconic(character) -> bool:
    """Whether the character may study every Aspect (no single-Aspect lock):
    the core Mystic iconic career, and the source book's Mystic careers,
    whose entries note they are 'not limited to one' Aspect."""
    iconic = getattr(character, "iconic_career", None)
    if not iconic:
        return False
    if iconic == "Mystic":
        return True
    career = next((c for c in tables.iconic_careers()
                   if c["career"] == iconic), None)
    return bool(career) and "not limited to one" in str(career.get("special") or "")


def _aspect_talent_entry(name: str) -> dict | None:
    for aspect in tables.aspects()["aspects"]:
        for talent in aspect["talents"]:
            if talent["name"] == name:
                return talent
    return None


def art_talents(character) -> list[str]:
    """The Aspect talents this character may take now.

    A Brotherhood character with the Mystic talent draws from the Aspect
    trees. Once locked to a single Aspect (a Mortificator or Inquisitor, or
    the "A Natural Gift" event), only that Aspect's tree is available; the
    Mystic iconic career is never locked. Before any lock, the first Aspect
    talent taken fixes the Aspect (Brotherhood sourcebook)."""
    state = getattr(character, "brotherhood", None)
    if state is None or state.art_forbidden:
        return []
    if "Mystic" not in character.talents:
        return []
    if _mystic_iconic(character):
        names = all_aspect_talent_names()
    elif state.aspect_locked:
        if not state.aspect:
            return []  # must choose an Aspect first
        names = [t["name"] for t in aspect_tree(state.aspect)]
    else:
        names = all_aspect_talent_names()
    out = []
    for name in names:
        if name in character.talents:
            continue
        entry = _aspect_talent_entry(name)
        if entry and all(prereq_met(character, p)
                         for p in entry["prerequisite"]):
            out.append(name)
    return out


def tree_of(name: str) -> tuple[str, list[dict]] | None:
    """The talent tree (skill, talents) a talent belongs to, if any."""
    for tree in tables.talents():
        for talent in tree["talents"]:
            if talent["name"] == name:
                return tree["skill"], tree["talents"]
    aspect_name = aspect_of_talent(name)
    if aspect_name:
        return aspect_name, aspect_tree(aspect_name)
    return None


def prereq_met(character, prereq: str) -> bool:
    """A talent prerequisite is either a skill rank or another talent."""
    prereq = prereq.strip()
    for skill in tables.skill_names():
        token = f"{skill} Expertise"
        if prereq.startswith(token):
            rank = int(prereq[len(token):].strip() or 1)
            return character.skill(skill).expertise >= rank
    return prereq in character.talents


def eligible(character, skill_name: str) -> list[str]:
    """The talents of a skill's tree whose prerequisites the character meets.

    For Mysticism, the Aspect of the Art talents are included (Brotherhood:
    "Mysticism talents include Arts talents"). A Brother locked to a single
    Aspect draws only from that Aspect's tree, not the generic Mysticism one."""
    tree = next((t for t in tables.talents() if t["skill"] == skill_name), None)
    if tree is None:
        return []
    generic = [
        talent["name"]
        for talent in tree["talents"]
        if all(prereq_met(character, p) for p in talent["prerequisite"])
    ]
    if skill_name != "Mysticism":
        return generic
    state = getattr(character, "brotherhood", None)
    if state is None or state.art_forbidden or "Mystic" not in character.talents:
        return generic
    art = art_talents(character)
    if (state.aspect_locked and state.aspect
            and not _mystic_iconic(character)):
        # locked to one Aspect: only that Aspect's tree is available
        return art
    return generic + [n for n in art if n not in generic]


def gain(character, name: str) -> None:
    """Award a talent; a duplicate award takes the next higher talent in the
    tree instead (book rule for repeated talents).

    The first Aspect of the Art talent a Brother learns fixes his Aspect for
    the rest of his life (Brotherhood sourcebook), unless he is a Mystic."""
    if name not in character.talents:
        character.talents.append(name)
        _lock_aspect(character, name)
        return
    found = tree_of(name)
    if found is None:
        character.notes.append(f"Talent {name} already known (no tree to upgrade)")
        return
    _, talents = found
    index = next(i for i, t in enumerate(talents) if t["name"] == name)
    for talent in talents[index + 1:]:
        if talent["name"] not in character.talents:
            character.talents.append(talent["name"])
            _lock_aspect(character, talent["name"])
            return
    character.notes.append(f"Talent {name} already known (tree exhausted)")


def _lock_aspect(character, talent_name: str) -> None:
    """Fix the character's Aspect when he learns his first Aspect talent."""
    aspect_name = aspect_of_talent(talent_name)
    if not aspect_name:
        return
    state = getattr(character, "brotherhood", None)
    if state is None or _mystic_iconic(character):
        return
    if not state.aspect:
        state.choose_aspect(aspect_name)


# ---------------------------------------------------------------------------
# Talent text of career and education blocks
# ---------------------------------------------------------------------------

def as_text(value) -> str:
    """Talent fields are sometimes a list of strings, sometimes one string."""
    if isinstance(value, list):
        return " ".join(str(v) for v in value)
    return str(value)


_WORD_NUMBERS = {"one": 1, "two": 2, "three": 3}
_COUNTED_TALENTS = re.compile(r"([0-9]+|one|two|three)\s+(?:\w+\s+)?talents?\b",
                              re.IGNORECASE)
_TALENTS_FROM = re.compile(r"\b(one|two|three)\s+from\b", re.IGNORECASE)


def talent_awards(talents_text) -> int:
    """How many talents a career or education block awards, parsed from its
    text ("two talents", "one from ...", "Instead of talents")."""
    text = as_text(talents_text)
    if "Instead of talents" in text:
        return 0
    total = 0
    for match in _COUNTED_TALENTS.finditer(text):
        word = match.group(1).lower()
        total += int(word) if word.isdigit() else _WORD_NUMBERS[word]
    for match in _TALENTS_FROM.finditer(text):
        total += _WORD_NUMBERS[match.group(1).lower()]
    if total == 0 and "talent" in text.lower():
        return 1
    return total
