"""Client Portal page."""
import streamlit as st

from crdp.engine import QuestionnaireError
from crdp.logging_config import get_logger
from crdp.services import RepositoryError
from crdp.ui import portal
from crdp.ui.common import fatal, get_container, inject_css

inject_css()
try:
    container = get_container()
except QuestionnaireError as exc:
    fatal(f"A questionnaire definition is invalid:\n\n```\n{exc}\n```", exc)
except RepositoryError as exc:
    fatal(f"Configuration error: {exc}", exc)
except Exception as exc:  # pragma: no cover - last-resort guard
    fatal("The portal is temporarily unavailable. Please try again shortly.", exc)

try:
    portal.render(container)
except Exception:  # Streamlit's rerun/stop signals are BaseException, so they pass through
    get_logger("app").exception("Unhandled portal error")
    st.error("Something went wrong on our side. Your answers are kept — please try that again.", icon="🚫")
