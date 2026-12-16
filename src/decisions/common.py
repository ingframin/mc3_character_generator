"""Shared helpers: dice rolls, career-table lookups, event mechanics."""
import re
import tables
from dice import d6, d20
from data_model import (
    STATUS_RANK,
    MISHIMA_STATUS_RANK,
    CAPITOL_STATUS_RANK,
    BAUHAUS_STATUS_RANK
)
from .base import Decision, DecisionError


COLUMNS = "ABCD"

# all faction-specific status names, for "Status" prerequisites
ALL_STATUS_RANK = {**STATUS_RANK, **MISHIMA_STATUS_RANK,
                   **CAPITOL_STATUS_RANK, **BAUHAUS_STATUS_RANK}




def _as_text(value) -> str:
    if isinstance(value, list):
        return " ".join(str(v) for v in value)
    return str(value)



def _career_rows(column: str, faction: str | None = None) -> list[dict]:
    """Career table column; Capitol replaces Column A (adds the Athlete career)."""
    if faction == "Capitol" and column == "A":
        return tables.career_table_capitol()
    return tables.primary_careers(column)



def _roll_in_table(table: list[dict], roll) -> dict:
    """Find a table row for the given roll; a row's 'roll' may be a single
    value or a list of values."""
    return next(r for r in table
                if roll in (r["roll"] if isinstance(r["roll"], list)
                            else [r["roll"]]))



def _match_career_key(variants: dict, career: str) -> str | None:
    """Case-insensitive match of a career name against variant keys,
    allowing prefix matches."""
    return next((k for k in variants
                 if career.lower() == k.lower()
                 or career.lower().startswith(k.lower())), None)



def _career_row(career_name: str, faction: str | None = None) -> tuple[str, dict]:
    """Find a career's table row by (fuzzy) name across all columns."""
    for col in COLUMNS:
        for row in _career_rows(col, faction):
            if career_name in row["career"] or row["career"] == career_name:
                return col, row
    raise DecisionError(f"Unknown career: {career_name}")



def _row_skills(row: dict, key: str) -> list[str]:
    """Career table skill lists, without free-text placeholders like
    'Any other' / 'Any skill' (the player picks those separately)."""
    raw = row.get(key) or []
    if isinstance(raw, str):
        raw = [raw]
    return [s for s in raw if s in tables.skill_names()]



def _free_career_names(entry) -> list[str]:
    """Expand an education's free-career grant into concrete career names."""
    names = entry if isinstance(entry, list) else [entry]
    out = []
    for n in names:
        n = str(n).strip()
        if n.lower().startswith("any from primary career table"):
            for col in ("A", "B"):
                for row in tables.primary_careers(col):
                    if row["career"] not in ("Pick result from Column A",
                                             "Roll on Column B") \
                            and row["career"] not in out:
                        out.append(row["career"])
        elif n not in out:
            out.append(n)
    return out



def _roll_column(column: str, faction: str | None = None) -> dict:
    """Roll 1d6 on a career column, resolving column A's meta rows."""
    roll = d6()
    if column == "A":
        if roll == 5 and faction != "Capitol":  # "Pick result from Column A"
            return _roll_column_restricted("A", (1, 2, 3, 4), faction)
        if roll == 6:  # "Roll on Column B"
            return _roll_column("B", faction)
    row = next(r for r in _career_rows(column, faction) if r["roll"] == roll)
    return {"column": column, "roll": roll, "career": row["career"], "data": row}



def _roll_column_restricted(column: str, allowed: tuple, faction: str | None = None) -> dict:
    roll = allowed[d6() % len(allowed)]
    row = next(r for r in _career_rows(column, faction) if r["roll"] == roll)
    return {"column": column, "roll": roll, "career": row["career"], "data": row}



def _resolve_mech_random(mech: dict, resolved: dict) -> dict:
    """Pre-resolve random mech parts at roll time; the resolved values are
    stored in the decision result so replay stays deterministic."""
    mech = dict(mech)
    if "assets_random" in mech:
        options = mech.pop("assets_random")
        mech["assets"] = options[(d20() - 1) % len(options)]
    if "assets_dice" in mech:
        n = mech.pop("assets_dice")
        mech["assets"] = mech.get("assets", 0) + sum(d6() for _ in range(n))
    if mech.get("age_flat"):
        resolved["age_years"] = resolved.get("age_years", 0) + mech["age_flat"]
    if mech.get("age_extra_dice"):
        resolved["age_years"] = resolved.get("age_years", 0) + sum(
            d6() for _ in range(mech["age_extra_dice"]))
    return mech



def _apply_persecution(character, result: dict, roll_key: str):
    """Mishima persecution rule: on an event-table roll, d20 <= 5 means the
    character gains a samurai enemy and must hide (one-shot immunity from
    event 36). The d20 is rolled at roll time and stored in the result so
    replay stays deterministic."""
    roll = result.get(roll_key)
    if roll is None:
        return
    if character.persecution_check(roll):
        event_roll = result.get("adolescent_roll") or result.get("event_roll")
        character.add_persecution(
            f"Event roll {event_roll}: hunted by a samurai enemy "
            "(d20 <= 5); hide your true nature")



def _apply_event_mech(character, mech: dict, result: dict):
    """Machine-readable effects ('mech' keys) of faction event tables.
    Random parts (assets_random/assets_dice, age dice) are pre-resolved at
    roll time and arrive already resolved in `mech`/`result`."""
    if not mech:
        return
    if mech.get("lp"):
        character.life_points += mech["lp"]
        character.log(f"Event grants {mech['lp']} Life point(s)")
    if "earnings" in mech:
        character.adjust_earnings(mech["earnings"], mech.get("earnings_cap"))
        character.log(f"Event changes Earnings Rating by {mech['earnings']:+d}")
    elif mech.get("earnings_cap") is not None:
        character.cap_earnings(mech["earnings_cap"])
    if "fame" in mech:
        character.add_fame(mech["fame"])
    if mech.get("criminal_record"):
        character.gain_criminal_record()
    if mech.get("corruption_soak"):
        character.corruption_soak_delta += mech["corruption_soak"]
        character.log(f"Corruption Soak {mech['corruption_soak']:+d}")
    if mech.get("wounds_delta"):
        for row, delta in mech["wounds_delta"].items():
            character.wounds_delta[row] = character.wounds_delta.get(row, 0) + delta
        character.log(f"Wound boxes changed: {mech['wounds_delta']}")
    if mech.get("status_change"):
        sc = mech["status_change"]
        if sc == "faceless_or_ronin":
            character.set_status("Commoner: Faceless" if character.caste == "commoner"
                                 else "Samurai: Ronin/Life")
        elif sc == "demote":
            character.shift_status(-1)
        elif sc == "promote":
            character.shift_status(1)
        elif sc == "promote_career":
            if character.caste == "commoner":
                character.set_status("Samurai: Ronin/Life")
            else:
                character.shift_status(1)
        elif sc == "disgrace":
            if character.is_noble():
                character.set_status("Commoner")
                character.log("Disgraced: stripped of noble status")
        elif sc == "bauhaus_demote":
            character.demote_status()
    if mech.get("persecuted"):
        character.add_persecution("The event marks you as persecuted")
    if mech.get("persecution_immune"):
        character.persecution_immunity += mech["persecution_immune"]
        character.log("Gained immunity to the next Persecution check")
    if mech.get("free_career"):
        character.free_careers.append(mech["free_career"])
        character.log(f"Event grants a free career: {mech['free_career']}")
    if mech.get("extra_mental_wound"):
        character.bonus_mental_wounds += mech["extra_mental_wound"]
    if mech.get("wounds_row_shift"):
        character.wounds_row_shift += mech["wounds_row_shift"]
    if mech.get("school_student") and not character.martial_arts_school:
        character.martial_arts_school = "Martial arts school (unspecified)"
    if mech.get("find_master_rerolls"):
        character.find_master_rerolls += mech["find_master_rerolls"]
    if mech.get("find_master_success"):
        character.find_master_success = True
        character.log("Found a master for your martial arts training")
    if mech.get("ki_negative"):
        character.ki_negative = True
    if mech.get("dishonoured") and character.careers:
        career = character.careers[-1]
        if career not in character.dishonoured_careers:
            character.dishonoured_careers.append(career)
            character.log(f"Dishonoured from {career}: re-entering costs 2 LP "
                          "and 1 Earnings Rating")
    if mech.get("trait"):
        character.add_trait(mech["trait"])
    if mech.get("promotion"):
        character.promotions = max(0, character.promotions + mech["promotion"])
        character.log(f"Promotions {'+' if mech['promotion'] > 0 else ''}"
                      f"{mech['promotion']} (now {character.promotions})")
    if mech.get("fired") and character.careers:
        career = character.careers[-1]
        if career not in character.fired_careers:
            character.fired_careers.append(career)
        character.log(f"Fired from {career}: may not continue in it")
    if mech.get("reserves"):
        character.reserves = mech["reserves"]
        character.log(f"Entered the Reserves ({mech['reserves']})")
    if mech.get("assets"):
        for _ in range(mech["assets"]):
            character.add_assets("Event assets")
    equipment = mech.get("equipment")
    if equipment:
        if isinstance(equipment, str):
            equipment = [equipment]
        for item in equipment:
            character.add_equipment(item)



# =====================================================================
# Decision 7: Iconic career
# =====================================================================

def _prereq_met(character, prereq: str) -> bool:
    p = prereq.strip()
    if p.startswith("GM's Permission"):
        return True
    if p in ("Brotherhood only", "Brotherhood"):
        return character.faction == "Brotherhood"
    if p in ("Mishima", "Capitol", "Bauhaus", "Imperial", "Cybertronic", "Whitestar"):
        return character.faction == p
    if p == "Mystic talent":
        return "Mystic" in character.talents
    # Mishima faction prerequisites (caste / Mishima status ladder)
    if p in ("Any Samurai", "Samurai"):
        return character.caste == "samurai"
    if p in ("Any Commoner", "Commoner"):
        return character.caste == "commoner"
    m = re.match(r"Samurai \((Low|High) Shareholder\)", p)
    if m:
        status = f"Samurai ({m.group(1)} Shareholder)"
        return character.caste == "samurai" and \
            character.status_rank() >= MISHIMA_STATUS_RANK[status]
    if p == "Student of a martial arts school":
        return bool(character.martial_arts_school)
    if p == "Not a student of a martial arts school":
        return not character.martial_arts_school
    if p == "Military or Police Primary Career":
        return any(c.startswith("Military") or c.startswith("Police")
                   for c in character.careers)
    if p == "Military Primary Career":
        return any(c.startswith("Military") for c in character.careers)
    if p == "10+ years in Military careers":
        return character.military_years >= 10
    if p == "Criminal Record":
        return character.criminal_record
    if p == "From Mercury":
        # Mercury is a Heritage Hotspot location in the Capitol book
        return character.environment == "Heritage Hotspot"
    m = re.match(r"Fame (\d+)\+", p)
    if m:
        return character.fame >= int(m.group(1))
    if p == "Military career":
        return any(c.startswith("Military") for c in character.careers)
    if p == "Rural career":
        return any(c.startswith("Farmer") or c.startswith("Rural")
                   for c in character.careers)
    if p == "Pilgrim career":
        return "Pilgrim" in character.careers
    if p.startswith("Any of "):
        return any(_prereq_met(character, x.strip())
                   for x in p[len("Any of "):].split(","))
    if "Status" in p:
        needed = [r for s, r in ALL_STATUS_RANK.items() if s in p]
        return bool(needed) and character.status_rank() >= min(needed)
    if "military education" in p.lower():
        return (character.education in ("Military Academy", "Teenage Draft")
                or any(c.startswith("Military") for c in character.careers))
    found = [s for s in tables.skill_names() if s in p]
    if found:
        m = re.search(r"Expertise\s*([0-9]+)", p)
        rank = int(m.group(1)) if m else 1
        return any(character.skill(s).expertise >= rank for s in found)
    return True



def _talent_awards(talents_text: str) -> int:
    """How many talents an iconic career awards, parsed from its text."""
    text = _as_text(talents_text)
    if "Instead of talents" in text:
        return 0
    total = 0
    for m in re.finditer(r"([0-9]+|one|two|three)\s+(?:\w+\s+)?talents?\b",
                         text, re.IGNORECASE):
        word = m.group(1).lower()
        total += int(word) if word.isdigit() else \
            {"one": 1, "two": 2, "three": 3}[word]
    for m in re.finditer(r"\b(one|two|three)\s+from\b", text, re.IGNORECASE):
        total += {"one": 1, "two": 2, "three": 3}[m.group(1).lower()]
    if total == 0 and "talent" in text.lower():
        return 1
    return total
