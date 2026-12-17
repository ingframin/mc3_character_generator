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
class CartelState:
    """Cartel: property, hired services and the character's own micro-corp.

    The chapter's acquisitions are paid for in assets and then cost assets
    every month, so each one is kept with both numbers.
    """

    properties: list[dict] = field(default_factory=list)
    services: list[dict] = field(default_factory=list)
    security: list[dict] = field(default_factory=list)
    micro_corp: bool = False
    assets_spent: int = 0
    journal: list[str] = field(default_factory=list, repr=False)

    def add_property(self, entry: dict) -> None:
        self.properties.append(entry)
        self.journal.append(
            f"Cartel property: {entry['type']} (Cost {entry['cost']}, "
            f"Maintenance {entry['maintenance']}/month)")

    def add_service(self, entry: dict) -> None:
        self.services.append(entry)
        self.journal.append(
            f"Cartel service: {entry['profession']} (Cost {entry['cost']}, "
            f"Maintenance {entry['maintenance']}/month)")

    def add_security(self, entry: dict) -> None:
        self.security.append(entry)
        self.journal.append(
            f"Site security: {entry['upgrade']} (Cost {entry['cost']}, "
            f"{entry['difficulty']} to fit)")

    def found_micro_corp(self) -> None:
        self.micro_corp = True
        self.journal.append("Founded a micro-corp of your own")

    def monthly_maintenance(self) -> int:
        """Rent and retainer Maintenance, payable every month."""
        items = self.properties + self.services
        return sum(item.get("maintenance") or 0 for item in items)

    def to_dict(self) -> dict:
        return {
            "cartel_properties": [dict(p) for p in self.properties],
            "cartel_services": [dict(s) for s in self.services],
            "cartel_security": [dict(s) for s in self.security],
            "cartel_micro_corp": self.micro_corp,
            "cartel_assets_spent": self.assets_spent,
            "cartel_maintenance": self.monthly_maintenance(),
        }
