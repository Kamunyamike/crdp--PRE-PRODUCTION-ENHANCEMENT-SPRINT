"""CRDP entry point (router).  Run:  streamlit run app.py

  /        → Client Portal (public)
  /admin   → Admin Dashboard (password protected; deliberately not linked from the portal)
"""
import streamlit as st

st.set_page_config(page_title="Client Requirements Discovery", page_icon="🧭", layout="centered")

portal = st.Page("views/portal_page.py", title="Client Portal", icon="🧭", url_path="portal", default=True)
admin = st.Page("views/admin_page.py", title="Admin Dashboard", icon="🔐", url_path="admin")

st.navigation([portal, admin], position="hidden").run()
