"""Cash-basis professional income and deductible expense recognition.

The engine recognizes invoice components only when customer receipts occur and
expense costs only when payments occur. Allocation across partial payments is
pro-rata and exact at full collection/payment. The caller must supply the tax
component policy explicitly; no component inclusion is silently assumed.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from engine.models import (
    AssetTreatment,
    DocumentKind,
    DocumentStatus,
    Expense,
    ExpensePayment,
    Invoice,
    Receipt,
    RecordType,
    ReviewStatus,
)
from engine.money import parse_rate, round_decimal_cents
from engine.trace import Trace, TraceLine


class ProfessionalIncomeError(ValueError):
    """Raised when cash-basis income cannot be derived from the supplied records."""


@dataclass(frozen=True, slots=True)
class CashBasisIncomePolicy:
    """Explicit caller-reviewed treatment of invoice and expense components."""

    policy_id: str
    review_status: ReviewStatus
    include_net_fees: bool
    include_cassa_rivalsa: bool
    include_bollo: bool
    include_nonrecoverable_iva_in_cost: bool
    source_note: str = ""

    def __post_init__(self) -> None:
        if not self.policy_id.strip():
            raise ValueError("income policy_id must not be empty")


@dataclass(frozen=True, slots=True)
class IncomeRecognition:
    receipt_id: int | None
    invoice_id: int
    recognition_date: date
    record_type: RecordType
    allocated_receipt_cents: int
    fee_component_cents: int
    cassa_rivalsa_component_cents: int
    bollo_component_cents: int
    tax_withheld_cents: int
    taxable_income_cents: int

    def __post_init__(self) -> None:
        for field_name, value in (
            ("allocated_receipt_cents", self.allocated_receipt_cents),
            ("fee_component_cents", self.fee_component_cents),
            ("cassa_rivalsa_component_cents", self.cassa_rivalsa_component_cents),
            ("bollo_component_cents", self.bollo_component_cents),
            ("tax_withheld_cents", self.tax_withheld_cents),
            ("taxable_income_cents", self.taxable_income_cents),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field_name} must be non-negative integer cents")


@dataclass(frozen=True, slots=True)
class ExpenseRecognition:
    payment_id: int | None
    expense_id: int
    recognition_date: date
    record_type: RecordType
    allocated_payment_cents: int
    deductible_expense_cents: int


@dataclass(frozen=True, slots=True)
class ProfessionalIncomeProjection:
    tax_year: int
    recognized_revenue_cents: int
    deductible_expense_cents: int
    taxable_income_cents: int
    unrelieved_loss_cents: int
    tax_withheld_credits_cents: int
    income_recognitions: tuple[IncomeRecognition, ...]
    expense_recognitions: tuple[ExpenseRecognition, ...]
    trace: Trace
    warnings: tuple[str, ...]


def _selected(record_type: RecordType, includes_forecast: bool) -> bool:
    return record_type is RecordType.ACTUAL or includes_forecast


def _round_ratio(total_cents: int, numerator: int, denominator: int) -> int:
    if denominator <= 0:
        raise ProfessionalIncomeError("allocation denominator must be positive")
    if numerator < 0 or numerator > denominator:
        raise ProfessionalIncomeError("allocation numerator is outside 0..denominator")
    return round_decimal_cents(
        Decimal(total_cents) * Decimal(numerator) / Decimal(denominator),
        field="pro-rata allocation",
    )


def _invoice_components(invoice: Invoice) -> tuple[int, int, int, int]:
    fee = sum(line.net_cents for line in invoice.lines)
    return fee, invoice.cassa_rivalsa_cents, invoice.bollo_cents, invoice.total_cents


def _income_amount(policy: CashBasisIncomePolicy, fee: int, cassa: int, bollo: int) -> int:
    return (
        (fee if policy.include_net_fees else 0)
        + (cassa if policy.include_cassa_rivalsa else 0)
        + (bollo if policy.include_bollo else 0)
    )


def _income_recognitions(
    *,
    invoices: Iterable[Invoice],
    receipts: Iterable[Receipt],
    policy: CashBasisIncomePolicy,
    includes_forecast: bool,
) -> list[IncomeRecognition]:
    invoice_by_id = {invoice.id: invoice for invoice in invoices if invoice.id is not None}
    receipts_by_invoice: dict[int, list[Receipt]] = {}
    for receipt in receipts:
        invoice = invoice_by_id.get(receipt.invoice_id)
        if invoice is None:
            raise ProfessionalIncomeError(
                f"receipt {receipt.id or 'unsaved'} references unknown invoice {receipt.invoice_id}"
            )
        if not _selected(receipt.record_type, includes_forecast):
            continue
        if receipt.record_type is RecordType.ACTUAL and invoice.record_type is RecordType.FORECAST:
            raise ProfessionalIncomeError(
                f"actual receipt {receipt.id or 'unsaved'} cannot settle a forecast invoice"
            )
        receipts_by_invoice.setdefault(receipt.invoice_id, []).append(receipt)

    recognitions: list[IncomeRecognition] = []
    for invoice_id, invoice_receipts in receipts_by_invoice.items():
        invoice = invoice_by_id[invoice_id]
        if invoice.document_kind is DocumentKind.CREDIT_NOTE:
            raise ProfessionalIncomeError("credit-note income treatment is not supported")
        if invoice.status is DocumentStatus.CANCELLED:
            continue
        if invoice.status is DocumentStatus.DRAFT:
            raise ProfessionalIncomeError(
                f"invoice {invoice_id} is a draft but has selected receipts"
            )
        if invoice.record_type is RecordType.FORECAST and not includes_forecast:
            continue
        fee_total, cassa_total, bollo_total, invoice_total = _invoice_components(invoice)
        if invoice_total <= 0:
            raise ProfessionalIncomeError(f"invoice {invoice_id} has a non-positive total")

        cumulative_receipt = 0
        cumulative_fee = 0
        cumulative_cassa = 0
        cumulative_bollo = 0
        for receipt in sorted(
            invoice_receipts,
            key=lambda item: (item.receipt_date, item.id if item.id is not None else 0),
        ):
            cumulative_receipt += receipt.allocated_cents
            if cumulative_receipt > invoice_total:
                raise ProfessionalIncomeError(
                    f"invoice {invoice_id} receipts exceed the invoice total"
                )
            next_fee = _round_ratio(fee_total, cumulative_receipt, invoice_total)
            next_cassa = _round_ratio(cassa_total, cumulative_receipt, invoice_total)
            next_bollo = _round_ratio(bollo_total, cumulative_receipt, invoice_total)
            fee_component = next_fee - cumulative_fee
            cassa_component = next_cassa - cumulative_cassa
            bollo_component = next_bollo - cumulative_bollo
            cumulative_fee = next_fee
            cumulative_cassa = next_cassa
            cumulative_bollo = next_bollo
            taxable_income = _income_amount(policy, fee_component, cassa_component, bollo_component)
            recognitions.append(
                IncomeRecognition(
                    receipt_id=receipt.id,
                    invoice_id=invoice_id,
                    recognition_date=receipt.receipt_date,
                    record_type=receipt.record_type,
                    allocated_receipt_cents=receipt.allocated_cents,
                    fee_component_cents=fee_component,
                    cassa_rivalsa_component_cents=cassa_component,
                    bollo_component_cents=bollo_component,
                    tax_withheld_cents=receipt.tax_withheld_cents,
                    taxable_income_cents=taxable_income,
                )
            )
    return recognitions


def _expense_cost_base(expense: Expense, policy: CashBasisIncomePolicy) -> int:
    if expense.asset_treatment is not AssetTreatment.EXPENSE:
        raise ProfessionalIncomeError(
            f"expense {expense.id or 'unsaved'} has unsupported asset treatment "
            f"{expense.asset_treatment.value}; depreciation is not implemented"
        )
    recoverable_iva = round_decimal_cents(
        Decimal(expense.iva_cents)
        * parse_rate(expense.iva_detraibile_pct, field="iva_detraibile_pct")
        / 100,
        field="recoverable IVA",
    )
    nonrecoverable_iva = expense.iva_cents - recoverable_iva
    cost_base = expense.taxable_amount_cents
    if policy.include_nonrecoverable_iva_in_cost:
        cost_base += nonrecoverable_iva
    return round_decimal_cents(
        Decimal(cost_base) * parse_rate(expense.deducibile_pct, field="deducibile_pct") / 100,
        field="deductible expense",
    )


def _expense_recognitions(
    *,
    expenses: Iterable[Expense],
    payments: Iterable[ExpensePayment],
    policy: CashBasisIncomePolicy,
    includes_forecast: bool,
) -> list[ExpenseRecognition]:
    expense_by_id = {expense.id: expense for expense in expenses if expense.id is not None}
    payments_by_expense: dict[int, list[ExpensePayment]] = {}
    for payment in payments:
        expense = expense_by_id.get(payment.expense_id)
        if expense is None:
            raise ProfessionalIncomeError(
                f"payment {payment.id or 'unsaved'} references unknown expense {payment.expense_id}"
            )
        if not _selected(payment.record_type, includes_forecast):
            continue
        if payment.record_type is RecordType.ACTUAL and expense.record_type is RecordType.FORECAST:
            raise ProfessionalIncomeError(
                f"actual payment {payment.id or 'unsaved'} cannot settle a forecast expense"
            )
        if expense.record_type is RecordType.FORECAST and not includes_forecast:
            continue
        payments_by_expense.setdefault(payment.expense_id, []).append(payment)

    recognitions: list[ExpenseRecognition] = []
    for expense_id, expense_payments in payments_by_expense.items():
        expense = expense_by_id[expense_id]
        if expense.total_cents <= 0:
            raise ProfessionalIncomeError(f"expense {expense_id} has a non-positive total")
        deductible_total = _expense_cost_base(expense, policy)
        cumulative_payment = 0
        cumulative_deductible = 0
        for payment in sorted(
            expense_payments,
            key=lambda item: (item.payment_date, item.id if item.id is not None else 0),
        ):
            cumulative_payment += payment.amount_cents
            if cumulative_payment > expense.total_cents:
                raise ProfessionalIncomeError(
                    f"expense {expense_id} payments exceed the expense total"
                )
            next_deductible = _round_ratio(
                deductible_total, cumulative_payment, expense.total_cents
            )
            recognized = next_deductible - cumulative_deductible
            cumulative_deductible = next_deductible
            recognitions.append(
                ExpenseRecognition(
                    payment_id=payment.id,
                    expense_id=expense_id,
                    recognition_date=payment.payment_date,
                    record_type=payment.record_type,
                    allocated_payment_cents=payment.amount_cents,
                    deductible_expense_cents=recognized,
                )
            )
    return recognitions


def calculate_professional_income(
    *,
    tax_year: int,
    invoices: Iterable[Invoice],
    receipts: Iterable[Receipt],
    expenses: Iterable[Expense],
    expense_payments: Iterable[ExpensePayment],
    policy: CashBasisIncomePolicy,
    includes_forecast: bool,
) -> ProfessionalIncomeProjection:
    """Derive annual cash-basis professional income and deductible expenses."""
    start = date(tax_year, 1, 1)
    end = date(tax_year, 12, 31)
    income_all = _income_recognitions(
        invoices=tuple(invoices),
        receipts=tuple(receipts),
        policy=policy,
        includes_forecast=includes_forecast,
    )
    expense_all = _expense_recognitions(
        expenses=tuple(expenses),
        payments=tuple(expense_payments),
        policy=policy,
        includes_forecast=includes_forecast,
    )
    income_items = tuple(item for item in income_all if start <= item.recognition_date <= end)
    expense_items = tuple(item for item in expense_all if start <= item.recognition_date <= end)
    recognized_revenue = sum(item.taxable_income_cents for item in income_items)
    deductible_expenses = sum(item.deductible_expense_cents for item in expense_items)
    tax_withheld = sum(item.tax_withheld_cents for item in income_items)
    net = recognized_revenue - deductible_expenses
    taxable_income = max(0, net)
    unrelieved_loss = max(0, -net)

    warnings = [
        "Partial collections and payments are allocated pro-rata across "
        "invoice/expense components.",
        "Income component inclusion and non-recoverable IVA treatment are "
        "caller-supplied policy, pending PG confirmation.",
        "Deductible percentages are raw stored inputs; category caps and "
        "mixed-use limits are not re-evaluated.",
        "Asset depreciation, credit notes, expense caps, and loss "
        "carry-forward/offset are not supported.",
        f"Income allocation policy {policy.policy_id!r} has review status "
        f"{policy.review_status.value!r}.",
    ]
    if unrelieved_loss:
        warnings.append(
            "Deductible expenses exceed recognized income; loss treatment is "
            "unsupported and taxable income is floored at zero."
        )
    trace = Trace(
        f"{tax_year} cash-basis professional income",
        warnings=tuple(warnings),
    )
    trace = (
        trace.add(
            TraceLine(
                label="Recognized professional income",
                formula="sum of selected invoice components allocated to dated receipts",
                amount_cents=recognized_revenue,
                input_refs=tuple(
                    f"receipt:{item.receipt_id}" for item in income_items if item.receipt_id
                ),
            )
        )
        .add(
            TraceLine(
                label="Tax withheld by customers",
                formula="sum of withholding on recognized receipts; credit, not expense",
                amount_cents=tax_withheld,
                input_refs=tuple(
                    f"receipt:{item.receipt_id}" for item in income_items if item.receipt_id
                ),
            )
        )
        .add(
            TraceLine(
                label="Deductible professional expenses",
                formula="sum of deductible cost allocated to dated expense payments",
                amount_cents=deductible_expenses,
                input_refs=tuple(
                    f"expense_payment:{item.payment_id}"
                    for item in expense_items
                    if item.payment_id
                ),
            )
        )
        .add(
            TraceLine(
                label="Taxable professional income",
                formula="max(0, recognized income - deductible expenses)",
                amount_cents=taxable_income,
                input_refs=(f"tax_year:{tax_year}",),
            )
        )
    )
    return ProfessionalIncomeProjection(
        tax_year=tax_year,
        recognized_revenue_cents=recognized_revenue,
        deductible_expense_cents=deductible_expenses,
        taxable_income_cents=taxable_income,
        unrelieved_loss_cents=unrelieved_loss,
        tax_withheld_credits_cents=tax_withheld,
        income_recognitions=income_items,
        expense_recognitions=expense_items,
        trace=trace,
        warnings=tuple(warnings),
    )
