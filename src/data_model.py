"""Character state and the cross-cutting training rules of the lifepath.

The Character is the single source of truth the lifepath builds up: decisions
read from it and write to it, never to a copy. Core state (attributes, skills,
talents, career record) lives here; faction-specific state lives in the
`faction_state` objects, status ladders in `status`, talent trees in `talents`.
"""
from dataclasses import dataclass

import status as status_rules
import tables
from errors import DecisionError, not_enough_life_points
from faction_state import (STATE_CLASSES, BauhausState, BrotherhoodState,
                           CapitolState, CartelState, CybertronicState,
                           HereticState, ImperialState, MishimaState,
                           WhitestarState, export_state)


@dataclass
class Skill:
    name: str
    expertise: int = 0
    focus: int = 0
    signature: bool = False


class Character:
    """Single source of truth for everything the lifepath builds up.

    Decisions read from and write to this object; they never keep their own
    copy of attributes/skills. All cross-cutting book rules (training caps,
    signature skills, earnings floors) live here.
    """

    MAX_RANK = 3
    SIGNATURE_MAX_RANK = 5
    MAX_SIGNATURE_SKILLS = 3

    def __init__(self, life_points: int = 5, point_buy: bool = False,
                 free: bool = False, event_per_year: bool = False):
        self.name = ""
        self.life_points = life_points
        self.point_buy = point_buy
        #: the free method: every table result is picked (none rolled, no Life
        #: point costs); only the starting attributes keep their own rules
        self.free = free
        #: the optional rule for the books' career-event conflict: one full
        #: career event per YEAR spent in a career (the rolled 1+1d6 years),
        #: instead of one event per career. Chosen on the starting screen.
        self.event_per_year = event_per_year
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
        self.affiliation: str | None = None
        self.heritage: str | None = None
        self.education: str | None = None
        self.environment: str | None = None
        self.age: int = 16
        self.free_careers: list[str] = []
        self.careers: list[str] = []
        #: the career events already had, by event text: a career event never
        #: happens twice in one lifepath, so later event rolls reroll it (see
        #: career_rolling). Kept as texts, not roll numbers, so the same
        #: number on a different faction's event table stays allowed.
        self.used_career_events: list[str] = []
        self.unemployed_phases = 0
        self.iconic_career: str | None = None
        self.relationship: str | None = None

        # faction variants (see the faction source books)
        self.mishima = MishimaState(journal=self.background)
        self.capitol = CapitolState(journal=self.background)
        self.bauhaus = BauhausState()
        self.cybertronic = CybertronicState()
        self.whitestar = WhitestarState(journal=self.background)
        self.brotherhood = BrotherhoodState(journal=self.background)
        self.heretic = HereticState(journal=self.background)
        self.cartel = CartelState(journal=self.background)
        self.imperial = ImperialState(journal=self.background)

    # ---------- attributes ----------

    def attr(self, name: str) -> int:
        return self.attributes[name]

    def raise_attribute(self, name: str, amount: int = 1):
        if name not in self.attributes:
            raise DecisionError(f"Unknown attribute: {name}")
        self.attributes[name] += amount

    # ---------- skills ----------

    def skill(self, name: str) -> Skill:
        """Read a skill. A valid but untrained skill reads as a transient
        0/0 Skill: reading never adds an entry, so what `skills` contains
        depends only on training and a replay reproduces it exactly."""
        if name in self.skills:
            return self.skills[name]
        if name not in tables.skill_names():
            raise DecisionError(f"Unknown skill: {name}")
        return Skill(name)

    def _store_skill(self, name: str) -> Skill:
        """The stored entry of a skill, creating it on first training."""
        if name not in self.skills:
            self.skills[name] = self.skill(name)  # validates the name
        return self.skills[name]

    def _cap(self, skill: Skill) -> int:
        return self.SIGNATURE_MAX_RANK if skill.signature else self.MAX_RANK

    def train_skill(self, name: str, ranks: int = 1, assign: str = "E") -> int:
        """Award ranks of training. The first rank in a skill always goes to
        Expertise; later ranks go to Expertise or Focus (per `assign`) up to
        the training caps (3, or 5 for Signature Skills). Returns ranks applied."""
        skill = self._store_skill(name)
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
        skill = self._store_skill(name)
        if target == "F":
            if skill.focus != 0:
                raise DecisionError(f"{name}: Focus is not 0")
            skill.focus = 1
        else:
            if skill.expertise != 0:
                raise DecisionError(f"{name}: Expertise is not 0")
            skill.expertise = 1

    def signature_skills(self) -> list[Skill]:
        return [s for s in self.skills.values() if s.signature]

    def nominate_signature(self, name: str) -> None:
        skill = self._store_skill(name)
        if skill.signature:
            raise DecisionError(f"{name} is already a Signature Skill")
        if skill.expertise < 1:
            raise DecisionError(f"{name} needs at least Expertise 1 to become a Signature Skill")
        if len(self.signature_skills()) >= self.MAX_SIGNATURE_SKILLS:
            raise DecisionError("A character may only have three Signature Skills")
        skill.signature = True
        self.train_skill(name, 1)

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

    def record_career_event(self, event: str) -> None:
        """Record a career event as had. A career event never happens twice
        in one lifepath, so later event rolls reroll an event already in
        this list (career_rolling.CareerRoller.roll_event). Replay rebuilds
        the list by re-running the applies that record it."""
        if event not in self.used_career_events:
            self.used_career_events.append(event)

    def spend_lp(self, amount: int, reason: str = ""):
        if amount > self.life_points:
            raise not_enough_life_points(self.life_points, reason)
        self.life_points -= amount

    def adjust_earnings(self, delta: int, cap: int | None = None):
        value = self.earnings_rating + delta
        if cap is not None:
            value = min(value, cap)
        self.earnings_rating = max(0, value)

    def cap_earnings(self, cap: int):
        if self.earnings_rating > cap:
            self.earnings_rating = cap

    # ---------- social status ----------

    @property
    def clan(self) -> str | None:
        """Imperial clan, recorded by Decision 3."""
        return self.imperial.clan

    @property
    def caste(self) -> str | None:
        """Mishima caste, derived from the social status."""
        return status_rules.caste_of(self.social_status)

    def status_rank(self) -> int:
        return status_rules.rank_of(self.faction, self.social_status)

    def is_noble(self) -> bool:
        """Bauhaus nobility: Nobility or a Noble House status."""
        return status_rules.is_noble(self.social_status)

    def set_status(self, status: str):
        if status != self.social_status:
            self.log(f"Social status changed: {self.social_status} -> {status}")
        self.social_status = status

    def adopt_affiliation(self, name: str):
        """Join an organisation in later life: the Cartel, the Brotherhood."""
        if self.affiliation != name:
            self.log(f"Affiliation: {name}")
        self.affiliation = name

    @property
    def event_faction(self) -> str | None:
        """The faction whose event tables this character rolls on.

        A character born into one corporation may join another faction's
        organisation in later life (the Brotherhood, the Cartel, a Heretic
        cult); its source book then replaces the general event tables.
        """
        return self.affiliation or self.faction

    def shift_status(self, steps: int, log: bool = True):
        """Move up/down the Mishima status ladder of the current caste."""
        ladder = status_rules.mishima_ladder_for(self.social_status)
        new = status_rules.shifted(self.social_status, ladder, steps)
        if new is None:
            return
        if new != self.social_status and log:
            self.log(f"Social status changed: {self.social_status} -> {new}")
        self.social_status = new

    def demote_status(self):
        """One category down the Bauhaus status ladder (minimum Thrall)."""
        new = status_rules.demoted(self.social_status)
        if new is not None:
            self.set_status(new)

    # ---------- serialization ----------

    def to_dict(self) -> dict:
        out = {
            "name": self.name,
            "life_points": self.life_points,
            "free": self.free,
            "event_per_year": self.event_per_year,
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
            "affiliation": self.affiliation,
            "heritage": self.heritage,
            "education": self.education,
            "environment": self.environment,
            "age": self.age,
            "free_careers": list(self.free_careers),
            "careers": list(self.careers),
            "used_career_events": list(self.used_career_events),
            "iconic_career": self.iconic_career,
            "relationship": self.relationship,
            "caste": self.caste,
            "clan": self.clan,
        }
        for name, state in vars(self).items():
            if not isinstance(state, STATE_CLASSES):
                continue
            for key, value in export_state(state).items():
                if key in out:
                    raise RuntimeError(
                        f"duplicate export key {key!r} from the {name} state; "
                        "give that state an _export_prefix or _export_renames "
                        "in faction_state")
                out[key] = value
        return out
