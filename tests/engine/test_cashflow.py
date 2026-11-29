from datetime import date

from engine.cashflow import (
    CashDirection,
    CashEventKind,
    build_cash_events,
    build_monthly_cash_calendar,
    expand_fixed_cost_schedule,
)
from engine.models import (
    ExpensePayment,
    FixedCostSchedule,
    OpeningCash,
    OwnerDraw,
    Receipt,
    RecordType,
    Recurrence,
    ReviewStatus,
    TaxKind,
    TaxPayment,
    TaxRecordType,
)


def schedule(
    *,
    recurrence: Recurrence,
    start: date,
    day: int | None = None,
    month: int | None = None,
    end: date | None = None,
    amount: int = 10_000,
    label: str = "Fixed cost",
    record_type: RecordType = RecordType.ACTUAL,
) -> FixedCostSchedule:
    return FixedCostSchedule(
        label=label,
        category_key="test_category",
        amount_cents=amount,
        recurrence=recurrence,
        start_date=start,
        end_date=end,
        day_of_month=day,
        month_of_year=month,
        record_type=record_type,
    )


def opening(
    amount: int = 100_000,
    *,
    as_of: date = date(2026, 1, 1),
    record_type: RecordType = RecordType.ACTUAL,
    label: str = "Business account",
) -> OpeningCash:
    return OpeningCash(
        as_of_date=as_of,
        amount_cents=amount,
        record_type=record_type,
        account_label=label,
    )


def receipt(
    amount: int,
    when: date,
    record_type: RecordType = RecordType.ACTUAL,
    invoice_id: int = 1,
) -> Receipt:
    return Receipt(
        invoice_id=invoice_id,
        receipt_date=when,
        cash_received_cents=amount,
        tax_withheld_cents=0,
        record_type=record_type,
    )


def expense_payment(
    amount: int, when: date, record_type: RecordType = RecordType.ACTUAL
) -> ExpensePayment:
    return ExpensePayment(
        expense_id=1,
        payment_date=when,
        amount_cents=amount,
        record_type=record_type,
    )


def actual_tax(amount: int, *, due: date, paid: date) -> TaxPayment:
    return TaxPayment(
        tax_kind=TaxKind.IRPEF,
        due_date=due,
        amount_cents=amount,
        record_type=TaxRecordType.ACTUAL,
        payment_date=paid,
        review_status=ReviewStatus.PROFESSIONAL_CONFIRMED,
    )


def manual_tax(amount: int, *, due: date) -> TaxPayment:
    return TaxPayment(
        tax_kind=TaxKind.IRPEF,
        due_date=due,
        amount_cents=amount,
        record_type=TaxRecordType.MANUAL_FORECAST,
        source_note="PG forecast",
        review_status=ReviewStatus.PROFESSIONAL_CONFIRMED,
    )


def draw(
    amount: int,
    when: date,
    record_type: RecordType = RecordType.ACTUAL,
) -> OwnerDraw:
    return OwnerDraw(
        draw_date=when,
        amount_cents=amount,
        record_type=record_type,
    )


# A-17: recurrence expansion


def test_monthly_day_31_clamps_short_month_and_leap_year() -> None:
    normal = schedule(
        recurrence=Recurrence.MONTHLY,
        start=date(2026, 1, 31),
        day=31,
    )
    assert expand_fixed_cost_schedule(normal, date(2026, 1, 1), date(2026, 4, 30)) == (
        date(2026, 1, 31),
        date(2026, 2, 28),
        date(2026, 3, 31),
        date(2026, 4, 30),
    )

    leap = schedule(
        recurrence=Recurrence.MONTHLY,
        start=date(2028, 1, 31),
        day=31,
    )
    assert expand_fixed_cost_schedule(leap, date(2028, 1, 1), date(2028, 3, 31)) == (
        date(2028, 1, 31),
        date(2028, 2, 29),
        date(2028, 3, 31),
    )


def test_quarterly_expands_from_start_month() -> None:
    quarterly = schedule(
        recurrence=Recurrence.QUARTERLY,
        start=date(2026, 1, 15),
        day=31,
    )
    assert expand_fixed_cost_schedule(quarterly, date(2026, 2, 1), date(2026, 12, 31)) == (
        date(2026, 4, 30),
        date(2026, 7, 31),
        date(2026, 10, 31),
    )

    aligned = schedule(
        recurrence=Recurrence.QUARTERLY,
        start=date(2026, 1, 1),
        day=15,
    )
    assert expand_fixed_cost_schedule(aligned, date(2026, 1, 1), date(2026, 12, 31)) == (
        date(2026, 1, 15),
        date(2026, 4, 15),
        date(2026, 7, 15),
        date(2026, 10, 15),
    )


def test_yearly_respects_month_day_end_date_and_horizon() -> None:
    yearly = schedule(
        recurrence=Recurrence.YEARLY,
        start=date(2026, 6, 15),
        month=2,
        day=29,
        end=date(2028, 2, 28),
    )
    assert expand_fixed_cost_schedule(yearly, date(2026, 1, 1), date(2029, 12, 31)) == (
        date(2027, 2, 28),
    )

    open_ended = schedule(
        recurrence=Recurrence.YEARLY,
        start=date(2026, 6, 15),
        month=2,
        day=29,
    )
    assert expand_fixed_cost_schedule(open_ended, date(2027, 1, 1), date(2029, 12, 31)) == (
        date(2027, 2, 28),
        date(2028, 2, 29),
        date(2029, 2, 28),
    )


def test_once_and_out_of_horizon_schedules() -> None:
    once = schedule(
        recurrence=Recurrence.ONCE,
        start=date(2026, 12, 15),
    )
    assert expand_fixed_cost_schedule(once, date(2026, 11, 1), date(2026, 11, 30)) == ()
    assert expand_fixed_cost_schedule(once, date(2026, 12, 1), date(2026, 12, 31)) == (
        date(2026, 12, 15),
    )

    ended = schedule(
        recurrence=Recurrence.MONTHLY,
        start=date(2026, 1, 31),
        end=date(2026, 3, 31),
        day=31,
    )
    assert expand_fixed_cost_schedule(ended, date(2026, 1, 1), date(2026, 4, 30)) == (
        date(2026, 1, 31),
        date(2026, 2, 28),
        date(2026, 3, 31),
    )
    assert expand_fixed_cost_schedule(ended, date(2027, 1, 1), date(2027, 3, 31)) == ()


def test_schedule_expansion_is_row_order_invariant() -> None:
    first = schedule(
        recurrence=Recurrence.MONTHLY,
        start=date(2026, 1, 31),
        day=31,
        label="A",
    )
    second = schedule(
        recurrence=Recurrence.MONTHLY,
        start=date(2026, 1, 30),
        day=30,
        label="B",
    )
    args = {
        "horizon_start": date(2026, 1, 1),
        "horizon_end": date(2026, 3, 31),
        "includes_forecast": False,
    }
    forward = build_cash_events(fixed_cost_schedules=(first, second), **args)
    reverse = build_cash_events(fixed_cost_schedules=(second, first), **args)
    assert forward == reverse
    assert all(event.kind is CashEventKind.FIXED_COST for event in forward)
    assert all(event.direction is CashDirection.OUTFLOW for event in forward)


# A-18: pre-tax monthly calendar


def test_calendar_separates_actual_and_forecast_records() -> None:
    common = {
        "horizon_start": date(2026, 1, 1),
        "horizon_end": date(2026, 3, 31),
    }
    inputs = {
        "opening_cash": (opening(),),
        "receipts": (
            receipt(50_000, date(2026, 1, 10)),
            receipt(20_000, date(2026, 1, 15), RecordType.FORECAST),
        ),
        "expense_payments": (
            expense_payment(10_000, date(2026, 1, 20)),
            expense_payment(7_000, date(2026, 2, 5), RecordType.FORECAST),
        ),
        "fixed_cost_schedules": (
            schedule(
                recurrence=Recurrence.MONTHLY,
                start=date(2026, 2, 1),
                day=1,
                amount=3_000,
                record_type=RecordType.FORECAST,
            ),
        ),
        "tax_payments": (
            actual_tax(15_000, due=date(2026, 3, 1), paid=date(2026, 3, 5)),
            manual_tax(8_000, due=date(2026, 3, 10)),
        ),
        "owner_draws": (
            draw(5_000, date(2026, 1, 25)),
            draw(4_000, date(2026, 2, 10), RecordType.FORECAST),
        ),
    }

    actual = build_monthly_cash_calendar(includes_forecast=False, **common, **inputs)
    assert [period.receipts_cents for period in actual.periods] == [50_000, 0, 0]
    assert [period.expense_payments_cents for period in actual.periods] == [10_000, 0, 0]
    assert [period.fixed_costs_cents for period in actual.periods] == [0, 0, 0]
    assert [period.tax_payments_cents for period in actual.periods] == [0, 0, 15_000]
    assert [period.owner_draws_cents for period in actual.periods] == [5_000, 0, 0]
    assert [period.closing_cents for period in actual.periods] == [135_000, 135_000, 120_000]
    assert all(event.record_type is RecordType.ACTUAL for event in actual.events)

    forecast = build_monthly_cash_calendar(includes_forecast=True, **common, **inputs)
    assert [period.receipts_cents for period in forecast.periods] == [70_000, 0, 0]
    assert [period.expense_payments_cents for period in forecast.periods] == [10_000, 7_000, 0]
    assert [period.fixed_costs_cents for period in forecast.periods] == [0, 3_000, 3_000]
    assert [period.tax_payments_cents for period in forecast.periods] == [0, 0, 23_000]
    assert [period.owner_draws_cents for period in forecast.periods] == [5_000, 4_000, 0]
    assert [period.closing_cents for period in forecast.periods] == [155_000, 141_000, 115_000]
    assert any(event.record_type is RecordType.FORECAST for event in forecast.events)


def test_partial_receipts_use_collection_dates_not_invoice_issue_date() -> None:
    # The invoice was issued on January 31; the cash calendar does not receive
    # its issue date and therefore can only place the two receipts on cash dates.
    calendar = build_monthly_cash_calendar(
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 3, 31),
        includes_forecast=False,
        opening_cash=(opening(0),),
        receipts=(
            receipt(40_000, date(2026, 2, 5)),
            receipt(60_000, date(2026, 3, 10)),
        ),
    )
    assert [period.receipts_cents for period in calendar.periods] == [0, 40_000, 60_000]
    assert [period.closing_cents for period in calendar.periods] == [0, 40_000, 100_000]


def test_withheld_tax_is_not_customer_cash() -> None:
    receipt_with_withholding = Receipt(
        invoice_id=1,
        receipt_date=date(2026, 1, 15),
        cash_received_cents=80_000,
        tax_withheld_cents=20_000,
        record_type=RecordType.ACTUAL,
    )
    calendar = build_monthly_cash_calendar(
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 1, 31),
        includes_forecast=False,
        opening_cash=(opening(0),),
        receipts=(receipt_with_withholding,),
    )
    assert calendar.periods[0].receipts_cents == 80_000
    assert calendar.events[0].amount_cents == 80_000


def test_actual_tax_uses_payment_date_and_manual_forecast_uses_due_date() -> None:
    calendar = build_monthly_cash_calendar(
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 3, 31),
        includes_forecast=True,
        opening_cash=(opening(0),),
        tax_payments=(
            actual_tax(10_000, due=date(2026, 2, 28), paid=date(2026, 3, 2)),
            manual_tax(20_000, due=date(2026, 2, 20)),
        ),
    )
    assert [period.tax_payments_cents for period in calendar.periods] == [0, 20_000, 10_000]


def test_owner_draws_reduce_cash_and_are_not_expense_payments() -> None:
    calendar = build_monthly_cash_calendar(
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 1, 31),
        includes_forecast=False,
        opening_cash=(opening(100_000),),
        owner_draws=(draw(25_000, date(2026, 1, 20)),),
    )
    period = calendar.periods[0]
    assert period.owner_draws_cents == 25_000
    assert period.expense_payments_cents == 0
    assert period.closing_cents == 75_000
    assert any(event.kind is CashEventKind.OWNER_DRAW for event in calendar.events)
    assert not any(event.kind is CashEventKind.EXPENSE_PAYMENT for event in calendar.events)


def test_calendar_includes_empty_months_and_year_boundary() -> None:
    calendar = build_monthly_cash_calendar(
        horizon_start=date(2026, 12, 1),
        horizon_end=date(2027, 2, 28),
        includes_forecast=False,
        opening_cash=(opening(10_000),),
        receipts=(receipt(5_000, date(2027, 2, 1)),),
    )
    assert [period.month for period in calendar.periods] == [
        date(2026, 12, 1),
        date(2027, 1, 1),
        date(2027, 2, 1),
    ]
    assert [period.closing_cents for period in calendar.periods] == [10_000, 10_000, 15_000]


def test_calendar_is_row_order_invariant() -> None:
    receipts = (
        receipt(10_000, date(2026, 1, 15), invoice_id=1),
        receipt(20_000, date(2026, 1, 15), invoice_id=2),
    )
    payments = (
        expense_payment(5_000, date(2026, 1, 10)),
        expense_payment(2_000, date(2026, 1, 20)),
    )
    first = build_monthly_cash_calendar(
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 2, 28),
        includes_forecast=False,
        opening_cash=(opening(),),
        receipts=receipts,
        expense_payments=payments,
    )
    second = build_monthly_cash_calendar(
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 2, 28),
        includes_forecast=False,
        opening_cash=(opening(),),
        receipts=tuple(reversed(receipts)),
        expense_payments=tuple(reversed(payments)),
    )
    assert first.events == second.events
    assert first.periods == second.periods


def test_calendar_requires_explicit_consistent_opening_cash() -> None:
    base = {
        "horizon_start": date(2026, 1, 1),
        "horizon_end": date(2026, 1, 31),
        "includes_forecast": False,
    }
    try:
        build_monthly_cash_calendar(opening_cash=(), **base)
    except ValueError as exc:
        assert "explicit opening-cash" in str(exc)
    else:
        raise AssertionError("missing opening cash should fail")

    try:
        build_monthly_cash_calendar(opening_cash=(opening(), opening()), **base)
    except ValueError as exc:
        assert "multiple selected opening-cash" in str(exc)
    else:
        raise AssertionError("duplicate account snapshots should fail")

    try:
        build_monthly_cash_calendar(opening_cash=(opening(as_of=date(2026, 1, 2)),), **base)
    except ValueError as exc:
        assert "after horizon start" in str(exc)
    else:
        raise AssertionError("post-horizon opening cash should fail")


def test_calendar_trace_contains_totals_and_pre_tax_warning() -> None:
    calendar = build_monthly_cash_calendar(
        horizon_start=date(2026, 1, 1),
        horizon_end=date(2026, 1, 31),
        includes_forecast=False,
        opening_cash=(opening(1_000),),
        receipts=(receipt(500, date(2026, 1, 10)),),
    )
    assert any("estimated unpaid tax reserves" in warning for warning in calendar.trace.warnings)
    closing_lines = [
        line for line in calendar.trace.lines if line.label == "2026-01-01 closing cash"
    ]
    assert closing_lines[0].amount_cents == 1_500
