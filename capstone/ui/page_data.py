"""Data Management: sample datasets, CSV/Excel upload with column mapping, manual entry, preview and validation."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

import data_loader
import schema
from services import datasets
from ui import results, state, theme
from ui.state import Context

SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}


def render(ctx: Context) -> None:
    theme.page_header("Data Management", "Load data, map its columns, and review validation before any analysis. "
                      "Loading and validating data never calls the AI.")
    loaded = st.session_state.get("dataset_label") if ctx.dataset is not None else None
    theme.context_bar([("Currently loaded", loaded or "Nothing yet"),
                       ("Company", ctx.company or "Not specified"),
                       ("Rows", str(len(ctx.dataset.frame)) if ctx.dataset is not None else "—")])
    t_sample, t_upload, t_manual, t_preview, t_dict = st.tabs(
        ["Sample Datasets", "Upload File", "Manual Entry", "Preview & Validation", "Data Dictionary"])
    with t_sample:
        _samples(loaded)
    with t_upload:
        _upload()
    with t_manual:
        _manual()
    with t_preview:
        _preview(ctx)
    with t_dict:
        _dictionary()


@st.cache_data(show_spinner=False)
def _facts(label: str) -> dict:
    return datasets.sample_facts(label)


def _samples(loaded: str | None) -> None:
    st.caption("Three fictional demonstration businesses. All names and numbers are invented.")
    cols = st.columns(3)
    for col, (label, blurb) in zip(cols, datasets.SAMPLE_BLURBS.items()):
        industry, _, company = label.partition(" — ")
        facts = _facts(label)
        current = loaded == label
        with col:
            st.markdown(f"<div class='bq-card{' current' if current else ''}' style='min-height:215px'><h4>{company}"
                        f"{'<span class=bq-pill>Loaded</span>' if current else ''}</h4>"
                        f"<div class='bq-note'><b>{industry}</b> · {facts['kind']} file</div>"
                        f"<div style='font-size:.88rem'>{blurb}</div>"
                        f"<div class='bq-note'>{facts['rows']} rows · {len(facts['entities'])} entities "
                        f"({', '.join(facts['entities'])}) · {facts['first']} to {facts['last']}</div></div>",
                        unsafe_allow_html=True)
            a, b = st.columns(2)
            if a.button("Loaded" if current else "Load", key=f"load_{label}", type="primary", disabled=current,
                        width="stretch"):
                try:
                    state.set_dataset(datasets.load_sample(label), label)
                except (data_loader.DataError, KeyError) as e:
                    st.error(str(e))
                else:
                    st.rerun()
            mime = ("text/csv" if facts["kind"] == "CSV"
                    else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            b.download_button("Download", datasets.sample_bytes(label), facts["file"], mime, key=f"dl_{label}",
                              width="stretch")


def _upload() -> None:
    st.markdown("Upload a **CSV** or **Excel (.xlsx)** file with one row per reporting period (per business entity). "
                "Only `period` and one numeric field are required; every other column is optional.")
    a, b, _ = st.columns([1, 1, 2])
    a.download_button("Download CSV template", datasets.template_csv(), "businessiq-template.csv", "text/csv",
                      width="stretch")
    b.download_button("Download Excel template", datasets.template_xlsx(), "businessiq-template.xlsx",
                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch")
    with st.expander("Data schema"):
        st.code(schema.schema_description(), language="text")
    file = st.file_uploader("Choose a file", type=["csv", "xlsx", "xlsm"], key="uploader")
    if file is None:
        return
    sheet = None
    if Path(file.name).suffix.lower() in data_loader.EXCEL_SUFFIXES:
        try:
            sheets = data_loader.excel_sheet_names(file)
        except data_loader.DataError as e:
            st.error(str(e))
            return
        sheet = st.selectbox("Worksheet", sheets, key=f"sheet_{file.file_id if hasattr(file, 'file_id') else file.name}")
    try:
        raw, source = data_loader.read_upload(file, file.name, sheet)
    except data_loader.DataError as e:
        st.error(str(e))
        return
    st.markdown("**File preview**")
    st.dataframe(raw.head(8), hide_index=True, width="stretch")

    st.markdown("**Column mapping** — match each column in your file to a BusinessIQ field.")
    suggested = datasets.suggest_mapping(list(raw.columns))
    options = [datasets.IGNORE] + [f.name for f in schema.FIELDS]
    with st.form(f"mapping_{file.name}_{sheet}"):
        grid = st.columns(3)
        chosen = {}
        for i, col in enumerate(raw.columns):
            chosen[col] = grid[i % 3].selectbox(str(col), options, index=options.index(suggested[col]),
                                                key=f"map_{file.name}_{sheet}_{col}")
        apply = st.form_submit_button("Apply mapping and load data", type="primary")
    if apply:
        try:
            ds = datasets.apply_mapping(raw, chosen, Path(file.name).stem, source)
        except ValueError as e:
            st.error(str(e))
            return
        state.set_dataset(ds, source)
        st.rerun()


def _manual() -> None:
    st.markdown("Type or paste rows below. Leave a cell blank when a value is not available — blanks are "
                "treated as missing, never as zero. Periods look like `2026-03`, `Mar 2026` or `2026-Q1`.")
    if "manual_df" not in st.session_state:
        st.session_state["manual_df"] = datasets.blank_manual_frame()
    config = {f.name: (st.column_config.TextColumn(f.name, help=f.description) if not f.numeric
                       else st.column_config.NumberColumn(f.name, help=f.description))
              for f in schema.FIELDS}
    edited = st.data_editor(st.session_state["manual_df"], num_rows="dynamic", column_config=config,
                            width="stretch", key="manual_editor")
    if st.button("Use manual data", type="primary", key="use_manual"):
        ds = datasets.dataset_from_manual(edited)
        state.set_dataset(ds, "Manual entry")
        st.rerun()


def _preview(ctx: Context) -> None:
    ds = ctx.dataset
    if ds is None:
        st.info("No data loaded yet. Load a sample, upload a file, or enter data manually.")
        return
    name = st.text_input("Company or organization name (optional, shown on dashboards and reports)",
                         value=st.session_state.get("company_name", ""), max_chars=80,
                         key=f"company_input_{ctx.dataset_id}")
    st.session_state["company_name"] = " ".join(name.split())
    stale = [e for e in st.session_state["results"] if e.get("dataset_id") not in (None, ctx.dataset_id)
             and e.get("use_data", True)]
    if stale:
        theme.banner(f"{len(stale)} AI analysis(es) from this session were produced for earlier data and are marked "
                     "outdated. Changing the data or the sidebar filters never changes an existing report.",
                     tone="warn")
    c = st.columns(5)
    c[0].metric("Rows used", len(ds.frame))
    c[1].metric("Entities", len(ds.entities))
    c[2].metric("Period type", ds.granularity or "—")
    errs = len(ds.errors())
    c[3].metric("Errors", errs)
    c[4].metric("Warnings", sum(i.severity == "warning" for i in ds.issues))
    if ds.usable:
        theme.banner("The data is usable. " + ("Errors below were excluded from calculations; review them."
                                               if errs else "No errors found."), alert=False)
    else:
        theme.banner("The data cannot be analyzed until the blocking errors below are fixed.", alert=True)

    theme.section("Validation Results")
    if not ds.issues:
        st.success("No data-quality issues found.")
    for issue in sorted(ds.issues, key=lambda i: SEVERITY_ORDER[i.severity]):
        text = f"**{issue.severity.title()}** — {issue.message}" + (
            f"  \n_Rows: {', '.join(map(str, issue.rows[:12]))}{'...' if len(issue.rows) > 12 else ''}_" if issue.rows else "")
        {"error": st.error, "warning": st.warning, "info": st.info}[issue.severity](text)

    theme.section("Missing-Data Summary")
    st.caption("A blank cell is treated as missing, never as zero. A KPI is calculated only when all of its inputs are present.")
    st.dataframe(datasets.missing_summary(ds), hide_index=True, width="stretch")

    theme.section("Data Preview")
    if not ds.frame.empty:
        shown = ds.frame.drop(columns=["granularity", "ordinal"]).rename(columns={"row": "source row"})
        st.dataframe(shown, hide_index=True, width="stretch")
        st.caption("Optional fields that were not provided are absent, not zero: "
                   + (", ".join(ds.numeric_absent) or "none") + ".")


def _dictionary() -> None:
    st.caption("Only `period` and one numeric field are required. Column names are matched case-insensitively "
               "with common aliases (for example Sales, Net Sales and revenue all map to revenue).")
    st.dataframe(datasets.data_dictionary(), hide_index=True, width="stretch")
    st.caption("Accepted period formats: 2026-03, Mar 2026, 2026-Q1, 2026. All periods in one file must use the same format.")
