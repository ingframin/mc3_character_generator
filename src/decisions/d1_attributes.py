"""D1Attributes."""
from .base import Decision
from .errors import DecisionError


# =====================================================================
# Decision 1: Starting attributes
# =====================================================================

class D1Attributes(Decision):
    key = "d1"
    title = "Decision 1: Starting Attributes"
    prompt = ("All attributes start at 5. Lower attributes (to 4) to raise others, "
              "and/or spend Life points to raise attributes (no attribute above 6).")
    needs_result = False
    answers_attributes = True

    def __init__(self, initial_lp: int = 5):
        super().__init__()
        self.initial_lp = initial_lp

    @property
    def max_total(self) -> int:
        """The highest attribute total the Life points allow."""
        return 40 + self.initial_lp

    def life_points_for(self, total: int) -> int:
        """Life points left after an attribute total (one per point above 40)."""
        return self.initial_lp - (total - 40)

    def record(self, choices: dict, values: dict | None = None) -> dict:
        """Starting attributes are answered, not rolled: the record holds the
        attribute values and costs nothing."""
        return {"result": {"values": values or {}}, "choices": {}, "lp_spent": 0}

    def apply(self, character, data: dict):
        values = data["result"].get("values", {})
        if set(values) != set(character.attributes):
            raise DecisionError("A value for every attribute is required")
        for name, v in values.items():
            if not isinstance(v, int) or not 4 <= v <= 6:
                raise DecisionError(f"{name} must be between 4 and 6")
        total = sum(values.values())
        if not 40 <= total <= self.max_total:
            raise DecisionError(f"The attribute total must be between 40 and "
                                f"{self.max_total} (one Life point per point above 40)")
        character.attributes.update(values)
        character.life_points = self.life_points_for(total)
