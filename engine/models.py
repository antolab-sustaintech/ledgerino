"""Immutable domain inputs shared by the engine and repository.

These models validate structural invariants only. They do not encode tax law.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from engine.money import MoneyError, parse_rate

EU_B2B_COUNTRY_CODES = frozenset(
    {
        "AT",
        "BE",
        "BG",
        "HR",
        "CY",
        "CZ",
        "DK",
        "EE",
        "FI",
        "FR",
        "DE",
        "GR",
        "HU",
        "IE",
        "IT",
        "LV",
        "LT",
        "LU",
        "MT",
        "NL",
        "PL",
        "PT",
        "RO",
        "SK",
        "SI",
        "ES",
        "SE",
    }
)


class RecordType(StrEnum):
    ACTUAL = "actual"
    FORECAST = "forecast"


class TaxRecordType(StrEnum):
    ACTUAL = "actual"
    MANUAL_FORECAST = "manual_forecast"


class InvoiceTreatment(StrEnum):
    DOMESTIC = "domestic"
    EU_B2B_SERVICES = "eu_b2b_services"


class DocumentKind(StrEnum):
    INVOICE = "invoice"
    CREDIT_NOTE = "credit_note"


class DocumentStatus(StrEnum):
    DRAFT = "draft"
    ISSUED = "issued"
    CANCELLED = "cancelled"
    PLANNED = "planned"
    CONFIRMED = "confirmed"


class VatStatus(StrEnum):
    NOT_REQUIRED = "not_required"
    PROVIDED = "provided"
    VERIFIED = "verified"


class Recurrence(StrEnum):
    ONCE = "once"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    YEARLY = "yearly"


class AssetTreatment(StrEnum):
    EXPENSE = "expense"
    CAPITALIZE = "capitalize"
    UNSUPPORTED = "unsupported"


class TaxKind(StrEnum):
    IVA = "iva"
    INPS = "inps"
    IRPEF = "irpef"
    ADDIZIONALI = "addizionali"
    OTHER = "other"


class ReviewStatus(StrEnum):
    UNKNOWN = "unknown"
    MY_ASSUMPTION = "my_assumption"
    PROFESSIONAL_CONFIRMED = "professional_confirmed"


class TaxInputStatus(StrEnum):
    MISSING = "missing"
    MY_ASSUMPTION = "my_assumption"
    PROFESSIONAL_CONFIRMED = "professional_confirmed"


def _require_text(value: str, field: str) -> None:
    if not value or not value.strip():
        raise ValueError(f"{field} must not be empty")


def _require_nonnegative(value: int, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")


def _require_positive(value: int, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field} must be a positive integer")


@dataclass(frozen=True, slots=True)
class Scenario:
    name: str
    description: str = ""
    is_default: bool = False
    id: int | None = None

    def __post_init__(self) -> None:
        _require_text(self.name, "scenario name")


@dataclass(frozen=True, slots=True)
class Assumption:
    key: str
    value_json: str
    status: ReviewStatus
    source_note: str = ""
    scenario_id: int | None = None
    id: int | None = None

    def __post_init__(self) -> None:
        _require_text(self.key, "assumption key")
        if not self.value_json.strip():
            raise ValueError("assumption value_json must not be empty")


@dataclass(frozen=True, slots=True)
class Counterparty:
    name: str
    country_code: str
    is_business: bool
    vat_id: str | None = None
    vat_status: VatStatus = VatStatus.NOT_REQUIRED
    notes: str = ""
    id: int | None = None

    def __post_init__(self) -> None:
        _require_text(self.name, "counterparty name")
        code = self.country_code.strip().upper()
        if len(code) != 2 or not code.isalpha():
            raise ValueError("country_code must be a two-letter ISO country code")
        object.__setattr__(self, "country_code", code)
        if self.vat_id is not None:
            object.__setattr__(self, "vat_id", self.vat_id.strip() or None)
        if self.vat_status is VatStatus.NOT_REQUIRED and self.vat_id:
            raise ValueError("a VAT ID requires VAT status 'provided' or 'verified'")
        if self.vat_status is not VatStatus.NOT_REQUIRED and not self.vat_id:
            raise ValueError("VAT status provided/verified requires a VAT ID")


@dataclass(frozen=True, slots=True)
class InvoiceLine:
    line_number: int
    description: str
    net_cents: int
    iva_rate_pct: Decimal
    iva_cents: int
    iva_nature_code: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.line_number, bool) or self.line_number <= 0:
            raise ValueError("line_number must be positive")
        _require_text(self.description, "invoice line description")
        _require_nonnegative(self.net_cents, "invoice line net_cents")
        _require_nonnegative(self.iva_cents, "invoice line iva_cents")
        try:
            parse_rate(self.iva_rate_pct, field="iva_rate_pct")
        except MoneyError as exc:
            raise ValueError(str(exc)) from exc
        if self.iva_nature_code is not None:
            object.__setattr__(self, "iva_nature_code", self.iva_nature_code.strip() or None)


@dataclass(frozen=True, slots=True)
class Invoice:
    counterparty_id: int
    record_type: RecordType
    document_kind: DocumentKind
    treatment: InvoiceTreatment
    lines: tuple[InvoiceLine, ...]
    cassa_rivalsa_cents: int = 0
    bollo_cents: int = 0
    ritenuta_cents: int = 0
    total_cents: int = 0
    document_number: str | None = None
    issue_date: date | None = None
    treatment_rule_id: str | None = None
    status: DocumentStatus = DocumentStatus.DRAFT
    notes: str = ""
    id: int | None = None

    def __post_init__(self) -> None:
        if isinstance(self.counterparty_id, bool) or self.counterparty_id <= 0:
            raise ValueError("counterparty_id must be positive")
        if not self.lines:
            raise ValueError("an invoice must contain at least one line")
        numbers = [line.line_number for line in self.lines]
        if len(numbers) != len(set(numbers)):
            raise ValueError("invoice line numbers must be unique")
        _require_nonnegative(self.cassa_rivalsa_cents, "cassa_rivalsa_cents")
        _require_nonnegative(self.bollo_cents, "bollo_cents")
        _require_nonnegative(self.ritenuta_cents, "ritenuta_cents")
        _require_nonnegative(self.total_cents, "total_cents")
        calculated_total = (
            sum(line.net_cents + line.iva_cents for line in self.lines)
            + self.cassa_rivalsa_cents
            + self.bollo_cents
        )
        if self.total_cents != calculated_total:
            raise ValueError(
                f"invoice total_cents ({self.total_cents}) does not reconcile to components "
                f"({calculated_total})"
            )
        if self.ritenuta_cents > self.total_cents:
            raise ValueError("ritenuta_cents cannot exceed the invoice total")
        if self.status in {DocumentStatus.ISSUED, DocumentStatus.CONFIRMED}:
            if self.issue_date is None:
                raise ValueError("issued/confirmed invoices require issue_date")
        if self.record_type is RecordType.FORECAST and self.status not in {
            DocumentStatus.PLANNED,
            DocumentStatus.CONFIRMED,
        }:
            raise ValueError("forecast invoices must be planned or confirmed")
        if self.record_type is RecordType.ACTUAL and self.status not in {
            DocumentStatus.DRAFT,
            DocumentStatus.ISSUED,
            DocumentStatus.CANCELLED,
        }:
            raise ValueError("actual invoices must be draft, issued, or cancelled")

    @property
    def iva_total_cents(self) -> int:
        return sum(line.iva_cents for line in self.lines)


@dataclass(frozen=True, slots=True)
class Receipt:
    invoice_id: int
    receipt_date: date
    cash_received_cents: int
    tax_withheld_cents: int
    record_type: RecordType
    notes: str = ""
    id: int | None = None

    def __post_init__(self) -> None:
        if isinstance(self.invoice_id, bool) or self.invoice_id <= 0:
            raise ValueError("invoice_id must be positive")
        _require_nonnegative(self.cash_received_cents, "cash_received_cents")
        _require_nonnegative(self.tax_withheld_cents, "tax_withheld_cents")
        if self.cash_received_cents + self.tax_withheld_cents <= 0:
            raise ValueError("a receipt must allocate a positive amount")

    @property
    def allocated_cents(self) -> int:
        return self.cash_received_cents + self.tax_withheld_cents


@dataclass(frozen=True, slots=True)
class Expense:
    supplier_name: str
    category_key: str
    record_type: RecordType
    taxable_amount_cents: int
    iva_cents: int
    total_cents: int
    iva_detraibile_pct: Decimal
    deducibile_pct: Decimal
    asset_treatment: AssetTreatment = AssetTreatment.EXPENSE
    treatment_rule_id: str | None = None
    document_number: str | None = None
    document_date: date | None = None
    notes: str = ""
    id: int | None = None

    def __post_init__(self) -> None:
        _require_text(self.supplier_name, "supplier_name")
        _require_text(self.category_key, "category_key")
        _require_nonnegative(self.taxable_amount_cents, "taxable_amount_cents")
        _require_nonnegative(self.iva_cents, "iva_cents")
        _require_nonnegative(self.total_cents, "total_cents")
        if self.taxable_amount_cents + self.iva_cents != self.total_cents:
            raise ValueError("expense total_cents must equal taxable_amount_cents + iva_cents")
        try:
            parse_rate(self.iva_detraibile_pct, field="iva_detraibile_pct")
            parse_rate(self.deducibile_pct, field="deducibile_pct")
        except MoneyError as exc:
            raise ValueError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class ExpensePayment:
    expense_id: int
    payment_date: date
    amount_cents: int
    record_type: RecordType
    notes: str = ""
    id: int | None = None

    def __post_init__(self) -> None:
        if isinstance(self.expense_id, bool) or self.expense_id <= 0:
            raise ValueError("expense_id must be positive")
        _require_positive(self.amount_cents, "expense payment amount_cents")


@dataclass(frozen=True, slots=True)
class FixedCostSchedule:
    """A scheduled gross cash outflow, before any tax treatment is applied."""

    label: str
    category_key: str
    amount_cents: int
    recurrence: Recurrence
    start_date: date
    record_type: RecordType
    end_date: date | None = None
    day_of_month: int | None = None
    month_of_year: int | None = None
    notes: str = ""
    id: int | None = None

    def __post_init__(self) -> None:
        _require_text(self.label, "fixed-cost label")
        _require_text(self.category_key, "fixed-cost category_key")
        _require_positive(self.amount_cents, "fixed-cost amount_cents")
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("fixed-cost end_date cannot precede start_date")
        if self.day_of_month is not None and not 1 <= self.day_of_month <= 31:
            raise ValueError("day_of_month must be between 1 and 31")
        if self.month_of_year is not None and not 1 <= self.month_of_year <= 12:
            raise ValueError("month_of_year must be between 1 and 12")
        if self.recurrence is Recurrence.MONTHLY and self.day_of_month is None:
            raise ValueError("monthly schedules require day_of_month")
        if self.recurrence is Recurrence.QUARTERLY and self.day_of_month is None:
            raise ValueError("quarterly schedules require day_of_month")
        if self.recurrence is Recurrence.YEARLY:
            if self.day_of_month is None or self.month_of_year is None:
                raise ValueError("yearly schedules require day_of_month and month_of_year")
        if self.recurrence is Recurrence.ONCE and self.end_date is not None:
            raise ValueError("once schedules cannot have end_date")


@dataclass(frozen=True, slots=True)
class OpeningCash:
    as_of_date: date
    amount_cents: int
    record_type: RecordType
    account_label: str = "Business account"
    notes: str = ""
    id: int | None = None

    def __post_init__(self) -> None:
        if isinstance(self.amount_cents, bool) or not isinstance(self.amount_cents, int):
            raise ValueError("opening cash must be integer cents")
        _require_text(self.account_label, "account_label")


@dataclass(frozen=True, slots=True)
class OwnerDraw:
    draw_date: date
    amount_cents: int
    record_type: RecordType
    notes: str = ""
    id: int | None = None

    def __post_init__(self) -> None:
        _require_positive(self.amount_cents, "owner draw amount_cents")


@dataclass(frozen=True, slots=True)
class TaxPayment:
    tax_kind: TaxKind
    due_date: date
    amount_cents: int
    record_type: TaxRecordType
    liability_key: str | None = None
    payment_date: date | None = None
    source_note: str = ""
    review_status: ReviewStatus = ReviewStatus.UNKNOWN
    id: int | None = None

    def __post_init__(self) -> None:
        _require_positive(self.amount_cents, "tax payment amount_cents")
        if self.record_type is TaxRecordType.ACTUAL and self.payment_date is None:
            raise ValueError("actual tax payments require payment_date")
        if self.record_type is TaxRecordType.MANUAL_FORECAST and self.payment_date is not None:
            raise ValueError("manual tax forecasts use due_date, not payment_date")
        if self.liability_key is not None:
            object.__setattr__(self, "liability_key", self.liability_key.strip() or None)


@dataclass(frozen=True, slots=True)
class YearTaxInput:
    tax_year: int
    other_taxable_income_cents: int | None
    other_credits_cents: int | None
    status: TaxInputStatus
    source_note: str = ""

    def __post_init__(self) -> None:
        if not 2000 <= self.tax_year <= 2100:
            raise ValueError("tax_year is outside the supported range")
        for field_name, value in (
            ("other_taxable_income_cents", self.other_taxable_income_cents),
            ("other_credits_cents", self.other_credits_cents),
        ):
            if value is not None:
                _require_nonnegative(value, field_name)
        if self.status is TaxInputStatus.MISSING:
            if self.other_taxable_income_cents is not None or self.other_credits_cents is not None:
                raise ValueError("missing tax input cannot contain aggregate amounts")
        elif self.other_taxable_income_cents is None or self.other_credits_cents is None:
            raise ValueError(
                "reviewed tax input requires explicit amounts, including zero where applicable"
            )
