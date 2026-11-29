import json
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from db.local import open_local_database  # noqa: E402
from db.repo import Repository  # noqa: E402
from db.settings import load_settings, save_settings  # noqa: E402
from engine.models import ReviewStatus  # noqa: E402
from engine.settings import (  # noqa: E402
    SETTINGS_CATALOG,
    SettingKind,
    SettingState,
    settings_groups,
    unverified_settings,
)

STATUS_OPTIONS = (
    ReviewStatus.UNKNOWN,
    ReviewStatus.MY_ASSUMPTION,
    ReviewStatus.PROFESSIONAL_CONFIRMED,
)
STATUS_LABELS = {
    ReviewStatus.UNKNOWN: "🔺 Unverified",
    ReviewStatus.MY_ASSUMPTION: "🔺 My assumption",
    ReviewStatus.PROFESSIONAL_CONFIRMED: "✅ Commercialista confirmed",
}

st.set_page_config(page_title="Settings · Ledgerino", page_icon="⚙️", layout="wide")
st.title("Settings")
st.caption(
    "These settings are persisted locally. A red triangle means the value is not "
    "marked as professionally confirmed; it does not block calculations."
)

connection = open_local_database()
try:
    repository = Repository(connection)
    states = load_settings(repository)
finally:
    connection.close()

unverified = unverified_settings(states.values())
if unverified:
    st.warning(
        f"🔺 {len(unverified)} unverified setting(s). Review the red-triangle "
        "entries before relying on a calculation."
    )

form_values: dict[str, object] = {}
form_statuses: dict[str, ReviewStatus] = {}
form_notes: dict[str, str] = {}

with st.form("settings_form"):
    for group in settings_groups():
        st.header(group)
        for definition in (item for item in SETTINGS_CATALOG if item.group == group):
            state = states[definition.key]
            marker = "🔺" if state.red_flag else "✅"
            label = f"{marker} {definition.label}"
            widget_key = f"setting_{definition.key}"

            if definition.kind is SettingKind.TOGGLE:
                value: object = st.toggle(
                    label,
                    value=bool(state.value),
                    help=definition.description,
                    key=widget_key,
                )
            elif definition.kind is SettingKind.SELECT:
                choice_values = [choice.value for choice in definition.choices]
                labels = {choice.value: choice.label for choice in definition.choices}
                index = (
                    choice_values.index(str(state.value))
                    if str(state.value) in choice_values
                    else 0
                )
                value = st.selectbox(
                    label,
                    options=choice_values,
                    index=index,
                    format_func=lambda option, labels=labels: labels[option],
                    help=definition.description,
                    key=widget_key,
                )
            else:
                value = st.text_input(
                    label,
                    value=str(state.value),
                    help=definition.description,
                    key=widget_key,
                )

            status = st.selectbox(
                "Verification status",
                options=STATUS_OPTIONS,
                index=STATUS_OPTIONS.index(state.status),
                format_func=lambda option: STATUS_LABELS[option],
                key=f"status_{definition.key}",
            )
            note = st.text_input(
                "Source / note",
                value=state.source_note,
                key=f"note_{definition.key}",
            )
            form_values[definition.key] = value
            form_statuses[definition.key] = status
            form_notes[definition.key] = note
            st.divider()

    submitted = st.form_submit_button("Save settings", type="primary")

if submitted:
    updated: list[SettingState] = []
    try:
        for key, state in states.items():
            definition = state.definition
            updated.append(
                SettingState(
                    definition=definition,
                    value_json=json.dumps(form_values[key]),
                    status=form_statuses[key],
                    source_note=form_notes[key],
                )
            )
        connection = open_local_database()
        try:
            save_settings(Repository(connection), updated)
        finally:
            connection.close()
    except Exception as exc:
        st.error(f"Could not save settings: {exc}")
    else:
        st.success("Settings saved locally.")
        st.rerun()
