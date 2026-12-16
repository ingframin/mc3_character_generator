"""Faction-variant factories (the bifurcation point of the lifepath)."""
from .d3_social_status import D3SocialStatus
from .d3_mishima_social_status import D3MishimaSocialStatus
from .d3_capitol_social_status import D3CapitolSocialStatus
from .d3_bauhaus_social_status import D3BauhausSocialStatus
from .d5_education import D5Education
from .d5_mishima_education import D5MishimaEducation
from .d5_capitol_education import D5CapitolEducation
from .d5_bauhaus_education import D5BauhausEducation




# =====================================================================
# Faction-variant factories (the bifurcation point of the lifepath)
# =====================================================================

def d3_for_faction(faction: str | None):
    if faction == "Mishima":
        return D3MishimaSocialStatus()
    if faction == "Capitol":
        return D3CapitolSocialStatus()
    if faction == "Bauhaus":
        return D3BauhausSocialStatus()
    return D3SocialStatus()



def d5_for_faction(faction: str | None):
    if faction == "Mishima":
        return D5MishimaEducation()
    if faction == "Capitol":
        return D5CapitolEducation()
    if faction == "Bauhaus":
        return D5BauhausEducation()
    return D5Education()
