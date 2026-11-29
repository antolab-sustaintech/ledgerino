from decimal import Decimal

import pytest

from engine.rules import RulebookError
from rulebook import load_iva_rules


def test_official_2026_iva_rules_load() -> None:
    rules = load_iva_rules(2026)
    assert rules.monthly_due_day == 16
    assert [
        (deadline.quarter, deadline.months_after_period_end, deadline.due_day)
        for deadline in rules.quarterly_deadlines
    ] == [(1, 2, 16), (2, 2, 20), (3, 2, 16), (4, 3, 16)]
    assert rules.quarterly_interest_pct == Decimal("1")
    assert rules.services_eligibility_threshold_cents == 50_000_000
    assert rules.other_activities_eligibility_threshold_cents == 80_000_000
    assert rules.credit_carry_forward is True
    assert rules.unconfirmed_rule_ids == (
        "iva.periodicity_and_deadlines",
        "iva.credit_carry_forward_or_refund",
    )


def test_unfilled_2027_iva_rules_cannot_be_activated() -> None:
    with pytest.raises(RulebookError, match="required rule values are missing"):
        load_iva_rules(2027)
