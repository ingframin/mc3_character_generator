"""Battery: build a complete character for every possible career.

For every career the engine can offer — each primary-career option of every
faction context (birth factions, Cybertronic pillars, Imperial clans,
Brotherhood and Heretic affiliations, free education careers), every
sub-career / Cartel / unemployment variant, and every iconic career — this
battery plays the whole lifepath (D1 -> D8) with that career forced, then
asserts the character is coherent and that the recorded history replays to
the identical character.

Design notes:

- Dice are faked, never random: every roll goes through ``dice.randint``,
  which the battery patches with a deterministic cycling faker (fresh per
  build, so every build in a context sees the same prefix). The iconic entry
  test is rolled with all-minimum dice plus the maximum Life-point difficulty
  reduction, which passes for every difficulty in the tables (max 4).
- Choices are answered by ``auto_choices`` (first option, distinct pairs
  kept distinct, point spends at their minimum).
- Iconic careers have prerequisites a random lifepath cannot reliably meet
  (Fame, clan, caste, talents...). The battery drives a real prefix, then
  applies a *fixture* to the character at the career hub that satisfies the
  career's prerequisites (mirroring decisions/prerequisites.py rule order).
  The fixture is verified with the engine's own ``prereq_met`` and by
  checking the career is actually offered in the D7 option list — the pick
  never bypasses the prerequisite filter. Replay for these builds re-applies
  the same fixture at the same history index (``replay_with_fixture``).
- Boundaries: state *filters* rather than careers (a Capitol Criminal Record
  restricting the option list, Mishima Dishonoured pricing) are not swept;
  every career itself is.

Run from the repository root with the project virtualenv:

    .venv\\Scripts\\python -m unittest discover -s tests -v
"""

import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import dice
import status as status_rules
import tables
import talents
from data_model import Character
from decisions import brotherhood, heretic
from decisions.brotherhood import JOIN_APPRENTICE, JOIN_CAREER
from decisions.career_tables import is_meta_row, row_skills
from decisions.prerequisites import (FACTIONS, _CAREER_NAME, _CLAN,
                                     _CYBERTRONIC_COLUMN, _EDUCATION_FIELD,
                                     _EXPERTISE, _FAME, _HERETIC_OF,
                                     _SAMURAI_TIER,
                                     prereq_met)
from decisions.registry import build
from errors import DecisionError
from lifepath import Lifepath

#: Life points a battery character starts with, so no pick is ever unaffordable
LP_POOL = 30


# ---------------------------------------------------------------------------
# faked dice
# ---------------------------------------------------------------------------

class FakeDice:
    """Deterministic dice: the n-th call returns a + (n mod (b - a + 1)).

    Cycles through each die's whole range, so table rolls, events and
    sub-career rolls all see varied but reproducible values. A fresh faker
    per build makes every build of a context see the same dice sequence.
    """

    def __init__(self, start=0):
        self.n = start

    def __call__(self, a, b):
        value = a + (self.n % (b - a + 1))
        self.n += 1
        return value


def faked(faker):
    """Patch the single dice entry point every decision module rolls through."""
    return mock.patch.object(dice, "randint", faker)


def all_minimum_dice():
    """Every die shows its lowest face (used for iconic entry tests)."""
    return mock.patch.object(dice, "randint", lambda a, b: a)


# ---------------------------------------------------------------------------
# answering choice specs
# ---------------------------------------------------------------------------

def auto_choices(decision, character, overrides=None):
    """Answer every choice spec: first option, minimum spends, distinct pairs
    kept distinct (Decision 8's attribute and skill pairs).

    One spec per round, re-reading the specs with the answers made so far:
    the iconic career's sequential talent dropdowns offer what the earlier
    picks and the chosen electives unlock, so each answer must see the
    previous ones."""
    choices = {}
    settled = set()
    for _ in range(64):
        specs = decision.choices_with_answers(character, choices)
        spec = next((s for s in specs if s["name"] not in settled), None)
        if spec is None:
            break
        settled.add(spec["name"])
        pairs = {}
        for s in specs:
            other = s.get("distinct_from")
            if other:
                pairs.setdefault(s["name"], set()).add(other)
                pairs.setdefault(other, set()).add(s["name"])
        name, kind = spec["name"], spec["kind"]
        if kind == "select":
            options = list(spec.get("options") or [])
            if not options:
                continue
            taken = {choices[p] for p in pairs.get(name, ()) if p in choices}
            value = next((o for o in options if o not in taken), options[0])
        elif kind == "multi":
            count = spec.get("count")
            options = list(spec.get("options") or [])
            value = [] if count is None else options[:count]
        elif kind == "number":
            value = spec.get("min", 0)
        elif kind == "text":
            value = ""
        else:
            continue
        if value not in (None, "", []):
            choices[name] = value
    if overrides:
        choices.update(overrides)
    return choices


# ---------------------------------------------------------------------------
# the lifepath driver
# ---------------------------------------------------------------------------

class Context:
    """One character context: who the character is before the career phase.

    faction/d3/d4/d5 are option ids claimed at those steps (None = roll with
    the faked dice); d5_extra lists extra action ids run at Decision 5
    (Brotherhood apprenticeship, Heretic cult join); hub is the first career
    hub target (default "career", or the Brotherhood join option).
    """

    def __init__(self, label, faction, d3=None, d4=None, d5=None,
                 d5_extra=(), hub="career"):
        self.label = label
        self.faction = faction
        self.d3 = d3
        self.d4 = d4
        self.d5 = d5
        self.d5_extra = tuple(d5_extra)
        self.hub = hub

    def __repr__(self):
        return f"Context({self.label})"


def resolve_step(lp, pick=None, extra=(), overrides=None):
    """Resolve the current step: claim `pick`, else roll, else first pick."""
    dec, ch = lp.current, lp.character
    if pick is not None:
        lp.claim_option(pick)
    else:
        if dec.can_roll():
            try:
                lp.roll_current()
            except DecisionError:
                pass
        if dec.result is None:
            picks = [o for o in dec.options(ch) if o["action"] == "pick"]
            if not picks:
                raise AssertionError(f"cannot resolve step {dec.key}")
            lp.claim_option(picks[0]["id"])
    for extra_id in extra:
        lp.run_extra_action(extra_id)
    lp.apply_current(auto_choices(dec, ch, overrides))


def drive_to_hub(lp, ctx):
    """Play D1-D5 of a context; leaves the lifepath on the career hub."""
    ch = lp.character
    assert lp.current.key == "d1"
    lp.apply_current({}, {n: 5 for n in ch.attributes})
    assert lp.current.key == "d2"
    resolve_step(lp, pick=ctx.faction)
    for key, pick, extra in (("d3", ctx.d3, ()), ("d4", ctx.d4, ()),
                             ("d5", ctx.d5, ctx.d5_extra)):
        assert lp.current.key == key, f"expected {key}, at {lp.current.key}"
        resolve_step(lp, pick=pick, extra=extra)
    assert lp.current.key == "hub", f"expected hub, at {lp.current.key}"
    return lp


def play_hub(lp, target):
    assert lp.current.key == "hub", f"expected hub, at {lp.current.key}"
    lp.claim_option(target)
    lp.apply_current({})


def total_ranks(character):
    return sum(s.expertise + s.focus for s in character.skills.values())


def play_career(lp, option_id=None, overrides=None):
    """Play one career phase; returns info about the resolved result."""
    dec, ch = lp.current, lp.character
    assert dec.key == "career", f"expected career, at {dec.key}"
    before_careers = len(ch.careers)
    before_ranks = total_ranks(ch)
    if option_id is not None:
        lp.claim_option(option_id)
    else:
        if dec.can_roll():
            try:
                lp.roll_current()
            except DecisionError:
                pass
        if dec.result is None:
            picks = [o for o in dec.options(ch) if o["action"] == "pick"]
            lp.claim_option(picks[0]["id"])
    info = {"career": dec.result.get("career"),
            "variant": dec.result.get("variant"),
            "sub_name": dec.result.get("sub_name"),
            # a Brotherhood-forbidden career is rerolled by the engine
            "rerouted": bool(dec.result.get("brotherhood_reroll")),
            # the result data row is final unless a sub-career or
            # unemployment choice will swap it at apply time
            "data_final": not (dec.result.get("sub_variants")
                               or dec.result.get("unemployment_variants")),
            "data_mandatory": row_skills(dec.result["data"],
                                         "mandatory skills")}
    specs = {s["name"]: s for s in dec.choices(ch)}
    for name, key in (("sub_career", "sub_options"),
                      ("cartel_career", "cartel_options"),
                      ("luna_career", "luna_options"),
                      ("unemployed_career", "unemployed_options")):
        if name in specs:
            info[key] = list(specs[name]["options"])
    lp.apply_current(auto_choices(dec, ch, overrides))
    assert len(ch.careers) > before_careers, "no career recorded"
    info["recorded"] = ch.careers[-1]
    info["ranks_gained"] = total_ranks(ch) - before_ranks
    return info


def play_d8(lp, name):
    assert lp.current.key == "d8", f"expected d8, at {lp.current.key}"
    dec, ch = lp.current, lp.character
    lp.apply_current(auto_choices(dec, ch,
                                  {"character_name": name, "traits": ""}))
    assert lp.done, "lifepath not finished after Decision 8"


def build_character(ctx, option_id=None, overrides=None, name="Battery"):
    """One complete character (D1->D8) of a context, with the first career
    phase forced to `option_id`. Returns (lifepath, career-phase info)."""
    with faked(FakeDice(0)):
        lp = Lifepath(LP_POOL, False)
        drive_to_hub(lp, ctx)
        play_hub(lp, ctx.hub)
        info = play_career(lp, option_id, overrides)
        play_hub(lp, "career")
        play_career(lp)  # second phase: roll, or the first pick when locked
        play_hub(lp, "d8")
        play_d8(lp, name)
    check_replay(lp)
    return lp, info


def list_options(ctx):
    """The career-phase options a context offers (no build)."""
    with faked(FakeDice(0)):
        lp = Lifepath(LP_POOL, False)
        drive_to_hub(lp, ctx)
        play_hub(lp, ctx.hub)
        dec = lp.current
        assert dec.key == "career"
        return [dict(o) for o in dec.options(lp.character)]


def probe_option(ctx, option_id):
    """Claim one option on a fresh prefix and read its result and specs."""
    with faked(FakeDice(0)):
        lp = Lifepath(LP_POOL, False)
        drive_to_hub(lp, ctx)
        play_hub(lp, ctx.hub)
        dec, ch = lp.current, lp.character
        lp.claim_option(option_id)
        info = {"career": dec.result.get("career"),
                "variant": dec.result.get("variant")}
        specs = {s["name"]: s for s in dec.choices(ch)}
        for name, key in (("sub_career", "sub_options"),
                          ("cartel_career", "cartel_options"),
                          ("luna_career", "luna_options"),
                          ("unemployed_career", "unemployed_options")):
            if name in specs:
                info[key] = list(specs[name]["options"])
        return info


# ---------------------------------------------------------------------------
# replay checks
# ---------------------------------------------------------------------------

def check_replay(lp):
    """The recorded history must rebuild the identical character."""
    restored = Lifepath.from_dict(json.loads(lp.to_json()))
    assert restored.done == lp.done
    assert restored.character.to_dict() == lp.character.to_dict(), \
        "replay diverged from the live character"


def replay_with_fixture(lp, inject_at, fixture):
    """Replay the history, re-applying the test fixture at `inject_at`.

    Mirrors Lifepath.rebuild, but the fixture that the live run applied to
    the character mid-history is applied at the same point, so the final
    character must match exactly.
    """
    character = Character(lp.initial_lp, lp.point_buy)
    for index, record in enumerate(lp.history):
        if index == inject_at:
            fixture(character)
        decision = build(record["key"], character, lp.initial_lp)
        decision.result = record["input"].get("result")
        decision.apply(character, record["input"])
    return character


# ---------------------------------------------------------------------------
# the context matrix
# ---------------------------------------------------------------------------

def all_contexts():
    """Every context the battery sweeps: birth factions, faction-specific
    states (castes, pillars, clans, nobilities), organisation affiliations
    and education-granted free careers."""
    contexts = [
        Context("freelancer", "Freelancer|Mishima"),
        Context("criminal", "Criminal|Capitol"),
        Context("microcorp", "Microcorp|Bauhaus"),
        # educations that grant free careers (offered as free| options)
        Context("freelancer-streets", "Freelancer|Mishima",
                d5="A|Grew Up On The Streets"),
        Context("freelancer-clerical", "Freelancer|Mishima",
                d5="A|Clerical Education"),
        Context("freelancer-brotherhood-edu", "Freelancer|Mishima",
                d5="B|Brotherhood Educated"),
        Context("capitol", "Capitol|Capitol"),
        Context("mishima-commoner", "Mishima|Mishima", d3="Commoner: Worker"),
        Context("mishima-samurai", "Mishima|Mishima",
                d3="Samurai (Low Shareholder)"),
        Context("bauhaus", "Bauhaus|Bauhaus"),
        Context("bauhaus-thrall", "Bauhaus|Bauhaus", d3="Thrall"),
        Context("bauhaus-noble", "Bauhaus|Bauhaus", d3="Noble: Great House"),
        Context("bauhaus-technical-edu", "Bauhaus|Bauhaus",
                d5="A|Technical OTJ Training"),
        Context("bauhaus-military-edu", "Bauhaus|Bauhaus",
                d5="B|Military Academy"),
        Context("whitestar", "Whitestar|Whitestar"),
        Context("brotherhood-apprentice", "Capitol|Capitol",
                d5_extra=(JOIN_APPRENTICE,)),
        Context("brotherhood-hub-join", "Capitol|Capitol", hub=JOIN_CAREER),
        Context("heretic-ilian", "Capitol|Capitol",
                d5_extra=("join|Ilian",)),
    ]
    for row in tables.status_table("Cybertronic"):
        contexts.append(Context(f"cybertronic-{row['status']}",
                                "Cybertronic|Cybertronic", d3=row["status"]))
    for clan in tables.imperial_clans():
        if clan["clan"] == "Choose One":
            continue
        contexts.append(Context(f"imperial-{clan['clan']}",
                                "Imperial|Imperial",
                                d3=f"clan|{clan['clan']}"))
    return contexts


def option_name(option_id):
    """The career name an option id refers to ('A|X' -> 'X', 'free|X' -> 'X')."""
    return option_id.split("|", 1)[1] if "|" in option_id else option_id


def name_matches(recorded, expected):
    """Lenient name match: free-career and family options may resolve to a
    longer table row name ('Technical' -> 'Technical (repairman)')."""
    recorded, expected = recorded.lower(), expected.lower()
    return (recorded == expected or recorded.startswith(expected)
            or expected in recorded)


def override_builds(info):
    """Extra builds a resolved career calls for: every sub-career variant,
    every Cartel replacement, every Luna replacement, every allowed
    unemployment variant. The base build already answers each spec with its
    first option."""
    out = []
    for variant in info.get("sub_options", [])[1:]:
        out.append(({"sub_career": variant}, f"sub_career={variant}"))
    for replacement in (info.get("cartel_options") or [])[1:]:
        out.append(({"cartel_career": replacement},
                    f"cartel={replacement}"))
    for replacement in (info.get("luna_options") or [])[1:]:
        out.append(({"luna_career": replacement},
                    f"luna={replacement}"))
    for variant in info.get("unemployed_options", [])[1:]:
        out.append(({"unemployed_career": variant},
                    f"unemployed_career={variant}"))
    return out


# ---------------------------------------------------------------------------
# iconic career prerequisites: the fixture
# ---------------------------------------------------------------------------

BIRTH_FACTIONS = [f["name"] for f in tables.factions()]
HERITAGE_FACTIONS = [f["name"] for f in tables.heritage_factions()]

#: realistic career names a fixture appends for career-name prerequisites
CAREER_FIXTURE_NAMES = {
    "Military": "Military (basic)",
    "Police": "Police (beat cop)",
    "Intelligence": "Intelligence (operative)",
    "Medical": "Medical (first responder)",
    "Farmer": "Farmer/Frontiersman",
    "Rural": "Rural (homesteader)",
    "Pilgrim": "Pilgrim",
    "Wolfbairn": "Military (Wolfbairn)",
    "Criminal": "Criminal",
}


def faction_pick_id(faction):
    if faction in HERITAGE_FACTIONS:
        return f"{faction}|{faction}"
    return f"{faction}|{HERITAGE_FACTIONS[0]}"


def effective_prereqs(character, career):
    """The prerequisites the D7 option filter actually applies: a faction
    book may replace the general list with its own."""
    key = (character.faction or "").lower()
    override = career.get(f"{key}_prerequisites") if key else None
    return override or career["prerequisites"]


def _career_is(career, name):
    return (career.lower().startswith(name.lower())
            or name.lower() in career.lower())


def ensure_career(character, names):
    """Guarantee a career entry matching one of the prerequisite's names."""
    for name in names:
        if any(_career_is(c, name) for c in character.careers):
            return
    for name in names:
        fixture = CAREER_FIXTURE_NAMES.get(name)
        if fixture:
            character.careers.append(fixture)
            return
    character.careers.append(names[0])


def _status_for_rank(character, target):
    """The lowest status of the character's faction ladder ranked >= target."""
    best = None
    for row in tables.status_table(character.faction):
        name = row.get("status")
        if not name:
            continue
        rank = status_rules.rank_of(character.faction, name)
        if rank >= target and (best is None or rank < best[1]):
            best = (name, rank)
    if best:
        return best[0]
    for name, rank in sorted(status_rules.STATUS_RANK.items(),
                             key=lambda kv: kv[1]):
        if rank >= target:
            return name
    return None


def _train_to(character, skill, rank):
    while character.skill(skill).expertise < rank:
        character.train_skill(skill, 1)


def satisfy(character, prereq):
    """Mutate the character so one written prerequisite holds.

    Mirrors the rule order of decisions/prerequisites.py: the first matching
    rule decides what the prerequisite means, and unmatched forms are
    permissive in the engine (prereq_met answers True), so they need nothing.
    """
    text = prereq.strip()
    if text.startswith("GM's Permission"):
        return
    name = text.removesuffix(" only")
    if name == "Brotherhood":
        brotherhood.join(character, "Lay-Brother")
        return
    if name in FACTIONS or name == "Heretic":
        if name in ("Heretic", "Dark Soul"):
            if not heretic.is_heretic(character):
                heretic.enter(character, "Ilian", "Dark Curse")
        elif name == "Cartel":
            character.adopt_affiliation("Cartel")
        else:
            # a birth faction: the candidate selection must have chosen it
            assert character.faction == name, \
                f"prerequisite {name} but faction is {character.faction}"
        return
    match = _HERETIC_OF.match(text)
    if match:
        # a cult Iconic Career: the character must be a Heretic of that cult
        apostle = match.group(1)
        if not heretic.is_heretic(character) \
                or character.heretic.cult != apostle:
            heretic.enter(character, apostle, "Dark Curse")
        return
    if text == "Mystic talent":
        talents.gain(character, "Mystic")
        return
    if text in ("Any Samurai", "Samurai"):
        character.social_status = "Samurai (Low Shareholder)"
        return
    if text in ("Any Commoner", "Commoner"):
        character.social_status = "Commoner: Worker"
        return
    match = _SAMURAI_TIER.match(text)
    if match:
        character.social_status = f"Samurai ({match.group(1)} Shareholder)"
        return
    if text == "Student of a martial arts school":
        character.mishima.martial_arts_school = "Fixture School"
        return
    if text == "Not a student of a martial arts school":
        character.mishima.martial_arts_school = None
        return
    if text == "Military or Police Primary Career":
        ensure_career(character, ["Military", "Police"])
        return
    if text in ("Military Primary Career", "Military career"):
        ensure_career(character, ["Military"])
        return
    if text == "10+ years in Military careers":
        character.capitol.military_years = 10
        return
    if text == "Criminal Record":
        character.capitol.gain_criminal_record()
        return
    if text == "From Mercury":
        character.environment = "Heritage Hotspot"
        return
    match = _FAME.match(text)
    if match:
        character.capitol.fame = int(match.group(1))
        return
    if text == "Rural career":
        ensure_career(character, ["Farmer", "Rural"])
        return
    if text == "Pilgrim career":
        if "Pilgrim" not in character.careers:
            character.careers.append("Pilgrim")
        return
    if text.startswith("Any of "):
        for part in text[len("Any of "):].split(","):
            part = part.strip()
            if prereq_met(character, part):
                return
            satisfy(character, part)
            if prereq_met(character, part):
                return
        return
    if "Status" in text:
        needed = [rank for name, rank in status_rules.ALL_STATUS_RANK.items()
                  if name in text]
        if needed:
            status = _status_for_rank(character, min(needed))
            if status:
                character.social_status = status
        return
    if "military education" in text.lower():
        character.education = "Military Academy"
        return
    match = _CLAN.match(text)
    if match:
        names = [n.strip() for n in match.group(1).split(" or ")]
        character.imperial.clan = names[0]
        return
    match = _EDUCATION_FIELD.match(text)
    if match:
        field = match.group(1)
        block = next((b for b in tables.imperial_education_blocks()
                      if b.get("speciality") == field), None)
        if block:
            character.education = block["description"]
        return
    match = _CAREER_NAME.match(text)
    if match:
        names = [n.strip() for n in match.group(1).split(" or ")]
        ensure_career(character, names)
        return
    if any(s in text for s in tables.skill_names()):
        found = [s for s in tables.skill_names() if s in text]
        match = _EXPERTISE.search(text)
        rank = int(match.group(1)) if match else 1
        for skill in found:
            _train_to(character, skill, max(rank, 1))
        return
    match = _CYBERTRONIC_COLUMN.match(text)
    if match:
        division, pillar, employee_type = match.groups()
        state = character.cybertronic
        if division:
            ensure_career(character, [
                f"{division} {employee_type or state.employee_type}"])
        else:
            state.pillar = pillar
            if employee_type:
                state.employee_type = employee_type
        return
    if text == "Member of Siege Perilous":
        character.adopt_affiliation("Cartel")
        return
    if "Persuasion" in text:
        match = _EXPERTISE.search(text)
        _train_to(character, "Persuade",
                  int(match.group(1)) if match else 1)
        return
    # unmatched forms are permissive in the engine; nothing to satisfy


def make_fixture(career):
    """The fixture that satisfies a career's effective prerequisites."""
    def fixture(character):
        for prereq in effective_prereqs(character, career):
            satisfy(character, prereq)
    return fixture


def candidate_factions(career):
    """Birth factions to try for a career, most likely first: factions named
    in the prerequisites, then state hints (Fame -> Capitol, Clan -> Imperial,
    pillar -> Cybertronic, caste -> Mishima), then every birth faction."""
    base = career["prerequisites"]
    out = []
    for prereq in base:
        name = prereq.strip().removesuffix(" only")
        if name in BIRTH_FACTIONS and name not in out:
            out.append(name)
    text = " ".join(base)
    hints = []
    if any(k in text for k in ("Fame", "Criminal Record", "Mercury",
                               "years in Military", "Persuasion")):
        hints.append("Capitol")
    if any(p.strip().startswith("Clan ") for p in base) or "education" in text:
        hints.append("Imperial")
    if any(_CYBERTRONIC_COLUMN.match(p.strip()) for p in base):
        hints.append("Cybertronic")
    if any(k in text for k in ("Samurai", "Commoner", "martial arts")):
        hints.append("Mishima")
    for hint in hints:
        if hint not in out:
            out.append(hint)
    for faction in ("Capitol", "Mishima", "Bauhaus", "Imperial", "Whitestar",
                    "Freelancer", "Criminal", "Microcorp", "Cybertronic"):
        if faction not in out:
            out.append(faction)
    return out


def try_iconic(career, faction):
    """One attempt at an iconic career as `faction`.

    Drives a real prefix and first career phase, applies the prerequisite
    fixture at the hub, then claims the career through the controller (the
    option must genuinely be offered), passes the entry test with minimum
    dice and maximum Life-point reduction, and finishes the character.
    Returns (lifepath, inject_at, fixture) or (None, reason, None).
    """
    fixture = make_fixture(career)
    with faked(FakeDice(0)):
        lp = Lifepath(LP_POOL, False)
        drive_to_hub(lp, Context("iconic", faction_pick_id(faction)))
        play_hub(lp, "career")
        play_career(lp)  # first phase: any career (the hub requires one)
        inject_at = len(lp.history)
        fixture(lp.character)
        play_hub(lp, "iconic")
        dec, ch = lp.current, lp.character
        assert dec.key == "iconic"
        offered = {o["id"] for o in dec.options(ch)}
        if career["career"] not in offered:
            unmet = [p for p in effective_prereqs(ch, career)
                     if not prereq_met(ch, p)]
            return None, f"not offered; unmet: {unmet}", None
        lp.claim_option(career["career"])
        test_choices = auto_choices(dec, ch)
        for spec in dec.choices(ch):
            if spec["name"] == "lp_reduce":
                test_choices["lp_reduce"] = spec["max"]
            elif spec["name"] == "difficulty_choice":
                test_choices["difficulty_choice"] = spec["options"][0]
        with all_minimum_dice():
            test = lp.run_entry_test(test_choices)
        if not test["passed"]:
            return None, f"entry test failed: {test}", None
        lp.apply_current(auto_choices(dec, ch))
        if ch.iconic_career != career["career"]:
            return None, "iconic career not recorded", None
        play_hub(lp, "d8")
        play_d8(lp, f"Iconic {career['career']}")
    replayed = replay_with_fixture(lp, inject_at, fixture)
    if replayed.to_dict() != ch.to_dict():
        return None, "fixture replay diverged", None
    return lp, None, None


def build_iconic(testcase, career):
    """Build a full character with `career` as its iconic career, trying each
    candidate faction until the engine offers and accepts the career."""
    reasons = []
    for faction in candidate_factions(career):
        try:
            lp, reason, _ = try_iconic(career, faction)
        except Exception as error:  # noqa: BLE001 - reported per candidate
            reasons.append(f"{faction}: {type(error).__name__}: {error}")
            continue
        if lp is not None:
            return lp
        reasons.append(f"{faction}: {reason}")
    testcase.fail(f"no faction could enter {career['career']!r}: "
                  + "; ".join(reasons))


# ---------------------------------------------------------------------------
# the battery: every primary career option of every context
# ---------------------------------------------------------------------------

class TestPrimaryCareerBattery(unittest.TestCase):
    """Build a complete character for every career option of every context,
    plus every sub-career, Cartel and unemployment variant it resolves to."""

    def assert_build(self, lp, ctx, option, info, expected=None):
        ch = lp.character
        self.assertTrue(lp.done)
        self.assertGreaterEqual(len(ch.careers), 2)
        self.assertGreater(ch.age, 16)
        self.assertTrue(ch.skills)
        self.assertGreaterEqual(info["ranks_gained"], 1,
                                f"{ctx.label}/{option['id']}: no training")
        if expected and expected != "Unemployed" and not info["rerouted"]:
            # 'Unemployed' may be replaced by a faction variant (Bauhaus
            # Unemployment Table, Brotherhood Disciple) and a Brotherhood-
            # forbidden career is rerolled, so both are exempt
            self.assertTrue(
                name_matches(ch.careers[0], expected),
                f"{ctx.label}/{option['id']}: expected {expected!r}, "
                f"recorded {ch.careers[0]!r}")
        if info["data_final"]:
            # the result row is applied as-is (Mishima caste variants swap
            # it at resolve time): its mandatory skills must be trained
            for skill in info["data_mandatory"]:
                self.assertGreaterEqual(
                    ch.skill(skill).expertise, 1,
                    f"{ctx.label}/{option['id']}: mandatory {skill} untrained")
        if info.get("sub_options"):
            # the base build answers the sub-career spec with its first option
            self.assertIn(f"Career variant: {info['sub_options'][0]}",
                          ch.background)

    def sweep(self, contexts):
        for ctx in contexts:
            for option in list_options(ctx):
                info = None
                with self.subTest(context=ctx.label, option=option["id"]):
                    lp, info = build_character(ctx, option["id"],
                                               name=f"{ctx.label} "
                                                    f"{option['id']}")
                    expected = (option_name(option["id"])
                                if option["action"] == "pick" else None)
                    self.assert_build(lp, ctx, option, info, expected)
                if info is None:
                    continue
                for overrides, label in override_builds(info):
                    with self.subTest(context=ctx.label,
                                      option=option["id"], override=label):
                        lp, info2 = build_character(ctx, option["id"],
                                                    overrides,
                                                    name=f"{ctx.label} "
                                                         f"{label}")
                        self.assertTrue(lp.done)
                        ch = lp.character
                        if "sub_career" in overrides:
                            self.assertIn(
                                f"Career variant: {overrides['sub_career']}",
                                ch.background)
                        elif "cartel_career" in overrides:
                            self.assertIn(overrides["cartel_career"],
                                          ch.careers)
                            self.assertEqual(ch.affiliation, "Cartel")
                        elif "luna_career" in overrides:
                            # a Luna replacement sets no affiliation of its
                            # own (unlike the Cartel); the character keeps
                            # whatever affiliation it already had
                            self.assertIn(overrides["luna_career"],
                                          ch.careers)
                            self.assertNotEqual(ch.affiliation, "Luna")
                        elif "unemployed_career" in overrides:
                            self.assertIn(overrides["unemployed_career"],
                                          ch.careers)

    def test_independent_factions(self):
        self.sweep([c for c in all_contexts()
                    if c.label.startswith(("freelancer", "criminal",
                                           "microcorp"))])

    def test_capitol(self):
        self.sweep([c for c in all_contexts()
                    if c.label.startswith("capitol")])

    def test_mishima(self):
        self.sweep([c for c in all_contexts()
                    if c.label.startswith("mishima")])

    def test_bauhaus(self):
        self.sweep([c for c in all_contexts()
                    if c.label.startswith("bauhaus")])

    def test_imperial_clans(self):
        self.sweep([c for c in all_contexts()
                    if c.label.startswith("imperial")])

    def test_cybertronic_pillars(self):
        self.sweep([c for c in all_contexts()
                    if c.label.startswith("cybertronic")])

    def test_whitestar(self):
        self.sweep([c for c in all_contexts()
                    if c.label.startswith("whitestar")])

    def test_brotherhood(self):
        self.sweep([c for c in all_contexts()
                    if c.label.startswith("brotherhood")])

    def test_heretic(self):
        self.sweep([c for c in all_contexts()
                    if c.label.startswith("heretic")])


# ---------------------------------------------------------------------------
# the battery: every iconic career
# ---------------------------------------------------------------------------

class TestIconicCareerBattery(unittest.TestCase):
    """Build a complete character for every iconic career in the tables,
    entering it through the real hub -> D7 -> entry test -> D8 path."""

    def test_every_iconic_career_builds_a_character(self):
        careers = tables.iconic_careers()
        self.assertTrue(careers, "no iconic careers loaded")
        for career in careers:
            with self.subTest(career=career["career"]):
                lp = build_iconic(self, career)
                ch = lp.character
                self.assertTrue(lp.done)
                self.assertEqual(ch.iconic_career, career["career"])
                self.assertIn(career["career"], ch.careers)
                self.assertGreater(ch.age, 16)
                for skill in career["mandatory skills"]:
                    self.assertGreaterEqual(
                        ch.skill(skill).expertise, 2,
                        f"{career['career']}: mandatory {skill} "
                        f"at {ch.skill(skill).expertise}")


# ---------------------------------------------------------------------------
# coverage: the sweep actually reaches every career in the data files
# ---------------------------------------------------------------------------

def primary_table_files():
    """(faction, column) of every primary career table file that exists."""
    out = []
    for name in sorted(os.listdir(tables.TABLE_DIR)):
        if not (name.startswith("primary_career_table")
                and name.endswith(".json")):
            continue
        stem = name[len("primary_career_table"):-len(".json")]
        column, _, faction = stem.partition("_")
        out.append((faction or None, column))
    return out


class TestCareerUniverseCoverage(unittest.TestCase):
    """Prove the battery's contexts offer every career the data files
    define — the sweep tests then prove each offered option builds."""

    @classmethod
    def setUpClass(cls):
        cls.offered = set()
        cls.sub_variants = set()
        cls.cartel = set()
        cls.luna = set()
        cls.unemployed = set()
        cls.result_variants = set()
        for ctx in all_contexts():
            for option in list_options(ctx):
                if option["action"] != "pick":
                    continue
                cls.offered.add(option_name(option["id"]))
                try:
                    info = probe_option(ctx, option["id"])
                except DecisionError:
                    # an option the engine offers but cannot pick (e.g. a
                    # free career whose name matches no table row) fails
                    # loudly in the sweep tests; there is nothing to collect
                    continue
                cls.sub_variants.update(info.get("sub_options") or [])
                cls.cartel.update(info.get("cartel_options") or [])
                cls.luna.update(info.get("luna_options") or [])
                cls.unemployed.update(info.get("unemployed_options") or [])
                if info.get("variant"):
                    cls.result_variants.add(info["variant"])

    def test_every_primary_table_row_is_offered(self):
        missing = []
        for faction, column in primary_table_files():
            for row in tables.career_table(faction, column):
                if is_meta_row(row):
                    continue
                if row["career"] not in self.offered:
                    missing.append(f"{faction or 'core'} column {column}: "
                                   f"{row['career']}")
        self.assertEqual(missing, [], "table rows no context offers")

    def test_every_sub_career_variant_is_reachable(self):
        loaders = (tables.career_variants_capitol,
                   tables.career_variants_bauhaus,
                   tables.career_variants_imperial,
                   tables.career_variants_whitestar)
        missing = []
        for load in loaders:
            for career_key, entry in load().items():
                for name in entry.get("variants", {}):
                    if name not in self.sub_variants:
                        missing.append(f"{career_key}: {name}")
        self.assertEqual(missing, [], "sub-career variants never offered")

    def test_every_mishima_caste_variant_is_reachable(self):
        missing = []
        for career_key, castes in tables.career_variants_mishima().items():
            for caste, block in castes.items():
                variant = block.get("variant") if isinstance(block, dict) \
                    else None
                if variant and variant not in self.result_variants:
                    missing.append(f"{career_key}/{caste}: {variant}")
        self.assertEqual(missing, [], "Mishima caste variants never applied")

    def test_every_brotherhood_career_is_reachable(self):
        missing = [name for name
                   in tables.career_variants_brotherhood()["careers"]
                   if name not in self.sub_variants]
        self.assertEqual(missing, [], "Brotherhood careers never offered")

    def test_every_cartel_replacement_is_reachable(self):
        missing = [entry["career"]
                   for entries in tables.career_variants_cartel().values()
                   for entry in entries
                   if entry["career"] not in self.cartel]
        self.assertEqual(missing, [], "Cartel replacements never offered")

    def test_every_luna_replacement_is_reachable(self):
        missing = [entry["career"]
                   for entries in tables.career_variants_luna().values()
                   for entry in entries
                   if entry["career"] not in self.luna]
        self.assertEqual(missing, [], "Luna replacements never offered")

    def test_every_bauhaus_unemployment_career_is_reachable(self):
        missing = [name for name in tables.unemployment_bauhaus()["variants"]
                   if name not in self.unemployed]
        self.assertEqual(missing, [], "unemployment careers never offered")

    def test_every_cybertronic_career_is_offered(self):
        missing = []
        for pillar, rows in tables.career_variants_cybertronic().items():
            for row in rows:
                for employee_type in ("VAC", "TIFF"):
                    name = row[employee_type]["career"]
                    if name not in self.offered:
                        missing.append(f"{pillar}: {name}")
        self.assertEqual(missing, [], "Cybertronic careers never offered")

    def test_every_heretic_career_is_offered(self):
        missing = [name for name in tables.heretic_careers()
                   if name not in self.offered]
        self.assertEqual(missing, [], "Heretic careers never offered")


# ---------------------------------------------------------------------------
# determinism of the faked dice
# ---------------------------------------------------------------------------

class TestBatteryDeterminism(unittest.TestCase):
    def test_same_faked_dice_rebuild_the_same_character(self):
        ctx = Context("capitol", "Capitol|Capitol")
        lp1, _ = build_character(ctx, "A|Corporate worker", name="Det")
        lp2, _ = build_character(ctx, "A|Corporate worker", name="Det")
        self.assertEqual(lp1.history, lp2.history)
        self.assertEqual(lp1.character.to_dict(), lp2.character.to_dict())


if __name__ == "__main__":
    unittest.main()
