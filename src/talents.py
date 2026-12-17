"""Talent trees: eligibility, prerequisites and the duplicate-award rule.

Talent rules are a separate concern from the character sheet: they read the
talent trees from the tables and answer "which talents may this character
take now?" and "what does a second award of the same talent become?".
"""
import re

import tables


def tree_of(name: str) -> tuple[str, list[dict]] | None:
    """The talent tree (skill, talents) a talent belongs to, if any."""
    for tree in tables.talents():
        for talent in tree["talents"]:
            if talent["name"] == name:
                return tree["skill"], tree["talents"]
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
    """The talents of a skill's tree whose prerequisites the character meets."""
    tree = next((t for t in tables.talents() if t["skill"] == skill_name), None)
    if tree is None:
        return []
    return [
        talent["name"]
        for talent in tree["talents"]
        if all(prereq_met(character, p) for p in talent["prerequisite"])
    ]


def gain(character, name: str) -> None:
    """Award a talent; a duplicate award takes the next higher talent in the
    tree instead (book rule for repeated talents)."""
    if name not in character.talents:
        character.talents.append(name)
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
            return
    character.notes.append(f"Talent {name} already known (tree exhausted)")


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
