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
class CybertronicState:
    """Cybertronic: Pillar, employee type and the XLR8 issue.

    Decision 3 replaces the social status with a Pillar (AEM, RDM or SWI) and
    an employee type: a VAC (Volunteer Associate Citizen) or a TIFF
    (Transferred In). Both drive the education and career tables, so they are
    kept here rather than read back from the status text.

    Cuirassiers (thinking-machine cores) are playable only with the GM's
    express approval and are not on the chapter's random tables, so a
    character only becomes one when the GM says so; Neoclones are ordinary
    TIFF characters whose factory-default Pillar, Environment, Education and
    Career are pre-chosen (any TIFF may turn out to be one).
    """

    pillar: str | None = None           # AEM, RDM or SWI
    employee_type: str | None = None    # VAC or TIFF
    starting_earnings: int = 0          # Earnings Rating set by Decision 3
    xlr8: str | None = None             # Mark 1 (VAC) or Mark 2 (TIFF)
    cuirassier: bool = False            # GM approval only
    neoclone: str | None = None         # model name, if the GM says so

    def to_dict(self) -> dict:
        return {
            "pillar": self.pillar,
            "employee_type": self.employee_type,
            "starting_earnings": self.starting_earnings,
            "xlr8": self.xlr8,
            "cuirassier": self.cuirassier,
            "neoclone": self.neoclone,
        }


@dataclass
class WhitestarState:
    """Whitestar: Federation Commendations, the household contact, Cadet
    service, and the record a Criminal Record leaves behind."""

    commendations: int = 0
    family_contact: bool = False      # Those Who Govern: family as a contact
    sdvc_skill: str | None = None     # Stronghold Defence Volunteer Cadre
    criminal_record: bool = False
    fired_careers: list[str] = field(default_factory=list)
    nameless: bool = False            # may freely take the Nameless career
    forced_iconic: str | None = None  # unemployment: Nameless or Waste Walker
    journal: list[str] = field(default_factory=list, repr=False)

    def add_commendations(self, delta: int, reason: str = "") -> None:
        """Award or spend Federation Commendations (never below zero)."""
        self.commendations = max(0, self.commendations + delta)
        if delta:
            sign = "+" if delta > 0 else ""
            note = f": {reason}" if reason else ""
            self.journal.append(
                f"Federation Commendations {sign}{delta} "
                f"(now {self.commendations}){note}")

    def gain_criminal_record(self) -> None:
        if not self.criminal_record:
            self.criminal_record = True
            self.journal.append(
                "Gained a Criminal Record: Primary Careers restricted to "
                "Columns A and B")

    def record_firing(self, career: str | None) -> None:
        if not career:
            return
        if career not in self.fired_careers:
            self.fired_careers.append(career)
        self.journal.append(f"Fired from {career}: may not continue in it")

    def to_dict(self) -> dict:
        return {
            "whitestar_commendations": self.commendations,
            "whitestar_family_contact": self.family_contact,
            "whitestar_sdvc_skill": self.sdvc_skill,
            "whitestar_criminal_record": self.criminal_record,
            "whitestar_fired_careers": list(self.fired_careers),
            "whitestar_nameless": self.nameless,
            "whitestar_forced_iconic": self.forced_iconic,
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
    aspect: str | None = None         # the chosen Aspect, once picked
    may_buy_mystic: bool = False      # a career event allows the Mystic talent
    art_forbidden: bool = False       # Art-Resistant: no Art powers, ever
    art_power_discount: bool = False  # Art powers cost half the experience
    journal: list[str] = field(default_factory=list, repr=False)

    def take_vow(self, vow: str) -> None:
        if vow not in self.vows:
            self.vows.append(vow)
            self.journal.append(f"Vow: {vow}")

    def choose_aspect(self, aspect: str) -> None:
        self.aspect = aspect
        self.aspect_locked = True
        self.journal.append(f"Aspect of the Art: {aspect}")

    def to_dict(self) -> dict:
        return {
            "rank": self.rank,
            "sect": self.sect,
            "vows": list(self.vows),
            "art_trained": self.art_trained,
            "aspect_locked": self.aspect_locked,
            "aspect": self.aspect,
            "may_buy_mystic": self.may_buy_mystic,
            "art_forbidden": self.art_forbidden,
            "art_power_discount": self.art_power_discount,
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


@dataclass
class ImperialState:
    """Imperial: clan and family, its regiment and the clan's special rules."""

    clan: str | None = None
    family: str | None = None
    core_family: bool = False
    clan_regiment: str | None = None  # clan special forces unit, if any
    criminal_record: bool = False     # not the Capitol record: no Fame to lose
    rune_magic: bool = False          # clan may learn Rune Magic
    journal: list[str] = field(default_factory=list, repr=False)

    def set_clan(self, clan: str, family: str, core: bool) -> None:
        self.clan = clan
        self.family = family
        self.core_family = core
        self.journal.append(
            f"Clan {clan}, {family}{' (core family)' if core else ''}")

    def add_criminal_record(self) -> None:
        if not self.criminal_record:
            self.criminal_record = True
            self.journal.append("Gained a Criminal Record")

    def to_dict(self) -> dict:
        return {
            "clan": self.clan,
            "family": self.family,
            "core_family": self.core_family,
            "clan_regiment": self.clan_regiment,
            "criminal_record": self.criminal_record,
            "rune_magic": self.rune_magic,
        }
