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


@dataclass(frozen=True, slots=True)
class SettingOption:
    value: str
    label: str


@dataclass(frozen=True, slots=True)
class SettingDefinition:
    key: str
    group: str
    label: str
    description: str
    kind: SettingKind
    default_json: str
    choices: tuple[SettingOption, ...] = ()

    def __post_init__(self) -> None:
        if not self.key.strip() or not self.label.strip() or not self.group.strip():
            raise SettingsError("setting key, label, and group must not be empty")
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


IVA_MONTHLY = SettingOption("monthly", "Monthly")
IVA_QUARTERLY = SettingOption("quarterly", "Quarterly")
INPS_STANDARD = SettingOption(
    "not_other_coverage_not_pensioner",
    "Professional, not pensioner and no other mandatory scheme",
)
INPS_OTHER = SettingOption(
    "other_coverage_or_pensioner",
    "Pensioner or covered by another mandatory scheme (not implemented)",
)
ACCONTO_STORICO = SettingOption("storico", "Storico")
ACCONTO_PREVISIONALE = SettingOption("previsionale", "Previsionale")
IVA_ACCONTO_ANALITICO = SettingOption("analitico", "Analitico")

SETTINGS_CATALOG: tuple[SettingDefinition, ...] = (
    SettingDefinition(
        key="iva.periodicity",
        group="IVA",
        label="IVA periodicity",
        description="Select monthly or quarterly IVA liquidation.",
        kind=SettingKind.SELECT,
        default_json='"monthly"',
        choices=(IVA_MONTHLY, IVA_QUARTERLY),
    ),
    SettingDefinition(
        key="iva.periodicity_eligibility_confirmed",
        group="IVA",
        label="Periodicity eligibility confirmed",
        description="Confirm prior-year turnover allows the selected periodicity.",
        kind=SettingKind.TOGGLE,
        default_json="false",
    ),
    SettingDefinition(
        key="iva.acconto_method",
        group="IVA",
        label="IVA December acconto method",
        description="Select storico, previsionale, or analitico.",
        kind=SettingKind.SELECT,
        default_json='"previsionale"',
        choices=(ACCONTO_STORICO, ACCONTO_PREVISIONALE, IVA_ACCONTO_ANALITICO),
    ),
    SettingDefinition(
        key="inps.profile",
        group="INPS",
        label="INPS profile",
        description="Select the Gestione Separata contribution profile.",
        kind=SettingKind.SELECT,
        default_json='"not_other_coverage_not_pensioner"',
        choices=(INPS_STANDARD, INPS_OTHER),
    ),
    SettingDefinition(
        key="inps.applicability_confirmed",
        group="INPS",
        label="Gestione Separata applicability confirmed",
        description="Confirm the activity is subject to Gestione Separata.",
        kind=SettingKind.TOGGLE,
        default_json="false",
    ),
    SettingDefinition(
        key="inps.acconto_method",
        group="INPS",
        label="INPS acconto method",
        description="Select the method used for INPS saldo and acconti.",
        kind=SettingKind.SELECT,
        default_json='"previsionale"',
        choices=(ACCONTO_STORICO, ACCONTO_PREVISIONALE),
    ),
    SettingDefinition(
        key="income.include_net_fees",
        group="Income and expenses",
        label="Include net professional fees",
        description="Treat invoice line net fees as professional income.",
        kind=SettingKind.TOGGLE,
        default_json="true",
    ),
    SettingDefinition(
        key="income.include_cassa_rivalsa",
        group="Income and expenses",
        label="Include cassa/rivalsa",
        description="Treat the cassa/rivalsa invoice component as taxable income.",
        kind=SettingKind.TOGGLE,
        default_json="false",
    ),
    SettingDefinition(
        key="income.include_bollo",
        group="Income and expenses",
        label="Include bollo reimbursement",
        description="Treat the bollo invoice component as taxable income.",
        kind=SettingKind.TOGGLE,
        default_json="false",
    ),
    SettingDefinition(
        key="income.include_nonrecoverable_iva",
        group="Income and expenses",
        label="Include non-recoverable IVA in cost",
        description="Include the non-recoverable share of expense IVA in deductible cost.",
        kind=SettingKind.TOGGLE,
        default_json="true",
    ),
    SettingDefinition(
        key="addizionali.regione",
        group="Addizionali",
        label="Regione",
        description="Regione used for the regional addizionale.",
        kind=SettingKind.TEXT,
        default_json='""',
    ),
    SettingDefinition(
        key="addizionali.comune",
        group="Addizionali",
        label="Comune",
        description="Comune used for the municipal addizionale.",
        kind=SettingKind.TEXT,
        default_json='""',
    ),
    SettingDefinition(
        key="addizionali.regional_rate_pct",
        group="Addizionali",
        label="Regional rate (%)",
        description="Reviewed regional rate or an explicit placeholder pending PG.",
        kind=SettingKind.PERCENT,
        default_json='"0"',
    ),
    SettingDefinition(
        key="addizionali.municipal_rate_pct",
        group="Addizionali",
        label="Municipal rate (%)",
        description="Reviewed municipal rate or an explicit placeholder pending PG.",
        kind=SettingKind.PERCENT,
        default_json='"0"',
    ),
    SettingDefinition(
        key="acconti.irpef_method",
        group="Acconti",
        label="IRPEF acconto method",
        description="Select storico or previsionale for direct-tax acconti.",
        kind=SettingKind.SELECT,
        default_json='"previsionale"',
        choices=(ACCONTO_STORICO, ACCONTO_PREVISIONALE),
    ),
    SettingDefinition(
        key="impatriati.enabled",
        group="Impatriati",
        label="Enable impatriati scenario",
        description="Apply a reviewed impatriati direct-tax scenario. Eligibility is not inferred.",
        kind=SettingKind.TOGGLE,
        default_json="false",
    ),
    SettingDefinition(
        key="impatriati.inclusion_pct",
        group="Impatriati",
        label="Impatriati taxable inclusion (%)",
        description="Professional tax base inclusion percentage supplied by PG.",
        kind=SettingKind.PERCENT,
        default_json='"100"',
    ),
    SettingDefinition(
        key="impatriati.income_cap_eur",
        group="Impatriati",
        label="Impatriati annual income cap (EUR)",
        description="Annual cap supplied by PG; zero means no cap is configured.",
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
