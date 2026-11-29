from datetime import date
from decimal import Decimal

import pytest

from engine.iva import (
    IvaCalculationError,
    IvaPeriodicity,
    build_iva_movements,
    calculate_iva,
)
from engine.models import (
    AssetTreatment,
    DocumentKind,
    DocumentStatus,
    Expense,
    Invoice,
    InvoiceLine,
    InvoiceTreatment,
    RecordType,
)
from rulebook import load_iva_rules


@pytest.fixture(scope="module")
def rules():
    return load_iva_rules(2026)


def invoice(
    *,
    when: date | None,
    net: int,
    iva: int,
    record_type: RecordType = RecordType.ACTUAL,
    status: DocumentStatus = DocumentStatus.ISSUED,
    treatment: InvoiceTreatment = InvoiceTreatment.DOMESTIC,
    invoice_id: int = 1,
) -> Invoice:
    return Invoice(
        id=invoice_id,
        counterparty_id=1,
        record_type=record_type,
        document_kind=DocumentKind.INVOICE,
        treatment=treatment,
        status=status,
        issue_date=when,
        lines=(
            InvoiceLine(
                line_number=1,
                description="Services",
                net_cents=net,
                iva_rate_pct=Decimal("22") if iva else Decimal("0"),
                iva_cents=iva,
                iva_nature_code="N2.2" if iva == 0 else None,
            ),
        ),
        total_cents=net + iva,
    )


def expense(
    *,
    when: date | None,
    iva: int,
    recoverable_pct: str,
    record_type: RecordType = RecordType.ACTUAL,
    expense_id: int = 1,
) -> Expense:
    return Expense(
        id=expense_id,
        supplier_name="Supplier",
        category_key="software_saas",
        record_type=record_type,
        document_date=when,
        taxable_amount_cents=100_000,
        iva_cents=iva,
        total_cents=100_000 + iva,
        iva_detraibile_pct=Decimal(recoverable_pct),
        deducibile_pct=Decimal("100"),
        asset_treatment=AssetTreatment.EXPENSE,
    )


def test_supported_invoice_and_expense_build_sourced_movements(rules) -> None:
    movements = build_iva_movements(
        invoices=(invoice(when=date(2026, 1, 15), net=100_000, iva=22_000),),
        expenses=(expense(when=date(2026, 1, 20), iva=22_000, recoverable_pct="50"),),
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 12, 31),
        periodicity=IvaPeriodicity.MONTHLY,
        includes_forecast=False,
    )
    assert [(movement.output_iva_cents, movement.input_iva_cents) for movement in movements] == [
        (22_000, 0),
        (0, 11_000),
    ]
    assert movements[0].period_start == date(2026, 1, 1)
    assert movements[1].source_ref == "expense:1"


def test_build_movements_filters_actual_and_forecast(rules) -> None:
    movements = build_iva_movements(
        invoices=(
            invoice(when=date(2026, 1, 15), net=100_000, iva=22_000),
            invoice(
                when=date(2026, 2, 15),
                net=100_000,
                iva=22_000,
                record_type=RecordType.FORECAST,
                status=DocumentStatus.PLANNED,
                invoice_id=2,
            ),
        ),
        expenses=(),
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 12, 31),
        periodicity=IvaPeriodicity.MONTHLY,
        includes_forecast=False,
    )
    assert len(movements) == 1
    assert movements[0].record_type is RecordType.ACTUAL


def test_eu_b2b_invoice_with_no_iva_creates_no_output_iva() -> None:
    movements = build_iva_movements(
        invoices=(
            invoice(
                when=date(2026, 1, 15),
                net=100_000,
                iva=0,
                treatment=InvoiceTreatment.EU_B2B_SERVICES,
            ),
        ),
        expenses=(),
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 1, 31),
        periodicity=IvaPeriodicity.MONTHLY,
        includes_forecast=False,
    )
    assert movements[0].output_iva_cents == 0


def test_missing_iva_timing_date_is_rejected() -> None:
    with pytest.raises(IvaCalculationError, match="issue_date"):
        build_iva_movements(
            invoices=(
                invoice(
                    when=None,
                    net=100_000,
                    iva=22_000,
                    record_type=RecordType.FORECAST,
                    status=DocumentStatus.PLANNED,
                ),
            ),
            expenses=(),
            horizon_start=date(2026, 1, 1),
            horizon_end=date(2026, 1, 31),
            periodicity=IvaPeriodicity.MONTHLY,
            includes_forecast=True,
        )
    with pytest.raises(IvaCalculationError, match="document_date"):
        build_iva_movements(
            invoices=(),
            expenses=(expense(when=None, iva=22_000, recoverable_pct="50"),),
            horizon_start=date(2026, 1, 1),
            horizon_end=date(2026, 1, 31),
            periodicity=IvaPeriodicity.MONTHLY,
            includes_forecast=False,
        )


def test_monthly_liquidation_carries_credit(rules) -> None:
    movements = build_iva_movements(
        invoices=(
            invoice(when=date(2026, 1, 15), net=100_000, iva=22_000, invoice_id=1),
            invoice(when=date(2026, 3, 15), net=45_455, iva=10_000, invoice_id=2),
        ),
        expenses=(expense(when=date(2026, 2, 10), iva=90_909, recoverable_pct="22"),),
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 3, 31),
        periodicity=IvaPeriodicity.MONTHLY,
        includes_forecast=False,
    )
    projection = calculate_iva(
        tax_year=2026,
        periodicity=IvaPeriodicity.MONTHLY,
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 3, 31),
        movements=movements,
        rules=rules,
        opening_credit_cents=0,
        periodicity_eligibility_confirmed=True,
    )
    assert [item.amount_due_cents for item in projection.liquidations] == [22_000, 0, 0]
    assert [item.closing_credit_cents for item in projection.liquidations] == [
        0,
        20_000,
        10_000,
    ]
    assert [item.due_date for item in projection.liquidations] == [
        date(2026, 2, 16),
        date(2026, 3, 16),
        date(2026, 4, 16),
    ]
    assert projection.closing_credit_cents == 10_000


def test_quarterly_liquidation_applies_interest_and_deadlines(rules) -> None:
    movements = build_iva_movements(
        invoices=(
            invoice(when=date(2026, 1, 15), net=1_000_000, iva=220_000, invoice_id=1),
            invoice(when=date(2026, 4, 15), net=100_000, iva=22_000, invoice_id=2),
            invoice(when=date(2026, 10, 15), net=500_000, iva=110_000, invoice_id=3),
        ),
        expenses=(expense(when=date(2026, 5, 10), iva=1_000_000, recoverable_pct="100"),),
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 12, 31),
        periodicity=IvaPeriodicity.QUARTERLY,
        includes_forecast=False,
    )
    projection = calculate_iva(
        tax_year=2026,
        periodicity=IvaPeriodicity.QUARTERLY,
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 12, 31),
        movements=movements,
        rules=rules,
        opening_credit_cents=0,
        periodicity_eligibility_confirmed=True,
    )
    assert [item.amount_due_cents for item in projection.liquidations] == [
        222_200,
        0,
        0,
        0,
    ]
    assert [item.interest_cents for item in projection.liquidations] == [2_200, 0, 0, 0]
    assert projection.closing_credit_cents == 868_000
    assert [item.due_date for item in projection.liquidations] == [
        date(2026, 5, 16),
        date(2026, 8, 20),
        date(2026, 11, 16),
        date(2027, 3, 16),
    ]


def test_opening_credit_reduces_debit_without_refund(rules) -> None:
    movements = build_iva_movements(
        invoices=(invoice(when=date(2026, 1, 15), net=100_000, iva=22_000),),
        expenses=(),
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 1, 31),
        periodicity=IvaPeriodicity.MONTHLY,
        includes_forecast=False,
    )
    projection = calculate_iva(
        tax_year=2026,
        periodicity=IvaPeriodicity.MONTHLY,
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 1, 31),
        movements=movements,
        rules=rules,
        opening_credit_cents=10_000,
        periodicity_eligibility_confirmed=True,
    )
    liquidation = projection.liquidations[0]
    assert liquidation.credit_used_cents == 10_000
    assert liquidation.amount_due_cents == 12_000
    assert projection.warnings[3] == (
        "December IVA acconto, annual return, refunds, and actual F24 payments are not included."
    )


def test_inconsistent_movement_period_is_rejected(rules) -> None:
    movements = build_iva_movements(
        invoices=(invoice(when=date(2026, 1, 15), net=100_000, iva=22_000),),
        expenses=(),
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 1, 31),
        periodicity=IvaPeriodicity.MONTHLY,
        includes_forecast=False,
    )
    with pytest.raises(IvaCalculationError, match="does not align"):
        calculate_iva(
            tax_year=2026,
            periodicity=IvaPeriodicity.QUARTERLY,
            horizon_start=date(2026, 1, 1),
            horizon_end=date(2026, 3, 31),
            movements=movements,
            rules=rules,
            opening_credit_cents=0,
            periodicity_eligibility_confirmed=True,
        )


def test_periodicity_eligibility_must_be_explicitly_confirmed(rules) -> None:
    with pytest.raises(IvaCalculationError, match="eligibility"):
        calculate_iva(
            tax_year=2026,
            periodicity=IvaPeriodicity.QUARTERLY,
            horizon_start=date(2026, 1, 1),
            horizon_end=date(2026, 3, 31),
            movements=(),
            rules=rules,
            opening_credit_cents=0,
            periodicity_eligibility_confirmed=False,
        )


def test_negative_opening_credit_is_rejected(rules) -> None:
    with pytest.raises(IvaCalculationError, match="cannot be negative"):
        calculate_iva(
            tax_year=2026,
            periodicity=IvaPeriodicity.MONTHLY,
            horizon_start=date(2026, 1, 1),
            horizon_end=date(2026, 1, 31),
            movements=(),
            rules=rules,
            opening_credit_cents=-1,
            periodicity_eligibility_confirmed=True,
        )
