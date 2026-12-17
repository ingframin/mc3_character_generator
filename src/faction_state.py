"""Per-faction character state.

The faction source books add state that only their own rules use. Keeping it
here, instead of as a dozen more fields on Character, means each source book's
state and rules change together and the core character sheet stays the same.

Each state object appends its own log lines to the character's life path log
(the `journal` list it is constructed with).
"""
from dataclasses import dataclass, field


@dataclass
class MishimaState:
    """Mishima: persecution, caste privileges, martial arts training."""

    persecuted_reasons: list[str] = field(default_factory=list)
    persecution_immunity: int = 0      # one-shot immunity from event roll 36
    dishonoured_careers: list[str] = field(default_factory=list)
    martial_arts_school: str | None = None
    bonus_mental_wounds: int = 0
    wounds_row_shift: int = 0
    ki_negative: bool = False
    find_master_rerolls: int = 0
    find_master_success: bool = False
    journal: list[str] = field(default_factory=list, repr=False)

    def add_persecution(self, reason: str) -> None:
        self.persecuted_reasons.append(reason)
        self.journal.append(f"Persecution: {reason}")

    def check_persecution(self, roll: int) -> bool:
        """A d20 event roll of 5 or less means a samurai enemy. Returns True
        when the check triggers (and was not immunised)."""
        if self.persecution_immunity > 0:
            self.persecution_immunity -= 1
            self.journal.append(
                f"Persecution check (d20 {roll}) averted by earlier favour")
            return False
        return roll <= 5

    def to_dict(self) -> dict:
        return {
            "persecuted_reasons": list(self.persecuted_reasons),
            "persecution_immunity": self.persecution_immunity,
            "dishonoured_careers": list(self.dishonoured_careers),
            "martial_arts_school": self.martial_arts_school,
            "bonus_mental_wounds": self.bonus_mental_wounds,
            "wounds_row_shift": self.wounds_row_shift,
            "ki_negative": self.ki_negative,
            "find_master_rerolls": self.find_master_rerolls,
            "find_master_success": self.find_master_success,
        }


@dataclass
class CapitolState:
    """Capitol: Fame, Criminal Record and the military service track."""

    fame: int = 0
    criminal_record: bool = False
    corruption_soak_delta: int = 0
    wounds_delta: dict[str, int] = field(default_factory=dict)
    military_years: int = 0
    journal: list[str] = field(default_factory=list, repr=False)

    def add_fame(self, delta: int) -> None:
        self.fame = max(0, self.fame + delta)
        if delta:
            self.journal.append(
                f"Fame {'+' if delta > 0 else ''}{delta} (now {self.fame})")

    def gain_criminal_record(self) -> None:
        if not self.criminal_record:
            self.criminal_record = True
            self.fame = 0  # a Criminal Record reduces Fame to 0
            self.journal.append("Gained a Criminal Record (Fame reduced to 0)")

    def expunge_criminal_record(self) -> None:
        if self.criminal_record:
            self.criminal_record = False
            self.journal.append("Criminal Record expunged")

    def add_military_years(self, years: int) -> None:
        self.military_years += years

    def shift_wounds(self, row: str, delta: int) -> None:
        self.wounds_delta[row] = self.wounds_delta.get(row, 0) + delta

    def to_dict(self) -> dict:
        return {
            "fame": self.fame,
            "criminal_record": self.criminal_record,
            "corruption_soak_delta": self.corruption_soak_delta,
            "wounds_delta": dict(self.wounds_delta),
            "military_years": self.military_years,
        }


@dataclass
class BauhausState:
    """Bauhaus: Noble House, Reserve service, Promotions, employment record."""

    noble_house: str | None = None
    reserves: str | None = None       # skill granted by Reserve service
    promotions: int = 0
    fired_careers: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "noble_house": self.noble_house,
            "reserves": self.reserves,
            "promotions": self.promotions,
            "fired_careers": list(self.fired_careers),
        }


@dataclass
class BrotherhoodState:
    """Brotherhood: rank, Directorate, vows and training in the Art.

    The Brotherhood is joined, not born into, so this state exists for every
    character and only has content once he has taken the Book of Law.
    """

    rank: str | None = None           # Apprentice or Lay-Brother
    sect: str | None = None           # Directorate the contact/ally is in
    vows: list[str] = field(default_factory=list)
    art_trained: bool = False         # the Mystic talent of an Apprentice
    aspect_locked: bool = False       # a single Aspect of the Art, from now on
    may_buy_mystic: bool = False      # a career event allows the Mystic talent
    art_forbidden: bool = False       # Art-Resistant: no Art powers, ever
    art_power_discount: bool = False  # Art powers cost half the experience
    journal: list[str] = field(default_factory=list, repr=False)

    def take_vow(self, vow: str) -> None:
        if vow not in self.vows:
            self.vows.append(vow)
            self.journal.append(f"Vow: {vow}")

    def to_dict(self) -> dict:
        return {
            "rank": self.rank,
            "sect": self.sect,
            "vows": list(self.vows),
            "art_trained": self.art_trained,
            "aspect_locked": self.aspect_locked,
            "may_buy_mystic": self.may_buy_mystic,
            "art_forbidden": self.art_forbidden,
            "art_power_discount": self.art_power_discount,
        }
