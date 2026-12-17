"""Social status ladders.

Each faction source book replaces the core social status table with its own,
and ranks are only ever compared inside one faction's ladder (a Mishiman
"Samurai Lord" and a Capitol "Capitalist Class" both rank 3+ but mean
different things).
"""

STATUS_RANK: dict[str, int] = {
    "Unemployed Underclass": 0,
    "Employed Underclass": 1,
    "Working Lower": 2,
    "Working Middle": 3,
    "Upper": 4,
    "Elite": 5,
}

# Mishima replaces the core status table with a caste-based one (2d6, its own
# statuses). Ranks are compared only within the samurai ladder for prereqs.
MISHIMA_STATUS_RANK: dict[str, int] = {
    "Commoner: Faceless": 0,
    "Commoner: Worker": 1,
    "Commoner: Guildsman": 2,
    "Samurai: Ronin/Life": 0,
    "Samurai (Low Shareholder)": 1,
    "Samurai (High Shareholder)": 2,
    "Samurai Lord": 3,
}

MISHIMA_LADDERS: dict[str, list[str]] = {
    "commoner": ["Commoner: Faceless", "Commoner: Worker", "Commoner: Guildsman"],
    "samurai": ["Samurai: Ronin/Life", "Samurai (Low Shareholder)",
                "Samurai (High Shareholder)", "Samurai Lord"],
}

# Capitol replaces the core status table with its own 2d6 statuses.
CAPITOL_STATUS_RANK: dict[str, int] = {
    "Underclass": 0,
    "Working Poor": 1,
    "Working Class": 2,
    "Lower Middle Class": 3,
    "Upper Middle Class": 4,
    "Capitalist Class": 5,
}

# Bauhaus replaces the core status table with its own 2d6 statuses.
BAUHAUS_STATUS_RANK: dict[str, int] = {
    "Thrall": 0,
    "Commoner": 1,
    "Retainer": 2,
    "Nobility": 3,
    "Noble: Great House": 4,
    "Noble: Electoral House": 5,
}

BAUHAUS_LADDER: list[str] = list(BAUHAUS_STATUS_RANK)

NOBLE_STATUSES = ("Nobility", "Noble: Great House", "Noble: Electoral House")

# Cybertronic replaces the core status table with its Pillar Table: the status
# is the Pillar and the employee type, not a band of wealth. TIFFs (the elite
# top employees) rank above VACs (the rank and file) in every Pillar.
CYBERTRONIC_STATUS_RANK: dict[str, int] = {
    "VAC, AEM": 0,
    "VAC, RDM": 0,
    "VAC, SWI": 0,
    "TIFF, AEM": 1,
    "TIFF, RDM": 1,
    "TIFF, SWI": 1,
}

# Whitestar replaces the core status table with its own 2d6 statuses. Social
# standing reflects community contribution: the ladder runs from those who
# gather and renew up to those who govern and counsel.
WHITESTAR_STATUS_RANK: dict[str, int] = {
    "Those Who Gather": 0,
    "Those Who Renew": 1,
    "Those Who Preserve": 2,
    "Those Who Organise": 3,
    "Those Who Govern": 4,
    "Those Who Counsel": 5,
}

# Imperial rates social standing from one to six, and the rating itself is the
# status (a clan's family decides it, not a 2d6 roll).
IMPERIAL_STATUS_RANK: dict[str, int] = {
    f"Social Standing {rank}": rank for rank in range(0, 7)
}

IMPERIAL_LADDER: list[str] = list(IMPERIAL_STATUS_RANK)

_FACTION_RANKS: dict[str, dict[str, int]] = {
    "Mishima": MISHIMA_STATUS_RANK,
    "Capitol": CAPITOL_STATUS_RANK,
    "Bauhaus": BAUHAUS_STATUS_RANK,
    "Cybertronic": CYBERTRONIC_STATUS_RANK,
    "Imperial": IMPERIAL_STATUS_RANK,
    "Whitestar": WHITESTAR_STATUS_RANK,
}

#: every status name of every faction, for "Status" prerequisites
ALL_STATUS_RANK: dict[str, int] = {
    **STATUS_RANK, **MISHIMA_STATUS_RANK,
    **CAPITOL_STATUS_RANK, **BAUHAUS_STATUS_RANK,
    **CYBERTRONIC_STATUS_RANK,
    **IMPERIAL_STATUS_RANK,
    **WHITESTAR_STATUS_RANK,
}


def rank_of(faction: str | None, status: str | None) -> int:
    """Rank of a status inside its faction's ladder (-1 if unknown)."""
    table = _FACTION_RANKS.get(faction or "", STATUS_RANK)
    if status in table:
        return table[status]
    return STATUS_RANK.get(status, -1)


def is_noble(status: str | None) -> bool:
    """Bauhaus nobility: Nobility or a Noble House status."""
    return status in NOBLE_STATUSES


def caste_of(status: str | None) -> str | None:
    """Mishima caste, derived from the social status name."""
    text = status or ""
    if text.startswith("Samurai"):
        return "samurai"
    if text.startswith("Commoner"):
        return "commoner"
    return None


def mishima_ladder_for(status: str | None) -> list[str]:
    return MISHIMA_LADDERS.get(caste_of(status) or "", [])


def shifted(status: str | None, ladder: list[str], steps: int) -> str | None:
    """Move a status up/down its ladder, clamped at both ends."""
    if status not in ladder:
        return None
    index = max(0, min(len(ladder) - 1, ladder.index(status) + steps))
    return ladder[index]


def demoted(status: str | None) -> str | None:
    """One category down the Bauhaus ladder, minimum Thrall."""
    if status not in BAUHAUS_LADDER:
        return None
    return BAUHAUS_LADDER[max(0, BAUHAUS_LADDER.index(status) - 1)]
