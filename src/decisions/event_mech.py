"""Machine-readable effects ('mech' keys) of the event tables.

Faction event tables describe their consequences both as text (shown to the
player) and as a small dict of machine-readable effects, for example:

    {"fame": 1, "wounds_delta": {"serious": -1}, "status_change": "promote"}

Random parts (assets_random / assets_dice, age dice) are resolved at roll time
and arrive here already resolved, so replaying a recorded event is exact.

Adding an effect means appending one entry to EFFECTS; the order of the table
is the order the effects are applied in.
"""
from typing import Callable, NamedTuple

import tables
from dice import d6, d20


class Effect(NamedTuple):
    """When an effect applies, and what it does."""

    active: Callable[[dict], bool]
    handler: Callable[[object, dict], None]


def _present(*keys: str) -> Callable[[dict], bool]:
    """The effect applies when any of these keys is in the mech."""
    return lambda mech: any(key in mech for key in keys)


def _truthy(*keys: str) -> Callable[[dict], bool]:
    """The effect applies when any of these keys has a non-empty value."""
    return lambda mech: any(mech.get(key) for key in keys)


# ---------------------------------------------------------------------------
# Effect handlers
# ---------------------------------------------------------------------------

def _life_points(character, mech: dict) -> None:
    character.life_points += mech["lp"]
    character.log(f"Event grants {mech['lp']} Life point(s)")


def _earnings(character, mech: dict) -> None:
    if "earnings" in mech:
        character.adjust_earnings(mech["earnings"], mech.get("earnings_cap"))
        character.log(f"Event changes Earnings Rating by {mech['earnings']:+d}")
    elif mech.get("earnings_cap") is not None:
        character.cap_earnings(mech["earnings_cap"])


def _fame(character, mech: dict) -> None:
    character.capitol.add_fame(mech["fame"])


def _criminal_record(character, mech: dict) -> None:
    character.capitol.gain_criminal_record()


def _corruption_soak(character, mech: dict) -> None:
    character.capitol.corruption_soak_delta += mech["corruption_soak"]
    character.log(f"Corruption Soak {mech['corruption_soak']:+d}")


def _wounds_delta(character, mech: dict) -> None:
    for row, delta in mech["wounds_delta"].items():
        character.capitol.shift_wounds(row, delta)
    character.log(f"Wound boxes changed: {mech['wounds_delta']}")


def _status_faceless_or_ronin(character, change: str) -> None:
    character.set_status("Commoner: Faceless" if character.caste == "commoner"
                         else "Samurai: Ronin/Life")


def _status_promote_career(character, change: str) -> None:
    if character.caste == "commoner":
        character.set_status("Samurai: Ronin/Life")
    else:
        character.shift_status(1)


def _status_disgrace(character, change: str) -> None:
    if character.is_noble():
        character.set_status("Commoner")
        character.log("Disgraced: stripped of noble status")


def _status_demote_bauhaus(character, change: str) -> None:
    character.demote_status()


#: the status changes an event may ask for, by name
STATUS_CHANGES: dict[str, Callable[[object, str], None]] = {
    "faceless_or_ronin": _status_faceless_or_ronin,
    "demote": lambda character, change: character.shift_status(-1),
    "promote": lambda character, change: character.shift_status(1),
    "promote_career": _status_promote_career,
    "disgrace": _status_disgrace,
    "bauhaus_demote": _status_demote_bauhaus,
}


def _status_change(character, mech: dict) -> None:
    handler = STATUS_CHANGES.get(mech["status_change"])
    if handler is not None:
        handler(character, mech["status_change"])


def _persecuted(character, mech: dict) -> None:
    character.mishima.add_persecution("The event marks you as persecuted")


def _persecution_immune(character, mech: dict) -> None:
    character.mishima.persecution_immunity += mech["persecution_immune"]
    character.log("Gained immunity to the next Persecution check")


def _free_career(character, mech: dict) -> None:
    character.free_careers.append(mech["free_career"])
    character.log(f"Event grants a free career: {mech['free_career']}")


def _extra_mental_wound(character, mech: dict) -> None:
    character.mishima.bonus_mental_wounds += mech["extra_mental_wound"]


def _wounds_row_shift(character, mech: dict) -> None:
    character.mishima.wounds_row_shift += mech["wounds_row_shift"]


def _school_student(character, mech: dict) -> None:
    if not character.mishima.martial_arts_school:
        character.mishima.martial_arts_school = "Martial arts school (unspecified)"


def _find_master_rerolls(character, mech: dict) -> None:
    character.mishima.find_master_rerolls += mech["find_master_rerolls"]


def _find_master_success(character, mech: dict) -> None:
    character.mishima.find_master_success = True
    character.log("Found a master for your martial arts training")


def _ki_negative(character, mech: dict) -> None:
    character.mishima.ki_negative = True


def _dishonoured(character, mech: dict) -> None:
    if not character.careers:
        return
    career = character.careers[-1]
    if career not in character.mishima.dishonoured_careers:
        character.mishima.dishonoured_careers.append(career)
        character.log(f"Dishonoured from {career}: re-entering costs 2 LP "
                      "and 1 Earnings Rating")


def _trait(character, mech: dict) -> None:
    character.add_trait(mech["trait"])


def _promotion(character, mech: dict) -> None:
    character.bauhaus.promotions = max(0, character.bauhaus.promotions
                                       + mech["promotion"])
    character.log(f"Promotions {'+' if mech['promotion'] > 0 else ''}"
                  f"{mech['promotion']} (now {character.bauhaus.promotions})")


def _fired(character, mech: dict) -> None:
    if not character.careers:
        return
    career = character.careers[-1]
    if career not in character.bauhaus.fired_careers:
        character.bauhaus.fired_careers.append(career)
    character.log(f"Fired from {career}: may not continue in it")


def _reserves(character, mech: dict) -> None:
    character.bauhaus.reserves = mech["reserves"]
    character.log(f"Entered the Reserves ({mech['reserves']})")


def _assets(character, mech: dict) -> None:
    for _ in range(mech["assets"]):
        character.add_assets("Event assets")


def _equipment(character, mech: dict) -> None:
    items = mech["equipment"]
    if isinstance(items, str):
        items = [items]
    for item in items:
        character.add_equipment(item)


def _fcc(character, mech: dict) -> None:
    """Federation Commendations for Contribution (Whitestar)."""
    character.whitestar.add_commendations(mech["fcc"])


def _chronicle_points(character, mech: dict) -> None:
    character.chronicle_points += mech["chronicle_points"]
    character.log(f"Chronicle points {mech['chronicle_points']:+d} "
                  f"(now {character.chronicle_points})")


def _whitestar_criminal_record(character, mech: dict) -> None:
    character.whitestar.gain_criminal_record()


def _whitestar_fired(character, mech: dict) -> None:
    character.whitestar.record_firing(
        character.careers[-1] if character.careers else None)


#: basic Corruption Soak (core book p. 151); the Book of Law makes it three
BASE_CORRUPTION_SOAK = 2


def _sect(character, mech: dict) -> None:
    character.brotherhood.sect = mech["sect"]
    character.log(f"Brotherhood Directorate: {mech['sect']}")


def _art_available(character, mech: dict) -> None:
    character.brotherhood.may_buy_mystic = True
    character.log("May now purchase the Mystic talent, counted as a Mysticism "
                  "talent for all purposes")


def _art_aspect(character, mech: dict) -> None:
    character.brotherhood.aspect_locked = True
    character.log("Choose a single Aspect of the Art: talents and powers from "
                  "any other Aspect are out of reach from now on")


def _art_forbidden(character, mech: dict) -> None:
    character.brotherhood.art_forbidden = True
    character.brotherhood.may_buy_mystic = False
    if "Mystic" in character.talents:
        character.talents.remove("Mystic")
    character.log("Art-Resistant: the Mystic talent is lost and no Art power "
                  "may ever be learned")


def _art_power_discount(character, mech: dict) -> None:
    character.brotherhood.art_power_discount = True
    character.log("An Art power costs 50 experience less, to a minimum of 100")


def _corruption_soak_set(character, mech: dict) -> None:
    soak = mech["corruption_soak_set"]
    character.capitol.corruption_soak_delta = soak - BASE_CORRUPTION_SOAK
    character.log(f"Corruption Soak is now {soak}")


# ---------------------------------------------------------------------------
# Heretic events (the Dark Soul book)
#
# The two handlers that move a Heretic's Rank or read his cult import
# `heretic` inside the function: that module applies this one.
# ---------------------------------------------------------------------------

#: Heretic event counters: mech key -> HereticState field
HERETIC_COUNTERS: dict[str, str] = {
    "heretic_gift": "gifts_owed",
    "heretic_endowment": "endowments_owed",
    "heretic_stigmata": "stigmata",
    "heretic_degeneration": "degeneration",
    "heretic_transfiguration": "transfiguration",
    "heretic_discovery_bonus": "discovery_bonus",
    "heretic_discovery_dice": "discovery_dice",
    "heretic_black_hunger": "black_hunger",
    "heretic_debt": "debt",
}


def _heretic_counters(character, mech: dict) -> None:
    state = character.heretic
    for key, name in HERETIC_COUNTERS.items():
        if mech.get(key):
            setattr(state, name, getattr(state, name) + mech[key])
            character.log(f"Heretic: {name.replace('_', ' ')} {mech[key]:+d}")


def _heretic_boon(character, mech: dict) -> None:
    character.heretic.add_boon(mech["heretic_boon"])


def _heretic_free_columns(character, mech: dict) -> None:
    character.heretic.free_career_columns = True
    character.log("Heretic: Primary Career picks from Column A or B are free")


def _heretic_discovery_lower(character, mech: dict) -> None:
    character.heretic.discovery_lower_of_two = True
    character.log("Heretic: roll twice on the Discovery Table, keep the lower")


def _heretic_contact(character, mech: dict) -> None:
    contact = mech["heretic_contact"]
    character.add_trait(f"Corporate contact ({contact})")
    character.log(f"Corporate contact: {contact}")


def _heretic_arrogant(character, mech: dict) -> None:
    character.heretic.arrogant = True
    character.log("Heretic: Arrogant — careers cost one Life point more, "
                  "iconic careers are one step harder")


def _heretic_psychopathy(character, mech: dict) -> None:
    from .heretic import cult_of_character
    cult = cult_of_character(character)
    text = (cult["psychopathy"] if cult
            else "Blessed Psychopathy (the GM picks one)")
    character.heretic.psychopathy = text
    character.log(f"Blessed Psychopathy: {text}")


def _heretic_rank(character, mech: dict) -> None:
    from .heretic import promote
    promote(character, mech["heretic_rank"])


def _heretic_gift_lost(character, mech: dict) -> None:
    name = character.heretic.lose_gift()
    character.log(f"Punishment: the Dark Gift {name or 'owed'} is stripped")


def _imperial_standing(character, mech: dict) -> None:
    """Imperial Social Standing: the clan family's rating, 0 to 6."""
    change = mech["imperial_standing"]
    if "set" in change:
        rank = change["set"]
    else:
        rank = character.status_rank() + change.get("delta", 0)
        minimum = change.get("min", 0)
        core_min = change.get("core_min")
        if core_min is not None and character.imperial.core_family:
            minimum = core_min
        rank = max(rank, minimum)
    character.set_status(f"Social Standing {max(0, min(6, rank))}")


def _imperial_switched_at_birth(character, mech: dict) -> None:
    """Switched at Birth: swap the clan's core and affiliated families."""
    entry = tables.imperial_clan(character.imperial.clan)
    if not entry:
        return
    rows = entry["family_table"]
    core = next((r for r in rows if r["core"]), None)
    affiliated = next((r for r in rows if not r["core"]), None)
    row = affiliated if character.imperial.core_family else core
    if row is None:
        return
    character.imperial.family = row["family"]
    character.imperial.core_family = bool(row["core"])
    character.set_status(f"Social Standing {row['standing']}")
    character.earnings_rating = row["earnings"]
    character.log(f"Switched at Birth: raised as {row['family']} "
                  f"(Social Standing {row['standing']}, Earnings Rating "
                  f"{row['earnings']})")


def _imperial_criminal_record(character, mech: dict) -> None:
    """An Imperial Criminal Record (core book p.49): no Fame to lose."""
    character.imperial.add_criminal_record()
    character.log("Gained a Criminal Record (core book p.49)")


#: every event effect, in the order the events list them
EFFECTS: tuple[Effect, ...] = (
    Effect(_truthy("lp"), _life_points),
    Effect(_present("earnings", "earnings_cap"), _earnings),
    Effect(_present("fame"), _fame),
    Effect(_truthy("criminal_record"), _criminal_record),
    Effect(_truthy("corruption_soak"), _corruption_soak),
    Effect(_truthy("wounds_delta"), _wounds_delta),
    Effect(_truthy("status_change"), _status_change),
    Effect(_truthy("persecuted"), _persecuted),
    Effect(_truthy("persecution_immune"), _persecution_immune),
    Effect(_truthy("free_career"), _free_career),
    Effect(_truthy("extra_mental_wound"), _extra_mental_wound),
    Effect(_truthy("wounds_row_shift"), _wounds_row_shift),
    Effect(_truthy("school_student"), _school_student),
    Effect(_truthy("find_master_rerolls"), _find_master_rerolls),
    Effect(_truthy("find_master_success"), _find_master_success),
    Effect(_truthy("ki_negative"), _ki_negative),
    Effect(_truthy("dishonoured"), _dishonoured),
    Effect(_truthy("trait"), _trait),
    Effect(_truthy("promotion"), _promotion),
    Effect(_truthy("fired"), _fired),
    Effect(_truthy("reserves"), _reserves),
    Effect(_truthy("assets"), _assets),
    Effect(_truthy("equipment"), _equipment),
    Effect(_truthy("fcc"), _fcc),
    Effect(_truthy("chronicle_points"), _chronicle_points),
    Effect(_truthy("whitestar_criminal_record"), _whitestar_criminal_record),
    Effect(_truthy("whitestar_fired"), _whitestar_fired),
    Effect(_truthy("sect"), _sect),
    Effect(_truthy("art"), _art_available),
    Effect(_truthy("art_aspect"), _art_aspect),
    Effect(_truthy("art_forbidden"), _art_forbidden),
    Effect(_truthy("art_power_discount"), _art_power_discount),
    Effect(_truthy("corruption_soak_set"), _corruption_soak_set),
    Effect(_truthy(*HERETIC_COUNTERS), _heretic_counters),
    Effect(_truthy("heretic_boon"), _heretic_boon),
    Effect(_truthy("heretic_free_columns"), _heretic_free_columns),
    Effect(_truthy("heretic_discovery_lower"), _heretic_discovery_lower),
    Effect(_truthy("heretic_contact"), _heretic_contact),
    Effect(_truthy("heretic_arrogant"), _heretic_arrogant),
    Effect(_truthy("heretic_psychopathy"), _heretic_psychopathy),
    Effect(_truthy("heretic_rank"), _heretic_rank),
    Effect(_truthy("heretic_gift_lost"), _heretic_gift_lost),
    Effect(_truthy("imperial_standing"), _imperial_standing),
    Effect(_truthy("imperial_switched_at_birth"), _imperial_switched_at_birth),
    Effect(_truthy("imperial_criminal_record"), _imperial_criminal_record),
)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def apply_event_mech(character, mech: dict) -> None:
    """Apply an event's machine-readable effects."""
    if not mech:
        return
    for effect in EFFECTS:
        if effect.active(mech):
            effect.handler(character, mech)


def resolve_mech_random(mech: dict, resolved: dict) -> dict:
    """Pre-resolve random mech parts at roll time; the resolved values are
    stored in the decision result so replay stays deterministic."""
    mech = dict(mech)
    if "assets_random" in mech:
        options = mech.pop("assets_random")
        mech["assets"] = options[(d20() - 1) % len(options)]
    if "assets_dice" in mech:
        count = mech.pop("assets_dice")
        mech["assets"] = mech.get("assets", 0) + sum(d6() for _ in range(count))
    if mech.get("age_flat"):
        resolved["age_years"] = resolved.get("age_years", 0) + mech["age_flat"]
    if mech.get("age_extra_dice"):
        resolved["age_years"] = resolved.get("age_years", 0) + sum(
            d6() for _ in range(mech["age_extra_dice"]))
    if "age_years_reduce" in mech:
        # "1d6-2 years (minimum of one) instead of the normal amount"
        reduce_by = mech.pop("age_years_reduce")
        resolved["age_years"] = max(1, d6() - reduce_by)
    if "sect_random" in mech:
        # a 1d6 Directorate table, resolved now so replay is exact
        options = mech.pop("sect_random")
        mech["sect"] = options[(d6() - 1) % len(options)]
    return mech


def apply_persecution(character, result: dict, roll_key: str) -> None:
    """Mishima persecution rule: on an event-table roll, d20 <= 5 means the
    character gains a samurai enemy and must hide (one-shot immunity from
    event 36). The d20 is rolled at roll time and stored in the result so
    replay stays deterministic."""
    if character.faction != "Mishima":
        return
    roll = result.get(roll_key)
    if roll is None:
        return
    if character.mishima.check_persecution(roll):
        event_roll = result.get("adolescent_roll") or result.get("event_roll")
        character.mishima.add_persecution(
            f"Event roll {event_roll}: hunted by a samurai enemy "
            "(d20 <= 5); hide your true nature")
