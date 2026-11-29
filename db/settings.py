"""Persistence adapters for user-selectable settings."""

from collections.abc import Iterable

from db.repo import Repository
from engine.models import Assumption
from engine.settings import (
    SETTINGS_CATALOG,
    SettingState,
    default_setting_state,
    parse_setting_state,
)


def load_settings(
    repository: Repository,
    scenario_id: int | None = None,
) -> dict[str, SettingState]:
    stored = {assumption.key: assumption for assumption in repository.get_assumptions(scenario_id)}
    states: dict[str, SettingState] = {}
    for definition in SETTINGS_CATALOG:
        assumption = stored.get(definition.key)
        if assumption is None:
            states[definition.key] = default_setting_state(definition)
        else:
            states[definition.key] = parse_setting_state(
                definition,
                assumption.value_json,
                assumption.status,
                assumption.source_note,
            )
    return states


def save_settings(
    repository: Repository,
    states: Iterable[SettingState],
    *,
    scenario_id: int | None = None,
) -> None:
    for state in states:
        repository.set_assumption(
            Assumption(
                key=state.definition.key,
                value_json=state.value_json,
                status=state.status,
                source_note=state.source_note,
                scenario_id=scenario_id,
            )
        )
