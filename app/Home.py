import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ui import current_translator, render_language_selector  # noqa: E402

st.set_page_config(page_title="Ledgerino", page_icon="📒", layout="wide")
render_language_selector()
translator = current_translator()

navigation = st.navigation(
    [
        st.Page(
            "pages/home.py",
            title=translator.t("nav.home"),
            icon="🏠",
            default=True,
        ),
        st.Page(
            "pages/1_Settings.py",
            title=translator.t("nav.settings"),
            icon="⚙️",
        ),
    ]
)
navigation.run()
