"""Career table lookups: rows by column and by name, and the column rolls.

The career tables replace or extend each other per faction (Capitol adds an
Athlete career to column A), so every lookup takes the character's faction.
"""
import tables
from dice import d6
from errors import DecisionError

COLUMNS = "ABCD"

#: the meta rows of column A, which point at other columns instead of a career
_META_ROWS = ("Pick result from Column A", "Roll on Column B")


def career_rows(column: str, faction: str | None = None) -> list[dict]:
    """A career table column; Capitol replaces Column A."""
    if faction == "Capitol" and column == "A":
        return tables.career_table_capitol()
    return tables.primary_careers(column)


def career_row(career_name: str, faction: str | None = None) -> tuple[str, dict]:
    """Find a career's table row by (fuzzy) name across all columns."""
    for column in COLUMNS:
        for row in career_rows(column, faction):
            if career_name in row["career"] or row["career"] == career_name:
                return column, row
    raise DecisionError(f"Unknown career: {career_name}")


def row_skills(row: dict, key: str) -> list[str]:
    """Career table skill lists, without free-text placeholders like
    'Any other' / 'Any skill' (the player picks those separately)."""
    raw = row.get(key) or []
    if isinstance(raw, str):
        raw = [raw]
    return [s for s in raw if s in tables.skill_names()]


def free_career_names(entry) -> list[str]:
    """Expand an education's free-career grant into concrete career names."""
    names = entry if isinstance(entry, list) else [entry]
    out = []
    for name in names:
        name = str(name).strip()
        if name.lower().startswith("any from primary career table"):
            for column in ("A", "B"):
                for row in tables.primary_careers(column):
                    if row["career"] not in _META_ROWS and row["career"] not in out:
                        out.append(row["career"])
        elif name not in out:
            out.append(name)
    return out


def row_for_roll(rows: list[dict], roll: int, what: str) -> dict:
    """The row a roll lands on; a row's 'roll' may be a list of values."""
    for row in rows:
        values = row["roll"] if isinstance(row["roll"], list) else [row["roll"]]
        if roll in values:
            return row
    raise DecisionError(f"No {what} for roll {roll}")


def roll_in_table(table: list[dict], roll: int) -> dict:
    """The table row for a roll; a row's 'roll' may be a list of values."""
    return row_for_roll(table, roll, "table row")


def match_career_key(variants: dict, career: str) -> str | None:
    """Case-insensitive match of a career name against variant keys,
    allowing prefix matches."""
    lowered = career.lower()
    return next((key for key in variants
                 if lowered == key.lower() or lowered.startswith(key.lower())), None)


def roll_column(column: str, faction: str | None = None) -> dict:
    """Roll 1d6 on a career column, resolving column A's meta rows."""
    roll = d6()
    if column == "A":
        if roll == 5 and faction != "Capitol":  # "Pick result from Column A"
            return roll_column_restricted("A", (1, 2, 3, 4), faction)
        if roll == 6:  # "Roll on Column B"
            return roll_column("B", faction)
    row = row_for_roll(career_rows(column, faction), roll, f"career on Column {column}")
    return {"column": column, "roll": roll, "career": row["career"], "data": row}


def roll_column_restricted(column: str, allowed: tuple, faction: str | None = None) -> dict:
    roll = allowed[d6() % len(allowed)]
    row = row_for_roll(career_rows(column, faction), roll, f"career on Column {column}")
    return {"column": column, "roll": roll, "career": row["career"], "data": row}
