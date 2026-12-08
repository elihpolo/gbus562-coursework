"""Session state and the dashboard context (current dataset, filtered view, and its KPIs)."""

from __future__ import annotations

from dataclasses import dataclass

import streamlit as st

import agents
import kpis
from data_loader import Dataset
from services import filtering

from ui.navigation import SECTIONS, goto  # noqa: E402,F401  (re-exported: pages call state.goto)


@dataclass
class Context:
    dataset: Dataset | None          # everything that was loaded
    view: Dataset | None             # after the sidebar entity and period filters
    report: kpis.KpiReport | None    # deterministic KPIs of the view (None if there is no usable data)
    scope: str                       # one-line description of the current view
    dataset_id: int = 0
    company: str = ""                # organization name (entered by the user, or taken from a sample's title)
    period_label: str = ""           # reporting period of the view, for example "2025-01 to 2025-12 (12 periods)"
    entities_label: str = ""         # selected entities, for example "Downtown, Lakeside"


def init() -> None:
    ss = st.session_state
    ss.setdefault("dataset", None)
    ss.setdefault("dataset_label", "")
    ss.setdefault("dataset_id", 0)
    ss.setdefault("results", [])                  # AI analyses run in this browser session, newest first
    ss.setdefault("model", agents.DEFAULT_MODEL)
    ss.setdefault("company_name", "")


def company_from_label(label: str) -> str:
    """Sample datasets are titled "Industry — Company"; use the company part. Uploads and manual data have none."""
    return label.split(" — ", 1)[1].strip() if " — " in label else ""


def set_dataset(ds: Dataset, label: str) -> None:
    st.session_state["dataset"] = ds
    st.session_state["dataset_label"] = label
    st.session_state["dataset_id"] += 1
    st.session_state["company_name"] = company_from_label(label)


def sidebar_filters() -> Context:
    """Draw the entity and period filters in the sidebar and return the resulting context."""
    ds: Dataset | None = st.session_state["dataset"]
    did = st.session_state["dataset_id"]
    company = st.session_state.get("company_name", "")
    if ds is None:
        st.sidebar.caption("No data loaded. Open **Data Management**.")
        return Context(None, None, None, "No data loaded", did, company)
    st.sidebar.markdown(f"**Data:** {st.session_state['dataset_label'] or ds.name}")
    if not ds.usable:
        st.sidebar.caption("The data has blocking errors. See Data Management.")
        return Context(ds, None, None, "Data not usable", did, company)
    periods = filtering.periods_of(ds)
    entities = ds.entities
    chosen = st.sidebar.multiselect("Business entities", entities, default=entities, key=f"flt_entities_{did}")
    if len(periods) > 1:
        lo, hi = st.sidebar.select_slider("Reporting period", options=periods, value=(periods[0], periods[-1]),
                                          key=f"flt_periods_{did}")
    else:
        lo = hi = periods[0]
    view = filtering.filter_dataset(ds, chosen or None, lo, hi)
    if view.frame.empty or not chosen:
        st.sidebar.warning("The filters leave no data. Select at least one entity.")
        return Context(ds, None, None, "No rows match the current filters.", did, company)
    per = filtering.periods_of(view)
    period_label = f"{per[0]} to {per[-1]} ({len(per)} periods)" if len(per) > 1 else per[0]
    return Context(ds, view, kpis.compute_kpis(view), filtering.describe_filters(ds, view), did, company,
                   period_label, ", ".join(view.entities))
