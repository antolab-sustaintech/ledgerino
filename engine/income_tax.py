"""IRPEF progressive tax and self-employment detrazione calculations."""

from dataclasses import dataclass
from decimal import Decimal

from engine.money import parse_rate, round_decimal_cents
from engine.rules import IrpefRules, SelfEmploymentDetrazione
from engine.trace import Trace, TraceLine


class IrpefCalculationError(ValueError):
    """Raised when IRPEF cannot be calculated for the supplied input."""


class UnsupportedHighIncomeError(IrpefCalculationError):
    """Raised when income exceeds the reviewed high-income support boundary."""


@dataclass(frozen=True, slots=True)
class IrpefCalculation:
    taxable_income_cents: int
    gross_tax_cents: int
    calculated_detrazione_cents: int
    applied_detrazione_cents: int
    net_tax_cents: int
    trace: Trace


def _round_cents(value: Decimal) -> int:
    return round_decimal_cents(value, field="IRPEF amount")


def calculate_self_employment_detrazione(
    income_cents: int,
    rules: SelfEmploymentDetrazione,
) -> int:
    """Calculate the art. 13(5) TUIR phase-out using sourced parameters."""
    if isinstance(income_cents, bool) or income_cents < 0:
        raise IrpefCalculationError("income_cents must be non-negative integer cents")
    if income_cents <= rules.full_income_limit_cents:
        return rules.full_detraction_cents
    if income_cents <= rules.first_phaseout_limit_cents:
        remaining = Decimal(rules.first_phaseout_limit_cents - income_cents)
        span = Decimal(rules.first_phaseout_limit_cents - rules.full_income_limit_cents)
        reduction = (
            Decimal(rules.full_detraction_cents - rules.phaseout_base_cents) * remaining / span
        )
        return _round_cents(Decimal(rules.phaseout_base_cents) + reduction)
    if income_cents <= rules.second_phaseout_limit_cents:
        remaining = Decimal(rules.second_phaseout_limit_cents - income_cents)
        span = Decimal(rules.second_phaseout_limit_cents - rules.first_phaseout_limit_cents)
        return _round_cents(Decimal(rules.phaseout_base_cents) * remaining / span)
    return 0


def calculate_irpef(taxable_income_cents: int, rules: IrpefRules) -> IrpefCalculation:
    """Calculate gross, detrazione, and net IRPEF without addizionali or credits."""
    if isinstance(taxable_income_cents, bool) or taxable_income_cents < 0:
        raise IrpefCalculationError("taxable_income_cents must be non-negative")
    if taxable_income_cents > rules.max_supported_income_cents:
        raise UnsupportedHighIncomeError(
            "IRPEF above EUR 200,000 requires the high-income sterilisation rule, "
            "which is deliberately unsupported until reviewed"
        )

    trace = Trace("IRPEF calculation")
    gross_tax_cents = 0
    lower_bound = 0
    for bracket in rules.brackets:
        if taxable_income_cents <= lower_bound:
            break
        upper_bound = (
            taxable_income_cents
            if bracket.up_to_cents is None
            else min(taxable_income_cents, bracket.up_to_cents)
        )
        portion = max(0, upper_bound - lower_bound)
        if portion:
            bracket_tax = _round_cents(Decimal(portion) * parse_rate(bracket.rate_pct) / 100)
            gross_tax_cents += bracket_tax
            trace = trace.add(
                TraceLine(
                    label=f"IRPEF bracket {bracket.rate_pct}%",
                    formula=f"{portion} cents x {bracket.rate_pct}% (rounded to cents)",
                    amount_cents=bracket_tax,
                    input_refs=("taxable_income_cents",),
                    rule_refs=("irpef.brackets",),
                )
            )
        lower_bound = bracket.up_to_cents or taxable_income_cents

    calculated_detrazione = calculate_self_employment_detrazione(
        taxable_income_cents, rules.detrazione
    )
    applied_detrazione = min(gross_tax_cents, calculated_detrazione)
    net_tax = gross_tax_cents - applied_detrazione
    trace = trace.add(
        TraceLine(
            label="Self-employment detrazione",
            formula="art. 13(5) TUIR phase-out from sourced parameters",
            amount_cents=calculated_detrazione,
            input_refs=("taxable_income_cents",),
            rule_refs=("irpef.detrazioni",),
        )
    ).add(
        TraceLine(
            label="IRPEF net of self-employment detrazione",
            formula="gross IRPEF - detrazione applied (not below zero)",
            amount_cents=net_tax,
            input_refs=("irpef:gross",),
            rule_refs=("irpef.brackets", "irpef.detrazioni"),
        )
    )
    return IrpefCalculation(
        taxable_income_cents=taxable_income_cents,
        gross_tax_cents=gross_tax_cents,
        calculated_detrazione_cents=calculated_detrazione,
        applied_detrazione_cents=applied_detrazione,
        net_tax_cents=net_tax,
        trace=trace,
    )
