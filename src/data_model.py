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

# Mishima replaces the core status table with a caste-based one (2d6, its own
# statuses). Ranks are compared only within the samurai ladder for prereqs.
MISHIMA_STATUS_RANK = {
    "Commoner: Faceless": 0,
    "Commoner: Worker": 1,
    "Commoner: Guildsman": 2,
    "Samurai: Ronin/Life": 0,
    "Samurai (Low Shareholder)": 1,
    "Samurai (High Shareholder)": 2,
    "Samurai Lord": 3,
}

MISHIMA_LADDERS = {
    "commoner": ["Commoner: Faceless", "Commoner: Worker", "Commoner: Guildsman"],
    "samurai": ["Samurai: Ronin/Life", "Samurai (Low Shareholder)",
                "Samurai (High Shareholder)", "Samurai Lord"],
}

# Capitol replaces the core status table with its own 2d6 statuses.
CAPITOL_STATUS_RANK = {
    "Underclass": 0,
    "Working Poor": 1,
    "Working Class": 2,
    "Lower Middle Class": 3,
    "Upper Middle Class": 4,
    "Capitalist Class": 5,
}

# Bauhaus replaces the core status table with its own 2d6 statuses.
BAUHAUS_STATUS_RANK = {
    "Thrall": 0,
    "Commoner": 1,
    "Retainer": 2,
    "Nobility": 3,
    "Noble: Great House": 4,
    "Noble: Electoral House": 5,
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

        # Mishima faction variant state (see faction source book)
        self.persecuted_reasons: list[str] = []
        self.persecution_immunity = 0      # one-shot immunity from event roll 36
        self.dishonoured_careers: list[str] = []
        self.martial_arts_school: str | None = None
        self.bonus_mental_wounds = 0
        self.wounds_row_shift = 0
        self.ki_negative = False
        self.find_master_rerolls = 0
        self.find_master_success = False

        # Capitol faction variant state (faction source book)
        self.fame = 0
        self.criminal_record = False
        self.corruption_soak_delta = 0
        self.wounds_delta: dict[str, int] = {}
        self.military_years = 0

        # Bauhaus faction variant state (faction source book)
        self.noble_house: str | None = None
        self.reserves: str | None = None       # skill granted by Reserve service
        self.promotions = 0
        self.fired_careers: list[str] = []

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
        if self.faction == "Mishima" and self.social_status in MISHIMA_STATUS_RANK:
            return MISHIMA_STATUS_RANK[self.social_status]
        if self.faction == "Capitol" and self.social_status in CAPITOL_STATUS_RANK:
            return CAPITOL_STATUS_RANK[self.social_status]
        if self.faction == "Bauhaus" and self.social_status in BAUHAUS_STATUS_RANK:
            return BAUHAUS_STATUS_RANK[self.social_status]
        return STATUS_RANK.get(self.social_status, -1)

    def is_noble(self) -> bool:
        """Bauhaus nobility: Nobility or a Noble House status."""
        return self.social_status in ("Nobility", "Noble: Great House",
                                    "Noble: Electoral House")

    def add_fame(self, delta: int):
        self.fame = max(0, self.fame + delta)
        if delta:
            self.log(f"Fame {'+' if delta > 0 else ''}{delta} (now {self.fame})")

    def gain_criminal_record(self):
        if not self.criminal_record:
            self.criminal_record = True
            self.fame = 0  # a Criminal Record reduces Fame to 0
            self.log("Gained a Criminal Record (Fame reduced to 0)")

    def expunge_criminal_record(self):
        if self.criminal_record:
            self.criminal_record = False
            self.log("Criminal Record expunged")

    def add_military_years(self, years: int):
        self.military_years += years

    @property
    def caste(self) -> str | None:
        """Mishima caste, derived from the social status ("Samurai..."/"Commoner...")."""
        s = self.social_status or ""
        if s.startswith("Samurai"):
            return "samurai"
        if s.startswith("Commoner"):
            return "commoner"
        return None

    def shift_status(self, steps: int, log: bool = True):
        """Move up/down the Mishima status ladder of the current caste."""
        ladder = MISHIMA_LADDERS.get(self.caste or "", [])
        if not ladder or self.social_status not in ladder:
            return
        idx = max(0, min(len(ladder) - 1, ladder.index(self.social_status) + steps))
        new = ladder[idx]
        if new != self.social_status and log:
            self.log(f"Social status changed: {self.social_status} -> {new}")
        self.social_status = new

    def set_status(self, status: str):
        if status != self.social_status:
            self.log(f"Social status changed: {self.social_status} -> {status}")
        self.social_status = status

    def demote_status(self):
        """One category down the Bauhaus status ladder (minimum Thrall)."""
        order = list(BAUHAUS_STATUS_RANK)
        if self.social_status in order:
            idx = max(0, order.index(self.social_status) - 1)
            self.set_status(order[idx])

    def adjust_earnings(self, delta: int, cap: int | None = None):
        value = self.earnings_rating + delta
        if cap is not None:
            value = min(value, cap)
        self.earnings_rating = max(0, value)

    def cap_earnings(self, cap: int):
        if self.earnings_rating > cap:
            self.earnings_rating = cap

    def add_persecution(self, reason: str):
        self.persecuted_reasons.append(reason)
        self.log(f"Persecution: {reason}")

    def persecution_check(self, roll: int) -> bool:
        """Mishima persecution: d20 <= 5 on an event roll means a samurai enemy.
        Returns True if the check triggers (and was not immunised)."""
        if self.faction != "Mishima":
            return False
        if self.persecution_immunity > 0:
            self.persecution_immunity -= 1
            self.log(f"Persecution check (d20 {roll}) averted by earlier favour")
            return False
        return roll <= 5

    def spend_lp(self, amount: int, reason: str = ""):
        if amount > self.life_points:
            raise ValueError(f"Not enough Life points ({self.life_points} left) for {reason}")
        self.life_points -= amount

    # ---------- derived stats (Decision 8) ----------

    def derived(self) -> dict:
        phys_str = self.attr("Physique") + self.attr("Strength")
        wounds = tables.wounds_for(phys_str + self.wounds_row_shift)
        return {
            "ranged_bonus": tables.damage_bonus_for(self.attr("Awareness")),
            "close_combat_bonus": tables.damage_bonus_for(self.attr("Strength")),
            "influence": tables.damage_bonus_for(self.attr("Personality")),
            "mental_wounds": self.attr("Mental Strength") + self.bonus_mental_wounds,
            "wounds": {k: max(0, wounds[k] + self.wounds_delta.get(k, 0))
                       for k in ("head", "torso", "arms", "legs", "serious", "critical")},
            "assets": self.attr("Personality") + len(self.asset_notes),
            "fame": self.fame,
            "criminal_record": self.criminal_record,
            "corruption_soak_delta": self.corruption_soak_delta,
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
            "caste": self.caste,
            "persecuted_reasons": list(self.persecuted_reasons),
            "persecution_immunity": self.persecution_immunity,
            "dishonoured_careers": list(self.dishonoured_careers),
            "martial_arts_school": self.martial_arts_school,
            "bonus_mental_wounds": self.bonus_mental_wounds,
            "wounds_row_shift": self.wounds_row_shift,
            "ki_negative": self.ki_negative,
            "find_master_rerolls": self.find_master_rerolls,
            "find_master_success": self.find_master_success,
            "fame": self.fame,
            "criminal_record": self.criminal_record,
            "corruption_soak_delta": self.corruption_soak_delta,
            "wounds_delta": dict(self.wounds_delta),
            "military_years": self.military_years,
            "noble_house": self.noble_house,
            "reserves": self.reserves,
            "promotions": self.promotions,
            "fired_careers": list(self.fired_careers),
        }
