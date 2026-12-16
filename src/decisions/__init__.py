"""Lifepath decisions D1-D8, one file per class.

Each decision is one step: it can be rolled, picked (for Life points), or
otherwise resolved, and is then applied to the shared Character. Decisions
never keep character state of their own; they only hold the pending result of
the current roll/pick while the player confirms, re-rolls sub-events, or makes
choices.

Life point accounting: the controller accumulates `pending_lp` on the
decision as the player pays for picks/hired rolls/re-rolls, and passes the
total in input['lp_spent']; apply() charges it exactly once. Because
apply(character, input) is a pure function of the recorded input, the
Lifepath controller can replay history deterministically (undo/serialize).
"""
from .base import Decision, DecisionError
from .common import (
    ALL_STATUS_RANK,
    COLUMNS,
    _apply_event_mech,
    _apply_persecution,
    _as_text,
    _career_row,
    _career_rows,
    _free_career_names,
    _prereq_met,
    _resolve_mech_random,
    _roll_column,
    _roll_column_restricted,
    _talent_awards
)
from .d1_attributes import D1Attributes
from .d2_faction_heritage import D2FactionHeritage
from .d3_social_status import D3SocialStatus
from .d3_mishima_social_status import D3MishimaSocialStatus
from .d3_capitol_social_status import D3CapitolSocialStatus
from .d3_bauhaus_social_status import D3BauhausSocialStatus
from .d4_environment import D4Environment
from .d5_education import D5Education
from .d5_mishima_education import D5MishimaEducation
from .d5_capitol_education import D5CapitolEducation
from .d5_bauhaus_education import D5BauhausEducation
from .career_hub import CareerHub
from .d6_career import D6Career
from .d7_iconic_career import D7IconicCareer
from .d7_iconic_fail import D7IconicFail
from .d8_final_customisation import D8FinalCustomisation
from .factories import d3_for_faction, d5_for_faction
