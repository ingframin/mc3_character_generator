"""Character state and the cross-cutting training rules of the lifepath."""
from dataclasses import dataclass, field

import tables


@dataclass
class Skill:
    name: str
    expertise: int = 0
    focus: int = 0
    signature: bool = False


STATUS_RANK = {
    "Unemployed Underclass": 0,
    "Employed Underclass": 1,
    "Working Lower": 2,
    "Working Middle": 3,
    "Upper": 4,
    "Elite": 5,
}


class Character:
    """Single source of truth for everything the lifepath builds up.

    Decisions read from and write to this object; they never keep their own
    copy of attributes/skills. All cross-cutting book rules (training caps,
    signature skills, duplicate talents, earnings floors) live here.
    """

    MAX_RANK = 3
    SIGNATURE_MAX_RANK = 5
    MAX_SIGNATURE_SKILLS = 3

    def __init__(self, life_points: int = 5, point_buy: bool = False):
        self.name = ""
        self.life_points = life_points
        self.point_buy = point_buy
        self.chronicle_points = 0
        self.attributes: dict[str, int] = {a["name"]: a["value"] for a in tables.attributes()}
        self.skills: dict[str, Skill] = {}
        self.talents: list[str] = []
        self.languages: list[str] = []
        self.equipment: list[str] = []
        self.asset_notes: list[str] = []
        self.traits: list[str] = []
        self.background: list[str] = []
        self.notes: list[str] = []
        self.earnings_rating = 0
        self.social_status: str | None = None
        self.faction: str | None = None
        self.heritage: str | None = None
        self.education: str | None = None
        self.environment: str | None = None
        self.age: int = 16
        self.free_careers: list[str] = []
        self.careers: list[str] = []
        self.unemployed_phases = 0
        self.iconic_career: str | None = None
        self.relationship: str | None = None

    # ---------- attributes ----------

    def attr(self, name: str) -> int:
        return self.attributes[name]

    def raise_attribute(self, name: str, amount: int = 1):
        if name not in self.attributes:
            raise ValueError(f"Unknown attribute: {name}")
        self.attributes[name] += amount

    # ---------- skills ----------

    def skill(self, name: str) -> Skill:
        if name not in self.skills:
            if name not in tables.skill_names():
                raise ValueError(f"Unknown skill: {name}")
            self.skills[name] = Skill(name)
        return self.skills[name]

    def _cap(self, skill: Skill) -> int:
        return self.SIGNATURE_MAX_RANK if skill.signature else self.MAX_RANK

    def train_skill(self, name: str, ranks: int = 1, assign: str = "E") -> int:
        """Award ranks of training. The first rank in a skill always goes to
        Expertise; later ranks go to Expertise or Focus (per `assign`) up to
        the training caps (3, or 5 for Signature Skills). Returns ranks applied."""
        skill = self.skill(name)
        applied = 0
        for _ in range(ranks):
            cap = self._cap(skill)
            if skill.expertise == 0:
                skill.expertise = 1
            elif assign == "F" and skill.focus < cap:
                skill.focus += 1
            elif skill.expertise < cap:
                skill.expertise += 1
            elif skill.focus < cap:
                skill.focus += 1
            else:
                self.notes.append(f"{name}: training rank lost (at cap)")
                break
            applied += 1
        return applied

    def bump_skill_from_zero(self, name: str, target: str = "E"):
        """Increase a skill from Focus 0 to Focus 1 or Expertise 0 to Expertise 1."""
        skill = self.skill(name)
        if target == "F":
            if skill.focus != 0:
                raise ValueError(f"{name}: Focus is not 0")
            skill.focus = 1
        else:
            if skill.expertise != 0:
                raise ValueError(f"{name}: Expertise is not 0")
            skill.expertise = 1

    def signature_skills(self) -> list[Skill]:
        return [s for s in self.skills.values() if s.signature]

    def nominate_signature(self, name: str) -> None:
        skill = self.skill(name)
        if skill.signature:
            raise ValueError(f"{name} is already a Signature Skill")
        if skill.expertise < 1:
            raise ValueError(f"{name} needs at least Expertise 1 to become a Signature Skill")
        if len(self.signature_skills()) >= self.MAX_SIGNATURE_SKILLS:
            raise ValueError("A character may only have three Signature Skills")
        skill.signature = True
        self.train_skill(name, 1)

    # ---------- talents ----------

    def _talent_tree(self, name: str) -> tuple[str, list[dict]] | None:
        for tree in tables.talents():
            for t in tree["talents"]:
                if t["name"] == name:
                    return tree["skill"], tree["talents"]
        return None

    def prereq_met(self, prereq: str) -> bool:
        prereq = prereq.strip()
        for skill in tables.skill_names():
            token = f"{skill} Expertise"
            if prereq.startswith(token):
                rank = int(prereq[len(token):].strip() or 1)
                return self.skill(skill).expertise >= rank
        return prereq in self.talents

    def eligible_talents(self, skill_name: str) -> list[str]:
        tree = next((t for t in tables.talents() if t["skill"] == skill_name), None)
        if tree is None:
            return []
        return [
            t["name"]
            for t in tree["talents"]
            if all(self.prereq_met(p) for p in t["prerequisite"])
        ]

    def gain_talent(self, name: str) -> None:
        """Award a talent; a duplicate award takes the next higher talent in
        the tree instead (book rule for repeated talents)."""
        if name not in self.talents:
            self.talents.append(name)
            return
        found = self._talent_tree(name)
        if found is None:
            self.notes.append(f"Talent {name} already known (no tree to upgrade)")
            return
        _, talents = found
        idx = next(i for i, t in enumerate(talents) if t["name"] == name)
        for t in talents[idx + 1:]:
            if t["name"] not in self.talents:
                self.talents.append(t["name"])
                return
        self.notes.append(f"Talent {name} already known (tree exhausted)")

    # ---------- bookkeeping ----------

    def earnings_floor(self, value: int):
        self.earnings_rating = max(self.earnings_rating, value)

    def add_language(self, lang: str):
        if lang not in self.languages:
            self.languages.append(lang)

    def add_equipment(self, item):
        if item and item not in self.equipment:
            self.equipment.append(item)

    def add_assets(self, note: str):
        self.asset_notes.append(note)

    def add_trait(self, trait: str):
        if trait and trait not in self.traits:
            self.traits.append(trait)

    def log(self, entry: str):
        self.background.append(entry)

    def status_rank(self) -> int:
        return STATUS_RANK.get(self.social_status, -1)

    def spend_lp(self, amount: int, reason: str = ""):
        if amount > self.life_points:
            raise ValueError(f"Not enough Life points ({self.life_points} left) for {reason}")
        self.life_points -= amount

    # ---------- derived stats (Decision 8) ----------

    def derived(self) -> dict:
        phys_str = self.attr("Physique") + self.attr("Strength")
        wounds = tables.wounds_for(phys_str)
        return {
            "ranged_bonus": tables.damage_bonus_for(self.attr("Awareness")),
            "close_combat_bonus": tables.damage_bonus_for(self.attr("Strength")),
            "influence": tables.damage_bonus_for(self.attr("Personality")),
            "mental_wounds": self.attr("Mental Strength"),
            "wounds": {k: wounds[k] for k in ("head", "torso", "arms", "legs", "serious", "critical")},
            "assets": self.attr("Personality") + len(self.asset_notes),
        }

    # ---------- serialization ----------

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "life_points": self.life_points,
            "chronicle_points": self.chronicle_points,
            "attributes": dict(self.attributes),
            "skills": {n: {"expertise": s.expertise, "focus": s.focus, "signature": s.signature}
                       for n, s in sorted(self.skills.items())
                       if s.expertise or s.focus or s.signature},
            "talents": list(self.talents),
            "languages": list(self.languages),
            "equipment": list(self.equipment),
            "asset_notes": list(self.asset_notes),
            "traits": list(self.traits),
            "background": list(self.background),
            "notes": list(self.notes),
            "earnings_rating": self.earnings_rating,
            "social_status": self.social_status,
            "faction": self.faction,
            "heritage": self.heritage,
            "education": self.education,
            "environment": self.environment,
            "age": self.age,
            "free_careers": list(self.free_careers),
            "careers": list(self.careers),
            "iconic_career": self.iconic_career,
            "relationship": self.relationship,
        }
