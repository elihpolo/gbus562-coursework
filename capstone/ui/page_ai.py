"""AI Business Analyst: the only page that can call the Claude API, and only when Run AI Analysis is clicked."""

from __future__ import annotations

from datetime import datetime

import streamlit as st

import agents
import analyst
import kpis
from services import context as run_context
from services import costing, history, models, summary
from ui import results, theme
from ui.state import Context

MAX_QUESTION = 2000
COMPREHENSIVE = "Comprehensive (all categories)"
FOCUSED = "Focused (choose categories)"
STAGES = ["Data Analyst", "Operations Analyst", "Process Improvement Consultant", "QA Reviewer"]
STAGE_ROLES = ["Reviews the KPIs and calls calculation tools", "Interprets operational performance",
               "Proposes evidence-based improvements", "Checks every claim and writes the report"]

HOW_IT_WORKS = """\
**Four specialists, one report.** Claude is asked to play four roles in sequence. The *Data Analyst* reviews the
KPIs (and may call calculation tools), the *Operations Analyst* interprets performance, the *Process Improvement
Consultant* proposes improvements, and the *QA Reviewer* checks every claim against the verified numbers and
writes the final report.

**Prompt engineering.** Each role has its own written instructions (`prompts/`). They require plain language, say
what to do when data is missing, forbid inventing figures, and require the QA Reviewer to remove anything not
supported by the data or the reference documents.

**Retrieval (RAG).** Before the specialists start, the question is matched against a small library of reference
documents (reporting standards, cost-management and process-improvement guidance, an approval policy) held in an
in-memory ChromaDB vector collection. The three best-matching sections are given to the specialists as guidance,
not as data.

**Deterministic calculations.** Every number comes from Python, not from Claude: KPIs are computed before the AI
runs, and the AI may only call Python calculation tools. The QA Reviewer sees those verified results and must not
report other figures.

**Human oversight.** The report is always a draft (`PENDING_HUMAN_APPROVAL`; code enforces this). A person must
review it. Reviewer sign-off is a local record and reviewer names are not authenticated.
"""


def _signature(ctx: Context, use_data: bool, cats: list[str], question: str) -> tuple:
    return (ctx.dataset_id, ctx.scope, use_data, tuple(cats), question.strip())


def _set_question(text: str) -> None:
    st.session_state["ai_question"] = text


def render(ctx: Context) -> None:
    theme.page_header("AI Business Analyst", "Four AI specialists interpret your data. Python calculates every "
                      "number; a person approves every report.")
    ss = st.session_state
    has_data = ctx.report is not None
    runs, _ = history.load_runs()

    with st.container(border=True):
        theme.group("1 · What should be analyzed?")
        use_data = st.checkbox("Analyze the loaded data", value=has_data, disabled=not has_data, key="ai_use_data")
        use_data = use_data and has_data
        if use_data:
            theme.context_bar([("Company", ctx.company or "Not specified"), ("Reporting period", ctx.period_label),
                               ("Entities", ctx.entities_label)])
        mode = st.radio("Analysis depth", [COMPREHENSIVE, FOCUSED], horizontal=True, key="ai_mode",
                        disabled=not use_data, help="Comprehensive sends every KPI. Focused sends only the KPIs of "
                        "the categories you choose, which lowers token use and cost.")
        cats: list[str] = []
        if use_data and mode == FOCUSED:
            cats = st.multiselect("Analysis categories", list(kpis.ANALYSIS_CATEGORIES), key="ai_categories",
                                  placeholder="Choose one or more categories")
        theme.group("2 · What do you want to know? (optional)")
        picks = summary.suggested_questions(ctx.report if use_data else None)
        st.caption("Suggested questions for this data — click one to use it, or type your own below.")
        cols = st.columns(min(len(picks), 3))
        for i, q in enumerate(picks):
            cols[i % len(cols)].button(q, key=f"sugg_{i}", on_click=_set_question, args=(q,), width="stretch")
        question = st.text_area("Business question", max_chars=MAX_QUESTION, key="ai_question",
                                placeholder="For example: Which store needs the most attention, and why?")
        theme.group("3 · Which model?")
        model = st.selectbox("Model", agents.SUPPORTED_MODELS, key="model", format_func=models.friendly,
                             help="Haiku is the default: it matched Sonnet's quality in the Week 7 comparison at a "
                                  "fraction of the cost. Sonnet is available for harder questions.")

    est = costing.estimate_run(model, runs)
    key_ok = agents.KEY_PATH.exists()
    can_run = bool(use_data or question.strip()) and key_ok and (mode == COMPREHENSIVE or bool(cats) or not use_data)
    scope = ctx.scope if use_data else "No dataset — free-text question only"
    depth = ("no dataset" if not use_data else "all KPIs" if mode == COMPREHENSIVE else ", ".join(cats) or "none selected")
    theme.group("Before you run")
    theme.cards_row([
        summary.Card("Scope", "Loaded data" if use_data else "Question only", scope[:60], scope),
        summary.Card("KPIs Sent", "All KPIs" if use_data and mode == COMPREHENSIVE else
                     (f"{len(cats)} categories" if use_data else "None"), depth[:60], depth),
        summary.Card("Estimated Cost", f"${est['cost']:.3f}" if est["cost"] is not None else "n/a",
                     f"{models.short(model)} · {est['basis']}"[:70], est["basis"]),
        summary.Card("Estimated Time", f"~{est['seconds']:.0f} s", "From earlier runs; varies with load")])
    st.caption("Estimates only. Nothing is sent to Claude until you click Run AI Analysis.")
    if not key_ok:
        st.error("The API key file was not found one folder above the repository, so AI analysis is unavailable. "
                 "The rest of the dashboard still works.")
    if not (use_data or question.strip()):
        st.caption("Load data and tick “Analyze the loaded data”, or type a business question with figures.")
    if use_data and mode == FOCUSED and not cats:
        st.caption("Choose at least one category, or switch to Comprehensive.")

    clicked = st.button("Run AI Analysis", type="primary", disabled=not can_run, key="run_ai")
    if clicked:
        _run(ctx, use_data, cats, question, model)

    with st.expander("How this analysis works"):
        st.markdown(HOW_IT_WORKS)

    entries = ss["results"]
    if not entries:
        st.caption("No analysis has been run in this session yet.")
        return
    theme.section("Results")
    labels = [f"{e['created']} · {models.short(e['result'].model)} · {e['dataset']}" for e in entries]
    pick = labels.index(st.selectbox("Analysis to display", labels, key="ai_pick")) if len(entries) > 1 else 0
    entry = entries[pick]
    stale = results.staleness(entry, ctx)
    if stale:
        theme.banner(stale, tone="warn")
    elif entry["signature"] != _signature(ctx, use_data, cats, question) and entry["signature"][:2] == (
            ctx.dataset_id, ctx.scope):
        st.caption("The categories or question above differ from this analysis; they apply to the next run.")
    _show(entry)


def _run(ctx: Context, use_data: bool, cats: list[str], question: str, model: str) -> None:
    agents.MODEL = model
    status = st.status("Running the four-specialist analysis. This takes about a minute.", expanded=True)
    tracker = status.empty()
    state = {"done": 0, "active": None, "detail": list(STAGE_ROLES)}

    def draw() -> None:
        tracker.markdown(theme.stage_tracker(STAGES, state["done"], state["active"], state["detail"]),
                         unsafe_allow_html=True)

    def on_step(msg: str) -> None:
        if msg.startswith("[tokens]"):
            return
        if msg.startswith("[") and "/4]" in msg[:5]:
            n = int(msg[1])
            state.update(done=n - 1, active=n - 1)
            status.update(label=f"Stage {n} of 4: {STAGES[n - 1]}")
        else:
            status.write(msg)
        draw()

    draw()
    try:
        result = analyst.analyze_detailed(question.strip() or None, data=ctx.view if use_data else None,
                                          categories=cats if use_data else None, on_step=on_step)
    except analyst.RunLogFailure as e:
        status.update(label="Analysis finished, but the run could not be logged", state="error")
        st.error(str(e))
        return
    except agents.AnalysisError as e:
        status.update(label="The analysis failed", state="error")
        st.error(f"{e}  If any tokens were used, the failed run is recorded in the run log.")
        return
    state.update(done=4, active=None)
    draw()
    cost = costing.cost_usd(result.model, result.input_tokens, result.output_tokens)
    status.update(label=f"Analysis complete in {result.seconds:.0f} s", state="complete", expanded=False)
    focus = "; ".join(x for x in ([", ".join(cats)] if cats else []) + ([question.strip()] if question.strip() else []))
    label = st.session_state.get("dataset_label") or (ctx.dataset.name if ctx.dataset else "")
    dataset = f"{label} · {ctx.scope}" if use_data else "Free-text request (no dataset)"
    snapshot = summary.snapshot(ctx.report) if use_data else []
    dq = [str(i) for i in ctx.dataset.issues if i.severity != "info"][:15] if use_data else []
    try:                                  # the original context goes in its own file; the run log is unchanged
        run_context.record_context(
            result.run_timestamp, result.model, result.request, company=ctx.company if use_data else "",
            dataset=label if use_data else "", scope=ctx.scope if use_data else "",
            period=ctx.period_label if use_data else "", entities=ctx.entities_label if use_data else "",
            categories=cats if use_data else [], question=question.strip(), kpis=snapshot, data_quality=dq)
    except OSError:
        st.warning("The analysis context could not be saved, so this report's data context will show as unavailable "
                   "in the history. The run itself was logged.")
    st.session_state["results"].insert(0, {
        "created": datetime.now().strftime("%Y-%m-%d %H:%M"), "result": result, "cost": cost,
        "signature": _signature(ctx, use_data, cats, question), "focus": focus, "dataset": dataset,
        "dataset_id": ctx.dataset_id, "scope": ctx.scope, "use_data": use_data, "company": ctx.company,
        "period": ctx.period_label, "entities": ctx.entities_label, "kpis": snapshot, "dq": dq})


def _show(entry: dict) -> None:
    r = entry["result"]
    results.status_banner(r.report)
    results.run_stats(r.model, r.input_tokens, r.output_tokens, r.seconds, entry["cost"])
    results.render_report(r.report)
    results.review_panel(r.report, f"{entry['created']}-{r.run_timestamp}", r.run_timestamp)
    st.caption("Create a downloadable report from the **Executive Reports** page.")
