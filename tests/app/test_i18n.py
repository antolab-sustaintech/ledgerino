from app.i18n import (
    DEFAULT_LANGUAGE,
    LANGUAGES,
    Translator,
    format_eur_localized,
    normalize_language,
    translation_keys,
)
from engine.models import ReviewStatus
from engine.settings import SETTINGS_BY_KEY, SETTINGS_CATALOG, SettingKind, SettingState


def test_language_catalogs_have_identical_keys() -> None:
    english = translation_keys("en")
    italian = translation_keys("it")
    assert english == italian
    assert DEFAULT_LANGUAGE == "it"
    assert LANGUAGES == ("it", "en")


def test_every_setting_and_option_has_translations() -> None:
    for language in LANGUAGES:
        translator = Translator(language)
        for definition in SETTINGS_CATALOG:
            translator.t(f"setting.{definition.key}.label")
            translator.t(f"setting.{definition.key}.description")
            translator.t(f"group.{definition.group}.label")
            translator.t(f"group.{definition.group}.help")
            for choice in definition.choices:
                translator.t(choice.label_key)


def test_translation_formatting_and_normalization() -> None:
    assert normalize_language("en") == "en"
    assert normalize_language("fr") == "it"
    assert normalize_language(None) == "it"
    assert Translator("it").t("metrics.settings") == "Impostazioni"
    assert Translator("en").t("metrics.settings") == "Settings"
    assert format_eur_localized(123_456, "it") == "1.234,56 €"
    assert format_eur_localized(123_456, "en") == "€1,234.56"


def test_integer_setting_validation() -> None:
    definition = SETTINGS_BY_KEY["planning.horizon_months"]
    assert definition.kind is SettingKind.INTEGER
    assert SettingState(definition, "12", ReviewStatus.UNKNOWN).value == 12
