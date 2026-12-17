"""Faction-variant factories (the bifurcation point of the lifepath).

Each step a faction source book may replace has one dict here, keyed by the
faction name in `tables/factions_heritage.json`. Adding a variant is one import
and one dict entry; the step's own builder in `registry` is untouched.
"""
from decisions.d3_social_status import D3SocialStatus
from decisions.d3_mishima_social_status import D3MishimaSocialStatus
from decisions.d3_capitol_social_status import D3CapitolSocialStatus
from decisions.d3_bauhaus_social_status import D3BauhausSocialStatus
from decisions.d3_cybertronic_social_status import D3CybertronicSocialStatus
from decisions.d3_imperial_clan import D3ImperialClan
from decisions.d3_whitestar_social_status import D3WhitestarSocialStatus
from decisions.d4_environment import D4Environment
from decisions.d4_imperial_environment import D4ImperialEnvironment
from decisions.d4_whitestar_environment import D4WhitestarEnvironment
from decisions.d5_education import D5Education
from decisions.d5_mishima_education import D5MishimaEducation
from decisions.d5_capitol_education import D5CapitolEducation
from decisions.d5_bauhaus_education import D5BauhausEducation
from decisions.d5_cybertronic_education import D5CybertronicEducation
from decisions.d5_imperial_education import D5ImperialEducation
from decisions.d5_whitestar_education import D5WhitestarEducation
from decisions.d6_career import D6Career
from decisions.d6_cybertronic_career import D6CybertronicCareer
from decisions.d6_imperial_career import D6ImperialCareer
from decisions.career_whitestar import D6WhitestarCareer


#: faction -> Decision class that replaces Decision 3 (social status)
D3_VARIANTS: dict[str, type] = {
    "Mishima": D3MishimaSocialStatus,
    "Capitol": D3CapitolSocialStatus,
    "Bauhaus": D3BauhausSocialStatus,
    "Cybertronic": D3CybertronicSocialStatus,
    "Imperial": D3ImperialClan,
    "Whitestar": D3WhitestarSocialStatus,
}

#: faction -> Decision class that replaces Decision 4 (environment)
D4_VARIANTS: dict[str, type] = {
    "Imperial": D4ImperialEnvironment,
    "Whitestar": D4WhitestarEnvironment,
}

#: faction -> Decision class that replaces Decision 5 (education)
D5_VARIANTS: dict[str, type] = {
    "Mishima": D5MishimaEducation,
    "Capitol": D5CapitolEducation,
    "Bauhaus": D5BauhausEducation,
    "Cybertronic": D5CybertronicEducation,
    "Imperial": D5ImperialEducation,
    "Whitestar": D5WhitestarEducation,
}

#: faction -> Decision class that replaces a primary-career phase
CAREER_VARIANTS: dict[str, type] = {
    "Cybertronic": D6CybertronicCareer,
    "Imperial": D6ImperialCareer,
    "Whitestar": D6WhitestarCareer,
}


def d3_for_faction(faction: str | None):
    return D3_VARIANTS.get(faction or "", D3SocialStatus)()


def d4_for_faction(faction: str | None):
    return D4_VARIANTS.get(faction or "", D4Environment)()


def d5_for_faction(faction: str | None):
    return D5_VARIANTS.get(faction or "", D5Education)()


def career_for_faction(faction: str | None, phase: int):
    variant = CAREER_VARIANTS.get(faction or "")
    return (variant or D6Career)(phase)
