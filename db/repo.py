"""Explicit SQLite persistence for ledger records.

The repository validates structural consistency and supported transaction scope.
It must not contain tax calculations.
"""

import json
import sqlite3
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Any

from engine.models import (
    EU_B2B_COUNTRY_CODES,
    AssetTreatment,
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
from engine.money import basis_points_to_rate, rate_to_basis_points


class RepositoryError(ValueError):
    """Base class for repository-level errors."""


class RecordNotFound(RepositoryError):
    """Raised when a requested record does not exist."""


class UnsupportedCaseError(RepositoryError):
    """Raised when a structurally valid record is outside supported scope."""


def _iso(value: date) -> str:
    return value.isoformat()


def _date(value: str | None) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise RepositoryError(f"invalid stored ISO date: {value!r}") from exc


def _required_date(value: str) -> date:
    parsed = _date(value)
    if parsed is None:
        raise RepositoryError("required stored date is null")
    return parsed


def _as_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _receipt_from_row(row: sqlite3.Row) -> Receipt:
    return Receipt(
        id=row["id"],
        invoice_id=row["invoice_id"],
        receipt_date=_required_date(row["receipt_date"]),
        cash_received_cents=row["cash_received_cents"],
        tax_withheld_cents=row["tax_withheld_cents"],
        record_type=RecordType(row["record_type"]),
        notes=row["notes"],
    )


def _expense_payment_from_row(row: sqlite3.Row) -> ExpensePayment:
    return ExpensePayment(
        id=row["id"],
        expense_id=row["expense_id"],
        payment_date=_required_date(row["payment_date"]),
        amount_cents=row["amount_cents"],
        record_type=RecordType(row["record_type"]),
        notes=row["notes"],
    )


def _fixed_cost_schedule_from_row(row: sqlite3.Row) -> FixedCostSchedule:
    return FixedCostSchedule(
        id=row["id"],
        label=row["label"],
        category_key=row["category_key"],
        amount_cents=row["amount_cents"],
        recurrence=Recurrence(row["recurrence"]),
        start_date=_required_date(row["start_date"]),
        end_date=_date(row["end_date"]),
        day_of_month=row["day_of_month"],
        month_of_year=row["month_of_year"],
        record_type=RecordType(row["record_type"]),
        notes=row["notes"],
    )


def _opening_cash_from_row(row: sqlite3.Row) -> OpeningCash:
    return OpeningCash(
        id=row["id"],
        as_of_date=_required_date(row["as_of_date"]),
        amount_cents=row["amount_cents"],
        record_type=RecordType(row["record_type"]),
        account_label=row["account_label"],
        notes=row["notes"],
    )


def _tax_payment_from_row(row: sqlite3.Row) -> TaxPayment:
    return TaxPayment(
        id=row["id"],
        tax_kind=TaxKind(row["tax_kind"]),
        liability_key=row["liability_key"],
        due_date=_required_date(row["due_date"]),
        amount_cents=row["amount_cents"],
        record_type=TaxRecordType(row["record_type"]),
        payment_date=_date(row["payment_date"]),
        source_note=row["source_note"],
        review_status=ReviewStatus(row["review_status"]),
    )


def _owner_draw_from_row(row: sqlite3.Row) -> OwnerDraw:
    return OwnerDraw(
        id=row["id"],
        draw_date=_required_date(row["draw_date"]),
        amount_cents=row["amount_cents"],
        record_type=RecordType(row["record_type"]),
        notes=row["notes"],
    )


def _contains_json_float(value: object) -> bool:
    if isinstance(value, float):
        return True
    if isinstance(value, dict):
        return any(
            _contains_json_float(key) or _contains_json_float(item) for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_json_float(item) for item in value)
    return False


class Repository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection

    # Scenarios and assumptions

    def add_scenario(self, scenario: Scenario) -> Scenario:
        try:
            with self.connection:
                cursor = self.connection.execute(
                    "INSERT INTO scenarios (name, description, is_default) VALUES (?, ?, ?)",
                    (scenario.name.strip(), scenario.description, int(scenario.is_default)),
                )
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"cannot add scenario: {exc}") from exc
        return replace(scenario, id=int(cursor.lastrowid))

    def get_scenario(self, scenario_id: int) -> Scenario:
        row = self.connection.execute(
            "SELECT id, name, description, is_default FROM scenarios WHERE id = ?",
            (scenario_id,),
        ).fetchone()
        if row is None:
            raise RecordNotFound(f"scenario {scenario_id} not found")
        return Scenario(
            id=row["id"],
            name=row["name"],
            description=row["description"],
            is_default=bool(row["is_default"]),
        )

    def set_assumption(self, assumption: Assumption) -> Assumption:
        try:
            decoded = json.loads(assumption.value_json)
        except json.JSONDecodeError as exc:
            raise RepositoryError("assumption value_json must be valid JSON") from exc
        if _contains_json_float(decoded):
            raise RepositoryError(
                "assumption JSON must not contain floats; use integer cents or quoted decimals"
            )
        if assumption.scenario_id is not None:
            self.get_scenario(assumption.scenario_id)
        if assumption.scenario_id is None:
            existing = self.connection.execute(
                "SELECT id FROM assumptions WHERE scenario_id IS NULL AND key = ?",
                (assumption.key,),
            ).fetchone()
        else:
            existing = self.connection.execute(
                "SELECT id FROM assumptions WHERE scenario_id = ? AND key = ?",
                (assumption.scenario_id, assumption.key),
            ).fetchone()

        try:
            with self.connection:
                if existing is None:
                    cursor = self.connection.execute(
                        """
                        INSERT INTO assumptions
                            (scenario_id, key, value_json, status, source_note)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            assumption.scenario_id,
                            assumption.key,
                            assumption.value_json,
                            assumption.status,
                            assumption.source_note,
                        ),
                    )
                    assumption_id = int(cursor.lastrowid)
                else:
                    assumption_id = int(existing["id"])
                    self.connection.execute(
                        """
                        UPDATE assumptions
                        SET value_json = ?, status = ?, source_note = ?,
                            updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                        WHERE id = ?
                        """,
                        (
                            assumption.value_json,
                            assumption.status,
                            assumption.source_note,
                            assumption_id,
                        ),
                    )
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"cannot store assumption: {exc}") from exc
        return replace(assumption, id=assumption_id)

    def get_assumptions(self, scenario_id: int | None = None) -> list[Assumption]:
        if scenario_id is None:
            rows = self.connection.execute(
                "SELECT * FROM assumptions WHERE scenario_id IS NULL ORDER BY key"
            ).fetchall()
        else:
            self.get_scenario(scenario_id)
            rows = self.connection.execute(
                "SELECT * FROM assumptions WHERE scenario_id = ? ORDER BY key",
                (scenario_id,),
            ).fetchall()
        return [
            Assumption(
                id=row["id"],
                scenario_id=row["scenario_id"],
                key=row["key"],
                value_json=row["value_json"],
                status=ReviewStatus(row["status"]),
                source_note=row["source_note"],
            )
            for row in rows
        ]

    # Counterparties

    def add_counterparty(self, counterparty: Counterparty) -> Counterparty:
        try:
            with self.connection:
                cursor = self.connection.execute(
                    """
                    INSERT INTO counterparties
                        (name, country_code, is_business, vat_id, vat_status, notes)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        counterparty.name.strip(),
                        counterparty.country_code,
                        int(counterparty.is_business),
                        counterparty.vat_id,
                        counterparty.vat_status,
                        counterparty.notes,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"cannot add counterparty: {exc}") from exc
        return replace(counterparty, id=int(cursor.lastrowid))

    def get_counterparty(self, counterparty_id: int) -> Counterparty:
        row = self.connection.execute(
            "SELECT * FROM counterparties WHERE id = ?", (counterparty_id,)
        ).fetchone()
        if row is None:
            raise RecordNotFound(f"counterparty {counterparty_id} not found")
        return Counterparty(
            id=row["id"],
            name=row["name"],
            country_code=row["country_code"],
            is_business=bool(row["is_business"]),
            vat_id=row["vat_id"],
            vat_status=VatStatus(row["vat_status"]),
            notes=row["notes"],
        )

    # Invoices and receipts

    def add_invoice(self, invoice: Invoice) -> Invoice:
        counterparty = self.get_counterparty(invoice.counterparty_id)
        if invoice.document_kind is DocumentKind.CREDIT_NOTE:
            raise UnsupportedCaseError("credit-note treatment is not supported yet")
        self._validate_invoice_scope(invoice, counterparty)
        if (
            invoice.record_type is RecordType.ACTUAL
            and invoice.status is DocumentStatus.ISSUED
            and not (invoice.document_number or "").strip()
        ):
            raise RepositoryError("an issued actual invoice requires document_number")

        try:
            with self.connection:
                cursor = self.connection.execute(
                    """
                    INSERT INTO invoices
                        (counterparty_id, record_type, document_kind, document_number,
                         issue_date, treatment, treatment_rule_id, status,
                         cassa_rivalsa_cents, bollo_cents, ritenuta_cents, total_cents, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        invoice.counterparty_id,
                        invoice.record_type,
                        invoice.document_kind,
                        _as_optional_text(invoice.document_number),
                        _iso(invoice.issue_date) if invoice.issue_date else None,
                        invoice.treatment,
                        _as_optional_text(invoice.treatment_rule_id),
                        invoice.status,
                        invoice.cassa_rivalsa_cents,
                        invoice.bollo_cents,
                        invoice.ritenuta_cents,
                        invoice.total_cents,
                        invoice.notes,
                    ),
                )
                invoice_id = int(cursor.lastrowid)
                for line in invoice.lines:
                    self.connection.execute(
                        """
                        INSERT INTO invoice_lines
                            (invoice_id, line_number, description, net_cents,
                             iva_rate_pct, iva_cents, iva_nature_code)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            invoice_id,
                            line.line_number,
                            line.description.strip(),
                            line.net_cents,
                            str(line.iva_rate_pct),
                            line.iva_cents,
                            _as_optional_text(line.iva_nature_code),
                        ),
                    )
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"cannot add invoice: {exc}") from exc
        return replace(invoice, id=invoice_id)

    def _validate_invoice_scope(self, invoice: Invoice, counterparty: Counterparty) -> None:
        if invoice.treatment is InvoiceTreatment.DOMESTIC:
            if counterparty.country_code != "IT":
                raise UnsupportedCaseError("domestic treatment requires an Italian counterparty")
            return

        if invoice.treatment is not InvoiceTreatment.EU_B2B_SERVICES:
            raise UnsupportedCaseError(f"unsupported invoice treatment: {invoice.treatment}")
        if (
            counterparty.country_code not in EU_B2B_COUNTRY_CODES
            or counterparty.country_code == "IT"
        ):
            raise UnsupportedCaseError("EU B2B services require a non-Italian EU customer country")
        if not counterparty.is_business:
            raise UnsupportedCaseError("EU B2B services require a business customer")
        if counterparty.vat_status not in {VatStatus.PROVIDED, VatStatus.VERIFIED}:
            raise UnsupportedCaseError(
                "EU B2B services require provided or verified customer VAT status"
            )
        if not counterparty.vat_id:
            raise UnsupportedCaseError("EU B2B services require a customer VAT ID")
        if not (invoice.treatment_rule_id or "").strip():
            raise UnsupportedCaseError("EU B2B services require a reviewed treatment_rule_id")
        missing_nature = [line.line_number for line in invoice.lines if not line.iva_nature_code]
        if missing_nature:
            raise UnsupportedCaseError(
                "EU B2B invoice lines require an IVA nature code: "
                + ", ".join(str(number) for number in missing_nature)
            )

    def get_invoice(self, invoice_id: int) -> Invoice:
        row = self.connection.execute(
            "SELECT * FROM invoices WHERE id = ?", (invoice_id,)
        ).fetchone()
        if row is None:
            raise RecordNotFound(f"invoice {invoice_id} not found")
        line_rows = self.connection.execute(
            "SELECT * FROM invoice_lines WHERE invoice_id = ? ORDER BY line_number",
            (invoice_id,),
        ).fetchall()
        lines = tuple(
            InvoiceLine(
                line_number=line["line_number"],
                description=line["description"],
                net_cents=line["net_cents"],
                iva_rate_pct=Decimal(line["iva_rate_pct"]),
                iva_cents=line["iva_cents"],
                iva_nature_code=line["iva_nature_code"],
            )
            for line in line_rows
        )
        return Invoice(
            id=row["id"],
            counterparty_id=row["counterparty_id"],
            record_type=RecordType(row["record_type"]),
            document_kind=DocumentKind(row["document_kind"]),
            document_number=row["document_number"],
            issue_date=_date(row["issue_date"]),
            treatment=InvoiceTreatment(row["treatment"]),
            treatment_rule_id=row["treatment_rule_id"],
            status=DocumentStatus(row["status"]),
            cassa_rivalsa_cents=row["cassa_rivalsa_cents"],
            bollo_cents=row["bollo_cents"],
            ritenuta_cents=row["ritenuta_cents"],
            total_cents=row["total_cents"],
            lines=lines,
            notes=row["notes"],
        )

    def add_receipt(self, receipt: Receipt) -> Receipt:
        invoice = self.get_invoice(receipt.invoice_id)
        if invoice.status is DocumentStatus.CANCELLED:
            raise RepositoryError("cannot add a receipt to a cancelled invoice")
        if invoice.document_kind is DocumentKind.CREDIT_NOTE:
            raise UnsupportedCaseError("credit-note receipts are not supported yet")
        if (
            receipt.record_type is RecordType.ACTUAL
            and invoice.record_type is not RecordType.ACTUAL
        ):
            raise RepositoryError("an actual receipt cannot settle a forecast invoice")

        allocated = self.connection.execute(
            "SELECT COALESCE(SUM(cash_received_cents + tax_withheld_cents), 0) AS total "
            "FROM receipts WHERE invoice_id = ?",
            (receipt.invoice_id,),
        ).fetchone()["total"]
        if allocated + receipt.allocated_cents > invoice.total_cents:
            raise RepositoryError(
                "receipt allocation exceeds invoice total: "
                f"already {allocated}, adding {receipt.allocated_cents}, "
                f"invoice total {invoice.total_cents}"
            )

        try:
            with self.connection:
                cursor = self.connection.execute(
                    """
                    INSERT INTO receipts
                        (invoice_id, receipt_date, cash_received_cents,
                         tax_withheld_cents, record_type, notes)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        receipt.invoice_id,
                        _iso(receipt.receipt_date),
                        receipt.cash_received_cents,
                        receipt.tax_withheld_cents,
                        receipt.record_type,
                        receipt.notes,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"cannot add receipt: {exc}") from exc
        return replace(receipt, id=int(cursor.lastrowid))

    def get_receipts(self, invoice_id: int) -> list[Receipt]:
        self.get_invoice(invoice_id)
        rows = self.connection.execute(
            "SELECT * FROM receipts WHERE invoice_id = ? ORDER BY receipt_date, id",
            (invoice_id,),
        ).fetchall()
        return [_receipt_from_row(row) for row in rows]

    def list_receipts(self) -> list[Receipt]:
        rows = self.connection.execute(
            "SELECT * FROM receipts ORDER BY receipt_date, id"
        ).fetchall()
        return [_receipt_from_row(row) for row in rows]

    # Expenses and payments

    def add_expense(self, expense: Expense) -> Expense:
        try:
            with self.connection:
                cursor = self.connection.execute(
                    """
                    INSERT INTO expenses
                        (supplier_name, category_key, record_type, document_number,
                         document_date, taxable_amount_cents, iva_cents, total_cents,
                         iva_detraibile_bp, deducibile_bp, asset_treatment,
                         treatment_rule_id, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        expense.supplier_name.strip(),
                        expense.category_key.strip(),
                        expense.record_type,
                        _as_optional_text(expense.document_number),
                        _iso(expense.document_date) if expense.document_date else None,
                        expense.taxable_amount_cents,
                        expense.iva_cents,
                        expense.total_cents,
                        rate_to_basis_points(
                            expense.iva_detraibile_pct, field="iva_detraibile_pct"
                        ),
                        rate_to_basis_points(expense.deducibile_pct, field="deducibile_pct"),
                        expense.asset_treatment,
                        _as_optional_text(expense.treatment_rule_id),
                        expense.notes,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"cannot add expense: {exc}") from exc
        return replace(expense, id=int(cursor.lastrowid))

    def get_expense(self, expense_id: int) -> Expense:
        row = self.connection.execute(
            "SELECT * FROM expenses WHERE id = ?", (expense_id,)
        ).fetchone()
        if row is None:
            raise RecordNotFound(f"expense {expense_id} not found")
        return Expense(
            id=row["id"],
            supplier_name=row["supplier_name"],
            category_key=row["category_key"],
            record_type=RecordType(row["record_type"]),
            document_number=row["document_number"],
            document_date=_date(row["document_date"]),
            taxable_amount_cents=row["taxable_amount_cents"],
            iva_cents=row["iva_cents"],
            total_cents=row["total_cents"],
            iva_detraibile_pct=basis_points_to_rate(row["iva_detraibile_bp"]),
            deducibile_pct=basis_points_to_rate(row["deducibile_bp"]),
            asset_treatment=AssetTreatment(row["asset_treatment"]),
            treatment_rule_id=row["treatment_rule_id"],
            notes=row["notes"],
        )

    def add_expense_payment(self, payment: ExpensePayment) -> ExpensePayment:
        expense = self.get_expense(payment.expense_id)
        if (
            payment.record_type is RecordType.ACTUAL
            and expense.record_type is not RecordType.ACTUAL
        ):
            raise RepositoryError("an actual expense payment cannot settle a forecast expense")
        paid = self.connection.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) AS total "
            "FROM expense_payments WHERE expense_id = ?",
            (payment.expense_id,),
        ).fetchone()["total"]
        if paid + payment.amount_cents > expense.total_cents:
            raise RepositoryError(
                "expense payments exceed expense total: "
                f"already {paid}, adding {payment.amount_cents}, "
                f"expense total {expense.total_cents}"
            )
        try:
            with self.connection:
                cursor = self.connection.execute(
                    """
                    INSERT INTO expense_payments
                        (expense_id, payment_date, amount_cents, record_type, notes)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        payment.expense_id,
                        _iso(payment.payment_date),
                        payment.amount_cents,
                        payment.record_type,
                        payment.notes,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"cannot add expense payment: {exc}") from exc
        return replace(payment, id=int(cursor.lastrowid))

    def list_expense_payments(self) -> list[ExpensePayment]:
        rows = self.connection.execute(
            "SELECT * FROM expense_payments ORDER BY payment_date, id"
        ).fetchall()
        return [_expense_payment_from_row(row) for row in rows]

    # Scheduled cash and tax records

    def add_fixed_cost_schedule(self, schedule: FixedCostSchedule) -> FixedCostSchedule:
        try:
            with self.connection:
                cursor = self.connection.execute(
                    """
                    INSERT INTO fixed_cost_schedules
                        (label, category_key, amount_cents, recurrence, start_date,
                         end_date, day_of_month, month_of_year, record_type, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        schedule.label.strip(),
                        schedule.category_key.strip(),
                        schedule.amount_cents,
                        schedule.recurrence,
                        _iso(schedule.start_date),
                        _iso(schedule.end_date) if schedule.end_date else None,
                        schedule.day_of_month,
                        schedule.month_of_year,
                        schedule.record_type,
                        schedule.notes,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"cannot add fixed-cost schedule: {exc}") from exc
        return replace(schedule, id=int(cursor.lastrowid))

    def get_fixed_cost_schedule(self, schedule_id: int) -> FixedCostSchedule:
        row = self.connection.execute(
            "SELECT * FROM fixed_cost_schedules WHERE id = ?", (schedule_id,)
        ).fetchone()
        if row is None:
            raise RecordNotFound(f"fixed-cost schedule {schedule_id} not found")
        return _fixed_cost_schedule_from_row(row)

    def list_fixed_cost_schedules(self) -> list[FixedCostSchedule]:
        rows = self.connection.execute(
            "SELECT * FROM fixed_cost_schedules ORDER BY start_date, id"
        ).fetchall()
        return [_fixed_cost_schedule_from_row(row) for row in rows]

    def add_opening_cash(self, opening: OpeningCash) -> OpeningCash:
        try:
            with self.connection:
                cursor = self.connection.execute(
                    """
                    INSERT INTO opening_cash
                        (as_of_date, amount_cents, record_type, account_label, notes)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        _iso(opening.as_of_date),
                        opening.amount_cents,
                        opening.record_type,
                        opening.account_label.strip(),
                        opening.notes,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"cannot add opening cash: {exc}") from exc
        return replace(opening, id=int(cursor.lastrowid))

    def list_opening_cash(self) -> list[OpeningCash]:
        rows = self.connection.execute(
            "SELECT * FROM opening_cash ORDER BY as_of_date, id"
        ).fetchall()
        return [_opening_cash_from_row(row) for row in rows]

    def add_owner_draw(self, draw: OwnerDraw) -> OwnerDraw:
        try:
            with self.connection:
                cursor = self.connection.execute(
                    """
                    INSERT INTO owner_draws (draw_date, amount_cents, record_type, notes)
                    VALUES (?, ?, ?, ?)
                    """,
                    (_iso(draw.draw_date), draw.amount_cents, draw.record_type, draw.notes),
                )
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"cannot add owner draw: {exc}") from exc
        return replace(draw, id=int(cursor.lastrowid))

    def list_owner_draws(self) -> list[OwnerDraw]:
        rows = self.connection.execute(
            "SELECT * FROM owner_draws ORDER BY draw_date, id"
        ).fetchall()
        return [_owner_draw_from_row(row) for row in rows]

    def add_tax_payment(self, payment: TaxPayment) -> TaxPayment:
        if payment.record_type is TaxRecordType.MANUAL_FORECAST and not payment.source_note.strip():
            raise RepositoryError(
                "manual tax forecasts require a source_note explaining their origin"
            )
        try:
            with self.connection:
                cursor = self.connection.execute(
                    """
                    INSERT INTO tax_payments
                        (tax_kind, liability_key, due_date, amount_cents, record_type,
                         payment_date, source_note, review_status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        payment.tax_kind,
                        payment.liability_key,
                        _iso(payment.due_date),
                        payment.amount_cents,
                        payment.record_type,
                        _iso(payment.payment_date) if payment.payment_date else None,
                        payment.source_note,
                        payment.review_status,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"cannot add tax payment: {exc}") from exc
        return replace(payment, id=int(cursor.lastrowid))

    def get_tax_payment(self, payment_id: int) -> TaxPayment:
        row = self.connection.execute(
            "SELECT * FROM tax_payments WHERE id = ?", (payment_id,)
        ).fetchone()
        if row is None:
            raise RecordNotFound(f"tax payment {payment_id} not found")
        return _tax_payment_from_row(row)

    def list_tax_payments(self) -> list[TaxPayment]:
        rows = self.connection.execute(
            "SELECT * FROM tax_payments ORDER BY due_date, id"
        ).fetchall()
        return [_tax_payment_from_row(row) for row in rows]

    def set_year_tax_input(self, tax_input: YearTaxInput) -> YearTaxInput:
        try:
            with self.connection:
                self.connection.execute(
                    """
                    INSERT INTO year_tax_inputs
                        (tax_year, other_taxable_income_cents, other_credits_cents,
                         status, source_note)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT (tax_year) DO UPDATE SET
                        other_taxable_income_cents = excluded.other_taxable_income_cents,
                        other_credits_cents = excluded.other_credits_cents,
                        status = excluded.status,
                        source_note = excluded.source_note,
                        updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    """,
                    (
                        tax_input.tax_year,
                        tax_input.other_taxable_income_cents,
                        tax_input.other_credits_cents,
                        tax_input.status,
                        tax_input.source_note,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"cannot store year tax input: {exc}") from exc
        return tax_input

    def get_year_tax_input(self, tax_year: int) -> YearTaxInput | None:
        row = self.connection.execute(
            "SELECT * FROM year_tax_inputs WHERE tax_year = ?", (tax_year,)
        ).fetchone()
        if row is None:
            return None
        return YearTaxInput(
            tax_year=row["tax_year"],
            other_taxable_income_cents=row["other_taxable_income_cents"],
            other_credits_cents=row["other_credits_cents"],
            status=TaxInputStatus(row["status"]),
            source_note=row["source_note"],
        )


def row_to_jsonable(row: sqlite3.Row) -> dict[str, Any]:
    """Expose a row as a plain mapping for tests and future exports."""
    return dict(row)
