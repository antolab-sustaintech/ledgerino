"""Gestione Separata contribution calculation for professionals."""

from dataclasses import dataclass
from decimal import Decimal

from engine.money import parse_rate, round_decimal_cents
from engine.rules import InpsRules
from engine.trace import Trace, TraceLine


class InpsCalculationError(ValueError):
    """Raised when an INPS contribution cannot be calculated."""


@dataclass(frozen=True, slots=True)
class InpsCalculation:
    professional_income_cents: int
    contribution_base_cents: int
    rate_pct: Decimal
    contribution_cents: int
    irpef_deductible: bool
    trace: Trace


def calculate_inps(
    professional_income_cents: int,
    rules: InpsRules,
) -> InpsCalculation:
    """Apply the sourced professional rate up to the reviewed ceiling."""
    if isinstance(professional_income_cents, bool) or professional_income_cents < 0:
        raise InpsCalculationError("professional_income_cents must be non-negative")
    contribution_base = min(professional_income_cents, rules.ceiling_cents)
    contribution = round_decimal_cents(
        Decimal(contribution_base) * parse_rate(rules.rate_pct) / 100,
        field="INPS contribution",
    )
    trace = (
        Trace("INPS Gestione Separata calculation")
        .add(
            TraceLine(
                label="Contribution base",
                formula="min(professional income, sourced annual ceiling)",
                amount_cents=contribution_base,
                input_refs=("professional_income_cents",),
                rule_refs=("inps.gestione_separata",),
            )
        )
        .add(
            TraceLine(
                label="INPS Gestione Separata contribution",
                formula=f"{contribution_base} cents x {rules.rate_pct}%",
                amount_cents=contribution,
                input_refs=("professional_income_cents",),
                rule_refs=("inps.gestione_separata",),
            )
        )
        .warn("Contributions also build pension rights; this is not only a tax cost.")
    )
    return InpsCalculation(
        professional_income_cents=professional_income_cents,
        contribution_base_cents=contribution_base,
        rate_pct=rules.rate_pct,
        contribution_cents=contribution,
        irpef_deductible=rules.irpef_deductible,
        trace=trace,
    )
