"""Decision 8: the Cartel's property, services and assets (book pp. 19-34).

A character who has joined the Cartel may put the assets final customisation
leaves them towards the chapter's property, retainers and site security, and
may register a micro-corp of their own. Everything here is priced from
`tables/cartel_settlement.json`; no dice are rolled.
"""
import tables
from errors import DecisionError


class CartelSettlement:
    """The Cartel chapter's asset purchases at Decision 8.

    Costs are paid out of the assets the character holds as notes (the ones
    education, events and Life point conversions grant), because the asset
    total the sheet derives also counts Personality, which is not spent here.
    """

    CORP = "founded a micro-corp (registration fee of one asset)"
    NO_CORP = "(no micro-corp)"

    @staticmethod
    def applies(character) -> bool:
        return character.affiliation == "Cartel"

    @staticmethod
    def assets(character) -> int:
        """Assets the character can put towards an acquisition."""
        return len(character.asset_notes)

    # ---------- the forms ----------

    @staticmethod
    def property_options() -> dict[str, dict]:
        """Option text -> property row, priced as the table prints it."""
        return {f"{p['type']} (Cost {p['cost']}, "
                f"Maintenance {p['maintenance']}/month)": p
                for p in tables.cartel_settlement()["property"]}

    @staticmethod
    def service_options() -> dict[str, dict]:
        """Option text -> retainer/service row."""
        return {f"{s['profession']} (Cost {s['cost']}, "
                f"Maintenance {s['maintenance']}/month)": s
                for s in tables.cartel_settlement()["services"]}

    @staticmethod
    def security_options() -> dict[str, dict]:
        """Option text -> site security upgrade row."""
        return {f"{u['upgrade']} (Cost {u['cost']})": u
                for u in tables.cartel_settlement()["site_security"]}

    @classmethod
    def choices(cls, character) -> list[dict]:
        """Property, services, site security and the micro-corp."""
        if not cls.applies(character):
            return []
        held = cls.assets(character)
        return [
            {"name": "cartel_property",
             "label": f"Cartel property: deposit and first month in assets, "
                      f"then Maintenance each month (you hold {held} assets)",
             "kind": "multi", "count": None,
             "options": list(cls.property_options())},
            {"name": "cartel_services",
             "label": "Cartel services and retainers to hire (Cost in assets, "
                      "then Maintenance each month)",
             "kind": "multi", "count": None,
             "options": list(cls.service_options())},
            {"name": "cartel_security",
             "label": "Site security to fit to your property (Cost in assets)",
             "kind": "multi", "count": None,
             "options": list(cls.security_options())},
            {"name": "cartel_corp",
             "label": "Found your own micro-corp (registration is no more "
                      "than one asset)",
             "kind": "select", "count": 1, "options": [cls.NO_CORP, cls.CORP]},
        ]

    # ---------- applying ----------

    @classmethod
    def apply(cls, character, choices: dict, specs: dict) -> None:
        """Charge the assets and record what was acquired."""
        if not cls.applies(character):
            return
        table = tables.cartel_settlement()
        properties = cls._picked(choices, specs, "cartel_property",
                                 cls.property_options())
        services = cls._picked(choices, specs, "cartel_services",
                               cls.service_options())
        security = cls._picked(choices, specs, "cartel_security",
                               cls.security_options())
        corp = cls._chosen(choices, specs, "cartel_corp") == cls.CORP

        total = (sum(p["cost"] for p in properties)
                 + sum(s["cost"] for s in services)
                 + sum(u["cost"] for u in security))
        if corp:
            total += table["micro_corp"]["registration_fee"]
        if total:
            cls._spend(character, total)
        for entry in properties:
            character.cartel.add_property(entry)
        for entry in services:
            character.cartel.add_service(entry)
        for entry in security:
            character.cartel.add_security(entry)
        if corp:
            character.cartel.found_micro_corp()
        cls._log_rules(character, table, corp)
        if total:
            character.log(f"Cartel acquisitions: {total} assets, "
                          f"{character.cartel.monthly_maintenance()} a month "
                          "in Maintenance")

    @staticmethod
    def _log_rules(character, table: dict, corp: bool) -> None:
        """The chapter's spending rules, on the sheet with the character."""
        retainer = table["retainers"]
        income = table["micro_corp"]
        character.log(f"Bribery (Cartel): {table['bribery']['rule']}")
        character.log(f"Retainers: Cost {retainer['base_cost']} + "
                      f"{retainer['cost_per_expertise']} per Expertise rank, "
                      f"Restriction {retainer['base_restriction']}, "
                      f"Maintenance {retainer['maintenance']}")
        if corp:
            character.log(f"Micro-corp: {income['profitability_test']} Test each "
                          f"month, {income['income_per_success']} levels of "
                          f"income per success "
                          f"(+{income['momentum_income']} with Momentum)")

    @staticmethod
    def _spend(character, cost: int) -> None:
        """Pay an acquisition out of the assets the character holds."""
        available = len(character.asset_notes)
        if cost > available:
            raise DecisionError(f"Not enough assets: {cost} needed, "
                                f"{available} held")
        del character.asset_notes[available - cost:]
        character.cartel.assets_spent += cost

    @staticmethod
    def _picked(choices: dict, specs: dict, name: str,
                options: dict[str, dict]) -> list[dict]:
        """The rows behind a multi-select answer."""
        spec = specs.get(name)
        if spec is None:
            return []
        values = choices.get(name) or []
        if isinstance(values, str):
            values = [values]
        for value in values:
            if value not in spec.get("options", []) or value not in options:
                raise DecisionError(f"Invalid choice for {name}: {value}")
        return [options[value] for value in values]

    @staticmethod
    def _chosen(choices: dict, specs: dict, name: str) -> str:
        spec = specs.get(name)
        if spec is None:
            return ""
        value = choices.get(name) or ""
        if value not in spec.get("options", []):
            raise DecisionError(f"Invalid choice for {name}: {value}")
        return value
