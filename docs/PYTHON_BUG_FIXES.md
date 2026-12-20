# Python Latent Bug Fixes — Patch for master branch

These two bugs were found during the F# port and fixed in both implementations.
The F# fixes are on the `experimental_functional_style` branch. The Python
fixes below need to be applied to the `master` branch.

## Bug 1: Mishima caste-switch item validation

**File:** `src/decisions/d3_mishima_social_status.py`

**Problem:** `choices()` built the item spec from the primary (rolled) status,
but `apply()` validates against the CHOSEN status's items. When the caste
choice switches between disjoint item lists (Guildsman vs Ronin/Life), a
primary-list item failed validation with "Invalid choice for item".

**Fix:** In `choices()`, when alternatives exist, offer the union of all
alternatives' items instead of just the primary status's items.

```python
    def choices(self, character) -> list[dict]:
        if self.result and self.result.get("alternatives"):
            # LATENT BUG FIX: offer the union of all alternatives' items so
            # every shown option is valid for at least one choice; apply()
            # validates against the chosen status specifically.
            all_items = []
            for status in self.result["alternatives"]:
                equip = self._equipment_row(status)
                for item in equip["Items of Interest"]:
                    if item not in all_items:
                        all_items.append(item)
            specs = [{"name": "status_variant",
                      "label": "Rolled 6-8: choose your status/caste",
                      "kind": "select", "count": 1,
                      "options": self.result["alternatives"]},
                     {"name": "item", "label": "Pick one item of interest",
                      "kind": "select", "count": 1, "options": all_items}]
            return specs
        return super().choices(character)
```

## Bug 2: Bauhaus standard-Nobility house extras

**File:** `src/decisions/d3_bauhaus_social_status.py`

**Problem:** When "(standard Nobility benefits)" was chosen, `result["house"]`
was left as the ROLLED house name. The house extras guard
(`result["house"] != "(standard Nobility benefits)"`) was therefore true, and
the rolled house's talent/earnings/assets were still applied.

**Fix:** In `apply()`, when "(standard Nobility benefits)" is chosen, set
`result["house"]` to the standard string so the extras guard correctly skips.

```python
            if chosen != "(standard Nobility benefits)":
                house = self._house_entry(tier, chosen)
                row = dict(result["data"])
                if house.get("attribs"):
                    row["Attribute Bonus"] = list(house["attribs"])
                elif house.get("attribs_options"):
                    row["Attribute Bonus"] = self._multi(
                        choices, {"name": "house_attrs", "label": "house_attrs",
                                  "kind": "multi", "count": 2,
                                  "options": house["attribs_options"]})
                if house.get("skill"):
                    row["skills"] = [house["skill"]]
                elif house.get("skill_options"):
                    row["skills"] = [self._choice(
                        choices, "house_skill",
                        {"options": house["skill_options"]})]
                result = {**result, "data": row, "house": chosen}
                data = {**data, "result": result}
            else:
                # LATENT BUG FIX: record the standard choice as the house so
                # the extras guard below correctly skips the rolled house's
                # talent/earnings/assets.
                result = {**result, "house": "(standard Nobility benefits)"}
                data = {**data, "result": result}
```

## Verification

Regression tests for both fixes are in
`src/Tests/TestLatentBugFixes.fs` on the `experimental_functional_style`
branch. Equivalent Python tests should be added to the master test suite.
