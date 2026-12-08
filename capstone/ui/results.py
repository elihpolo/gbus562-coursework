"""Display of an AI analysis result and the human review panel (shared by the AI Analyst and Reports pages)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from services import approvals, formatting as fmt
from ui import theme


def status_banner(report: dict) -> None:
    label = approvals.status_label(report)
    theme.banner(f"Review status: {label}", alert=label.startswith("Rejected"))


def run_stats(model: str, tin: int, tout: int, seconds: float, cost: float | None) -> None:
    from services import models
    c = st.columns(4)
    c[0].metric("Model", models.friendly(model), help=f"API identifier: {model}")
    c[1].metric("Tokens (in / out)", f"{tin:,} / {tout:,}")
    c[2].metric("Response time", f"{seconds:.1f} s")
    c[3].metric("Estimated cost", f"${cost:.4f}" if cost is not None else fmt.NA)


def validation_panel(report: dict) -> None:
    """Result of the deterministic consistency checks that run on every report (code, not AI)."""
    v = report.get("validation")
    if not isinstance(v, dict):
        return
    errors = [i for i in v.get("issues", []) if i.get("severity") == "error"]
    warnings = [i for i in v.get("issues", []) if i.get("severity") == "warning"]
    if not errors and not warnings:
        theme.banner("Automated consistency check: no budget-direction, year-over-year or causal-wording problems found "
                     "(this checks wording against the verified numbers; it is not a full review).", tone="ok")
        return
    if errors:
        theme.banner(f"Automated consistency check found {len(errors)} error(s). This report cannot be approved; "
                     "re-run the analysis or reject it.", tone="alert")
    for i in errors + warnings:
        label = "Error" if i["severity"] == "error" else "Wording advice"
        with st.expander(f"{label}: {i['message'][:110]}", expanded=bool(errors) and i["severity"] == "error"):
            st.markdown(f"**Where:** {i['section']}")
            st.markdown(f"> {_md(i['excerpt'])}")
            st.caption(i["message"])


def render_report(report: dict) -> None:
    validation_panel(report)
    summary = report.get("executive_summary")
    if summary:
        theme.section("Executive Summary")
        st.markdown(f"<div class='bq-summary'>{_esc(summary)}</div>", unsafe_allow_html=True)
    for title, key in (("Findings", "findings"), ("Recommendations", "recommendations")):
        items = report.get(key) or []
        if items:
            theme.section(title)
            for i, item in enumerate(items, 1):
                st.markdown(f"{i}. {_md(item)}")
    calcs = report.get("calculations") or []
    if calcs:
        theme.section("Calculations")
        rows = [{"Metric": c.get("metric", ""), "Inputs": c.get("inputs", ""), "Result": c.get("result", "")}
                if isinstance(c, dict) else {"Metric": str(c), "Inputs": "", "Result": ""} for c in calcs]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    limits = report.get("limitations") or []
    if limits:
        theme.section("Limitations")
        for item in limits:
            st.markdown(f"- {_md(item)}")


def esc(text: object) -> str:
    import html
    return html.escape(str(text))


_esc = esc


def staleness(entry: dict, ctx) -> str | None:
    """Why a stored analysis no longer matches what the dashboard currently shows (None if it still matches).
    Changing the dataset or the sidebar filters does not change an old report; it only makes it out of date."""
    if entry.get("dataset_id") is None or not entry.get("use_data", True):
        return None
    if ctx.dataset is None:
        return "No data is loaded now. This analysis was produced for: " + entry["dataset"] + "."
    if entry["dataset_id"] != ctx.dataset_id:
        return ("Outdated: this analysis was produced for a different dataset (" + entry["dataset"] + "). "
                "The dashboard now shows " + (st.session_state.get("dataset_label") or ctx.dataset.name) + ".")
    if entry.get("scope") != ctx.scope:
        return ("Outdated: the entity or period filters have changed since this analysis was run (" + entry["dataset"]
                + "). Run the analysis again to cover the current selection.")
    return None


def _md(text: object) -> str:
    """Keep model text from being interpreted as markdown headings or dollar-sign math."""
    return str(text).replace("$", "\\$")


def review_panel(report: dict, key: str, run_timestamp: str | None) -> None:
    """Reviewer sign-off. Writes a separate, append-only record; the report's own status never changes."""
    theme.section("Human Review and Approval")
    st.info(approvals.DISCLOSURE)
    ok, why = approvals.can_review(report)
    current = approvals.latest_decision(report)
    st.markdown(f"**Current status:** {approvals.status_label(report)}")
    if not ok:
        st.warning(why)
        return
    blockers = approvals.approval_blockers(report)
    if blockers:
        st.error("Approval is blocked by the automated consistency check (see above). You can still reject this report.")
    with st.form(f"review_{key}", clear_on_submit=False):
        reviewer = st.text_input("Reviewer name (not authenticated)", max_chars=80, key=f"rv_name_{key}")
        comment = st.text_area("Comment (optional)", max_chars=500, key=f"rv_comment_{key}")
        ack = st.checkbox("I have read the findings, calculations and recommendations and reviewed them against "
                          "the source data.", key=f"rv_ack_{key}")
        a, b = st.columns(2)
        approve = a.form_submit_button("Approve report", type="primary", disabled=bool(blockers))
        reject = b.form_submit_button("Reject report")
    if approve or reject:
        if not ack:
            st.error("Tick the confirmation before recording a decision.")
            return
        try:
            approvals.record_decision(report, reviewer, approvals.APPROVED if approve else approvals.REJECTED,
                                      comment, run_timestamp)
        except approvals.ApprovalError as e:
            st.error(str(e))
            return
        st.success("Decision recorded in runs/approvals.jsonl.")
        st.rerun()
    if current:
        st.caption(f"Last decision: {current['decision'].title()} by {current['reviewer']} at {current['timestamp']}"
                   + (f" — {current['comment']}" if current.get("comment") else ""))
