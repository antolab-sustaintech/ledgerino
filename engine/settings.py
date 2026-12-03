"""User-selectable assumptions and their UI/confidence metadata.

Settings are persisted in the existing assumptions table. They are not legal
advice and remain visibly unverified until the user marks them as confirmed.
"""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from engine.models import ReviewStatus
from engine.professional_income import CashBasisIncomePolicy


class SettingsError(ValueError):
    """Raised when a setting value or state is invalid."""


class SettingKind(StrEnum):
    TOGGLE = "toggle"
    SELECT = "select"
    TEXT = "text"
    PERCENT = "percent"
    MONEY_EUR = "money_eur"
    INTEGER = "integer"


@dataclass(frozen=True, slots=True)
class SettingOption:
    value: str
    label_key: str


@dataclass(frozen=True, slots=True)
class SettingDefinition:
    key: str
    group: str
    kind: SettingKind
    default_json: str
    choices: tuple[SettingOption, ...] = ()

    def __post_init__(self) -> None:
        if not self.key.strip() or not self.group.strip():
            raise SettingsError("setting key and group must not be empty")
        if self.kind is SettingKind.SELECT:
            values = {choice.value for choice in self.choices}
            if not values:
                raise SettingsError(f"select setting {self.key} needs choices")
            if self.default_value not in values:
                raise SettingsError(f"select setting {self.key} has invalid default")
        validate_setting_value(self, self.default_json)

    @property
    def default_value(self) -> object:
        return json.loads(self.default_json)


@dataclass(frozen=True, slots=True)
class SettingState:
    definition: SettingDefinition
    value_json: str
    status: ReviewStatus
    source_note: str = ""

    def __post_init__(self) -> None:
        validate_setting_value(self.definition, self.value_json)

    @property
    def value(self) -> object:
        return json.loads(self.value_json)

    @property
    def is_verified(self) -> bool:
        return self.status is ReviewStatus.PROFESSIONAL_CONFIRMED

    @property
    def red_flag(self) -> bool:
        return not self.is_verified


def _parse_decimal_string(value: object, key: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SettingsError(f"{key} must be a quoted decimal string")
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise SettingsError(f"{key} must be a valid decimal string") from exc
    if not amount.is_finite() or amount < 0:
        raise SettingsError(f"{key} must be a finite non-negative decimal")
    return value


def _parse_percent(value: object, key: str) -> str:
    text = _parse_decimal_string(value, key)
    if not Decimal("0") <= Decimal(text) <= Decimal("100"):
        raise SettingsError(f"{key} must be between 0 and 100")
    return text


def validate_setting_value(definition: SettingDefinition, value_json: str) -> object:
    """Validate and return a JSON-compatible setting value."""
    if not isinstance(value_json, str):
        raise SettingsError(f"{definition.key} must be stored as JSON text")
    try:
        value = json.loads(value_json)
    except json.JSONDecodeError as exc:
        raise SettingsError(f"{definition.key} contains invalid JSON") from exc
    if definition.kind is SettingKind.TOGGLE:
        if not isinstance(value, bool):
            raise SettingsError(f"{definition.key} must be a boolean")
    elif definition.kind is SettingKind.SELECT:
        if not isinstance(value, str):
            raise SettingsError(f"{definition.key} must be a string")
        if value not in {choice.value for choice in definition.choices}:
            raise SettingsError(f"{definition.key} has an unsupported choice")
    elif definition.kind is SettingKind.TEXT:
        if not isinstance(value, str):
            raise SettingsError(f"{definition.key} must be text")
    elif definition.kind is SettingKind.PERCENT:
        _parse_percent(value, definition.key)
    elif definition.kind is SettingKind.MONEY_EUR:
        _parse_decimal_string(value, definition.key)
    elif definition.kind is SettingKind.INTEGER:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise SettingsError(f"{definition.key} must be a non-negative integer")
    else:
        raise SettingsError(f"unsupported setting kind {definition.kind}")
    if isinstance(value, float):
        raise SettingsError(f"{definition.key} must not be a binary float")
    return value


def default_setting_state(definition: SettingDefinition) -> SettingState:
    return SettingState(
        definition=definition,
        value_json=definition.default_json,
        status=ReviewStatus.UNKNOWN,
        source_note="",
    )


def parse_setting_state(
    definition: SettingDefinition,
    value_json: str,
    status: str,
    source_note: str,
) -> SettingState:
    try:
        review_status = ReviewStatus(status)
    except ValueError as exc:
        raise SettingsError(f"{definition.key} has unsupported review status {status!r}") from exc
    return SettingState(
        definition=definition,
        value_json=value_json,
        status=review_status,
        source_note=source_note,
    )


IVA_MONTHLY = SettingOption("monthly", "option.iva.monthly")
IVA_QUARTERLY = SettingOption("quarterly", "option.iva.quarterly")
INPS_STANDARD = SettingOption(
    "not_other_coverage_not_pensioner",
    "option.inps.standard",
)
INPS_OTHER = SettingOption(
    "other_coverage_or_pensioner",
    "option.inps.other",
)
ACCONTO_STORICO = SettingOption("storico", "option.acconto.storico")
ACCONTO_PREVISIONALE = SettingOption("previsionale", "option.acconto.previsionale")
IVA_ACCONTO_ANALITICO = SettingOption("analitico", "option.acconto.analitico")
IVA_CREDIT_CARRY = SettingOption("carry_forward", "option.iva.credit_carry")
IVA_CREDIT_REFUND = SettingOption("refund_request", "option.iva.credit_refund")

SETTINGS_CATALOG: tuple[SettingDefinition, ...] = (
    SettingDefinition(
        key="iva.periodicity",
        group="iva",
        kind=SettingKind.SELECT,
        default_json='"monthly"',
        choices=(IVA_MONTHLY, IVA_QUARTERLY),
    ),
    SettingDefinition(
        key="iva.periodicity_eligibility_confirmed",
        group="iva",
        kind=SettingKind.TOGGLE,
        default_json="false",
    ),
    SettingDefinition(
        key="iva.acconto_method",
        group="iva",
        kind=SettingKind.SELECT,
        default_json='"previsionale"',
        choices=(ACCONTO_STORICO, ACCONTO_PREVISIONALE, IVA_ACCONTO_ANALITICO),
    ),
    SettingDefinition(
        key="iva.credit_handling",
        group="iva",
        kind=SettingKind.SELECT,
        default_json='"carry_forward"',
        choices=(IVA_CREDIT_CARRY, IVA_CREDIT_REFUND),
    ),
    SettingDefinition(
        key="inps.profile",
        group="inps",
        kind=SettingKind.SELECT,
        default_json='"not_other_coverage_not_pensioner"',
        choices=(INPS_STANDARD, INPS_OTHER),
    ),
    SettingDefinition(
        key="inps.applicability_confirmed",
        group="inps",
        kind=SettingKind.TOGGLE,
        default_json="false",
    ),
    SettingDefinition(
        key="inps.acconto_method",
        group="inps",
        kind=SettingKind.SELECT,
        default_json='"previsionale"',
        choices=(ACCONTO_STORICO, ACCONTO_PREVISIONALE),
    ),
    SettingDefinition(
        key="income.include_net_fees",
        group="income",
        kind=SettingKind.TOGGLE,
        default_json="true",
    ),
    SettingDefinition(
        key="income.include_cassa_rivalsa",
        group="income",
        kind=SettingKind.TOGGLE,
        default_json="false",
    ),
    SettingDefinition(
        key="income.include_bollo",
        group="income",
        kind=SettingKind.TOGGLE,
        default_json="false",
    ),
    SettingDefinition(
        key="income.include_nonrecoverable_iva",
        group="income",
        kind=SettingKind.TOGGLE,
        default_json="true",
    ),
    SettingDefinition(
        key="addizionali.regione",
        group="addizionali",
        kind=SettingKind.TEXT,
        default_json='""',
    ),
    SettingDefinition(
        key="addizionali.comune",
        group="addizionali",
        kind=SettingKind.TEXT,
        default_json='""',
    ),
    SettingDefinition(
        key="addizionali.regional_rate_pct",
        group="addizionali",
        kind=SettingKind.PERCENT,
        default_json='"0"',
    ),
    SettingDefinition(
        key="addizionali.municipal_rate_pct",
        group="addizionali",
        kind=SettingKind.PERCENT,
        default_json='"0"',
    ),
    SettingDefinition(
        key="addizionali.regional_exemption_eur",
        group="addizionali",
        kind=SettingKind.MONEY_EUR,
        default_json='"0"',
    ),
    SettingDefinition(
        key="addizionali.municipal_exemption_eur",
        group="addizionali",
        kind=SettingKind.MONEY_EUR,
        default_json='"0"',
    ),
    SettingDefinition(
        key="acconti.irpef_method",
        group="acconti",
        kind=SettingKind.SELECT,
        default_json='"previsionale"',
        choices=(ACCONTO_STORICO, ACCONTO_PREVISIONALE),
    ),
    SettingDefinition(
        key="impatriati.enabled",
        group="impatriati",
        kind=SettingKind.TOGGLE,
        default_json="false",
    ),
    SettingDefinition(
        key="impatriati.eligibility_confirmed",
        group="impatriati",
        kind=SettingKind.TOGGLE,
        default_json="false",
    ),
    SettingDefinition(
        key="impatriati.inclusion_pct",
        group="impatriati",
        kind=SettingKind.PERCENT,
        default_json='"100"',
    ),
    SettingDefinition(
        key="impatriati.income_cap_eur",
        group="impatriati",
        kind=SettingKind.MONEY_EUR,
        default_json='"0"',
    ),
    SettingDefinition(
        key="planning.horizon_months",
        group="planning",
        kind=SettingKind.INTEGER,
        default_json="12",
    ),
    SettingDefinition(
        key="planning.collection_lag_days",
        group="planning",
        kind=SettingKind.INTEGER,
        default_json="30",
    ),
    SettingDefinition(
        key="planning.safety_buffer_eur",
        group="planning",
        kind=SettingKind.MONEY_EUR,
        default_json='"0"',
    ),
    SettingDefinition(
        key="planning.owner_draw_monthly_eur",
        group="planning",
        kind=SettingKind.MONEY_EUR,
        default_json='"0"',
    ),
)

SETTINGS_BY_KEY = {definition.key: definition for definition in SETTINGS_CATALOG}


def settings_groups() -> tuple[str, ...]:
    return tuple(dict.fromkeys(definition.group for definition in SETTINGS_CATALOG))


def default_settings() -> dict[str, SettingState]:
    return {definition.key: default_setting_state(definition) for definition in SETTINGS_CATALOG}


def unverified_settings(states: Iterable[SettingState]) -> tuple[SettingState, ...]:
    return tuple(state for state in states if state.red_flag)


def combined_review_status(states: Iterable[SettingState]) -> ReviewStatus:
    statuses = [state.status for state in states]
    if not statuses:
        return ReviewStatus.UNKNOWN
    if any(status is ReviewStatus.UNKNOWN for status in statuses):
        return ReviewStatus.UNKNOWN
    if any(status is ReviewStatus.MY_ASSUMPTION for status in statuses):
        return ReviewStatus.MY_ASSUMPTION
    return ReviewStatus.PROFESSIONAL_CONFIRMED


def income_policy_from_settings(states: dict[str, SettingState]) -> CashBasisIncomePolicy:
    keys = (
        "income.include_net_fees",
        "income.include_cassa_rivalsa",
        "income.include_bollo",
        "income.include_nonrecoverable_iva",
    )
    selected = [states[key] for key in keys]
    policy_id = "settings.income_components"
    return CashBasisIncomePolicy(
        policy_id=policy_id,
        review_status=combined_review_status(selected),
        include_net_fees=bool(selected[0].value),
        include_cassa_rivalsa=bool(selected[1].value),
        include_bollo=bool(selected[2].value),
        include_nonrecoverable_iva_in_cost=bool(selected[3].value),
        source_note="Settings: " + ", ".join(keys),
    )
