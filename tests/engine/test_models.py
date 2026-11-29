from datetime import date
from decimal import Decimal

import pytest

from engine.models import (
    DocumentKind,
    FixedCostSchedule,
    Invoice,
    InvoiceLine,
    InvoiceTreatment,
    Receipt,
    RecordType,
    Recurrence,
    TaxInputStatus,
    TaxKind,
    TaxPayment,
    TaxRecordType,
    YearTaxInput,
)
from engine.trace import Trace, TraceLine


def make_line(**overrides: object) -> InvoiceLine:
    values: dict[str, object] = {
        "line_number": 1,
        "description": "Consulting",
        "net_cents": 100_000,
        "iva_rate_pct": Decimal("22"),
        "iva_cents": 22_000,
        "iva_nature_code": None,
    }
    values.update(overrides)
    return InvoiceLine(**values)  # type: ignore[arg-type]


def test_invoice_reconciles_components_and_requires_lines() -> None:
    invoice = Invoice(
        counterparty_id=1,
        record_type=RecordType.ACTUAL,
        document_kind=DocumentKind.INVOICE,
        treatment=InvoiceTreatment.DOMESTIC,
        lines=(make_line(),),
        cassa_rivalsa_cents=4_000,
        bollo_cents=200,
        ritenuta_cents=20_000,
        total_cents=126_200,
    )
    assert invoice.iva_total_cents == 22_000

    with pytest.raises(ValueError, match="does not reconcile"):
        Invoice(
            counterparty_id=1,
            record_type=RecordType.ACTUAL,
            document_kind=DocumentKind.INVOICE,
            treatment=InvoiceTreatment.DOMESTIC,
            lines=(make_line(),),
            total_cents=1,
        )

    with pytest.raises(ValueError, match="at least one line"):
        Invoice(
            counterparty_id=1,
            record_type=RecordType.ACTUAL,
            document_kind=DocumentKind.INVOICE,
            treatment=InvoiceTreatment.DOMESTIC,
            lines=(),
        )


def test_invoice_rate_is_exact_and_bounded() -> None:
    with pytest.raises(ValueError, match="between 0 and 100"):
        make_line(iva_rate_pct=Decimal("101"))


def test_receipt_must_allocate_a_positive_amount() -> None:
    receipt = Receipt(
        invoice_id=1,
        receipt_date=date(2026, 11, 28),
        cash_received_cents=80_000,
        tax_withheld_cents=20_000,
        record_type=RecordType.ACTUAL,
    )
    assert receipt.allocated_cents == 100_000
    with pytest.raises(ValueError, match="positive"):
        Receipt(
            invoice_id=1,
            receipt_date=date(2026, 11, 28),
            cash_received_cents=0,
            tax_withheld_cents=0,
            record_type=RecordType.ACTUAL,
        )


def test_fixed_cost_recurrence_has_structural_fields() -> None:
    with pytest.raises(ValueError, match="yearly schedules"):
        FixedCostSchedule(
            label="Insurance",
            category_key="insurance",
            amount_cents=50_000,
            recurrence=Recurrence.YEARLY,
            start_date=date(2027, 1, 1),
            record_type=RecordType.FORECAST,
            day_of_month=15,
        )

    schedule = FixedCostSchedule(
        label="Rent",
        category_key="coworking",
        amount_cents=50_000,
        recurrence=Recurrence.MONTHLY,
        start_date=date(2027, 1, 1),
        record_type=RecordType.FORECAST,
        day_of_month=1,
    )
    assert schedule.recurrence is Recurrence.MONTHLY


def test_tax_payment_distinguishes_actual_and_manual_forecast() -> None:
    with pytest.raises(ValueError, match="actual tax payments require payment_date"):
        TaxPayment(
            tax_kind=TaxKind.IRPEF,
            due_date=date(2027, 6, 30),
            amount_cents=1_000,
            record_type=TaxRecordType.ACTUAL,
        )
    with pytest.raises(ValueError, match="use due_date"):
        TaxPayment(
            tax_kind=TaxKind.IRPEF,
            due_date=date(2027, 6, 30),
            amount_cents=1_000,
            record_type=TaxRecordType.MANUAL_FORECAST,
            payment_date=date(2027, 6, 30),
        )


def test_year_tax_input_preserves_missing_versus_explicit_zero() -> None:
    missing = YearTaxInput(
        tax_year=2027,
        other_taxable_income_cents=None,
        other_credits_cents=None,
        status=TaxInputStatus.MISSING,
    )
    assert missing.other_taxable_income_cents is None

    confirmed_zero = YearTaxInput(
        tax_year=2027,
        other_taxable_income_cents=0,
        other_credits_cents=0,
        status=TaxInputStatus.PROFESSIONAL_CONFIRMED,
    )
    assert confirmed_zero.other_taxable_income_cents == 0

    with pytest.raises(ValueError, match="explicit amounts"):
        YearTaxInput(
            tax_year=2027,
            other_taxable_income_cents=0,
            other_credits_cents=None,
            status=TaxInputStatus.PROFESSIONAL_CONFIRMED,
        )


def test_trace_preserves_order_and_warnings() -> None:
    trace = Trace("Invoice cash")
    trace = trace.add(
        TraceLine(
            label="Customer cash",
            formula="gross - withheld",
            amount_cents=80_000,
            input_refs=("invoice:1", "receipt:2"),
            rule_refs=("ritenuta.applicability_and_base",),
        )
    )
    trace = trace.warn("A material rule is provisional")
    assert trace.lines[0].amount_cents == 80_000
    assert trace.warnings == ("A material rule is provisional",)

    with pytest.raises(ValueError, match="integer cents"):
        TraceLine(label="Bad", formula="float", amount_cents=1.5)  # type: ignore[arg-type]
