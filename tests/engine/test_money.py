from decimal import ROUND_DOWN, Decimal

import pytest

from engine.money import (
    MoneyError,
    basis_points_to_rate,
    cents_to_decimal,
    format_eur,
    parse_rate,
    percentage_of_cents,
    rate_to_basis_points,
    sum_cents,
    to_cents,
)


def test_to_cents_rounds_half_up_and_accepts_exact_strings() -> None:
    assert to_cents("10.005") == 1001
    assert to_cents("-10.005") == -1001
    assert to_cents(Decimal("10.004")) == 1000


def test_to_cents_requires_an_explicit_contextual_quantum() -> None:
    assert to_cents("123.49", quantum=Decimal("1")) == 12300
    assert to_cents("123.50", quantum=Decimal("1")) == 12400
    assert to_cents("123.49", quantum=Decimal("1"), rounding=ROUND_DOWN) == 12300


def test_to_cents_rejects_floats_booleans_and_invalid_quantum() -> None:
    with pytest.raises(MoneyError, match="float"):
        to_cents(1.23)  # type: ignore[arg-type]
    with pytest.raises(MoneyError, match="bool"):
        to_cents(True)  # type: ignore[arg-type]
    with pytest.raises(MoneyError, match="finite"):
        to_cents("NaN")
    with pytest.raises(MoneyError, match="positive"):
        to_cents("1.00", quantum=Decimal("0"))


def test_cents_and_rates_are_exact() -> None:
    assert cents_to_decimal(12345) == Decimal("123.45")
    assert parse_rate("22.00") == Decimal("22.00")
    assert percentage_of_cents(10_000, "22.00") == Decimal("2200.00")
    assert rate_to_basis_points("22.00") == 2200
    assert basis_points_to_rate(2200) == Decimal("22")
    assert sum_cents([100, -20, 3]) == 83


def test_rate_rejects_out_of_range_and_excess_precision() -> None:
    with pytest.raises(MoneyError, match="between 0 and 100"):
        parse_rate("-1")
    with pytest.raises(MoneyError, match="at most two"):
        rate_to_basis_points("22.123")
    with pytest.raises(MoneyError):
        basis_points_to_rate(10_001)


def test_format_eur_never_uses_binary_float() -> None:
    assert format_eur(123_456) == "EUR 1,234.56"
    assert format_eur(-5) == "EUR -0.05"
