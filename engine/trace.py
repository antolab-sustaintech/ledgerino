"""Trace primitives for explainable calculations."""

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class TraceLine:
    label: str
    formula: str
    amount_cents: int | None = None
    input_refs: tuple[str, ...] = ()
    rule_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.label.strip():
            raise ValueError("trace label must not be empty")
        if not self.formula.strip():
            raise ValueError("trace formula must not be empty")
        if self.amount_cents is not None and (
            isinstance(self.amount_cents, bool) or not isinstance(self.amount_cents, int)
        ):
            raise ValueError("trace amount_cents must be integer cents or None")


@dataclass(frozen=True, slots=True)
class Trace:
    """An ordered explanation. Children can be represented by an explicit parent key."""

    title: str
    lines: tuple[TraceLine, ...] = ()
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("trace title must not be empty")

    def add(self, line: TraceLine) -> "Trace":
        return Trace(self.title, (*self.lines, line), self.warnings)

    def warn(self, warning: str) -> "Trace":
        if not warning.strip():
            raise ValueError("warning must not be empty")
        return Trace(self.title, self.lines, (*self.warnings, warning))
