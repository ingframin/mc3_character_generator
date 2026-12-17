"""Choice specs: what a decision asks the player, and how answers are read.

A choice spec is a plain dict the user interfaces render as a form field:

    {name, label, kind: select|multi|number|text, count, options, min, max}

The validation here is deliberately separate from the decisions: it only knows
about specs and answers, so every step validates its choices the same way.
"""
import talents
from errors import DecisionError


def choice_value(choices: dict, name: str, spec: dict | None = None):
    """The single answer to a select/number/text spec."""
    if name not in choices or choices[name] in (None, ""):
        raise DecisionError(f"Missing choice: {name}")
    value = choices[name]
    if spec and spec.get("options") and value not in spec["options"]:
        raise DecisionError(f"Invalid choice for {name}: {value}")
    return value


def multi_values(choices: dict, spec: dict, exact: bool = True) -> list:
    """The answers to a multi-select spec (duplicates rejected)."""
    name = spec["name"]
    count = spec.get("count")
    values = choices.get(name, [])
    if isinstance(values, str):
        values = [values]
    if exact and count is not None and len(values) != count:
        raise DecisionError(f"Choose exactly {count} for {spec['label']}")
    if len(set(values)) != len(values):
        raise DecisionError(f"Duplicate choice for {name}")
    for value in values:
        if value not in spec["options"]:
            raise DecisionError(f"Invalid choice for {name}: {value}")
    return values


def talents_for(character, skills: list[str]) -> list[str]:
    """Every talent the character may take through the given skills."""
    eligible: list[str] = []
    for skill in skills:
        for name in talents.eligible(character, skill):
            if name not in eligible:
                eligible.append(name)
    return eligible


# ---------------------------------------------------------------------------
# Constraints a choice spec may carry, for the user interfaces
# ---------------------------------------------------------------------------

def exclusive_pairs(specs: list[dict]) -> list[list[str]]:
    """Spec pairs that must not receive the same answer.

    A spec declares it with "distinct_from": "<other spec name>" (Decision 8:
    the two attributes, and the two skills, must differ)."""
    names = {spec["name"] for spec in specs}
    return [[spec["name"], spec["distinct_from"]] for spec in specs
            if spec.get("distinct_from") in names]


def budget_groups(specs: list[dict]) -> dict[str, list[dict]]:
    """Specs that share one pool of points, by group name, in spec order.

    A spec joins a group with "budget": "<group name>" (Decision 8: the Life
    point conversions and the Promotion spends all draw on the same total)."""
    groups: dict[str, list[dict]] = {}
    for spec in specs:
        group = spec.get("budget")
        if group:
            groups.setdefault(group, []).append(spec)
    return groups


def show_if_conditions(specs: list[dict]) -> list[tuple[str, dict]]:
    """Specs shown only while another answer has a given value, in spec order.

    A spec declares it with "show_if": {"<other spec>": "<value>"} (Decision 8:
    the attribute picks depend on the chosen increase mode). The interfaces
    hide the spec until the condition holds, so only the answers the chosen
    mode needs are visible and required."""
    return [(spec["name"], spec["show_if"]) for spec in specs
            if spec.get("show_if")]
