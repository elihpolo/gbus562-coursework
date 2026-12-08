"""BusinessIQ AI — Intelligent Business Performance & Operations Analyst: the Streamlit dashboard.

Launch (from the repository root, with the project's .venv):
    .venv\\Scripts\\python.exe -m streamlit run capstone\\app.py

KPIs, charts, validation and reports are calculated locally and are free. Claude is called only when you click
"Run AI Analysis" on the AI Business Analyst page.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd() / "capstone"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import streamlit as st  # noqa: E402

import identity  # noqa: E402
from ui import navigation, page_ai, page_data, page_dashboards, page_reports, page_settings, state, theme  # noqa: E402

PAGES = {
    "Executive Overview": page_dashboards.overview,
    "Data Management": page_data.render,
    "Financial Analysis": page_dashboards.financial,
    "Operational Analysis": page_dashboards.operational,
    "AI Business Analyst": page_ai.render,
    "Executive Reports": page_reports.reports,
    "Analysis History": page_reports.history_page,
    "Settings & Methodology": page_settings.render,
}
assert list(PAGES) == navigation.SECTIONS


def main() -> None:
    st.set_page_config(page_title=identity.NAME, page_icon="📊", layout="wide")
    theme.inject()
    state.init()
    st.logo(str(HERE / "ui" / "assets" / "logo.svg"), size="large")
    ctx = state.sidebar_filters()              # the sidebar filters apply to every page
    nav = navigation.build({name: (lambda fn=fn: fn(ctx)) for name, fn in PAGES.items()})
    request = st.session_state.pop("nav_request", None)      # lets tests and callers open a section directly
    if request in PAGES:
        navigation.goto(request)
    with st.sidebar:
        st.divider()
        st.caption(f"v{identity.VERSION} · AI output is a draft until a qualified person approves it.")
    nav.run()


main()
