import pytest

from engine.income_tax import (
    UnsupportedHighIncomeError,
    calculate_irpef,
    calculate_self_employment_detrazione,
)
from rulebook import load_tax_core_rules


@pytest.fixture(scope="module")
def rules():
    return load_tax_core_rules(2026).irpef


@pytest.mark.parametrize(
    ("income_cents", "expected_gross", "expected_net"),
    [
        (0, 0, 0),
        (550_000, 126_500, 0),
        (1_000_000, 230_000, 118_800),
        (2_800_000, 644_000, 594_000),
        (3_000_000, 710_000, 664_545),
        (5_000_000, 1_370_000, 1_370_000),
        (6_000_000, 1_800_000, 1_800_000),
    ],
)
def test_irpef_brackets_and_detrazione(
    rules, income_cents: int, expected_gross: int, expected_net: int
) -> None:
    result = calculate_irpef(income_cents, rules)
    assert result.gross_tax_cents == expected_gross
    assert result.net_tax_cents == expected_net


@pytest.mark.parametrize(
    ("income_cents", "expected"),
    [
        (550_000, 126_500),
        (1_000_000, 111_200),
        (2_800_000, 50_000),
        (3_000_000, 45_455),
        (5_000_000, 0),
        (5_000_001, 0),
    ],
)
def test_self_employment_detrazione_bands(rules, income_cents: int, expected: int) -> None:
    assert calculate_self_employment_detrazione(income_cents, rules.detrazione) == expected


def test_irpef_rejects_high_income_until_sterilisation_is_reviewed(rules) -> None:
    with pytest.raises(UnsupportedHighIncomeError, match="high-income"):
        calculate_irpef(20_000_001, rules)


def test_irpef_trace_identifies_brackets_and_detrazione(rules) -> None:
    trace = calculate_irpef(3_000_000, rules).trace
    assert any("23%" in line.label for line in trace.lines)
    assert any("33%" in line.label for line in trace.lines)
    assert any(line.rule_refs == ("irpef.detrazioni",) for line in trace.lines)
