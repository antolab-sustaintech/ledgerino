"""Exact money helpers.

Amounts are represented as integer minor units (cents) at boundaries. Major-unit
Decimal values are accepted only through explicit rounding policies.
"""

from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
WHOLE_EURO = Decimal("1")
DEFAULT_ROUNDING = ROUND_HALF_UP


class MoneyError(ValueError):
    """Raised when an amount, rate, or rounding policy is invalid."""


def as_decimal(value: Decimal | int | str, *, field: str = "value") -> Decimal:
    """Convert an exact value to Decimal, rejecting binary floats and NaN/infinity."""
    if isinstance(value, bool) or isinstance(value, float):
        raise MoneyError(f"{field} must not be a bool or float")
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    elif isinstance(value, str):
        try:
            result = Decimal(value.strip())
        except InvalidOperation as exc:
            raise MoneyError(f"{field} is not a valid decimal: {value!r}") from exc
    else:
        raise MoneyError(f"{field} must be Decimal, int, or str")
    if not result.is_finite():
        raise MoneyError(f"{field} must be finite")
    return result


def parse_rate(value: Decimal | int | str, *, field: str = "rate") -> Decimal:
    """Parse a percentage in the inclusive range 0..100."""
    rate = as_decimal(value, field=field)
    if rate < 0 or rate > 100:
        raise MoneyError(f"{field} must be between 0 and 100")
    return rate


def to_cents(
    major_units: Decimal | int | str,
    *,
    quantum: Decimal = CENT,
    rounding: str = DEFAULT_ROUNDING,
    field: str = "amount",
) -> int:
    """Round a major-unit amount and convert it to integer cents.

    ``quantum`` is expressed in major units. For example, cent rounding uses
    ``0.01``; annual-return rounding to whole euros uses ``1``.
    """
    amount = as_decimal(major_units, field=field)
    quantum_value = as_decimal(quantum, field="quantum")
    if quantum_value <= 0:
        raise MoneyError("quantum must be positive")
    try:
        rounded = amount.quantize(quantum_value, rounding=rounding)
    except InvalidOperation as exc:
        raise MoneyError(f"cannot apply rounding policy to {field}") from exc
    return int(rounded * 100)


def cents_to_decimal(cents: int) -> Decimal:
    """Convert integer cents to an exact major-unit Decimal."""
    if isinstance(cents, bool) or not isinstance(cents, int):
        raise MoneyError("cents must be an integer")
    return Decimal(cents) / 100


def round_decimal_cents(value: Decimal, *, field: str = "amount") -> int:
    """Round an exact cents value to an integer cent using ROUND_HALF_UP."""
    amount = as_decimal(value, field=field)
    return int(amount.quantize(Decimal("1"), rounding=DEFAULT_ROUNDING))


def percentage_of_cents(cents: int, rate: Decimal | int | str) -> Decimal:
    """Return an exact, unrounded percentage of an integer-cent amount, in cents."""
    if isinstance(cents, bool) or not isinstance(cents, int):
        raise MoneyError("cents must be an integer")
    return Decimal(cents) * parse_rate(rate) / 100


def rate_to_basis_points(rate: Decimal | int | str, *, field: str = "rate") -> int:
    """Convert a percentage with at most two decimals to integer basis points."""
    percentage = parse_rate(rate, field=field)
    basis_points = percentage * 100
    if basis_points != basis_points.to_integral_value():
        raise MoneyError(f"{field} must have at most two decimal places")
    return int(basis_points)


def basis_points_to_rate(basis_points: int, *, field: str = "basis points") -> Decimal:
    """Convert integer basis points to an exact percentage."""
    if isinstance(basis_points, bool) or not isinstance(basis_points, int):
        raise MoneyError(f"{field} must be an integer")
    if basis_points < 0 or basis_points > 10_000:
        raise MoneyError(f"{field} must be between 0 and 10000")
    return Decimal(basis_points) / 100


def sum_cents(values: Iterable[int]) -> int:
    """Sum integer cents without accepting floats or booleans."""
    total = 0
    for value in values:
        if isinstance(value, bool) or not isinstance(value, int):
            raise MoneyError("all amounts must be integer cents")
        total += value
    return total


def format_eur(cents: int) -> str:
    """Format cents for display without introducing binary floating point."""
    return f"EUR {cents_to_decimal(cents):,.2f}"
