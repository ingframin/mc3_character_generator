"""The decision contract and its optional capabilities.

One lifepath step is one Decision: it produces a result (by rolling or by
buying a pick with Life points), asks the player for choices, and applies both
to the shared Character. Because apply(character, data) is a pure function of
the recorded input, the Lifepath controller replays history deterministically
(see lifepath.py).

A step only supports the capabilities it declares, so each one is its own
small interface (a mixin) and `Decision` alone means "applies a recorded
result, offers nothing else":

    Rollable        resolved by rolling on a table
    Pickable        the player may spend Life points to choose a result
    Rerollable      an existing result may be re-rolled for Life points
    ExtraActions    decision-specific actions before applying
    PresentsChoices asks the player for form choices before applying
    TakesEntryTest  has a test that must be taken before applying

The user interface iterates the generic queries (can_roll, options, rerolls,
extra_actions, choices) on every step; a capability that is not declared
answers with its empty default, so no caller needs isinstance() checks.
"""
from abc import ABC, abstractmethod

from errors import DecisionError

from .choices import choice_value, multi_values, talents_for


def event_table_options(rows: list[dict], label_key: str = "event") -> list[dict]:
    """Event table rows as free-method pick options.

    A row covering several rolls (a list) yields one option per roll; rows
    without a roll (not reachable by a die) are not offered."""
    out = []
    for row in rows:
        roll = row.get("roll")
        if roll is None:
            continue
        for value in (roll if isinstance(roll, list) else [roll]):
            out.append({"id": f"event|{value}", "label": row[label_key],
                        "lp": 0, "action": "pick"})
    return out


class Decision(ABC):
    """A single step of the lifepath."""

    key = ""
    title = ""
    prompt = ""

    #: steps that need a roll or pick before they can be applied (Decision 8
    #: is pure customisation and is answered without a result)
    needs_result = True

    #: Decision 1 is answered with attribute values instead of choice specs
    answers_attributes = False

    #: the heading of a pending pick (the free method's life-event tables)
    pending_prompt = "Choose one"

    def __init__(self):
        self.result: dict | None = None
        self.applied = False
        self.pending_lp = 0

    # -- applying (every step does this) --------------------------------

    @abstractmethod
    def apply(self, character, data: dict):
        """Apply the recorded result and the player's choices, once."""

    # -- capabilities: "not supported" defaults --------------------------

    def can_roll(self) -> bool:
        return False

    def roll(self, character):
        raise DecisionError(f"{self.key or type(self).__name__} is not rolled")

    def roll_target(self, character, target: str):
        raise DecisionError(f"{self.key or type(self).__name__} has no roll targets")

    def options(self, character) -> list[dict]:
        """{id, label, lp, action: 'pick'|'roll', note} — what the step offers.

        The free method rewrites this list: a pending pick (a life event
        chosen after the step's own result) is offered instead, every pick
        costs no Life points, and roll options are not offered."""
        if self.pending_pick(character):
            return self.pending_options(character)
        out = self._options(character)
        if not character.free:
            return out
        return [{**o, "lp": 0} for o in out if o.get("action") != "roll"]

    def _options(self, character) -> list[dict]:
        """The step's own options, before the free-method rewrite."""
        return []

    def pick(self, character, option_id: str):
        """Resolve an option; a pending pick goes to `pick_pending`."""
        if self.pending_pick(character):
            self.pick_pending(character, option_id)
            return
        self._pick(character, option_id)

    def _pick(self, character, option_id: str):
        raise DecisionError(f"{self.key or type(self).__name__} has no options")

    # -- the free method's pending pick -----------------------------------
    # A step whose result carries a life event (or another table result)
    # produces it in two stages in the free method: the step's own result
    # first, then the event picked from its full table. While the second
    # stage is open, `pending_pick` is true: the controller offers
    # `pending_options` and refuses to apply the step.

    def pending_pick(self, character) -> bool:
        """Whether a result exists but still awaits a pick (free method)."""
        return False

    def pending_options(self, character) -> list[dict]:
        """{id, label, lp, action: 'pick'} — the pending pick's options."""
        return []

    def pick_pending(self, character, option_id: str):
        """Resolve the pending pick into the result, closing the stage."""
        raise DecisionError(f"{self.key or type(self).__name__} "
                            "has no pending pick")

    def rerolls(self, character) -> list[dict]:
        """{id, label, lp} - available once a result exists"""
        return []

    def reroll(self, character, reroll_id: str):
        raise DecisionError(f"{self.key or type(self).__name__} cannot re-roll")

    def extra_actions(self, character) -> list[dict]:
        """{id, label, lp} - decision-specific pre-apply actions"""
        return []

    def run_extra(self, character, extra_id: str):
        raise DecisionError(f"{self.key or type(self).__name__} has no extra actions")

    def choices(self, character) -> list[dict]:
        """{name, label, kind: select|multi|number|text|note, count, options}

        A "note" spec is informational only: the template renders its label
        as a plain message with no form field, and forms.py never reads an
        answer for it."""
        return []

    def choices_with_answers(self, character, answers: dict | None) -> list[dict]:
        """The choice specs given answers already made in the same form.

        Most steps' options do not depend on the other answers; the iconic
        career's sequential talent dropdowns do (each dropdown offers what
        the earlier picks and the chosen elective skills unlock), so the
        page re-renders its form through this query as the player answers.
        The default ignores the answers."""
        return self.choices(character)

    def run_test(self, character, choices: dict) -> dict:
        raise DecisionError("This step has no entry test.")

    # -- shared helpers --------------------------------------------------

    def result_lines(self) -> list[tuple[str, str]]:
        if not self.result:
            return []
        lines = [(k, str(v)) for k, v in self.result.items()
                 if not isinstance(v, (dict, list))]
        # the per-year rule's later career events (a list of dicts, hidden
        # by the scalar filter above) get one display line each
        for index, view in enumerate(self.result.get("additional_events")
                                     or []):
            lines.append((f"event {index + 2} (roll {view['event_roll']})",
                          f"{view['event']} {view['event_effects']}"))
        return lines

    def require_result(self) -> dict | None:
        """The result to apply, or a DecisionError if one is still needed."""
        if self.needs_result and self.result is None:
            raise DecisionError("Roll or pick a result first.")
        return self.result

    def record(self, choices: dict, values: dict | None = None) -> dict:
        """The history record for the player's answer to this step.

        `values` carries the starting attributes of Decision 1, which are
        answered instead of rolled; every other step ignores it."""
        self.require_result()
        return {"result": self.result, "choices": choices,
                "lp_spent": self.pending_lp}


class Rollable(ABC):
    """Capability: the step is resolved by rolling on a table."""

    def can_roll(self) -> bool:
        return True

    @abstractmethod
    def roll(self, character):
        ...


class Pickable(ABC):
    """Capability: results can also be bought with Life points."""

    @abstractmethod
    def _options(self, character) -> list[dict]:
        ...

    @abstractmethod
    def _pick(self, character, option_id: str):
        ...


class Rerollable(ABC):
    """Capability: a result can be re-rolled for Life points."""

    @abstractmethod
    def rerolls(self, character) -> list[dict]:
        ...

    @abstractmethod
    def reroll(self, character, reroll_id: str):
        ...


class ExtraActions(ABC):
    """Capability: decision-specific actions offered before applying."""

    @abstractmethod
    def extra_actions(self, character) -> list[dict]:
        ...

    @abstractmethod
    def run_extra(self, character, extra_id: str):
        ...


class PresentsChoices(ABC):
    """Capability: the step asks the player for form choices."""

    @abstractmethod
    def choices(self, character) -> list[dict]:
        ...

    def _choice(self, choices: dict, name: str, spec: dict | None = None):
        return choice_value(choices, name, spec)

    def _multi(self, choices: dict, spec: dict, exact: bool = True) -> list:
        return multi_values(choices, spec, exact)

    def _talent_options(self, character, skills: list[str]) -> list[str]:
        return talents_for(character, skills)


class TakesEntryTest(ABC):
    """Capability: the step requires a test roll before it can be applied."""

    @abstractmethod
    def run_test(self, character, choices: dict) -> dict:
        ...
