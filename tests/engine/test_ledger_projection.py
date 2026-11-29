from datetime import date
from decimal import Decimal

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
from engine.professional_income import CashBasisIncomePolicy
from engine.projection import project_ledger_core_taxes
from rulebook import load_tax_core_rules


def test_ledger_cash_basis_income_feeds_core_tax_projection() -> None:
    invoice = Invoice(
        id=1,
        counterparty_id=1,
        record_type=RecordType.ACTUAL,
        document_kind=DocumentKind.INVOICE,
        treatment=InvoiceTreatment.DOMESTIC,
        status=DocumentStatus.ISSUED,
        issue_date=date(2026, 1, 10),
        lines=(
            InvoiceLine(
                line_number=1,
                description="Consulting",
                net_cents=100_000,
                iva_rate_pct=Decimal("22"),
                iva_cents=22_000,
            ),
        ),
        total_cents=122_000,
    )
    receipt = Receipt(
        id=1,
        invoice_id=1,
        receipt_date=date(2026, 2, 1),
        cash_received_cents=102_000,
        tax_withheld_cents=20_000,
        record_type=RecordType.ACTUAL,
    )
    expense = Expense(
        id=1,
        supplier_name="Supplier",
        category_key="software_saas",
        record_type=RecordType.ACTUAL,
        document_date=date(2026, 1, 5),
        taxable_amount_cents=50_000,
        iva_cents=0,
        total_cents=50_000,
        iva_detraibile_pct=Decimal("0"),
        deducibile_pct=Decimal("100"),
        asset_treatment=AssetTreatment.EXPENSE,
    )
    payment = ExpensePayment(
        id=1,
        expense_id=1,
        payment_date=date(2026, 2, 2),
        amount_cents=50_000,
        record_type=RecordType.ACTUAL,
    )
    policy = CashBasisIncomePolicy(
        policy_id="test-cash-basis-policy",
        review_status=ReviewStatus.MY_ASSUMPTION,
        include_net_fees=True,
        include_cassa_rivalsa=True,
        include_bollo=False,
        include_nonrecoverable_iva_in_cost=True,
    )
    result = project_ledger_core_taxes(
        tax_year=2026,
        invoices=(invoice,),
        receipts=(receipt,),
        expenses=(expense,),
        expense_payments=(payment,),
        income_policy=policy,
        includes_forecast=False,
        other_taxable_income_cents=0,
        other_irpef_credits_cents=0,
        rules=load_tax_core_rules(2026),
    )
    assert result.income.recognized_revenue_cents == 100_000
    assert result.income.deductible_expense_cents == 50_000
    assert result.taxes.professional_taxable_income_cents == 50_000
    assert result.taxes.inps.contribution_cents == 13_035
    assert result.taxes.irpef.net_tax_cents == 0
    assert result.taxes.tax_withheld_credits_cents == 20_000
    assert result.taxes.irpef_credit_excess_cents == 20_000
    assert result.taxes.total_estimated_taxes_cents == 13_035
    assert result.taxes.total_cash_due_before_acconti_cents == 13_035
    assert any("test-cash-basis-policy" in warning for warning in result.warnings)
