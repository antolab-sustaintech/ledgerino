import json
from dataclasses import replace
from pathlib import Path

import pytest

from db.connection import connect
from db.local import database_path, open_local_database
from db.migrations import migrate
from db.repo import Repository
from db.settings import load_settings, save_settings
from engine.models import Assumption, ReviewStatus
from engine.settings import SettingState, default_settings


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    connection = connect(tmp_path / "ledger.sqlite3")
    migrate(connection)
    repository = Repository(connection)
    yield repository
    connection.close()


def test_settings_default_to_unverified_and_round_trip(repo: Repository) -> None:
    states = load_settings(repo)
    assert len(states) == 26
    assert all(state.status is ReviewStatus.UNKNOWN for state in states.values())

    confirmed = replace(
        states["iva.periodicity"],
        value_json=json.dumps("quarterly"),
        status=ReviewStatus.PROFESSIONAL_CONFIRMED,
        source_note="PG confirmed eligibility",
    )
    assumed = replace(
        states["income.include_cassa_rivalsa"],
        value_json="true",
        status=ReviewStatus.MY_ASSUMPTION,
        source_note="Scenario assumption",
    )
    save_settings(repo, (confirmed, assumed))

    reloaded = load_settings(repo)
    assert reloaded["iva.periodicity"].value == "quarterly"
    assert reloaded["iva.periodicity"].status is ReviewStatus.PROFESSIONAL_CONFIRMED
    assert reloaded["iva.periodicity"].source_note == "PG confirmed eligibility"
    assert reloaded["income.include_cassa_rivalsa"].value is True
    assert reloaded["income.include_cassa_rivalsa"].red_flag is True


def test_invalid_stored_setting_is_rejected(repo: Repository) -> None:
    repo.set_assumption(
        Assumption(
            key="iva.periodicity",
            value_json=json.dumps("weekly"),
            status=ReviewStatus.UNKNOWN,
        )
    )
    with pytest.raises(ValueError, match="unsupported choice"):
        load_settings(repo)


def test_settings_are_isolated_by_scenario(repo: Repository) -> None:
    from engine.models import Scenario

    scenario = repo.add_scenario(Scenario(name="Impatriati"))
    state: SettingState = default_settings()["impatriati.enabled"]
    enabled = replace(
        state,
        value_json="true",
        status=ReviewStatus.MY_ASSUMPTION,
        source_note="Scenario only",
    )
    save_settings(repo, (enabled,), scenario_id=scenario.id)
    assert load_settings(repo)["impatriati.enabled"].value is False
    assert load_settings(repo, scenario.id)["impatriati.enabled"].value is True


def test_database_path_can_be_overridden(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "custom" / "ledger.sqlite3"
    monkeypatch.setenv("LEDGERINO_DB", str(target))
    assert database_path() == target
    connection = open_local_database()
    try:
        tables = {
            row["name"]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert "assumptions" in tables
    finally:
        connection.close()
    assert target.is_file()
