"""Load typed tax rules from the source registry.

This is an I/O boundary. The pure engine receives only immutable typed values.
"""

from pathlib import Path

from engine.rules import IvaRules, TaxCoreRules, parse_iva_rules, parse_tax_core_rules
from tools.rules_audit import load_registry

ROOT = Path(__file__).resolve().parent


class RulebookLoadError(ValueError):
    """Raised when a requested tax-year rulebook cannot be activated."""


def _values_and_statuses(year: int, root: str | Path) -> tuple[dict, dict]:
    registry = load_registry(Path(root) / "rules" / f"{year}.yaml", year)
    values = {rule_id: rule.value for rule_id, rule in registry.rules.items()}
    statuses = {rule_id: rule.status for rule_id, rule in registry.rules.items()}
    return values, statuses


def load_tax_core_rules(year: int, root: str | Path = ROOT) -> TaxCoreRules:
    values, statuses = _values_and_statuses(year, root)
    return parse_tax_core_rules(year, values, statuses)


def load_iva_rules(year: int, root: str | Path = ROOT) -> IvaRules:
    values, statuses = _values_and_statuses(year, root)
    return parse_iva_rules(year, values, statuses)
