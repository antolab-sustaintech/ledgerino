"""Shared Streamlit localization state."""

import streamlit as st

from app.i18n import DEFAULT_LANGUAGE, LANGUAGES, Translator, normalize_language

LANGUAGE_KEY = "language"


def current_language() -> str:
    if LANGUAGE_KEY in st.session_state:
        return normalize_language(str(st.session_state[LANGUAGE_KEY]))
    query_language = st.query_params.get("lang")
    language = normalize_language(str(query_language) if query_language else DEFAULT_LANGUAGE)
    st.session_state[LANGUAGE_KEY] = language
    return language


def current_translator() -> Translator:
    return Translator(current_language())


def render_language_selector() -> str:
    """Render the persistent language switch in the sidebar and return the language."""
    current_language()
    language = st.sidebar.segmented_control(
        "Italiano / English",
        options=list(LANGUAGES),
        format_func=lambda value: "Italiano" if value == "it" else "English",
        key=LANGUAGE_KEY,
    )
    language = normalize_language(str(language))
    st.query_params["lang"] = language
    return language
