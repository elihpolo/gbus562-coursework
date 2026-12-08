"""Sidebar navigation using Streamlit's native st.navigation (active-page highlighting, scroll reset on page change)."""

from __future__ import annotations

from typing import Callable

import streamlit as st

SECTIONS = ["Executive Overview", "Data Management", "Financial Analysis", "Operational Analysis",
            "AI Business Analyst", "Executive Reports", "Analysis History", "Settings & Methodology"]
ICONS = {"Executive Overview": ":material/dashboard:", "Data Management": ":material/database:",
         "Financial Analysis": ":material/payments:", "Operational Analysis": ":material/engineering:",
         "AI Business Analyst": ":material/psychology:", "Executive Reports": ":material/description:",
         "Analysis History": ":material/history:", "Settings & Methodology": ":material/settings:"}
URL_PATHS = {"Executive Overview": "overview", "Data Management": "data", "Financial Analysis": "financial",
             "Operational Analysis": "operational", "AI Business Analyst": "ai-analyst",
             "Executive Reports": "reports", "Analysis History": "history", "Settings & Methodology": "settings"}

_PAGES: dict[str, "st.Page"] = {}          # rebuilt on every run; used by goto()


def build(funcs: dict[str, Callable[[], None]]) -> "st.navigation":
    """Create the pages (in the SECTIONS order) and return the navigation object (call .run() on it)."""
    assert list(funcs) == SECTIONS
    _PAGES.clear()
    for i, name in enumerate(SECTIONS):
        _PAGES[name] = st.Page(funcs[name], title=name, icon=ICONS[name], url_path=URL_PATHS[name], default=i == 0)
    return st.navigation(list(_PAGES.values()), position="sidebar")


def goto(section: str) -> None:
    """Button callback: open another section."""
    st.switch_page(_PAGES[section])
