import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from db.local import open_local_database  # noqa: E402
from db.repo import Repository  # noqa: E402
from db.settings import load_settings  # noqa: E402
from engine.settings import settings_groups, unverified_settings  # noqa: E402

st.set_page_config(page_title="Ledgerino", page_icon="📒", layout="wide")

connection = open_local_database()
try:
    repository = Repository(connection)
    states = list(load_settings(repository).values())
finally:
    connection.close()

unverified = unverified_settings(states)

st.title("Ledgerino")
st.caption("Local-first shadow ledger and cash planner for an Italian p.IVA")

if unverified:
    st.error(
        f"🔺 {len(unverified)} of {len(states)} settings are not verified. "
        "Open **Settings** to review and confirm them."
    )
else:
    st.success("All tracked settings are marked as professionally confirmed.")

columns = st.columns(3)
columns[0].metric("Settings", len(states))
columns[1].metric("Unverified", len(unverified))
columns[2].metric("Groups", len(settings_groups()))

st.subheader("Current boundary")
st.write(
    "No official accounting, tax return, e-invoicing, or filing integration is provided. "
    "Calculations are planning estimates and must be reviewed with the commercialista."
)

st.subheader("Next")
st.write(
    "Use the Settings page for IVA periodicity, INPS profile, income component policy, "
    "addizionali, acconto methods, and the impatriati scenario."
)
