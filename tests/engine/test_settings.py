import json
from dataclasses import replace

import pytest

from engine.models import ReviewStatus
from engine.settings import (
    SETTINGS_BY_KEY,
    SETTINGS_CATALOG,
    SettingDefinition,
    SettingKind,
    SettingOption,
    SettingsError,
    SettingState,
    combined_review_status,
    default_setting_state,
    default_settings,
    income_policy_from_settings,
    settings_groups,
    unverified_settings,
)


def test_catalog_keys_are_unique_and_every_default_is_unverified() -> None:
    keys = [definition.key for definition in SETTINGS_CATALOG]
    assert len(keys) == len(set(keys))
    assert settings_groups() == (
        "IVA",
        "INPS",
        "Income and expenses",
        "Addizionali",
        "Acconti",
        "Impatriati",
    )
    states = default_settings()
    assert set(states) == set(keys)
    assert all(state.status is ReviewStatus.UNKNOWN for state in states.values())
    assert len(unverified_settings(states.values())) == len(states)


def test_setting_validation_rejects_wrong_types_and_floats() -> None:
    percent = SETTINGS_BY_KEY["addizionali.regional_rate_pct"]
    with pytest.raises(SettingsError, match="quoted decimal"):
        SettingState(percent, "1.23", ReviewStatus.UNKNOWN)
    with pytest.raises(SettingsError, match="between 0 and 100"):
        SettingState(percent, json.dumps("101"), ReviewStatus.UNKNOWN)
    with pytest.raises(SettingsError, match="boolean"):
        SettingState(SETTINGS_BY_KEY["impatriati.enabled"], '"false"', ReviewStatus.UNKNOWN)
    with pytest.raises(SettingsError, match="unsupported choice"):
        SettingState(SETTINGS_BY_KEY["iva.periodicity"], '"weekly"', ReviewStatus.UNKNOWN)
    with pytest.raises(SettingsError, match="non-negative"):
        SettingState(
            SETTINGS_BY_KEY["impatriati.income_cap_eur"],
            json.dumps("-1"),
            ReviewStatus.UNKNOWN,
        )


def test_select_defaults_and_options_are_validated() -> None:
    with pytest.raises(SettingsError, match="invalid default"):
        SettingDefinition(
            key="test.select",
            group="Test",
            label="Select",
            description="Test",
            kind=SettingKind.SELECT,
            default_json='"bad"',
            choices=(SettingOption("ok", "OK"),),
        )


def test_review_status_and_red_flags() -> None:
    unknown = default_setting_state(SETTINGS_BY_KEY["iva.periodicity"])
    assumed = replace(unknown, status=ReviewStatus.MY_ASSUMPTION)
    confirmed = replace(unknown, status=ReviewStatus.PROFESSIONAL_CONFIRMED)
    assert unknown.red_flag is True
    assert assumed.red_flag is True
    assert confirmed.red_flag is False
    assert combined_review_status([unknown]) is ReviewStatus.UNKNOWN
    assert combined_review_status([confirmed, assumed]) is ReviewStatus.MY_ASSUMPTION
    assert combined_review_status([confirmed, confirmed]) is ReviewStatus.PROFESSIONAL_CONFIRMED


def test_income_policy_maps_settings_and_preserves_red_status() -> None:
    states = default_settings()
    states["income.include_cassa_rivalsa"] = replace(
        states["income.include_cassa_rivalsa"],
        value_json="true",
        status=ReviewStatus.MY_ASSUMPTION,
    )
    policy = income_policy_from_settings(states)
    assert policy.policy_id == "settings.income_components"
    assert policy.include_net_fees is True
    assert policy.include_cassa_rivalsa is True
    assert policy.include_bollo is False
    assert policy.review_status is ReviewStatus.UNKNOWN
    assert "settings.income_components" not in policy.source_note
    assert "income.include_cassa_rivalsa" in policy.source_note
