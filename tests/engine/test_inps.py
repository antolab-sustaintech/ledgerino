from decimal import Decimal

import pytest

from engine.inps import calculate_inps
from rulebook import load_tax_core_rules


@pytest.fixture(scope="module")
def rules():
    return load_tax_core_rules(2026).inps


@pytest.mark.parametrize(
    ("income_cents", "expected_base", "expected_contribution"),
    [
        (0, 0, 0),
        (1_000_000, 1_000_000, 260_700),
        (12_229_500, 12_229_500, 3_188_231),
        (13_000_000, 12_229_500, 3_188_231),
    ],
)
def test_inps_rate_and_ceiling(
    rules, income_cents: int, expected_base: int, expected_contribution: int
) -> None:
    result = calculate_inps(income_cents, rules)
    assert result.contribution_base_cents == expected_base
    assert result.contribution_cents == expected_contribution
    assert result.rate_pct == Decimal("26.07")


def test_inps_rejects_negative_income(rules) -> None:
    with pytest.raises(ValueError, match="non-negative"):
        calculate_inps(-1, rules)


def test_inps_trace_mentions_pension_rights(rules) -> None:
    result = calculate_inps(1_000_000, rules)
    assert any("pension rights" in warning for warning in result.trace.warnings)
