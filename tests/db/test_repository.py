import json
import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from db.connection import connect
from db.migrations import migrate
from db.repo import RecordNotFound, Repository, RepositoryError, UnsupportedCaseError
from engine.models import (
    Assumption,
    Counterparty,
    DocumentKind,
    DocumentStatus,
    Expense,
    ExpensePayment,
    FixedCostSchedule,
    Invoice,
    InvoiceLine,
    InvoiceTreatment,
    OpeningCash,
    OwnerDraw,
    Receipt,
    RecordType,
    Recurrence,
    ReviewStatus,
    Scenario,
    TaxInputStatus,
    TaxKind,
    TaxPayment,
    TaxRecordType,
    VatStatus,
    YearTaxInput,
)


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    connection = connect(tmp_path / "ledger.sqlite3")
    migrate(connection)
    repository = Repository(connection)
    yield repository
    connection.close()


def domestic_customer(repo: Repository) -> Counterparty:
    return repo.add_counterparty(
        Counterparty(name="Italian customer", country_code="IT", is_business=True)
    )


def eu_customer(repo: Repository, **overrides: object) -> Counterparty:
    values: dict[str, object] = {
        "name": "EU customer",
        "country_code": "DE",
        "is_business": True,
        "vat_id": "DE123456789",
        "vat_status": VatStatus.PROVIDED,
    }
    values.update(overrides)
    return repo.add_counterparty(Counterparty(**values))  # type: ignore[arg-type]


def invoice_for(
    counterparty_id: int,
    *,
    total_cents: int | None = None,
    record_type: RecordType = RecordType.ACTUAL,
    status: DocumentStatus = DocumentStatus.ISSUED,
    treatment: InvoiceTreatment = InvoiceTreatment.DOMESTIC,
    treatment_rule_id: str | None = None,
    document_kind: DocumentKind = DocumentKind.INVOICE,
) -> Invoice:
    is_eu = treatment is InvoiceTreatment.EU_B2B_SERVICES
    iva_cents = 0 if is_eu else 22_000
    return Invoice(
        counterparty_id=counterparty_id,
        record_type=record_type,
        document_kind=document_kind,
        document_number="2026-001",
        issue_date=date(2026, 11, 28),
        treatment=treatment,
        treatment_rule_id=treatment_rule_id,
        status=status,
        lines=(
            InvoiceLine(
                line_number=1,
                description="Consulting",
                net_cents=100_000,
                iva_rate_pct=Decimal("0" if is_eu else "22"),
                iva_cents=iva_cents,
                iva_nature_code="N2.2" if is_eu else None,
            ),
        ),
        total_cents=(100_000 if is_eu else 122_000) if total_cents is None else total_cents,
    )


def test_counterparty_and_invoice_round_trip(repo: Repository) -> None:
    customer = domestic_customer(repo)
    stored = repo.add_invoice(invoice_for(customer.id or 0))

    assert stored.id is not None
    loaded = repo.get_invoice(stored.id)
    assert loaded.document_number == "2026-001"
    assert loaded.status is DocumentStatus.ISSUED
    assert loaded.lines[0].iva_rate_pct == Decimal("22")
    assert loaded.total_cents == 122_000
    assert repo.get_counterparty(counterparty_id=customer.id or 0).country_code == "IT"


def test_partial_and_forecast_receipts_are_supported(repo: Repository) -> None:
    customer = domestic_customer(repo)
    invoice = repo.add_invoice(invoice_for(customer.id or 0))

    actual = repo.add_receipt(
        Receipt(
            invoice_id=invoice.id or 0,
            receipt_date=date(2026, 11, 28),
            cash_received_cents=60_000,
            tax_withheld_cents=0,
            record_type=RecordType.ACTUAL,
        )
    )
    forecast = repo.add_receipt(
        Receipt(
            invoice_id=invoice.id or 0,
            receipt_date=date(2026, 12, 15),
            cash_received_cents=62_000,
            tax_withheld_cents=0,
            record_type=RecordType.FORECAST,
        )
    )

    receipts = repo.get_receipts(invoice.id or 0)
    assert [receipt.id for receipt in receipts] == [actual.id, forecast.id]
    assert sum(receipt.allocated_cents for receipt in receipts) == invoice.total_cents
    assert repo.list_receipts() == receipts


def test_receipt_cannot_over_allocate_invoice(repo: Repository) -> None:
    customer = domestic_customer(repo)
    invoice = repo.add_invoice(invoice_for(customer.id or 0))
    repo.add_receipt(
        Receipt(
            invoice_id=invoice.id or 0,
            receipt_date=date(2026, 11, 28),
            cash_received_cents=120_000,
            tax_withheld_cents=0,
            record_type=RecordType.ACTUAL,
        )
    )
    with pytest.raises(RepositoryError, match="exceeds invoice total"):
        repo.add_receipt(
            Receipt(
                invoice_id=invoice.id or 0,
                receipt_date=date(2026, 11, 29),
                cash_received_cents=2_001,
                tax_withheld_cents=0,
                record_type=RecordType.ACTUAL,
            )
        )


def test_actual_receipt_cannot_settle_forecast_invoice(repo: Repository) -> None:
    customer = domestic_customer(repo)
    invoice = repo.add_invoice(
        invoice_for(
            customer.id or 0,
            record_type=RecordType.FORECAST,
            status=DocumentStatus.PLANNED,
        )
    )
    with pytest.raises(RepositoryError, match="actual receipt"):
        repo.add_receipt(
            Receipt(
                invoice_id=invoice.id or 0,
                receipt_date=date(2026, 11, 28),
                cash_received_cents=1_000,
                tax_withheld_cents=0,
                record_type=RecordType.ACTUAL,
            )
        )


def test_supported_eu_b2b_invoice_round_trip(repo: Repository) -> None:
    customer = eu_customer(repo)
    invoice = repo.add_invoice(
        invoice_for(
            customer.id or 0,
            treatment=InvoiceTreatment.EU_B2B_SERVICES,
            treatment_rule_id="eu_b2b_services.treatment",
        )
    )
    loaded = repo.get_invoice(invoice.id or 0)
    assert loaded.treatment is InvoiceTreatment.EU_B2B_SERVICES
    assert loaded.treatment_rule_id == "eu_b2b_services.treatment"


@pytest.mark.parametrize(
    ("customer_overrides", "error"),
    [
        ({"country_code": "IT"}, "non-Italian EU"),
        ({"country_code": "CH"}, "non-Italian EU"),
        ({"is_business": False}, "business customer"),
        ({"vat_id": None, "vat_status": VatStatus.NOT_REQUIRED}, "VAT status"),
    ],
)
def test_eu_b2b_requires_supported_customer_evidence(
    repo: Repository, customer_overrides: dict[str, object], error: str
) -> None:
    customer = eu_customer(repo, **customer_overrides)
    with pytest.raises(UnsupportedCaseError, match=error):
        repo.add_invoice(
            invoice_for(
                customer.id or 0,
                treatment=InvoiceTreatment.EU_B2B_SERVICES,
                treatment_rule_id="eu_b2b_services.treatment",
            )
        )


def test_eu_b2b_requires_treatment_rule_and_nature_codes(repo: Repository) -> None:
    customer = eu_customer(repo)
    with pytest.raises(UnsupportedCaseError, match="treatment_rule_id"):
        repo.add_invoice(invoice_for(customer.id or 0, treatment=InvoiceTreatment.EU_B2B_SERVICES))

    invoice = invoice_for(
        customer.id or 0,
        treatment=InvoiceTreatment.EU_B2B_SERVICES,
        treatment_rule_id="eu_b2b_services.treatment",
    )
    missing_nature = Invoice(
        counterparty_id=invoice.counterparty_id,
        record_type=invoice.record_type,
        document_kind=invoice.document_kind,
        document_number=invoice.document_number,
        issue_date=invoice.issue_date,
        treatment=invoice.treatment,
        treatment_rule_id=invoice.treatment_rule_id,
        status=invoice.status,
        lines=(
            InvoiceLine(
                line_number=1,
                description="Consulting",
                net_cents=100_000,
                iva_rate_pct=Decimal("0"),
                iva_cents=0,
            ),
        ),
        total_cents=100_000,
    )
    with pytest.raises(UnsupportedCaseError, match="nature code"):
        repo.add_invoice(missing_nature)


def test_domestic_treatment_rejects_foreign_customer(repo: Repository) -> None:
    customer = eu_customer(repo)
    with pytest.raises(UnsupportedCaseError, match="Italian counterparty"):
        repo.add_invoice(invoice_for(customer.id or 0))


def test_credit_notes_are_explicitly_unsupported(repo: Repository) -> None:
    customer = domestic_customer(repo)
    with pytest.raises(UnsupportedCaseError, match="credit-note"):
        repo.add_invoice(invoice_for(customer.id or 0, document_kind=DocumentKind.CREDIT_NOTE))


def test_expense_round_trip_and_payment_limits(repo: Repository) -> None:
    expense = repo.add_expense(
        Expense(
            supplier_name="Software vendor",
            category_key="software_saas",
            record_type=RecordType.ACTUAL,
            document_number="INV-1",
            document_date=date(2026, 11, 1),
            taxable_amount_cents=100_000,
            iva_cents=22_000,
            total_cents=122_000,
            iva_detraibile_pct=Decimal("100"),
            deducibile_pct=Decimal("100"),
        )
    )
    payment = repo.add_expense_payment(
        ExpensePayment(
            expense_id=expense.id or 0,
            payment_date=date(2026, 11, 2),
            amount_cents=122_000,
            record_type=RecordType.ACTUAL,
        )
    )
    loaded = repo.get_expense(expense.id or 0)
    assert loaded.iva_detraibile_pct == Decimal("100.00")
    assert payment.id is not None
    assert repo.list_expense_payments() == [payment]

    with pytest.raises(RepositoryError, match="exceed expense total"):
        repo.add_expense_payment(
            ExpensePayment(
                expense_id=expense.id or 0,
                payment_date=date(2026, 11, 3),
                amount_cents=1,
                record_type=RecordType.ACTUAL,
            )
        )


def test_schedule_and_opening_cash_round_trip(repo: Repository) -> None:
    schedule = repo.add_fixed_cost_schedule(
        FixedCostSchedule(
            label="Coworking",
            category_key="coworking",
            amount_cents=30_000,
            recurrence=Recurrence.MONTHLY,
            start_date=date(2026, 12, 1),
            end_date=date(2027, 12, 31),
            day_of_month=1,
            record_type=RecordType.FORECAST,
        )
    )
    assert repo.get_fixed_cost_schedule(schedule.id or 0).day_of_month == 1
    assert repo.list_fixed_cost_schedules() == [schedule]

    opening = repo.add_opening_cash(
        OpeningCash(
            as_of_date=date(2026, 11, 28),
            amount_cents=500_000,
            record_type=RecordType.ACTUAL,
        )
    )
    assert opening.id is not None
    assert repo.list_opening_cash() == [opening]


def test_owner_draw_round_trip_is_cash_only(repo: Repository) -> None:
    actual = repo.add_owner_draw(
        OwnerDraw(
            draw_date=date(2026, 12, 10),
            amount_cents=100_000,
            record_type=RecordType.ACTUAL,
            notes="Personal transfer",
        )
    )
    forecast = repo.add_owner_draw(
        OwnerDraw(
            draw_date=date(2027, 1, 10),
            amount_cents=120_000,
            record_type=RecordType.FORECAST,
        )
    )
    assert actual.id is not None
    assert forecast.id is not None
    assert repo.list_owner_draws() == [actual, forecast]
    assert not hasattr(actual, "deducibile_pct")


def test_tax_payment_requires_manual_source_and_round_trips(repo: Repository) -> None:
    with pytest.raises(RepositoryError, match="source_note"):
        repo.add_tax_payment(
            TaxPayment(
                tax_kind=TaxKind.IRPEF,
                due_date=date(2027, 6, 30),
                amount_cents=300_000,
                record_type=TaxRecordType.MANUAL_FORECAST,
            )
        )

    payment = repo.add_tax_payment(
        TaxPayment(
            tax_kind=TaxKind.IRPEF,
            liability_key="2026-irpef-saldo",
            due_date=date(2027, 6, 30),
            amount_cents=300_000,
            record_type=TaxRecordType.MANUAL_FORECAST,
            source_note="Commercialista worked example dated 2026-11-28",
            review_status=ReviewStatus.PROFESSIONAL_CONFIRMED,
        )
    )
    loaded = repo.get_tax_payment(payment.id or 0)
    assert loaded.payment_date is None
    assert loaded.record_type is TaxRecordType.MANUAL_FORECAST
    assert repo.list_tax_payments() == [payment]


def test_scenarios_and_assumptions_upsert(repo: Repository) -> None:
    scenario = repo.add_scenario(Scenario(name="Impatriati", description="Reviewed treatment"))
    assumption = repo.set_assumption(
        Assumption(
            key="impatriati.enabled",
            value_json=json.dumps(True),
            status=ReviewStatus.MY_ASSUMPTION,
            scenario_id=scenario.id,
            source_note="Scenario only; eligibility not confirmed",
        )
    )
    updated = repo.set_assumption(
        Assumption(
            key="impatriati.enabled",
            value_json=json.dumps(False),
            status=ReviewStatus.MY_ASSUMPTION,
            scenario_id=scenario.id,
            source_note="Baseline comparison",
        )
    )
    assert updated.id == assumption.id
    rows = repo.get_assumptions(scenario.id)
    assert len(rows) == 1
    assert json.loads(rows[0].value_json) is False

    with pytest.raises(RepositoryError, match="valid JSON"):
        repo.set_assumption(
            Assumption(
                key="bad",
                value_json="{",
                status=ReviewStatus.UNKNOWN,
            )
        )
    with pytest.raises(RepositoryError, match="must not contain floats"):
        repo.set_assumption(
            Assumption(
                key="float-rate",
                value_json='{"rate": 0.22}',
                status=ReviewStatus.MY_ASSUMPTION,
            )
        )


def test_year_tax_input_preserves_null_versus_reviewed_zero(repo: Repository) -> None:
    repo.set_year_tax_input(
        YearTaxInput(
            tax_year=2027,
            other_taxable_income_cents=None,
            other_credits_cents=None,
            status=TaxInputStatus.MISSING,
        )
    )
    missing = repo.get_year_tax_input(2027)
    assert missing is not None
    assert missing.other_taxable_income_cents is None

    repo.set_year_tax_input(
        YearTaxInput(
            tax_year=2027,
            other_taxable_income_cents=0,
            other_credits_cents=0,
            status=TaxInputStatus.PROFESSIONAL_CONFIRMED,
            source_note="PG confirmed no other taxable income or credits",
        )
    )
    confirmed_zero = repo.get_year_tax_input(2027)
    assert confirmed_zero is not None
    assert confirmed_zero.other_taxable_income_cents == 0


def test_missing_record_errors_are_explicit(repo: Repository) -> None:
    with pytest.raises(RecordNotFound):
        repo.get_invoice(999)
    with pytest.raises(RecordNotFound):
        repo.get_counterparty(999)


def test_sql_schema_rejects_invalid_actual_forecast_combinations(repo: Repository) -> None:
    customer = domestic_customer(repo)
    with pytest.raises(sqlite3.IntegrityError):
        repo.connection.execute(
            """
            INSERT INTO invoices
                (counterparty_id, record_type, document_kind, treatment, status,
                 total_cents)
            VALUES (?, 'forecast', 'invoice', 'domestic', 'issued', 0)
            """,
            (customer.id,),
        )
