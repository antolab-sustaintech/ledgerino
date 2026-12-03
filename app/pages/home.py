import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ui import current_translator  # noqa: E402
from db.local import open_local_database  # noqa: E402
from db.repo import Repository  # noqa: E402
from db.settings import load_settings  # noqa: E402
from engine.settings import settings_groups, unverified_settings  # noqa: E402

translator = current_translator()

connection = open_local_database()
try:
    states = list(load_settings(Repository(connection)).values())
finally:
    connection.close()

unverified = unverified_settings(states)

st.title(translator.t("home.title"))
st.caption(translator.t("home.caption"))

if unverified:
    st.error(
        translator.t(
            "home.unverified_error",
            count=len(unverified),
            total=len(states),
        )
    )
    st.caption(translator.t("home.review_hint"))
else:
    st.success(translator.t("home.verified_success"))

columns = st.columns(4)
columns[0].metric(translator.t("metrics.settings"), len(states))
columns[1].metric(
    translator.t("metrics.verified"),
    len(states) - len(unverified),
)
columns[2].metric(translator.t("metrics.unverified"), len(unverified))
columns[3].metric(translator.t("metrics.groups"), len(settings_groups()))

st.subheader(translator.t("home.boundary_title"))
st.write(translator.t("home.boundary_text"))

st.subheader(translator.t("home.next_title"))
st.write(translator.t("home.next_text"))
