"""Base classes: DecisionError and the Decision ABC."""
from abc import ABC




class DecisionError(Exception):
    """Rule violation; the message is shown to the player."""



def _choice_value(choices: dict, name: str, spec: dict | None = None):
    if name not in choices or choices[name] in (None, ""):
        raise DecisionError(f"Missing choice: {name}")
    value = choices[name]
    if spec and spec.get("options") and value not in spec["options"]:
        raise DecisionError(f"Invalid choice for {name}: {value}")
    return value


def _multi_values(choices: dict, spec: dict, exact: bool = True) -> list:
    name = spec["name"]
    count = spec.get("count")
    values = choices.get(name, [])
    if isinstance(values, str):
        values = [values]
    if exact and count is not None and len(values) != count:
        raise DecisionError(f"Choose exactly {count} for {spec['label']}")
    if len(set(values)) != len(values):
        raise DecisionError(f"Duplicate choice for {name}")
    for v in values:
        if v not in spec["options"]:
            raise DecisionError(f"Invalid choice for {name}: {v}")
    return values


def _talents_for(character, skills: list[str]) -> list[str]:
    eligible = []
    for skill in skills:
        for t in character.eligible_talents(skill):
            if t not in eligible:
                eligible.append(t)
    return eligible



class Decision(ABC):
    key = ""
    title = ""
    prompt = ""

    def __init__(self):
        self.result: dict | None = None
        self.applied = False
        self.pending_lp = 0

    # -- interface -----------------------------------------------------

    def can_roll(self) -> bool:
        return False

    def roll(self, character):
        raise NotImplementedError

    def roll_target(self, character, target: str):
        raise NotImplementedError

    def pick(self, character, option_id: str):
        raise NotImplementedError

    def options(self, character) -> list[dict]:
        """{id, label, lp, action: 'pick'|'roll', note}"""
        return []

    def rerolls(self, character) -> list[dict]:
        """{id, label, lp} - available once a result exists"""
        return []

    def reroll(self, character, reroll_id: str):
        raise NotImplementedError

    def extra_actions(self, character) -> list[dict]:
        """{id, label, lp} - decision-specific pre-apply actions"""
        return []

    def run_extra(self, character, extra_id: str):
        raise NotImplementedError

    def choices(self, character) -> list[dict]:
        """{name, label, kind: select|multi|number|text, count, options}"""
        return []

    def apply(self, character, input: dict):
        raise NotImplementedError

    # -- helpers -------------------------------------------------------

    def result_lines(self) -> list[tuple[str, str]]:
        if not self.result:
            return []
        return [(k, str(v)) for k, v in self.result.items()
                if not isinstance(v, (dict, list))]

    def _choice(self, choices: dict, name: str, spec: dict | None = None):
        return _choice_value(choices, name, spec)

    def _multi(self, choices: dict, spec: dict, exact: bool = True) -> list:
        return _multi_values(choices, spec, exact)

    def _talent_options(self, character, skills: list[str]) -> list[str]:
        return _talents_for(character, skills)
