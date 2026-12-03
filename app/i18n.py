"""Pure translation catalog and formatting helpers for the Streamlit UI."""

from functools import lru_cache
from pathlib import Path

import yaml

DEFAULT_LANGUAGE = "it"
LANGUAGES = ("it", "en")
LOCALES_DIR = Path(__file__).parent / "locales"


class TranslationError(ValueError):
    """Raised when a translation catalog or key is invalid."""


def normalize_language(value: str | None) -> str:
    return value if value in LANGUAGES else DEFAULT_LANGUAGE


@lru_cache(maxsize=2)
def load_catalog(language: str) -> dict[str, str]:
    normalized = normalize_language(language)
    path = LOCALES_DIR / f"{normalized}.yaml"
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise TranslationError(f"cannot load {path}: {exc}") from exc
    if not isinstance(data, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in data.items()
    ):
        raise TranslationError(f"{path} must be a flat string mapping")
    return data


class Translator:
    def __init__(self, language: str) -> None:
        self.language = normalize_language(language)
        self.catalog = load_catalog(self.language)
        self.fallback = load_catalog("en")

    def t(self, key: str, **values: object) -> str:
        template = self.catalog.get(key)
        if template is None:
            template = self.fallback.get(key)
        if template is None:
            raise TranslationError(f"missing translation key: {key}")
        try:
            return template.format(**values)
        except KeyError as exc:
            raise TranslationError(f"missing value for translation key {key}: {exc}") from exc


def translation_keys(language: str) -> set[str]:
    return set(load_catalog(language))


def format_eur_localized(cents: int, language: str) -> str:
    if isinstance(cents, bool) or not isinstance(cents, int):
        raise ValueError("cents must be an integer")
    sign = "-" if cents < 0 else ""
    euros, remainder = divmod(abs(cents), 100)
    thousands = f"{euros:,}".replace(",", ".")
    decimal = f",{remainder:02d}"
    if normalize_language(language) == "it":
        return f"{sign}{thousands}{decimal} €"
    return f"{sign}€{euros:,}.{remainder:02d}"
