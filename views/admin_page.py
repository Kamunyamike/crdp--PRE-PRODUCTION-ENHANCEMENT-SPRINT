"""Admin Dashboard page (password protected)."""
import streamlit as st

from crdp.logging_config import get_logger
from crdp.ui import admin
from crdp.ui.common import fatal, get_container, inject_css

st.set_page_config(page_title="CRDP Admin", page_icon="🔐", layout="wide")
inject_css()
st.markdown("<style>.block-container{max-width:1300px}</style>", unsafe_allow_html=True)
try:
    container = get_container()
except Exception as exc:
    fatal(f"Configuration error: {exc}", exc)

try:
    admin.render(container)
except Exception:
    get_logger("admin").exception("Unhandled admin error")
    st.error("Something went wrong. The error has been logged.", icon="🚫")
