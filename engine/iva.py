"""IVA period liquidation, credit carry-forward, and nominal payment dates.

Supported timing is deliberately narrow: sales use the invoice issue date and
purchases use the expense document date. Advances, registration-date timing,
reverse-charge purchases, credit notes, refunds, and December acconto are not
implemented.
"""

from calendar import monthrange
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from engine.models import (
    DocumentKind,
    DocumentStatus,
    Expense,
    Invoice,
    RecordType,
)
from engine.money import parse_rate, round_decimal_cents
from engine.rules import IvaRules
from engine.trace import Trace, TraceLine


class IvaCalculationError(ValueError):
    """Raised when IVA inputs or periods cannot be supported."""


class IvaPeriodicity(StrEnum):
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"


@dataclass(frozen=True, slots=True)
class IvaMovement:
    period_start: date
    period_end: date
    movement_date: date
    output_iva_cents: int
    input_iva_cents: int
    record_type: RecordType
    source_ref: str

    def __post_init__(self) -> None:
        if self.period_end < self.period_start:
            raise ValueError("IVA period end cannot precede start")
        for field_name, value in (
            ("output_iva_cents", self.output_iva_cents),
            ("input_iva_cents", self.input_iva_cents),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field_name} must be non-negative integer cents")


@dataclass(frozen=True, slots=True)
class IvaLiquidation:
    period_start: date
    period_end: date
    due_date: date
    output_iva_cents: int
    input_iva_cents: int
    opening_credit_cents: int
    credit_used_cents: int
    debit_before_interest_cents: int
    interest_cents: int
    amount_due_cents: int
    closing_credit_cents: int
    trace: Trace

    def __post_init__(self) -> None:
        values = (
            self.output_iva_cents,
            self.input_iva_cents,
            self.opening_credit_cents,
            self.credit_used_cents,
            self.debit_before_interest_cents,
            self.interest_cents,
            self.amount_due_cents,
            self.closing_credit_cents,
        )
        if any(
            isinstance(value, bool) or not isinstance(value, int) or value < 0 for value in values
        ):
            raise ValueError("IVA liquidation amounts must be non-negative integer cents")
        if self.amount_due_cents != self.debit_before_interest_cents + self.interest_cents:
            raise ValueError("IVA amount due must equal debit plus interest")


@dataclass(frozen=True, slots=True)
class IvaProjection:
    tax_year: int
    periodicity: IvaPeriodicity
    periodicity_eligibility_confirmed: bool
    opening_credit_cents: int
    liquidations: tuple[IvaLiquidation, ...]
    closing_credit_cents: int
    trace: Trace
    warnings: tuple[str, ...]


def _month_start(value: date) -> date:
    return date(value.year, value.month, 1)


def _month_end(value: date) -> date:
    return date(value.year, value.month, monthrange(value.year, value.month)[1])


def _add_months(year: int, month: int, months: int) -> tuple[int, int]:
    index = year * 12 + month - 1 + months
    return index // 12, index % 12 + 1


def _period_bounds(value: date, periodicity: IvaPeriodicity) -> tuple[date, date]:
    if periodicity is IvaPeriodicity.MONTHLY:
        return _month_start(value), _month_end(value)
    quarter_start_month = ((value.month - 1) // 3) * 3 + 1
    start = date(value.year, quarter_start_month, 1)
    end_year, end_month = _add_months(value.year, quarter_start_month, 2)
    return start, _month_end(date(end_year, end_month, 1))


def _generate_periods(
    horizon_start: date, horizon_end: date, periodicity: IvaPeriodicity
) -> tuple[tuple[date, date], ...]:
    if horizon_end < horizon_start:
        raise IvaCalculationError("IVA horizon_end cannot precede horizon_start")
    periods: list[tuple[date, date]] = []
    cursor = _period_bounds(horizon_start, periodicity)[0]
    while cursor <= horizon_end:
        start, end = _period_bounds(cursor, periodicity)
        periods.append((start, end))
        next_month = start.month + (1 if periodicity is IvaPeriodicity.MONTHLY else 3)
        year, month = _add_months(start.year, start.month, next_month - start.month)
        cursor = date(year, month, 1)
    return tuple(periods)


def build_iva_movements(
    *,
    invoices: Iterable[Invoice],
    expenses: Iterable[Expense],
    horizon_start: date,
    horizon_end: date,
    periodicity: IvaPeriodicity,
    includes_forecast: bool,
) -> tuple[IvaMovement, ...]:
    """Build sourced IVA movements using the explicitly supported timing basis."""
    _generate_periods(horizon_start, horizon_end, periodicity)
    movements: list[IvaMovement] = []

    for invoice in invoices:
        if invoice.document_kind is DocumentKind.CREDIT_NOTE:
            raise IvaCalculationError("credit-note IVA treatment is not supported by this engine")
        if invoice.status is DocumentStatus.CANCELLED:
            continue
        if invoice.record_type is RecordType.FORECAST and not includes_forecast:
            continue
        if invoice.record_type is RecordType.ACTUAL and invoice.status is DocumentStatus.DRAFT:
            continue
        if invoice.issue_date is None:
            raise IvaCalculationError(
                f"invoice {invoice.id or 'unsaved'} requires issue_date for IVA timing"
            )
        if not horizon_start <= invoice.issue_date <= horizon_end:
            continue
        period_start, period_end = _period_bounds(invoice.issue_date, periodicity)
        movements.append(
            IvaMovement(
                period_start=period_start,
                period_end=period_end,
                movement_date=invoice.issue_date,
                output_iva_cents=invoice.iva_total_cents,
                input_iva_cents=0,
                record_type=invoice.record_type,
                source_ref=f"invoice:{invoice.id or 'unsaved'}",
            )
        )

    for expense in expenses:
        if expense.record_type is RecordType.FORECAST and not includes_forecast:
            continue
        if expense.document_date is None:
            raise IvaCalculationError(
                f"expense {expense.id or 'unsaved'} requires document_date for IVA timing"
            )
        if not horizon_start <= expense.document_date <= horizon_end:
            continue
        period_start, period_end = _period_bounds(expense.document_date, periodicity)
        recoverable = round_decimal_cents(
            Decimal(expense.iva_cents)
            * parse_rate(expense.iva_detraibile_pct, field="iva_detraibile_pct")
            / 100,
            field="recoverable IVA",
        )
        movements.append(
            IvaMovement(
                period_start=period_start,
                period_end=period_end,
                movement_date=expense.document_date,
                output_iva_cents=0,
                input_iva_cents=recoverable,
                record_type=expense.record_type,
                source_ref=f"expense:{expense.id or 'unsaved'}",
            )
        )

    return tuple(
        sorted(
            movements,
            key=lambda movement: (
                movement.movement_date,
                movement.source_ref,
                movement.output_iva_cents,
                movement.input_iva_cents,
            ),
        )
    )


def _due_date(
    period_start: date,
    periodicity: IvaPeriodicity,
    rules: IvaRules,
) -> date:
    if periodicity is IvaPeriodicity.MONTHLY:
        year, month = _add_months(period_start.year, period_start.month, 1)
        day = min(rules.monthly_due_day, monthrange(year, month)[1])
        return date(year, month, day)
    quarter = (period_start.month - 1) // 3 + 1
    deadline = next(
        deadline for deadline in rules.quarterly_deadlines if deadline.quarter == quarter
    )
    year, month = _add_months(
        period_start.year,
        period_start.month,
        (3 - (period_start.month - 1) % 3) + deadline.months_after_period_end - 1,
    )
    day = min(deadline.due_day, monthrange(year, month)[1])
    return date(year, month, day)


def calculate_iva(
    *,
    tax_year: int,
    periodicity: IvaPeriodicity,
    horizon_start: date,
    horizon_end: date,
    movements: Iterable[IvaMovement],
    rules: IvaRules,
    opening_credit_cents: int,
    periodicity_eligibility_confirmed: bool,
) -> IvaProjection:
    """Liquidate IVA periods, carrying credits and applying quarterly interest."""
    if periodicity_eligibility_confirmed is not True:
        raise IvaCalculationError(
            "IVA periodicity eligibility must be explicitly confirmed against prior-year turnover"
        )
    if isinstance(opening_credit_cents, bool) or not isinstance(opening_credit_cents, int):
        raise IvaCalculationError("opening_credit_cents must be an integer")
    if opening_credit_cents < 0:
        raise IvaCalculationError("opening_credit_cents cannot be negative")
    periods = _generate_periods(horizon_start, horizon_end, periodicity)
    period_lookup = set(periods)
    movement_list = tuple(movements)
    for movement in movement_list:
        if (movement.period_start, movement.period_end) not in period_lookup:
            raise IvaCalculationError(
                f"IVA movement period {movement.period_start}..{movement.period_end} "
                "does not align with the selected periodicity and horizon"
            )

    credit = opening_credit_cents
    liquidations: list[IvaLiquidation] = []
    trace = Trace(f"{tax_year} IVA liquidations")
    for period_start, period_end in periods:
        period_movements = [
            movement
            for movement in movement_list
            if movement.period_start == period_start and movement.period_end == period_end
        ]
        output_iva = sum(movement.output_iva_cents for movement in period_movements)
        input_iva = sum(movement.input_iva_cents for movement in period_movements)
        net = output_iva - input_iva
        opening_credit = credit
        if net >= 0:
            credit_used = min(opening_credit, net)
            debit = net - credit_used
            closing_credit = opening_credit - credit_used
        else:
            credit_used = 0
            debit = 0
            closing_credit = opening_credit - net
        interest = 0
        if periodicity is IvaPeriodicity.QUARTERLY and debit > 0:
            interest = round_decimal_cents(
                Decimal(debit) * parse_rate(rules.quarterly_interest_pct) / 100,
                field="IVA quarterly interest",
            )
        amount_due = debit + interest
        credit = closing_credit
        due_date = _due_date(period_start, periodicity, rules)
        period_trace = Trace(
            f"IVA {period_start.isoformat()}..{period_end.isoformat()}",
            lines=(
                TraceLine(
                    label="Output IVA",
                    formula="sum of supported invoice-line output IVA",
                    amount_cents=output_iva,
                    input_refs=tuple(
                        movement.source_ref
                        for movement in period_movements
                        if movement.output_iva_cents
                    ),
                    rule_refs=("iva.periodicity_and_deadlines",),
                ),
                TraceLine(
                    label="Recoverable input IVA",
                    formula="sum of recoverable expense IVA",
                    amount_cents=input_iva,
                    input_refs=tuple(
                        movement.source_ref
                        for movement in period_movements
                        if movement.input_iva_cents
                    ),
                    rule_refs=("iva.periodicity_and_deadlines",),
                ),
                TraceLine(
                    label="Opening credit",
                    formula="IVA credit carried from the preceding period",
                    amount_cents=opening_credit,
                    rule_refs=("iva.credit_carry_forward_or_refund",),
                ),
                TraceLine(
                    label="IVA balance due",
                    formula="output - input - opening credit; credit carried otherwise",
                    amount_cents=amount_due,
                    rule_refs=(
                        "iva.periodicity_and_deadlines",
                        "iva.credit_carry_forward_or_refund",
                    ),
                ),
            ),
        )
        liquidations.append(
            IvaLiquidation(
                period_start=period_start,
                period_end=period_end,
                due_date=due_date,
                output_iva_cents=output_iva,
                input_iva_cents=input_iva,
                opening_credit_cents=opening_credit,
                credit_used_cents=credit_used,
                debit_before_interest_cents=debit,
                interest_cents=interest,
                amount_due_cents=amount_due,
                closing_credit_cents=closing_credit,
                trace=period_trace,
            )
        )
        trace = trace.add(
            TraceLine(
                label=f"IVA due {period_start.isoformat()}..{period_end.isoformat()}",
                formula="period liquidation, credit carry-forward, and quarterly interest",
                amount_cents=amount_due,
                input_refs=(period_start.isoformat(), period_end.isoformat()),
                rule_refs=(
                    "iva.periodicity_and_deadlines",
                    "iva.credit_carry_forward_or_refund",
                ),
            )
        )

    warning_list = [
        "IVA timing is limited to invoice issue date for sales and document date for purchases.",
        "Advances, registration-date timing, reverse-charge purchases, and "
        "credit notes are unsupported.",
        "IVA payment dates are nominal; weekend/holiday extensions are not applied.",
        "December IVA acconto, annual return, refunds, and actual F24 payments are not included.",
        "Periodicity eligibility is the caller's explicit assumption; "
        "thresholds are not re-evaluated.",
    ]
    if rules.unconfirmed_rule_ids:
        warning_list.append(
            "IVA rules pending professional confirmation: " + ", ".join(rules.unconfirmed_rule_ids)
        )
    warnings = tuple(warning_list)
    trace = Trace(trace.title, trace.lines, warnings=warnings)
    return IvaProjection(
        tax_year=tax_year,
        periodicity=periodicity,
        periodicity_eligibility_confirmed=True,
        opening_credit_cents=opening_credit_cents,
        liquidations=tuple(liquidations),
        closing_credit_cents=credit,
        trace=trace,
        warnings=warnings,
    )
