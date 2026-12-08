"""Executive Reports (downloads and review) and Analysis History (the run log)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from services import approvals, history, models, reporting
from services import context as run_context
from services import formatting as fmt
from ui import results, theme
from ui.state import Context


def _sources() -> list[dict]:
    """Reports available to export: this session's analyses (with the context captured when they ran), then
    completed runs from the run log (with their stored context, or an explicit "not available")."""
    out, seen = [], set()
    for e in st.session_state["results"]:
        r = e["result"]
        seen.add(r.run_timestamp)
        data = reporting.build_report_data(
            r.report, dataset=e["dataset"], company=e.get("company", ""), period=e.get("period", ""),
            entities=e.get("entities", ""), focus=e["focus"], model=r.model, input_tokens=r.input_tokens,
            output_tokens=r.output_tokens, seconds=r.seconds, cost=e["cost"], run_timestamp=r.run_timestamp,
            kpis=e["kpis"], data_quality=e["dq"])
        out.append({"label": f"This session · {e['created']} · {models.short(r.model)}", "report": r.report,
                    "timestamp": r.run_timestamp, "data": data, "entry": e, "known": True})
    rows, _ = history.load_history()
    contexts = run_context.load_contexts()
    for row in reversed(rows):
        if row["report"] is None or row["timestamp"] in seen:
            continue
        ctx = run_context.find_context(row["timestamp"], row["model"], row["input"]) if contexts else None
        data = reporting.report_data_from_context(
            row["report"], ctx, model=row["model"], input_tokens=row["input_tokens"],
            output_tokens=row["output_tokens"], seconds=row["seconds"], cost=row["cost"],
            run_timestamp=row["timestamp"])
        if ctx is None:
            data.dataset = row["request"]            # the request text is the only thing the log itself tells us
        out.append({"label": f"Run log · {row['timestamp']} · {models.short(row['model'])} · {row['request'][:50]}",
                    "report": row["report"], "timestamp": row["timestamp"], "data": data, "entry": None,
                    "known": ctx is not None})
    return out


def _context_panel(chosen: dict, ctx: Context) -> None:
    """Show which dataset the report is about and how it relates to the dataset loaded in the dashboard now."""
    rd: reporting.ReportData = chosen["data"]
    current = (st.session_state.get("dataset_label") or (ctx.dataset.name if ctx.dataset else "")) or "Nothing loaded"
    if chosen["known"]:
        theme.context_bar([("Company", rd.company or "Not specified"), ("Reporting period", rd.period or "Not applicable"),
                           ("Entities", rd.entities or "Not applicable"), ("Report is about", rd.dataset or "—")])
    else:
        theme.banner("Original analysis context unavailable. " + reporting.NO_CONTEXT, tone="warn")
    st.caption(f"Currently loaded in the dashboard: **{current}**. A report always describes the data it was run on, "
               "not the data currently loaded.")
    entry = chosen.get("entry")
    if entry is not None:
        stale = results.staleness(entry, ctx)
        if stale:
            theme.banner(stale, tone="warn")


def reports(ctx: Context) -> None:
    theme.page_header("Executive Reports", "Download a finished analysis as PDF, HTML or Markdown. Building a report "
                      "never calls the AI.")
    sources = _sources()
    if not sources:
        st.info("No completed analyses yet. Run one on the **AI Business Analyst** page; completed runs in the run "
                "log also appear here.")
        return
    labels = [s["label"] for s in sources]
    chosen = sources[labels.index(st.selectbox("Report", labels, key="report_pick"))]
    rd = chosen["data"]
    _context_panel(chosen, ctx)
    results.status_banner(chosen["report"])
    results.validation_panel(chosen["report"])
    if rd.quality_note:
        theme.banner(rd.quality_note, tone="alert")
    st.caption("Exports are marked as drafts unless a reviewer sign-off exists below. Reviewer names are not "
               "authenticated. Exports contain text and tables, not charts.")
    stem = f"businessiq-report-{(chosen['timestamp'] or 'draft').replace(':', '').replace('-', '')}"
    pdf = _pdf(rd)
    a, b, c = st.columns(3)
    a.download_button("Download PDF", pdf or b"", f"{stem}.pdf", "application/pdf", key="dl_pdf", disabled=pdf is None,
                      width="stretch")
    b.download_button("Download HTML", reporting.to_html(rd), f"{stem}.html", "text/html", key="dl_html", width="stretch")
    c.download_button("Download Markdown", reporting.to_markdown(rd), f"{stem}.md", "text/markdown", key="dl_md",
                      width="stretch")
    theme.section("Report Preview")
    with st.container(border=True):
        st.markdown(reporting.to_markdown(rd).replace("$", "\\$"))
    results.review_panel(chosen["report"], f"rep-{chosen['timestamp']}", chosen["timestamp"])


@st.cache_data(show_spinner=False)
def _pdf_bytes(markdown_key: str, _rd) -> bytes | None:
    try:
        return reporting.to_pdf(_rd)
    except Exception:                      # PDF is a convenience: HTML and Markdown always remain available
        return None


def _pdf(rd: reporting.ReportData) -> bytes | None:
    data = _pdf_bytes(reporting.to_markdown(rd), rd)
    if data is None:
        st.warning("The PDF could not be generated for this report. Use the HTML or Markdown download.")
    return data


def _stat_cards(stats: dict) -> None:
    def money(v: float | None) -> str:
        return fmt.NA if v is None else f"${v:,.4f}"
    cards = [("Total Runs", f"{stats['runs']:,}", "Every logged request"),
             ("Distinct Requests", f"{stats['distinct_requests']:,}", "Different inputs (repeats count once)"),
             ("Completed Executions", f"{stats['completed']:,}", "Finished and produced a report"),
             ("Failed Executions", f"{stats['failed']:,}", "Stopped with an error"),
             ("Total Tokens", f"{stats['tokens']:,}", "Input + output"),
             ("Avg Response Time", fmt.NA if stats["avg_seconds"] is None else f"{stats['avg_seconds']:.1f} s", "Per run"),
             ("Total Estimated Cost", money(stats["total_cost"]), "From logged tokens and prices.csv"),
             ("Avg Estimated Cost", money(stats["avg_cost"]), "Per run")]
    theme.cards_row([_card(*c) for c in cards], per_row=4)


def _card(label: str, value: str, sub: str):
    from services.summary import Card
    return Card(label, value, sub)


def history_page(ctx: Context) -> None:
    theme.page_header("Analysis History", "Every request that used Claude tokens is recorded in the run log "
                      "(append-only), whether it completed or failed.")
    all_rows, bad = history.load_history()
    if not all_rows:
        st.info("The run log is empty. Completed and failed AI analyses will be listed here.")
        return
    if bad:
        st.warning(f"{bad} damaged line(s) in the run log were skipped.")

    f1, f2, f3 = st.columns(3)
    model_ids = sorted({r["model"] for r in all_rows})
    chosen_models = f1.multiselect("Model", model_ids, default=model_ids, format_func=models.friendly, key="hist_models")
    statuses = [history.STATUS_OK, history.STATUS_FAILED]
    chosen_status = f2.multiselect("Execution status", statuses, default=statuses, key="hist_status")
    reviews = ["Pending", "Reviewed", "—"]
    chosen_review = f3.multiselect("Human review", reviews, default=reviews, key="hist_review",
                                   help="Pending = no sign-off recorded; Reviewed = approved or rejected locally; "
                                        "— = failed run (no report).")
    rows = [r for r in all_rows if r["model"] in chosen_models and r["status"] in chosen_status
            and (("Reviewed" if r["review"] not in ("Pending", "—") else r["review"]) in chosen_review)]
    st.caption(f"Showing {len(rows)} of {len(all_rows)} runs.")
    if not rows:
        st.info("No runs match the filters.")
        return
    _stat_cards(history.summarize(rows))
    theme.banner("Completed means the run finished and produced a structured report. It does not mean the analysis is "
                 "correct or complete: every report still needs human review, and “Report check” only tests structure.")

    table = pd.DataFrame([{"Time": r["timestamp"], "Request": r["request"], "Model": models.short(r["model"]),
                           "Execution": r["status"], "Report check": r["quality"], "Human review": r["review"],
                           "Input tokens": r["input_tokens"], "Output tokens": r["output_tokens"],
                           "Seconds": r["seconds"], "Est. cost ($)": r["cost"]} for r in reversed(rows)])
    st.dataframe(table, hide_index=True, width="stretch",
                 column_config={"Est. cost ($)": st.column_config.NumberColumn(format="$%.4f"),
                                "Input tokens": st.column_config.NumberColumn(format="%d"),
                                "Output tokens": st.column_config.NumberColumn(format="%d"),
                                "Seconds": st.column_config.NumberColumn(format="%.1f"),
                                "Request": st.column_config.TextColumn(width="large")})
    st.download_button("Download history (CSV)", table.to_csv(index=False), "businessiq-history.csv", "text/csv")

    theme.section("By Model")
    per = pd.DataFrame([{"Model": models.friendly(m["model"]), "API identifier": m["model"], "Runs": m["runs"],
                         "Avg input tokens": round(m["avg_input_tokens"]), "Avg output tokens": round(m["avg_output_tokens"]),
                         "Avg seconds": round(m["avg_seconds"], 1), "Total est. cost ($)": m["total_cost"],
                         "Avg est. cost ($)": m["avg_cost"]} for m in history.by_model(rows)])
    st.dataframe(per, hide_index=True, width="stretch",
                 column_config={"Total est. cost ($)": st.column_config.NumberColumn(format="$%.4f"),
                                "Avg est. cost ($)": st.column_config.NumberColumn(format="$%.4f")})

    theme.section("Run Detail")
    options = [r["timestamp"] + " · " + r["request"][:60] for r in reversed(rows)]
    pick = st.selectbox("Run", options, key="hist_pick")
    row = next(r for r in reversed(rows) if r["timestamp"] + " · " + r["request"][:60] == pick)
    ctxrec = run_context.find_context(row["timestamp"], row["model"], row["input"])
    if ctxrec:
        theme.context_bar([("Company", ctxrec["company"] or "Not specified"), ("Reporting period", ctxrec["period"] or "—"),
                           ("Entities", ctxrec["entities"] or "—"), ("Data", ctxrec["dataset"] or "Question only")])
    else:
        st.caption("Original analysis context: not available for this run (it was logged before context was "
                   "recorded, or it was started outside the dashboard).")
    if row["error"]:
        st.error("This run failed: " + row["error"])
    else:
        if row["quality_problems"]:
            theme.banner("Materially incomplete report: " + "; ".join(row["quality_problems"]) + ".", tone="alert")
        results.render_report(row["report"])
    with st.expander("Input sent to the agents"):
        st.text(row["input"][:6000] + ("\n... (truncated)" if len(row["input"]) > 6000 else ""))

    theme.section("Review Decisions")
    st.caption(approvals.DISCLOSURE)
    decisions = approvals.read_decisions()
    if decisions:
        st.dataframe(pd.DataFrame(decisions).drop(columns=["report_sha256"], errors="ignore"), hide_index=True,
                     width="stretch")
    else:
        st.caption("No review decisions have been recorded.")
