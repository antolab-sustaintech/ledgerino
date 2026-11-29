"""Typed, validated tax parameters parsed from the sourced rule registry.

Parsing validates structure and arithmetic relationships. It does not infer
legal values; those must already exist in the YAML registry with provenance.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from engine.money import MoneyError, parse_rate


class RulebookError(ValueError):
    """Raised when active rules are missing or structurally invalid."""


@dataclass(frozen=True, slots=True)
class IrpefBracket:
    up_to_cents: int | None
    rate_pct: Decimal


@dataclass(frozen=True, slots=True)
class SelfEmploymentDetrazione:
    full_detraction_cents: int
    full_income_limit_cents: int
    phaseout_base_cents: int
    first_phaseout_limit_cents: int
    second_phaseout_limit_cents: int


@dataclass(frozen=True, slots=True)
class IrpefRules:
    brackets: tuple[IrpefBracket, ...]
    detrazione: SelfEmploymentDetrazione
    max_supported_income_cents: int


@dataclass(frozen=True, slots=True)
class InpsRules:
    profile: str
    base: str
    rate_pct: Decimal
    ivs_rate_pct: Decimal
    additional_rate_pct: Decimal
    iscro_rate_pct: Decimal
    ceiling_cents: int
    irpef_deductible: bool


@dataclass(frozen=True, slots=True)
class IvaQuarterDeadline:
    quarter: int
    months_after_period_end: int
    due_day: int


@dataclass(frozen=True, slots=True)
class IvaRules:
    monthly_due_day: int
    quarterly_deadlines: tuple[IvaQuarterDeadline, ...]
    quarterly_interest_pct: Decimal
    services_eligibility_threshold_cents: int
    other_activities_eligibility_threshold_cents: int
    credit_carry_forward: bool
    unconfirmed_rule_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TaxCoreRules:
    tax_year: int
    irpef: IrpefRules
    inps: InpsRules
    unconfirmed_rule_ids: tuple[str, ...]


def _mapping(value: object, path: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise RulebookError(f"{path} must be a mapping")
    return value


def _list(value: object, path: str) -> list[object]:
    if not isinstance(value, list):
        raise RulebookError(f"{path} must be a list")
    return value


def _integer(
    mapping: Mapping[str, object], key: str, path: str, *, allow_none: bool = False
) -> int | None:
    value = mapping.get(key)
    if value is None and allow_none:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise RulebookError(f"{path}.{key} must be a non-negative integer")
    return value


def _boolean(mapping: Mapping[str, object], key: str, path: str) -> bool:
    value = mapping.get(key)
    if not isinstance(value, bool):
        raise RulebookError(f"{path}.{key} must be a boolean")
    return value


def _active_rule_values(
    values: Mapping[str, object],
    statuses: Mapping[str, str],
    required: tuple[str, ...],
) -> tuple[dict[str, object], tuple[str, ...]]:
    missing = [rule_id for rule_id in required if values.get(rule_id) is None]
    if missing:
        raise RulebookError(f"required rule values are missing: {', '.join(missing)}")
    invalid_status = [
        rule_id
        for rule_id in required
        if statuses.get(rule_id) not in {"official_source_checked", "professional_confirmed"}
    ]
    if invalid_status:
        raise RulebookError(
            "active calculations require sourced non-provisional rules: "
            + ", ".join(invalid_status)
        )
    active_values = {rule_id: values[rule_id] for rule_id in required}
    unconfirmed = tuple(
        rule_id for rule_id in required if statuses[rule_id] != "professional_confirmed"
    )
    return active_values, unconfirmed


def parse_tax_core_rules(
    tax_year: int,
    values: Mapping[str, object],
    statuses: Mapping[str, str],
) -> TaxCoreRules:
    required = (
        "irpef.brackets",
        "irpef.detrazioni",
        "irpef.high_income_interactions",
        "inps.gestione_separata",
    )
    active_values, unconfirmed = _active_rule_values(values, statuses, required)

    raw_brackets = _list(active_values["irpef.brackets"], "irpef.brackets")
    if not raw_brackets:
        raise RulebookError("irpef.brackets must contain at least one bracket")
    brackets: list[IrpefBracket] = []
    previous_limit = 0
    for index, raw_bracket in enumerate(raw_brackets):
        path = f"irpef.brackets[{index}]"
        mapping = _mapping(raw_bracket, path)
        up_to = _integer(mapping, "up_to_cents", path, allow_none=True)
        if up_to is not None and up_to <= previous_limit:
            raise RulebookError(f"{path}.up_to_cents must be increasing")
        if up_to is None and index != len(raw_brackets) - 1:
            raise RulebookError("only the final IRPEF bracket may be open-ended")
        if up_to is not None:
            previous_limit = up_to
        try:
            rate = parse_rate(mapping.get("rate_pct"), field=f"{path}.rate_pct")  # type: ignore[arg-type]
        except MoneyError as exc:
            raise RulebookError(str(exc)) from exc
        brackets.append(IrpefBracket(up_to, rate))
    if brackets[-1].up_to_cents is not None:
        raise RulebookError("final IRPEF bracket must be open-ended")

    raw_detrazione = _mapping(active_values["irpef.detrazioni"], "irpef.detrazioni")
    self_employment = _mapping(
        raw_detrazione.get("self_employment"),
        "irpef.detrazioni.self_employment",
    )
    detrazione = SelfEmploymentDetrazione(
        full_detraction_cents=_integer(  # type: ignore[arg-type]
            self_employment,
            "full_detraction_cents",
            "irpef.detrazioni.self_employment",
        ),
        full_income_limit_cents=_integer(  # type: ignore[arg-type]
            self_employment,
            "full_income_limit_cents",
            "irpef.detrazioni.self_employment",
        ),
        phaseout_base_cents=_integer(  # type: ignore[arg-type]
            self_employment,
            "phaseout_base_cents",
            "irpef.detrazioni.self_employment",
        ),
        first_phaseout_limit_cents=_integer(  # type: ignore[arg-type]
            self_employment,
            "first_phaseout_limit_cents",
            "irpef.detrazioni.self_employment",
        ),
        second_phaseout_limit_cents=_integer(  # type: ignore[arg-type]
            self_employment,
            "second_phaseout_limit_cents",
            "irpef.detrazioni.self_employment",
        ),
    )
    if not (
        0
        < detrazione.full_income_limit_cents
        < detrazione.first_phaseout_limit_cents
        < detrazione.second_phaseout_limit_cents
    ):
        raise RulebookError("detrazione income limits must be positive and increasing")
    if not 0 <= detrazione.phaseout_base_cents <= detrazione.full_detraction_cents:
        raise RulebookError("detrazione phase-out base is outside valid range")

    raw_high_income = _mapping(
        active_values["irpef.high_income_interactions"],
        "irpef.high_income_interactions",
    )
    max_supported = _integer(
        raw_high_income,
        "max_supported_income_cents",
        "irpef.high_income_interactions",
    )
    if max_supported is None or max_supported <= 0:
        raise RulebookError("max supported IRPEF income must be positive")
    if raw_high_income.get("above_limit_policy") != "reject_until_reviewed":
        raise RulebookError("unsupported high-income policy must reject until reviewed")

    raw_inps = _mapping(active_values["inps.gestione_separata"], "inps.gestione_separata")
    try:
        inps_rate = parse_rate(raw_inps.get("rate_pct"), field="inps.rate_pct")  # type: ignore[arg-type]
        ivs_rate = parse_rate(raw_inps.get("ivs_rate_pct"), field="inps.ivs_rate_pct")  # type: ignore[arg-type]
        additional_rate = parse_rate(
            raw_inps.get("additional_rate_pct"),
            field="inps.additional_rate_pct",  # type: ignore[arg-type]
        )
        iscro_rate = parse_rate(
            raw_inps.get("iscro_rate_pct"),
            field="inps.iscro_rate_pct",  # type: ignore[arg-type]
        )
    except MoneyError as exc:
        raise RulebookError(str(exc)) from exc
    if ivs_rate + additional_rate + iscro_rate != inps_rate:
        raise RulebookError("INPS component rates do not sum to the total rate")
    ceiling = _integer(raw_inps, "ceiling_cents", "inps.gestione_separata")
    if ceiling is None or ceiling <= 0:
        raise RulebookError("INPS ceiling must be positive")
    profile = raw_inps.get("profile")
    if profile != "not_other_coverage_not_pensioner":
        raise RulebookError(f"unsupported INPS profile: {profile!r}")
    base = raw_inps.get("base")
    if base != "professional_income_art53_comma1":
        raise RulebookError(f"unsupported INPS base: {base!r}")

    return TaxCoreRules(
        tax_year=tax_year,
        irpef=IrpefRules(
            brackets=tuple(brackets),
            detrazione=detrazione,
            max_supported_income_cents=max_supported,
        ),
        inps=InpsRules(
            profile=profile,
            base=base,
            rate_pct=inps_rate,
            ivs_rate_pct=ivs_rate,
            additional_rate_pct=additional_rate,
            iscro_rate_pct=iscro_rate,
            ceiling_cents=ceiling,
            irpef_deductible=_boolean(raw_inps, "irpef_deductible", "inps.gestione_separata"),
        ),
        unconfirmed_rule_ids=unconfirmed,
    )


def parse_iva_rules(
    tax_year: int,
    values: Mapping[str, object],
    statuses: Mapping[str, str],
) -> IvaRules:
    required = (
        "iva.periodicity_and_deadlines",
        "iva.credit_carry_forward_or_refund",
    )
    active_values, unconfirmed = _active_rule_values(values, statuses, required)
    raw_periodicity = _mapping(
        active_values["iva.periodicity_and_deadlines"],
        "iva.periodicity_and_deadlines",
    )
    if (
        raw_periodicity.get("timing_basis")
        != "invoice_issue_for_sales_expense_document_for_purchases"
    ):
        raise RulebookError("unsupported IVA timing basis")
    if raw_periodicity.get("deadline_adjustment") != "unsupported":
        raise RulebookError("unsupported IVA deadline-adjustment policy")
    monthly_due_day = _integer(raw_periodicity, "monthly_due_day", "iva.periodicity_and_deadlines")
    if monthly_due_day is None or not 1 <= monthly_due_day <= 31:
        raise RulebookError("IVA monthly due day must be between 1 and 31")

    raw_deadlines = _list(
        raw_periodicity.get("quarterly_deadlines"),
        "iva.periodicity_and_deadlines.quarterly_deadlines",
    )
    deadlines: list[IvaQuarterDeadline] = []
    for index, raw_deadline in enumerate(raw_deadlines):
        path = f"iva.periodicity_and_deadlines.quarterly_deadlines[{index}]"
        mapping = _mapping(raw_deadline, path)
        quarter = _integer(mapping, "quarter", path)
        months = _integer(mapping, "months_after_period_end", path)
        due_day = _integer(mapping, "due_day", path)
        if quarter is None or quarter not in {1, 2, 3, 4}:
            raise RulebookError(f"{path}.quarter must be 1..4")
        if months is None or months < 1:
            raise RulebookError(f"{path}.months_after_period_end must be positive")
        if due_day is None or not 1 <= due_day <= 31:
            raise RulebookError(f"{path}.due_day must be between 1 and 31")
        deadlines.append(IvaQuarterDeadline(quarter, months, due_day))
    if [deadline.quarter for deadline in deadlines] != [1, 2, 3, 4]:
        raise RulebookError("IVA quarterly deadlines must cover quarters 1-4 in order")

    try:
        interest = parse_rate(
            raw_periodicity.get("quarterly_interest_pct"),
            field="iva.periodicity_and_deadlines.quarterly_interest_pct",
        )
    except MoneyError as exc:
        raise RulebookError(str(exc)) from exc
    thresholds = _mapping(
        raw_periodicity.get("eligibility_thresholds"),
        "iva.periodicity_and_deadlines.eligibility_thresholds",
    )
    services_threshold = _integer(
        thresholds,
        "services_cents",
        "iva.periodicity_and_deadlines.eligibility_thresholds",
    )
    other_threshold = _integer(
        thresholds,
        "other_activities_cents",
        "iva.periodicity_and_deadlines.eligibility_thresholds",
    )
    if services_threshold is None or other_threshold is None:
        raise RulebookError("IVA eligibility thresholds must be present")

    raw_credit = _mapping(
        active_values["iva.credit_carry_forward_or_refund"],
        "iva.credit_carry_forward_or_refund",
    )
    if not _boolean(raw_credit, "credit_carry_forward", "iva.credit_carry_forward_or_refund"):
        raise RulebookError("IVA credit carry-forward must be enabled for this engine")
    if raw_credit.get("refund_requests") != "unsupported":
        raise RulebookError("IVA refund requests must remain explicitly unsupported")

    return IvaRules(
        monthly_due_day=monthly_due_day,
        quarterly_deadlines=tuple(deadlines),
        quarterly_interest_pct=interest,
        services_eligibility_threshold_cents=services_threshold,
        other_activities_eligibility_threshold_cents=other_threshold,
        credit_carry_forward=True,
        unconfirmed_rule_ids=unconfirmed,
    )
