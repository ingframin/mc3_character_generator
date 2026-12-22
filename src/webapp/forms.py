"""Reading the player's answers out of the posted HTML form.

The form field names come from the decision's choice specs, so every step is
read the same way and the routes never look at individual fields (Decision 1,
whose fields are the attributes themselves, is the one declared exception).
"""
from errors import DecisionError


def choices_for(decision, character, form) -> dict:
    """The current step's choice specs, read from the posted form."""
    choices = {}
    for spec in decision.choices(character):
        if spec["kind"] == "note":
            # informational only: no form field, so no answer to read
            continue
        name = spec["name"]
        if spec["kind"] == "multi":
            values = form.getlist(name)
            choices[name] = values if values else []
        else:
            value = form.get(name)
            if spec["kind"] == "number" and value not in (None, ""):
                try:
                    choices[name] = int(value)
                except ValueError:
                    choices[name] = value
            elif value is not None:
                choices[name] = value
    return choices


def attribute_values(character, form) -> dict[str, int]:
    """Decision 1: the starting attributes, straight from the form."""
    values = {}
    for name in character.attributes:
        try:
            values[name] = int(form.get(name))
        except (TypeError, ValueError):
            raise DecisionError(f"{name} must be a number.")
    return values


def read_answers(decision, character, form) -> tuple[dict, dict | None]:
    """The answers to a step: (choices, attribute values or None)."""
    choices = choices_for(decision, character, form)
    values = attribute_values(character, form) if decision.answers_attributes else None
    return choices, values
