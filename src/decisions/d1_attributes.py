"""D1Attributes."""
from .base import Decision, DecisionError




# =====================================================================
# Decision 1: Starting attributes
# =====================================================================

class D1Attributes(Decision):
    key = "d1"
    title = "Decision 1: Starting Attributes"
    prompt = ("All attributes start at 5. Lower attributes (to 4) to raise others, "
              "and/or spend Life points to raise attributes (no attribute above 6).")

    def __init__(self, initial_lp: int = 5):
        super().__init__()
        self.initial_lp = initial_lp

    def apply(self, character, input: dict):
        values = input["result"].get("values", {})
        if set(values) != set(character.attributes):
            raise DecisionError("A value for every attribute is required")
        for name, v in values.items():
            if not isinstance(v, int) or not 4 <= v <= 6:
                raise DecisionError(f"{name} must be between 4 and 6")
        total = sum(values.values())
        max_total = 40 + self.initial_lp
        if not 40 <= total <= max_total:
            raise DecisionError(f"The attribute total must be between 40 and "
                                f"{max_total} (one Life point per point above 40)")
        character.attributes.update(values)
        character.life_points = self.initial_lp - (total - 40)
