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
        raise NotImplementedError(f"{self.key or type(self).__name__} is not rolled")

    def roll_target(self, character, target: str):
        raise NotImplementedError(f"{self.key or type(self).__name__} has no roll targets")

    def options(self, character) -> list[dict]:
        """{id, label, lp, action: 'pick'|'roll', note}"""
        return []

    def pick(self, character, option_id: str):
        raise NotImplementedError(f"{self.key or type(self).__name__} has no options")

    def rerolls(self, character) -> list[dict]:
        """{id, label, lp} - available once a result exists"""
        return []

    def reroll(self, character, reroll_id: str):
        raise NotImplementedError(f"{self.key or type(self).__name__} cannot re-roll")

    def extra_actions(self, character) -> list[dict]:
        """{id, label, lp} - decision-specific pre-apply actions"""
        return []

    def run_extra(self, character, extra_id: str):
        raise NotImplementedError(f"{self.key or type(self).__name__} has no extra actions")

    def choices(self, character) -> list[dict]:
        """{name, label, kind: select|multi|number|text, count, options}"""
        return []

    def run_test(self, character, choices: dict) -> dict:
        raise DecisionError("This step has no entry test.")

    # -- shared helpers --------------------------------------------------

    def result_lines(self) -> list[tuple[str, str]]:
        if not self.result:
            return []
        return [(k, str(v)) for k, v in self.result.items()
                if not isinstance(v, (dict, list))]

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
    def options(self, character) -> list[dict]:
        ...

    @abstractmethod
    def pick(self, character, option_id: str):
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
