"""Deterministic recurrence expansion and pre-tax monthly cash calendar.

The calendar places stored cash movements on their cash dates. It does not
calculate estimated tax liabilities, reserves, or required invoicing.
"""

from calendar import monthrange
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from engine.models import (
    ExpensePayment,
    FixedCostSchedule,
    OpeningCash,
    OwnerDraw,
    Receipt,
    RecordType,
    Recurrence,
    TaxPayment,
    TaxRecordType,
)
from engine.trace import Trace, TraceLine


class CashflowInputError(ValueError):
    """Raised when a cash calendar cannot be built from the supplied inputs."""


class CashEventKind(StrEnum):
    RECEIPT = "receipt"
    EXPENSE_PAYMENT = "expense_payment"
    FIXED_COST = "fixed_cost"
    TAX_PAYMENT = "tax_payment"
    OWNER_DRAW = "owner_draw"


class CashDirection(StrEnum):
    INFLOW = "inflow"
    OUTFLOW = "outflow"


@dataclass(frozen=True, slots=True)
class CashEvent:
    event_date: date
    direction: CashDirection
    kind: CashEventKind
    amount_cents: int
    record_type: RecordType
    label: str
    source_ref: str

    def __post_init__(self) -> None:
        if isinstance(self.amount_cents, bool) or self.amount_cents <= 0:
            raise ValueError("cash event amount_cents must be a positive integer")
        if not self.label.strip():
            raise ValueError("cash event label must not be empty")
        if not self.source_ref.strip():
            raise ValueError("cash event source_ref must not be empty")

    @property
    def signed_cents(self) -> int:
        if self.direction is CashDirection.INFLOW:
            return self.amount_cents
        return -self.amount_cents


@dataclass(frozen=True, slots=True)
class MonthlyCashPeriod:
    month: date
    opening_cents: int
    receipts_cents: int
    expense_payments_cents: int
    fixed_costs_cents: int
    tax_payments_cents: int
    owner_draws_cents: int
    closing_cents: int

    def __post_init__(self) -> None:
        if self.month.day != 1:
            raise ValueError("monthly period must start on day 1")
        category_values = (
            self.receipts_cents,
            self.expense_payments_cents,
            self.fixed_costs_cents,
            self.tax_payments_cents,
            self.owner_draws_cents,
        )
        if any(
            isinstance(value, bool) or not isinstance(value, int) or value < 0
            for value in category_values
        ):
            raise ValueError("cash category totals must be non-negative integers")
        if any(
            isinstance(value, bool) or not isinstance(value, int)
            for value in (self.opening_cents, self.closing_cents)
        ):
            raise ValueError("opening and closing cash must be integer cents")
        if self.closing_cents != self.opening_cents + self.inflows_cents - self.outflows_cents:
            raise ValueError("monthly closing cash does not reconcile")

    @property
    def inflows_cents(self) -> int:
        return self.receipts_cents

    @property
    def outflows_cents(self) -> int:
        return (
            self.expense_payments_cents
            + self.fixed_costs_cents
            + self.tax_payments_cents
            + self.owner_draws_cents
        )

    @property
    def net_cents(self) -> int:
        return self.inflows_cents - self.outflows_cents


@dataclass(frozen=True, slots=True)
class CashCalendar:
    horizon_start: date
    horizon_end: date
    includes_forecast: bool
    opening_cash_cents: int
    periods: tuple[MonthlyCashPeriod, ...]
    events: tuple[CashEvent, ...]
    trace: Trace

    def __post_init__(self) -> None:
        if self.horizon_end < self.horizon_start:
            raise ValueError("cash calendar horizon_end cannot precede horizon_start")
        if not self.periods:
            raise ValueError("cash calendar must contain at least one monthly period")
        if self.periods[0].opening_cents != self.opening_cash_cents:
            raise ValueError("first period opening cash does not match opening_cash_cents")
        for previous, current in zip(self.periods[:-1], self.periods[1:], strict=True):
            if current.opening_cents != previous.closing_cents:
                raise ValueError("monthly cash periods do not chain correctly")
        for event in self.events:
            if not self.horizon_start <= event.event_date <= self.horizon_end:
                raise ValueError("cash event lies outside the calendar horizon")


def _validate_horizon(horizon_start: date, horizon_end: date) -> None:
    if horizon_end < horizon_start:
        raise CashflowInputError("horizon_end cannot precede horizon_start")


def _date_with_clamped_day(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, monthrange(year, month)[1]))


def _month_index(value: date) -> int:
    return value.year * 12 + value.month - 1


def _index_parts(index: int) -> tuple[int, int]:
    return index // 12, index % 12 + 1


def _is_selected(record_type: RecordType, includes_forecast: bool) -> bool:
    return record_type is RecordType.ACTUAL or includes_forecast


def _source_ref(kind: str, record_id: int | None) -> str:
    return f"{kind}:{record_id}" if record_id is not None else f"{kind}:unsaved"


def expand_fixed_cost_schedule(
    schedule: FixedCostSchedule,
    horizon_start: date,
    horizon_end: date,
) -> tuple[date, ...]:
    """Expand one schedule into occurrence dates inside an inclusive horizon.

    Day 31 is clamped to the last valid day of shorter months. Quarterly
    occurrences are anchored to the start month. The schedule end date and the
    horizon are inclusive. Occurrences never precede the schedule start date.
    """
    _validate_horizon(horizon_start, horizon_end)
    if schedule.end_date is not None and horizon_start > schedule.end_date:
        return ()
    effective_end = min(horizon_end, schedule.end_date or horizon_end)
    if effective_end < horizon_start:
        return ()

    occurrence_dates: list[date] = []
    if schedule.recurrence is Recurrence.ONCE:
        if horizon_start <= schedule.start_date <= effective_end:
            occurrence_dates.append(schedule.start_date)
        return tuple(occurrence_dates)

    if schedule.recurrence is Recurrence.MONTHLY:
        day = schedule.day_of_month or 0
        start_index = max(_month_index(schedule.start_date), _month_index(horizon_start))
        end_index = _month_index(effective_end)
        for index in range(start_index, end_index + 1):
            year, month = _index_parts(index)
            candidate = _date_with_clamped_day(year, month, day)
            if horizon_start <= candidate <= effective_end and candidate >= schedule.start_date:
                occurrence_dates.append(candidate)
    elif schedule.recurrence is Recurrence.QUARTERLY:
        day = schedule.day_of_month or 0
        anchor_index = _month_index(schedule.start_date)
        first_index = max(anchor_index, _month_index(horizon_start))
        offset = first_index - anchor_index
        index = anchor_index + ((offset + 2) // 3) * 3
        end_index = _month_index(effective_end)
        while index <= end_index:
            year, month = _index_parts(index)
            candidate = _date_with_clamped_day(year, month, day)
            if horizon_start <= candidate <= effective_end and candidate >= schedule.start_date:
                occurrence_dates.append(candidate)
            index += 3
    elif schedule.recurrence is Recurrence.YEARLY:
        if schedule.month_of_year is None or schedule.day_of_month is None:
            raise CashflowInputError("yearly schedule is missing month/day")
        for year in range(
            max(schedule.start_date.year, horizon_start.year),
            effective_end.year + 1,
        ):
            candidate = _date_with_clamped_day(year, schedule.month_of_year, schedule.day_of_month)
            if horizon_start <= candidate <= effective_end and candidate >= schedule.start_date:
                occurrence_dates.append(candidate)
    else:
        raise CashflowInputError(f"unsupported recurrence: {schedule.recurrence}")

    return tuple(sorted(occurrence_dates))


def _opening_cash_cents(
    records: Iterable[OpeningCash],
    horizon_start: date,
    includes_forecast: bool,
) -> int:
    selected = [record for record in records if _is_selected(record.record_type, includes_forecast)]
    if not selected:
        raise CashflowInputError(
            "at least one explicit opening-cash record is required for the selected view"
        )
    seen_accounts: set[str] = set()
    for record in selected:
        if record.as_of_date > horizon_start:
            raise CashflowInputError(
                f"opening cash dated {record.as_of_date} is after horizon start {horizon_start}"
            )
        if record.account_label in seen_accounts:
            raise CashflowInputError(
                "multiple selected opening-cash snapshots exist for account "
                f"{record.account_label!r}; supply one balance per account"
            )
        seen_accounts.add(record.account_label)
    return sum(record.amount_cents for record in selected)


def build_cash_events(
    *,
    horizon_start: date,
    horizon_end: date,
    includes_forecast: bool,
    receipts: Iterable[Receipt] = (),
    expense_payments: Iterable[ExpensePayment] = (),
    fixed_cost_schedules: Iterable[FixedCostSchedule] = (),
    tax_payments: Iterable[TaxPayment] = (),
    owner_draws: Iterable[OwnerDraw] = (),
) -> tuple[CashEvent, ...]:
    """Build sorted cash events for an inclusive horizon.

    Invoice issue dates are irrelevant here: receipts contribute on their
    receipt dates. Tax withheld is not customer cash and therefore is not an
    inflow. Actual tax payments use payment_date; manual forecasts use due_date.
    """
    _validate_horizon(horizon_start, horizon_end)
    events: list[CashEvent] = []

    for receipt in receipts:
        if not _is_selected(receipt.record_type, includes_forecast):
            continue
        if receipt.cash_received_cents == 0:
            continue
        if horizon_start <= receipt.receipt_date <= horizon_end:
            events.append(
                CashEvent(
                    event_date=receipt.receipt_date,
                    direction=CashDirection.INFLOW,
                    kind=CashEventKind.RECEIPT,
                    amount_cents=receipt.cash_received_cents,
                    record_type=receipt.record_type,
                    label=f"Customer receipt for invoice {receipt.invoice_id}",
                    source_ref=_source_ref("receipt", receipt.id),
                )
            )

    for payment in expense_payments:
        if not _is_selected(payment.record_type, includes_forecast):
            continue
        if horizon_start <= payment.payment_date <= horizon_end:
            events.append(
                CashEvent(
                    event_date=payment.payment_date,
                    direction=CashDirection.OUTFLOW,
                    kind=CashEventKind.EXPENSE_PAYMENT,
                    amount_cents=payment.amount_cents,
                    record_type=payment.record_type,
                    label=f"Expense payment for expense {payment.expense_id}",
                    source_ref=_source_ref("expense_payment", payment.id),
                )
            )

    for schedule in fixed_cost_schedules:
        if not _is_selected(schedule.record_type, includes_forecast):
            continue
        for occurrence in expand_fixed_cost_schedule(schedule, horizon_start, horizon_end):
            events.append(
                CashEvent(
                    event_date=occurrence,
                    direction=CashDirection.OUTFLOW,
                    kind=CashEventKind.FIXED_COST,
                    amount_cents=schedule.amount_cents,
                    record_type=schedule.record_type,
                    label=schedule.label,
                    source_ref=_source_ref("fixed_cost_schedule", schedule.id),
                )
            )

    for tax_payment in tax_payments:
        selected_type = (
            RecordType.ACTUAL
            if tax_payment.record_type is TaxRecordType.ACTUAL
            else RecordType.FORECAST
        )
        if not _is_selected(selected_type, includes_forecast):
            continue
        event_date = (
            tax_payment.payment_date
            if tax_payment.record_type is TaxRecordType.ACTUAL
            else tax_payment.due_date
        )
        if event_date is None:
            raise CashflowInputError("actual tax payment is missing payment_date")
        if horizon_start <= event_date <= horizon_end:
            events.append(
                CashEvent(
                    event_date=event_date,
                    direction=CashDirection.OUTFLOW,
                    kind=CashEventKind.TAX_PAYMENT,
                    amount_cents=tax_payment.amount_cents,
                    record_type=selected_type,
                    label=f"{tax_payment.tax_kind.value} tax payment",
                    source_ref=_source_ref("tax_payment", tax_payment.id),
                )
            )

    for draw in owner_draws:
        if not _is_selected(draw.record_type, includes_forecast):
            continue
        if horizon_start <= draw.draw_date <= horizon_end:
            events.append(
                CashEvent(
                    event_date=draw.draw_date,
                    direction=CashDirection.OUTFLOW,
                    kind=CashEventKind.OWNER_DRAW,
                    amount_cents=draw.amount_cents,
                    record_type=draw.record_type,
                    label="Owner draw (non-deductible)",
                    source_ref=_source_ref("owner_draw", draw.id),
                )
            )

    return tuple(
        sorted(
            events,
            key=lambda event: (
                event.event_date,
                event.kind.value,
                event.label,
                event.amount_cents,
                event.record_type.value,
            ),
        )
    )


def build_monthly_cash_calendar(
    *,
    horizon_start: date,
    horizon_end: date,
    includes_forecast: bool,
    opening_cash: Iterable[OpeningCash],
    receipts: Iterable[Receipt] = (),
    expense_payments: Iterable[ExpensePayment] = (),
    fixed_cost_schedules: Iterable[FixedCostSchedule] = (),
    tax_payments: Iterable[TaxPayment] = (),
    owner_draws: Iterable[OwnerDraw] = (),
) -> CashCalendar:
    """Build monthly opening/inflow/outflow/closing cash before estimated reserves."""
    _validate_horizon(horizon_start, horizon_end)
    opening_cash_cents = _opening_cash_cents(opening_cash, horizon_start, includes_forecast)
    events = build_cash_events(
        horizon_start=horizon_start,
        horizon_end=horizon_end,
        includes_forecast=includes_forecast,
        receipts=receipts,
        expense_payments=expense_payments,
        fixed_cost_schedules=fixed_cost_schedules,
        tax_payments=tax_payments,
        owner_draws=owner_draws,
    )

    events_by_month: dict[tuple[int, int], list[CashEvent]] = {}
    for event in events:
        events_by_month.setdefault((event.event_date.year, event.event_date.month), []).append(
            event
        )

    periods: list[MonthlyCashPeriod] = []
    cursor = date(horizon_start.year, horizon_start.month, 1)
    last_month = date(horizon_end.year, horizon_end.month, 1)
    running_cash = opening_cash_cents
    while cursor <= last_month:
        month_events = events_by_month.get((cursor.year, cursor.month), [])
        receipts_cents = sum(
            event.amount_cents for event in month_events if event.kind is CashEventKind.RECEIPT
        )
        expense_payments_cents = sum(
            event.amount_cents
            for event in month_events
            if event.kind is CashEventKind.EXPENSE_PAYMENT
        )
        fixed_costs_cents = sum(
            event.amount_cents for event in month_events if event.kind is CashEventKind.FIXED_COST
        )
        tax_payments_cents = sum(
            event.amount_cents for event in month_events if event.kind is CashEventKind.TAX_PAYMENT
        )
        owner_draws_cents = sum(
            event.amount_cents for event in month_events if event.kind is CashEventKind.OWNER_DRAW
        )
        closing_cents = (
            running_cash
            + receipts_cents
            - expense_payments_cents
            - fixed_costs_cents
            - tax_payments_cents
            - owner_draws_cents
        )
        periods.append(
            MonthlyCashPeriod(
                month=cursor,
                opening_cents=running_cash,
                receipts_cents=receipts_cents,
                expense_payments_cents=expense_payments_cents,
                fixed_costs_cents=fixed_costs_cents,
                tax_payments_cents=tax_payments_cents,
                owner_draws_cents=owner_draws_cents,
                closing_cents=closing_cents,
            )
        )
        running_cash = closing_cents
        cursor = date(cursor.year + (cursor.month == 12), cursor.month % 12 + 1, 1)

    trace = Trace(
        "Pre-tax monthly cash calendar",
        warnings=(
            "This calendar excludes estimated unpaid tax reserves and required-invoicing targets.",
            "Forecast records are included."
            if includes_forecast
            else "Forecast records are excluded.",
        ),
    )
    for period in periods:
        month_ref = period.month.isoformat()
        trace = trace.add(
            TraceLine(
                label=f"{month_ref} opening cash",
                formula="prior closing cash or selected opening cash",
                amount_cents=period.opening_cents,
                input_refs=("opening_cash", month_ref),
            )
        )
        for label, amount, ref in (
            ("customer receipts", period.receipts_cents, "receipts"),
            ("expense payments", -period.expense_payments_cents, "expense_payments"),
            ("fixed costs", -period.fixed_costs_cents, "fixed_cost_schedules"),
            ("tax payments and manual forecasts", -period.tax_payments_cents, "tax_payments"),
            ("owner draws", -period.owner_draws_cents, "owner_draws"),
        ):
            trace = trace.add(
                TraceLine(
                    label=f"{month_ref} {label}",
                    formula=f"sum of {ref} dated in the month",
                    amount_cents=amount,
                    input_refs=(ref,),
                )
            )
        trace = trace.add(
            TraceLine(
                label=f"{month_ref} closing cash",
                formula=(
                    "opening + customer receipts - expense payments - fixed costs "
                    "- tax payments - owner draws"
                ),
                amount_cents=period.closing_cents,
                input_refs=(month_ref,),
            )
        )

    return CashCalendar(
        horizon_start=horizon_start,
        horizon_end=horizon_end,
        includes_forecast=includes_forecast,
        opening_cash_cents=opening_cash_cents,
        periods=tuple(periods),
        events=events,
        trace=trace,
    )
