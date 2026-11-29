from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from engine.models import (
    AssetTreatment,
    DocumentKind,
    DocumentStatus,
    Expense,
    ExpensePayment,
    Invoice,
    InvoiceLine,
    InvoiceTreatment,
    Receipt,
    RecordType,
    ReviewStatus,
)
from engine.professional_income import (
    CashBasisIncomePolicy,
    ProfessionalIncomeError,
    calculate_professional_income,
)


def policy(
    *,
    fees: bool = True,
    cassa: bool = True,
    bollo: bool = False,
    nonrecoverable_iva: bool = True,
) -> CashBasisIncomePolicy:
    return CashBasisIncomePolicy(
        policy_id="test-cash-basis-policy",
        review_status=ReviewStatus.MY_ASSUMPTION,
        include_net_fees=fees,
        include_cassa_rivalsa=cassa,
        include_bollo=bollo,
        include_nonrecoverable_iva_in_cost=nonrecoverable_iva,
    )


def make_invoice(
    *,
    net: int = 100_000,
    iva: int = 22_000,
    cassa: int = 0,
    bollo: int = 0,
    record_type: RecordType = RecordType.ACTUAL,
    status: DocumentStatus = DocumentStatus.ISSUED,
    issue_date: date = date(2026, 1, 15),
    invoice_id: int | None = 1,
) -> Invoice:
    return Invoice(
        id=invoice_id,
        counterparty_id=1,
        record_type=record_type,
        document_kind=DocumentKind.INVOICE,
        treatment=InvoiceTreatment.DOMESTIC,
        status=status,
        issue_date=issue_date,
        lines=(
            InvoiceLine(
                line_number=1,
                description="Consulting",
                net_cents=net,
                iva_rate_pct=Decimal("22") if iva else Decimal("0"),
                iva_cents=iva,
            ),
        ),
        cassa_rivalsa_cents=cassa,
        bollo_cents=bollo,
        total_cents=net + iva + cassa + bollo,
    )


def make_receipt(
    *,
    when: date,
    cash: int,
    withheld: int = 0,
    record_type: RecordType = RecordType.ACTUAL,
    invoice_id: int = 1,
    receipt_id: int | None = 1,
) -> Receipt:
    return Receipt(
        id=receipt_id,
        invoice_id=invoice_id,
        receipt_date=when,
        cash_received_cents=cash,
        tax_withheld_cents=withheld,
        record_type=record_type,
    )


def make_expense(
    *,
    taxable: int = 100_000,
    iva: int = 22_000,
    recoverable_pct: str = "50",
    deductible_pct: str = "80",
    asset_treatment: AssetTreatment = AssetTreatment.EXPENSE,
    record_type: RecordType = RecordType.ACTUAL,
    expense_id: int | None = 1,
) -> Expense:
    return Expense(
        id=expense_id,
        supplier_name="Supplier",
        category_key="software_saas",
        record_type=record_type,
        document_date=date(2026, 1, 10),
        taxable_amount_cents=taxable,
        iva_cents=iva,
        total_cents=taxable + iva,
        iva_detraibile_pct=Decimal(recoverable_pct),
        deducibile_pct=Decimal(deductible_pct),
        asset_treatment=asset_treatment,
    )


def make_payment(
    *,
    when: date,
    amount: int,
    record_type: RecordType = RecordType.ACTUAL,
    expense_id: int = 1,
    payment_id: int | None = 1,
) -> ExpensePayment:
    return ExpensePayment(
        id=payment_id,
        expense_id=expense_id,
        payment_date=when,
        amount_cents=amount,
        record_type=record_type,
    )


def calculate(
    *,
    invoices=(),
    receipts=(),
    expenses=(),
    payments=(),
    includes_forecast: bool = False,
    income_policy: CashBasisIncomePolicy | None = None,
):
    return calculate_professional_income(
        tax_year=2026,
        invoices=invoices,
        receipts=receipts,
        expenses=expenses,
        expense_payments=payments,
        policy=income_policy or policy(),
        includes_forecast=includes_forecast,
    )


def test_full_receipt_recognizes_fee_and_withheld_tax_as_income() -> None:
    result = calculate(
        invoices=(make_invoice(),),
        receipts=(
            make_receipt(
                when=date(2026, 2, 1),
                cash=102_000,
                withheld=20_000,
            ),
        ),
    )
    assert result.recognized_revenue_cents == 100_000
    assert result.deductible_expense_cents == 0
    assert result.taxable_income_cents == 100_000
    assert result.tax_withheld_credits_cents == 20_000
    assert result.income_recognitions[0].taxable_income_cents == 100_000
    assert result.income_recognitions[0].tax_withheld_cents == 20_000


def test_partial_receipts_allocate_fee_pro_rata_and_sum_exactly() -> None:
    result = calculate(
        invoices=(make_invoice(),),
        receipts=(
            make_receipt(when=date(2026, 2, 1), cash=61_000, receipt_id=1),
            make_receipt(when=date(2026, 3, 1), cash=61_000, receipt_id=2),
        ),
    )
    assert [item.taxable_income_cents for item in result.income_recognitions] == [
        50_000,
        50_000,
    ]
    assert result.recognized_revenue_cents == 100_000


def test_income_policy_provenance_is_surfaced() -> None:
    result = calculate(invoices=(make_invoice(),), receipts=())
    assert any("test-cash-basis-policy" in warning for warning in result.warnings)
    assert any("my_assumption" in warning for warning in result.warnings)


def test_income_component_policy_controls_cassa_and_bollo() -> None:
    invoice = make_invoice(cassa=4_000, bollo=200)
    receipt = make_receipt(when=date(2026, 2, 1), cash=126_200)
    without_bollo = calculate(
        invoices=(invoice,),
        receipts=(receipt,),
        income_policy=policy(cassa=True, bollo=False),
    )
    with_bollo = calculate(
        invoices=(invoice,),
        receipts=(receipt,),
        income_policy=policy(cassa=True, bollo=True),
    )
    assert without_bollo.recognized_revenue_cents == 104_000
    assert with_bollo.recognized_revenue_cents == 104_200


def test_prior_period_receipt_is_used_for_allocation_but_not_current_income() -> None:
    result = calculate(
        invoices=(make_invoice(),),
        receipts=(
            make_receipt(when=date(2025, 12, 1), cash=61_000, receipt_id=1),
            make_receipt(when=date(2026, 1, 10), cash=61_000, receipt_id=2),
        ),
    )
    assert len(result.income_recognitions) == 1
    assert result.income_recognitions[0].recognition_date == date(2026, 1, 10)
    assert result.recognized_revenue_cents == 50_000


def test_forecast_records_are_excluded_until_enabled() -> None:
    forecast_invoice = make_invoice(
        record_type=RecordType.FORECAST,
        status=DocumentStatus.PLANNED,
    )
    forecast_receipt = make_receipt(
        when=date(2026, 2, 1),
        cash=122_000,
        record_type=RecordType.FORECAST,
    )
    actual_view = calculate(
        invoices=(forecast_invoice,),
        receipts=(forecast_receipt,),
        includes_forecast=False,
    )
    forecast_view = calculate(
        invoices=(forecast_invoice,),
        receipts=(forecast_receipt,),
        includes_forecast=True,
    )
    assert actual_view.recognized_revenue_cents == 0
    assert forecast_view.recognized_revenue_cents == 100_000


def test_deductible_expense_handles_nonrecoverable_iva_and_partial_payments() -> None:
    result = calculate(
        expenses=(make_expense(),),
        payments=(
            make_payment(when=date(2026, 2, 1), amount=61_000, payment_id=1),
            make_payment(when=date(2026, 3, 1), amount=61_000, payment_id=2),
        ),
    )
    assert [item.deductible_expense_cents for item in result.expense_recognitions] == [
        44_400,
        44_400,
    ]
    assert result.deductible_expense_cents == 88_800


def test_nonrecoverable_iva_policy_changes_deductible_cost() -> None:
    without_iva = calculate(
        expenses=(make_expense(),),
        payments=(make_payment(when=date(2026, 2, 1), amount=122_000),),
        income_policy=policy(nonrecoverable_iva=False),
    )
    with_iva = calculate(
        expenses=(make_expense(),),
        payments=(make_payment(when=date(2026, 2, 1), amount=122_000),),
        income_policy=policy(nonrecoverable_iva=True),
    )
    assert without_iva.deductible_expense_cents == 80_000
    assert with_iva.deductible_expense_cents == 88_800


def test_income_and_expense_totals_are_order_independent() -> None:
    invoices = (make_invoice(),)
    receipts = (
        make_receipt(when=date(2026, 2, 1), cash=61_000, receipt_id=1),
        make_receipt(when=date(2026, 3, 1), cash=61_000, receipt_id=2),
    )
    expenses = (make_expense(),)
    payments = (
        make_payment(when=date(2026, 2, 1), amount=61_000, payment_id=1),
        make_payment(when=date(2026, 3, 1), amount=61_000, payment_id=2),
    )
    forward = calculate(
        invoices=invoices,
        receipts=receipts,
        expenses=expenses,
        payments=payments,
    )
    reverse = calculate(
        invoices=tuple(reversed(invoices)),
        receipts=tuple(reversed(receipts)),
        expenses=tuple(reversed(expenses)),
        payments=tuple(reversed(payments)),
    )
    assert forward.income_recognitions == reverse.income_recognitions
    assert forward.expense_recognitions == reverse.expense_recognitions
    assert forward.taxable_income_cents == reverse.taxable_income_cents


def test_loss_is_reported_separately_and_floored_at_zero() -> None:
    result = calculate(
        invoices=(make_invoice(),),
        receipts=(make_receipt(when=date(2026, 2, 1), cash=61_000),),
        expenses=(make_expense(taxable=200_000, iva=0, recoverable_pct="0", deductible_pct="100"),),
        payments=(make_payment(when=date(2026, 2, 1), amount=200_000),),
    )
    assert result.recognized_revenue_cents == 50_000
    assert result.deductible_expense_cents == 200_000
    assert result.taxable_income_cents == 0
    assert result.unrelieved_loss_cents == 150_000
    assert any("loss treatment" in warning for warning in result.warnings)


def test_asset_treatment_and_draft_invoice_receipts_are_rejected() -> None:
    with pytest.raises(ProfessionalIncomeError, match="asset treatment"):
        calculate(
            expenses=(make_expense(asset_treatment=AssetTreatment.CAPITALIZE),),
            payments=(make_payment(when=date(2026, 2, 1), amount=61_000),),
        )

    draft = replace(make_invoice(), status=DocumentStatus.DRAFT)
    with pytest.raises(ProfessionalIncomeError, match="draft"):
        calculate(
            invoices=(draft,),
            receipts=(make_receipt(when=date(2026, 2, 1), cash=61_000),),
        )


def test_unknown_invoice_or_expense_is_rejected() -> None:
    with pytest.raises(ProfessionalIncomeError, match="unknown invoice"):
        calculate(receipts=(make_receipt(when=date(2026, 2, 1), cash=100, invoice_id=99),))
    with pytest.raises(ProfessionalIncomeError, match="unknown expense"):
        calculate(payments=(make_payment(when=date(2026, 2, 1), amount=100, expense_id=99),))


def test_actual_settlement_of_forecast_document_is_rejected() -> None:
    forecast_invoice = make_invoice(
        record_type=RecordType.FORECAST,
        status=DocumentStatus.PLANNED,
    )
    with pytest.raises(ProfessionalIncomeError, match="cannot settle a forecast invoice"):
        calculate(
            invoices=(forecast_invoice,),
            receipts=(make_receipt(when=date(2026, 2, 1), cash=100),),
        )

    forecast_expense = make_expense(record_type=RecordType.FORECAST)
    with pytest.raises(ProfessionalIncomeError, match="cannot settle a forecast expense"):
        calculate(
            expenses=(forecast_expense,),
            payments=(make_payment(when=date(2026, 2, 1), amount=100),),
        )
