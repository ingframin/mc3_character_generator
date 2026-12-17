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
class HereticState:
    """Dark Soul: cult, Rank, Gifts and the marks the Heretic tables leave.

    Creation only enters Rank 1 (joining a cult) and moves the Rank for the
    Chosen and Failure events and for the Heretic iconic careers. The Rank
    requirements and benefits, Personal Dark Symmetry, Gift and Endowment
    acquisition, Stigmata, Degeneration and Discovery are campaign
    bookkeeping: the lifepath records them for the sheet and never rolls them.
    """

    cult: str | None = None                  # the Patron Dark Apostle
    rank: int = 0                            # 0: not a Heretic yet
    ally: str | None = None
    personal_dark_symmetry: int = 0
    gifts: list[str] = field(default_factory=list)
    endowments: list[str] = field(default_factory=list)
    gifts_owed: int = 0                      # granted, name still to be chosen
    endowments_owed: int = 0                 # granted, roll still to be made
    stigmata: int = 0
    degeneration: int = 0
    transfiguration: int = 0                 # steps towards Transfiguration
    boons: list[str] = field(default_factory=list)
    discovery_bonus: int = 0                 # added to the Detection table
    discovery_dice: int = 0                  # extra dice rolled for Discovery
    discovery_lower_of_two: bool = False
    free_career_columns: bool = False        # Employment Program
    arrogant: bool = False                   # careers and iconic cost more
    psychopathy: str | None = None           # Blessed Psychopathy, by Apostle
    black_hunger: int = 0                    # stage of the Black Hunger
    debt: int = 0
    must_serve_as_sacristan: bool = False
    journal: list[str] = field(default_factory=list, repr=False)

    def join(self, apostle: str, ally: str) -> None:
        self.cult = apostle
        self.rank = 1
        self.ally = ally
        self.journal.append(f"Heretic: cult of {apostle}, Rank 1 (Acolyte)")

    def gain_gift(self, name: str | None) -> None:
        if name:
            self.gifts.append(name)
            self.journal.append(f"Dark Gift: {name}")
        else:
            self.gifts_owed += 1
            self.journal.append("Dark Gift granted (name one)")

    def gain_endowment(self, kind: str | None) -> None:
        if kind:
            self.endowments.append(kind)
            self.journal.append(f"Endowment: {kind}")
        else:
            self.endowments_owed += 1
            self.journal.append("Endowment granted (roll on the "
                                "Apostle's table)")

    def add_boon(self, boon: str) -> None:
        self.boons.append(boon)
        self.journal.append(f"Event boon: {boon}")

    def lose_gift(self) -> str | None:
        """Strip the newest named Gift (the GM picks one at the table)."""
        name = self.gifts.pop() if self.gifts else None
        self.journal.append(f"Dark Gift stripped: {name or 'none named'}")
        return name

    def safe_limit(self, character) -> int:
        """Gifts and Endowments held without a Stigmata roll: half the Mental
        Strength attribute, rounded up, plus the Rank."""
        return -(-character.attr("Mental Strength") // 2) + self.rank

    def to_dict(self) -> dict:
        return {
            "cult": self.cult,
            "rank": self.rank,
            "ally": self.ally,
            "personal_dark_symmetry": self.personal_dark_symmetry,
            "gifts": list(self.gifts),
            "endowments": list(self.endowments),
            "gifts_owed": self.gifts_owed,
            "endowments_owed": self.endowments_owed,
            "stigmata": self.stigmata,
            "degeneration": self.degeneration,
            "transfiguration": self.transfiguration,
            "boons": list(self.boons),
            "discovery_bonus": self.discovery_bonus,
            "discovery_dice": self.discovery_dice,
            "discovery_lower_of_two": self.discovery_lower_of_two,
            "free_career_columns": self.free_career_columns,
            "arrogant": self.arrogant,
            "psychopathy": self.psychopathy,
            "black_hunger": self.black_hunger,
            "debt": self.debt,
            "must_serve_as_sacristan": self.must_serve_as_sacristan,
        }
