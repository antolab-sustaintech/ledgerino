from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from db.local import open_local_database
from db.repo import Repository
from db.settings import load_settings
from engine.models import ReviewStatus

ROOT = Path(__file__).parents[2]


def test_settings_page_exposes_flagged_toggles_and_selects() -> None:
    page = ROOT / "app" / "pages" / "1_Settings.py"
    home = ROOT / "app" / "Home.py"
    page_source = page.read_text(encoding="utf-8")
    home_source = home.read_text(encoding="utf-8")

    compile(page_source, str(page), "exec")
    compile(home_source, str(home), "exec")

    assert "🔺" in page_source
    assert "st.toggle" in page_source
    assert "st.selectbox" in page_source
    assert "st.form_submit_button" in page_source
    assert "st.navigation" in home_source
    assert "🔺" in (ROOT / "app" / "locales" / "it.yaml").read_text(encoding="utf-8")
    assert "🔺" in (ROOT / "app" / "locales" / "en.yaml").read_text(encoding="utf-8")
    assert "127.0.0.1" in (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")


def test_settings_form_saves_and_clears_a_red_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LEDGERINO_DB", str(tmp_path / "ui.sqlite3"))
    settings = AppTest.from_file(str(ROOT / "app" / "pages" / "1_Settings.py"), default_timeout=20)
    settings.session_state["language"] = "en"
    settings.run()
    assert settings.exception == []

    status_widgets = [
        widget for widget in settings.selectbox if widget.label == "Verification status"
    ]
    status_widgets[0].set_value(ReviewStatus.PROFESSIONAL_CONFIRMED)
    settings.button[0].click().run()
    assert settings.exception == []

    connection = open_local_database()
    try:
        states = load_settings(Repository(connection))
    finally:
        connection.close()
    assert states["iva.periodicity"].status is ReviewStatus.PROFESSIONAL_CONFIRMED

    home = AppTest.from_file(str(ROOT / "app" / "pages" / "home.py"), default_timeout=20)
    home.session_state["language"] = "en"
    home.run()
    assert home.exception == []
    assert "25 of 26 settings are unverified" in home.error[0].value


def test_language_switch_translates_the_shell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LEDGERINO_DB", str(tmp_path / "language.sqlite3"))
    app = AppTest.from_file(str(ROOT / "app" / "Home.py"), default_timeout=20).run()
    assert app.exception == []
    assert "impostazioni" in app.error[0].value

    app.get("segmented_control")[0].set_value("en").run()
    assert app.exception == []
    assert "settings are unverified" in app.error[0].value
    assert app.metric[0].label == "Settings"


def test_iva_turnover_helper_reports_threshold_information(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LEDGERINO_DB", str(tmp_path / "helper.sqlite3"))
    settings = AppTest.from_file(str(ROOT / "app" / "pages" / "1_Settings.py"), default_timeout=20)
    settings.session_state["language"] = "en"
    settings.run()
    turnover = next(
        widget
        for widget in settings.text_input
        if widget.label == "Prior-year turnover for a quarterly eligibility check (EUR)"
    )
    turnover.set_value("600000")
    settings.run()
    assert settings.exception == []
    assert any("above the quarterly" in warning.value for warning in settings.warning)
