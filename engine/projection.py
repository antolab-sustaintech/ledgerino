"""Core annual direct-tax projection: INPS, IRPEF, and self-employment detrazione.

This slice deliberately excludes addizionali, ritenute, credits, acconti/saldi,
and cash dates. It accepts net professional taxable income as a supplied input.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from engine.income_tax import (
    IrpefCalculation,
    calculate_irpef,
)
from engine.inps import InpsCalculation, calculate_inps
from engine.models import Expense, ExpensePayment, Invoice, Receipt
from engine.professional_income import (
    CashBasisIncomePolicy,
    ProfessionalIncomeProjection,
    calculate_professional_income,
)
from engine.rules import TaxCoreRules
from engine.trace import Trace


class CoreProjectionError(ValueError):
    """Raised when the core projection inputs are invalid."""


@dataclass(frozen=True, slots=True)
class CoreTaxProjection:
    tax_year: int
    professional_taxable_income_cents: int
    other_taxable_income_cents: int
    inps: InpsCalculation
    irpef: IrpefCalculation
    total_estimated_taxes_cents: int
    trace: Trace
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LedgerCoreProjection:
    income: ProfessionalIncomeProjection
    taxes: CoreTaxProjection
    trace: Trace
    warnings: tuple[str, ...]


def project_core_taxes(
    *,
    tax_year: int,
    professional_taxable_income_cents: int,
    other_taxable_income_cents: int,
    rules: TaxCoreRules,
) -> CoreTaxProjection:
    """Project INPS and core IRPEF from explicit annual taxable income inputs."""
    if tax_year != rules.tax_year:
        raise CoreProjectionError(
            f"projection year {tax_year} does not match rulebook year {rules.tax_year}"
        )
    for field_name, value in (
        ("professional_taxable_income_cents", professional_taxable_income_cents),
        ("other_taxable_income_cents", other_taxable_income_cents),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise CoreProjectionError(f"{field_name} must be non-negative integer cents")

    total_before_contributions = professional_taxable_income_cents + other_taxable_income_cents
    if total_before_contributions > rules.irpef.max_supported_income_cents:
        raise CoreProjectionError(
            "total income above EUR 200,000 requires the high-income sterilisation "
            "rule, which is not supported until reviewed"
        )

    inps = calculate_inps(professional_taxable_income_cents, rules.inps)
    inps_deduction = inps.contribution_cents if rules.inps.irpef_deductible else 0
    taxable_irpef = max(0, total_before_contributions - inps_deduction)
    irpef = calculate_irpef(taxable_irpef, rules.irpef)
    total_estimated_taxes = inps.contribution_cents + irpef.net_tax_cents

    warnings = [
        "Core estimate only: addizionali regionali and comunali are not included.",
        "Ritenute, credits, acconti, saldi, and tax payment dates are not included.",
        "No estimated unpaid-tax reserve or cash calendar is calculated here.",
        "Only the self-employment detrazione is modelled; confirm other detrazioni with PG.",
        *inps.trace.warnings,
    ]
    if rules.unconfirmed_rule_ids:
        warnings.append(
            "Rules pending professional confirmation: " + ", ".join(rules.unconfirmed_rule_ids)
        )
    trace = Trace(
        f"{tax_year} core direct-tax projection",
        lines=inps.trace.lines + irpef.trace.lines,
        warnings=tuple(warnings),
    )
    return CoreTaxProjection(
        tax_year=tax_year,
        professional_taxable_income_cents=professional_taxable_income_cents,
        other_taxable_income_cents=other_taxable_income_cents,
        inps=inps,
        irpef=irpef,
        total_estimated_taxes_cents=total_estimated_taxes,
        trace=trace,
        warnings=tuple(warnings),
    )


def project_ledger_core_taxes(
    *,
    tax_year: int,
    invoices: Iterable[Invoice],
    receipts: Iterable[Receipt],
    expenses: Iterable[Expense],
    expense_payments: Iterable[ExpensePayment],
    income_policy: CashBasisIncomePolicy,
    includes_forecast: bool,
    other_taxable_income_cents: int,
    rules: TaxCoreRules,
) -> LedgerCoreProjection:
    """Derive cash-basis taxable income and feed it into the core tax projection."""
    income = calculate_professional_income(
        tax_year=tax_year,
        invoices=invoices,
        receipts=receipts,
        expenses=expenses,
        expense_payments=expense_payments,
        policy=income_policy,
        includes_forecast=includes_forecast,
    )
    taxes = project_core_taxes(
        tax_year=tax_year,
        professional_taxable_income_cents=income.taxable_income_cents,
        other_taxable_income_cents=other_taxable_income_cents,
        rules=rules,
    )
    warnings = income.warnings + taxes.warnings
    trace = Trace(
        f"{tax_year} ledger-to-core-tax projection",
        lines=income.trace.lines + taxes.trace.lines,
        warnings=warnings,
    )
    return LedgerCoreProjection(
        income=income,
        taxes=taxes,
        trace=trace,
        warnings=warnings,
    )
